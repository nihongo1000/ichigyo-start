#!/usr/bin/env python3
"""通常記事の品質検査と、検査したブロックHTMLの下書き保存。"""
import argparse
from collections import Counter
from contextlib import redirect_stdout
from html.parser import HTMLParser
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import urlsplit

from gpt_balloons import require_balloons
from gpt_capture_tables import require_review_capture, require_review_capture_record
from gpt_list_diagrams import IMAGE, image_role, media_id, require_list_diagrams, sections

MIN_ARTICLE_CHARS = 5000


class Article(HTMLParser):
    def __init__(self, body):
        super().__init__()
        self.text = []
        self.links = []
        self.feed(body)

    def handle_data(self, data):
        self.text.append(data)

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            href = dict(attrs).get('href')
            if href:
                self.links.append(href)


SKIP = ('まとめ', 'おわりに', 'さいごに', '最後に', 'よくある質問', 'FAQ', 'Q&A')


def check_links(links, host, official_links, facts):
    sources = set(re.findall(r'^- .+｜.+｜\s*(https?://\S+)', facts, re.M))
    allowed = set(official_links)
    if not allowed <= sources:
        raise SystemExit('公式リンクの完全なURLを事実メモに記録してください。')
    found = set()
    for href in links:
        href = href.strip()
        url = urlsplit(href)
        if (url.scheme and url.scheme not in ('http', 'https')) or url.username is not None:
            raise SystemExit('本文に未対応のリンク形式があります。')
        if url.hostname and url.hostname != host:
            if href not in allowed or url.scheme != 'https':
                raise SystemExit('本文に未確認の外部リンクがあります。')
            found.add(href)
    if found != allowed:
        raise SystemExit('指定された公式リンクが本文にそろっていません。')
    return len(found)


def check_layout(body, image_roles=None):
    require_list_diagrams(body, image_roles)
    heading_images = Counter()
    seen_media = set()
    expected_h2 = []
    real_h2 = []
    for section in sections(body):
        if section.level == 2 and not any(word in section.title for word in SKIP) and len(expected_h2) < 3:
            expected_h2.append(section.index)
        prefix = section.content.lstrip()
        diagrams = 0
        for image in IMAGE.finditer(section.content):
            block = image[0]
            native_role = image_role(block)
            role = native_role
            if image_roles is not None:
                identifier = media_id(block)
                role = image_roles.get(identifier)
                if not role or identifier in seen_media or (native_role and native_role != role):
                    raise SystemExit('本文画像と画像の役割一覧が一致しません。')
                seen_media.add(identifier)
            if not role:
                continue
            if not prefix.startswith(block):
                raise SystemExit('画像の位置が見出し直下の規則と一致しません。')
            prefix = prefix[len(block):].lstrip()
            heading_images[block] += 1
            if role == 'h2-photo' and section.level == 2:
                real_h2.append(section.index)
            elif role == 'h3-diagram' and section.items and diagrams == 0:
                diagrams += 1
            else:
                raise SystemExit('写真・図解と見出しの対応を確認してください。')
    if not expected_h2 or expected_h2 != real_h2:
        raise SystemExit('H2写真の枚数・配置を確認してください。')
    if image_roles is not None and seen_media != image_roles.keys():
        raise SystemExit('画像の役割一覧に本文にない画像があります。')
    if Counter(m[0] for m in IMAGE.finditer(body)) != heading_images:
        raise SystemExit('見出し直下の写真・図解以外の本文画像があります。')


def run_check(scripts, name, *args, directory):
    result = subprocess.run(
        [sys.executable, str(scripts / name), *map(str, args)], cwd=directory,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=False,
    )
    print(result.stdout, end='')
    if result.returncode:
        raise SystemExit(f'{name} が合格条件に達していません。')
    return result.stdout


def score_independently(scripts, args, title, reports):
    sys.path.insert(0, str(scripts))
    import strict_score

    original = strict_score.run_ai

    def request(task, command, *, input, **kwargs):
        return original(task, command, input=input + '\n\n' + reports, **kwargs)

    strict_score.run_ai = request
    argv = sys.argv
    sys.argv = [argv[0], str(args.article), '--keyword', args.keyword, '--title', title,
                '--type', args.article_type, '--label', args.article_type, '--facts', str(args.facts)]
    if args.reader:
        sys.argv.extend(['--reader', args.reader])
    output = io.StringIO()
    try:
        with redirect_stdout(output):
            strict_score.main()
    finally:
        sys.argv = argv
        strict_score.run_ai = original
    text = output.getvalue()
    print(text, end='')
    score = re.search(r'^STRICT_SCORE (\d+)$', text, re.M)
    repetition = re.search(r'^[-・]\s*同じ形のくり返しが無い\s*[:：]\s*(\d{1,2})\s*/\s*15\b', text, re.M)
    if not score or not repetition or int(score[1]) < 80 or not 11 <= int(repetition[1]) <= 15:
        raise SystemExit('独立採点が80点以上、くり返しが11/15以上である必要があります。')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('scripts', type=Path)
    p.add_argument('article', type=Path, help='先頭コメントにタイトルを含む最終ブロックHTML')
    p.add_argument('--keyword', required=True)
    p.add_argument('--type', dest='article_type', required=True)
    p.add_argument('--facts', type=Path, required=True)
    p.add_argument('--reader')
    p.add_argument('--research-log', type=Path, required=True)
    p.add_argument('--save', action='store_true', help='検査済み本文をWordPressに下書き保存する')
    p.add_argument('--featured-media', type=int)
    captures = p.add_mutually_exclusive_group()
    captures.add_argument('--official-capture-id', type=int, help='口コミ・評判の記事で使用する公式キャプチャのメディアID')
    captures.add_argument('--capture-unavailable', help='本体の手順で公式キャプチャを省略できる場合の理由')
    p.add_argument('--official-capture-review', type=Path,
                   help='公式トップのURL・メディアID・目視内容を記録したリポジトリ外のJSON')
    p.add_argument('--official-link', action='append', default=[], metavar='URL',
                   help='読者が開催・営業・予約を確認するための公式HTTPS URL。事実メモと同じURLを個別に指定')
    p.add_argument('--school-introduction', action='append', default=[], metavar='H3',
                   help='比較・選び方ガイドで個別に紹介する教室・校舎のH3を掲載順にすべて指定')
    p.add_argument('--venue-capture-id', type=int, action='append', default=[], metavar='MEDIA_ID',
                   help='会場案内のH3直下に置く公式キャプチャのメディアID')
    p.add_argument('--image-roles', type=Path,
                   help='既存下書きの読み取り検査用。画像IDとh2-photo/h3-diagramの対応を記したJSON')
    args = p.parse_args()
    if os.environ.get('ICHIGYO_AI') != 'gpt':
        p.error('ICHIGYO_AI=gpt が必要です。')
    scripts = args.scripts.resolve()
    for attr in ('article', 'facts', 'research_log'):
        setattr(args, attr, getattr(args, attr).resolve())
    original = args.article.read_text(encoding='utf-8')
    header = re.match(r'\s*<!--\s*([^\n<>]+?)\s*-->\s*', original)
    if not header or header[1].startswith('wp:'):
        p.error('先頭コメントにタイトルを入れてください。')
    title, body = header[1], original[header.end():]
    # タイトルの決まり（配布版 v7.27 の rule_gate.py。オーナーが 2026-12-20 に GPT版にも入れると決めた）：「｜」なし・36字まで など
    sys.path.insert(0, str(scripts))
    import rule_gate
    bad = rule_gate.title_problems(title)
    if bad:
        raise SystemExit('TITLE_RULE_NG タイトルを直してください: ' + ' ／ '.join(bad) + f'　タイトル:「{title}」')
    print('TITLE_RULE_OK')
    if '<!-- wp:' not in body:
        raise SystemExit('本文はWordPressのブロックHTMLで渡してください。')
    facts = args.facts.read_text(encoding='utf-8') if args.facts.is_file() else ''
    capture = None
    if args.article_type.upper() == 'REVIEW':
        if args.official_capture_id is not None and args.official_capture_id > 0:
            require_review_capture_record(args.official_capture_review, args.official_capture_id, facts)
            print('CAPTURE_REVIEW_OK')
            capture = require_review_capture(body, args.official_capture_id, require_h3=True)
            print('CAPTURE_TABLE_OK 1')
        elif args.official_capture_id is None and args.capture_unavailable and args.capture_unavailable.strip():
            if args.official_capture_review is not None:
                p.error('画像を省略する場合は --official-capture-review を外してください。')
            print('CAPTURE_TABLE_SKIPPED', args.capture_unavailable.strip())
        else:
            p.error('口コミ・評判の記事には --official-capture-id または --capture-unavailable が必要です。')
    elif any(value is not None for value in (args.official_capture_id, args.official_capture_review, args.capture_unavailable)):
        p.error('公式キャプチャの指定は口コミ・評判の記事で使ってください。')
    require_balloons(body)
    from gpt_prose import require_prose
    require_prose(body)
    article = Article(body)
    size = len(re.sub(r'\s', '', ''.join(article.text)))
    if size < MIN_ARTICLE_CHARS:
        raise SystemExit(f'本文 {size:,}字。通常記事は{MIN_ARTICLE_CHARS:,}字以上が必要です。')
    host = urlsplit(os.environ.get('WP_SITE', '')).hostname
    if re.search(r'参考リンク|(?:料金|数値)の出典', ''.join(article.text)):
        raise SystemExit('本文に出典欄があります。根拠は記事外の事実メモへ移してください。')
    if not re.search(r'^- .+｜.+｜\s*https?://\S+', facts, re.M):
        raise SystemExit('出典URLを含む事実メモが必要です。')
    official_count = check_links(article.links, host, args.official_link, facts)
    venue_captures = []
    if args.school_introduction:
        if len(set(args.school_introduction)) != len(args.school_introduction):
            p.error('個別紹介の教室・校舎のH3は異なる名前にしてください。')
        if len(args.school_introduction) != len(args.venue_capture_id):
            p.error('個別紹介のH3ごとに、公式キャプチャのメディアIDが必要です。')
        introductions = [section for section in sections(body)
                         if section.level == 3 and section.title in args.school_introduction]
        if [section.title for section in introductions] != args.school_introduction:
            raise SystemExit('SCHOOL_CAPTURE_NG 紹介する教室・校舎のH3が掲載順にそろっていません。')
        for section, identifier in zip(introductions, args.venue_capture_id):
            image = IMAGE.match(section.content.lstrip())
            if not image or media_id(image[0]) != str(identifier):
                raise SystemExit('SCHOOL_CAPTURE_NG 指定した各H3の直下に、その教室・校舎の公式キャプチャを置いてください。')
        print(f'SCHOOL_CAPTURE_OK {len(introductions)}')
    if args.venue_capture_id:
        identifiers = args.venue_capture_id
        if min(identifiers) < 1 or len(set(identifiers)) != len(identifiers):
            p.error('会場キャプチャのメディアIDは重複のない正の整数で指定してください。')
        first_images = {
            media_id(image[0])
            for section in sections(body) if section.level == 3
            if (image := IMAGE.match(section.content.lstrip()))
        }
        for identifier in identifiers:
            if str(identifier) not in first_images:
                raise SystemExit('CAPTURE_TABLE_NG 会場の公式キャプチャはH3の直下に置いてください。')
            venue_captures.append(require_review_capture(body, identifier))
        print(f'VENUE_CAPTURE_TABLE_OK {len(venue_captures)}')
    roles = None
    if args.image_roles:
        if args.save:
            p.error('--image-roles は読み取り検査にだけ使えます。')
        try:
            roles = json.loads(args.image_roles.read_text(encoding='utf-8'))
            if not isinstance(roles, dict) or any(
                not re.fullmatch(r'[1-9][0-9]*', key) or role not in ('h2-photo', 'h3-diagram')
                for key, role in roles.items()
            ):
                raise ValueError
        except (OSError, ValueError):
            p.error('--image-roles には画像IDと役割のJSONオブジェクトを指定してください。')
    layout_body = body.replace(capture, '', 1) if capture else body
    for venue_capture in venue_captures:
        layout_body = layout_body.replace(venue_capture, '', 1)
    check_layout(layout_body, roles)
    print(f'ARTICLE_LAYOUT_OK chars={size} external_links={official_count}')
    directory = args.article.parent
    research = run_check(scripts, 'research_check.py', args.research_log, directory=directory)
    if not research.rstrip().endswith('RESEARCH_OK'):
        raise SystemExit('調査ログを確認してください。')
    style = run_check(scripts, 'style_check.py', args.article, '--gpt-prose', directory=directory)
    if not re.search(r'^結果: FAIL 0件\b', style, re.M):
        raise SystemExit('文体検査のFAILを修正してください。')
    content = run_check(scripts, 'content_check.py', args.article, '--type', args.article_type,
                        '--keyword', args.keyword, directory=directory)
    machine = run_check(scripts, 'score_article.py', args.article, '--keyword', args.keyword,
                        '--images', 'h2', '--min-chars', MIN_ARTICLE_CHARS, directory=directory)
    if '同じ文末が' in machine:
        raise SystemExit('文末が続く箇所を自然な完結文に言い直してください。')
    reports = '\n\n'.join((style, content, machine, '==== 出典URL付き事実メモ ====\n' + args.facts.read_text(encoding='utf-8')))
    score_independently(scripts, args, title, reports)
    if args.save:
        if not args.featured_media or args.featured_media < 1:
            p.error('下書き保存には --featured-media が必要です。')
        if 'dryrun://' in body or '<!-- wp:' not in body:
            raise SystemExit('本体の画像を登録して最終ブロックHTMLに反映してください。')
        if args.article.read_text(encoding='utf-8') != original:
            raise SystemExit('検査中に本文ファイルが変更されました。')
        if not host or urlsplit(os.environ.get('WP_SITE', '')).scheme != 'https':
            raise SystemExit('WP_SITE に HTTPS の接続先が必要です。')
        import wp_post
        wp = wp_post.WP()
        from gpt_eyecatch import PHOTO_TITLE, read_settings, require_photo_title
        if read_settings().get('featured') == PHOTO_TITLE:
            from io import BytesIO
            from urllib.error import URLError
            from urllib.request import Request, urlopen
            media = wp.req('GET', f'/media/{args.featured_media}', query={'_fields': 'id,source_url'})
            url = media.get('source_url', '')
            if urlsplit(url).scheme != 'https':
                raise SystemExit('EYECATCH_NG 登録済み画像のHTTPS URLを確認してください。')
            try:
                with urlopen(Request(url, headers={'User-Agent': 'Mozilla/5.0'}), timeout=20) as response:
                    if urlsplit(response.geturl()).scheme != 'https':
                        raise SystemExit('EYECATCH_NG 登録済み画像の接続先を確認してください。')
                    image = response.read(8_000_001)
            except (URLError, OSError, ValueError):
                raise SystemExit('EYECATCH_NG 登録済み画像を読み戻せません。') from None
            if len(image) > 8_000_000:
                raise SystemExit('EYECATCH_NG 登録済み画像のサイズを確認してください。')
            require_photo_title(BytesIO(image))
        else:
            wp.req('GET', f'/media/{args.featured_media}', query={'_fields': 'id'})
        candidates = wp.all('/posts', {'search': title, 'context': 'edit',
                                       'status': 'draft,pending,private,future,publish', '_fields': 'id,status,title'})
        if any(item['title']['raw'] == title for item in candidates):
            raise SystemExit('同じタイトルの投稿があります。二重保存を避けるため、その投稿を確認してください。')
        from places_fetch import KEY_MARK, fill_key, mask_key
        post_body = fill_key(body)
        if post_body is None:
            raise SystemExit('地図の埋め込み設定を確認してください。')
        post = wp.req('POST', '/posts', data={
            'title': title, 'content': post_body, 'featured_media': args.featured_media, 'status': 'draft',
        })
        saved = wp.req('GET', f'/posts/{post["id"]}', query={'context': 'edit', '_fields': 'id,status,content,featured_media'})
        saved_body = saved['content']['raw'].strip()
        if KEY_MARK in body:
            if KEY_MARK in saved_body:
                raise SystemExit('地図の埋め込み設定が保存されていません。')
            saved_body = mask_key(saved_body)
        if (saved['status'] != 'draft' or saved['featured_media'] != args.featured_media
                or saved_body != body.strip()):
            raise SystemExit(f'下書き #{saved["id"]} の保存結果を確認してください。')
        if capture:
            require_review_capture(saved['content']['raw'], args.official_capture_id, require_h3=True)
        for identifier in args.venue_capture_id:
            require_review_capture(saved['content']['raw'], identifier)
        print(f'DRAFT_OK {saved["id"]}')
    else:
        print(f'ARTICLE_CHECK_OK chars={size}')


if __name__ == '__main__':
    main()
