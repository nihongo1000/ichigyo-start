#!/usr/bin/env python3
"""公式サイトのキャプチャと基本情報表の隣接を確認する。"""
import argparse
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from gpt_list_diagrams import HEAD, IMAGE, SRC, media_id, plain, sections

TABLE = re.compile(r'<!--\s*wp:table\b[^>]*?-->.*?<!--\s*/wp:table\s*-->', re.S)
CELL = re.compile(r'<t[hd]\b[^>]*>(.*?)</t[hd]>', re.S)
ROW = re.compile(r'<tr\b[^>]*>(.*?)</tr>', re.S)
RANK = re.compile(r'^(?:第\s*)?([1-9][0-9]*)\s*位(?:\s|[:：、]|$)')
REGIONAL_IMAGE = re.compile(r'(?:^|/)(?:shot_|rank_cap_)')


def table_headers(markup):
    row = ROW.search(markup)
    return [plain(x) for x in CELL.findall(row[1])] if row else []


def require_review_capture(body, identifier, *, require_h3=False):
    matches = [m for m in IMAGE.finditer(body) if media_id(m[0]) == str(identifier)]
    if len(matches) != 1:
        raise SystemExit('CAPTURE_TABLE_NG 指定した公式キャプチャが本文に1枚必要です。')
    capture = matches[0]
    if require_h3:
        headings = sections(body)
        h2 = [section.index for section in headings if section.level == 2]
        overview = headings[h2[0] + 1:h2[1] if len(h2) > 1 else len(headings)] if h2 else []
        if not any(
            section.level == 3 and section.title and section.content.lstrip().startswith(capture[0])
            for section in overview
        ):
            raise SystemExit('CAPTURE_TABLE_NG 最初のH2の中で、教室・サービス名のH3の直下に公式キャプチャを置いてください。')
    table = TABLE.match(body[capture.end():].lstrip())
    if not table or table_headers(table[0]) != ['項目', '内容']:
        raise SystemExit('CAPTURE_TABLE_NG 公式キャプチャの直下に「項目」「内容」の基本情報表を置いてください。')
    return capture[0]


def require_review_capture_record(path, identifier, facts):
    try:
        record = json.loads(path.read_text(encoding='utf-8'))
        home = record['official_home']
        url = urlsplit(home)
        if (record['media_id'] != identifier or record['captured_url'] != home
                or url.scheme != 'https' or not url.hostname or url.query or url.fragment
                or not any(line.rsplit('｜', 1)[-1].strip() == home for line in facts.splitlines())
                or any(not record[key].strip() for key in ('visible_site_name', 'visible_main_content'))):
            raise ValueError
    except (AttributeError, KeyError, OSError, TypeError, ValueError):
        raise SystemExit('CAPTURE_REVIEW_NG 事実メモの公式トップURLと一致する画像を目視し、メディアIDと表示内容を記録してください。') from None


def require_ranking_captures(body, identifiers):
    if len(set(identifiers)) != len(identifiers):
        raise SystemExit('CAPTURE_TABLE_NG 順位ごとに異なる公式キャプチャを指定してください。')
    ranked = []
    for section in sections(body):
        if section.level == 3 and (match := RANK.match(section.title)):
            ranked.append((int(match[1]), section))
    if [rank for rank, _ in ranked] != list(range(1, len(identifiers) + 1)):
        raise SystemExit('CAPTURE_TABLE_NG 順位のH3と指定したキャプチャの件数・順番が一致しません。')
    for (_, section), identifier in zip(ranked, identifiers):
        image = IMAGE.match(section.content.lstrip())
        if not image or media_id(image[0]) != str(identifier):
            raise SystemExit(f'CAPTURE_TABLE_NG {section.title} のH3直下に指定した公式キャプチャを置いてください。')
        require_review_capture(section.content, identifier)


def regional_school_sections(body):
    boundaries = [h for h in HEAD.finditer(body) if int(h[1]) <= 3]
    for i, heading in enumerate(boundaries):
        title = plain(heading[2])
        if heading[1] == '3' and RANK.match(title):
            end = boundaries[i + 1].start() if i + 1 < len(boundaries) else len(body)
            yield title, heading.end(), end


def regional_images(section):
    for block in IMAGE.finditer(section):
        src = SRC.search(block[0])
        if (src and REGIONAL_IMAGE.search(src[2])) or 'ichigyo-official-shot' in block[0]:
            yield block


def require_regional_capture_tables(body, expected=None):
    schools = list(regional_school_sections(body))
    if not schools:
        raise SystemExit('CAPTURE_TABLE_NG 地域ランキングの順位見出しがありません。')
    count = 0
    for title, start, end in schools:
        section = body[start:end]
        tables = [table for table in TABLE.finditer(section) if table_headers(table[0]) == ['', '詳細']]
        if len(tables) != 1:
            raise SystemExit(f'CAPTURE_TABLE_NG {title} の基本情報表は1つ必要です。')
        captures = list(regional_images(section))
        if len(captures) > 1:
            raise SystemExit(f'CAPTURE_TABLE_NG {title} の公式キャプチャが重複しています。')
        if captures:
            image = captures[0]
            table = tables[0]
            if table.start() < image.end() or section[image.end():table.start()].strip():
                raise SystemExit(f'CAPTURE_TABLE_NG {title} の基本情報表を公式キャプチャの直下に置いてください。')
            count += 1
    if expected is not None and count != expected:
        raise SystemExit(f'CAPTURE_TABLE_NG 指定した公式キャプチャが本文にそろっていません（{count}/{expected}）。')
    return count


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('article', type=Path)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--review', type=int, metavar='MEDIA_ID')
    mode.add_argument('--ranking', type=int, nargs='+', metavar='MEDIA_ID')
    mode.add_argument('--regional', action='store_true')
    p.add_argument('--expected', type=int, help='地域ランキングで予定した公式キャプチャ数')
    args = p.parse_args()
    body = args.article.read_text(encoding='utf-8')
    if args.expected is not None and (not args.regional or args.expected < 0):
        p.error('--expected は地域ランキングで0以上を指定してください。')
    if args.regional:
        print(f'CAPTURE_TABLE_OK {require_regional_capture_tables(body, args.expected)}')
        return
    ids = args.ranking if args.ranking is not None else [args.review]
    if not all(i > 0 for i in ids):
        p.error('メディアIDは正の整数で指定してください。')
    if args.ranking is not None:
        require_ranking_captures(body, args.ranking)
    else:
        require_review_capture(body, args.review, require_h3=True)
    print(f'CAPTURE_TABLE_OK {len(ids)}')


if __name__ == '__main__':
    main()
