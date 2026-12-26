"""地域ランキングと地図記事の共通検査。"""
import json
import os
import re
from pathlib import Path

from gpt_list_diagrams import HEAD, IMAGE, SRC, plain
from gpt_capture_tables import TABLE, RANK, regional_images, table_headers

MAP = re.compile(r'/maps/embed/v1/(?:place|search)\b')
INTRO = re.compile(r'<!--\s*wp:paragraph\b[^>]*-->\s*<p\b[^>]*>(.*?)</p>\s*<!--\s*/wp:paragraph\s*-->', re.S)
HEADINGS = re.compile(r'<h([23])\b[^>]*>(.*?)</h\1>', re.S | re.I)


def is_local(body):
    # The single-service REVIEW and regional layouts share review_shot's CSS class.
    if (MAP.search(body) or re.search(r'(?:/|src=")(?:shot_|rank_cap_)', body)
            or any(table_headers(t[0]) == ['', '詳細'] for t in TABLE.finditer(body))):
        return True
    if 'ichigyo-official-shot' not in body:
        return False
    record = os.getenv('ICHIGYO_REVIEW_CAPTURE_RECORD')
    facts = os.getenv('ICHIGYO_REVIEW_FACTS')
    if not record or not facts or any(RANK.match(plain(h[2])) for h in HEADINGS.finditer(body)):
        return True
    from gpt_capture_tables import require_review_capture, require_review_capture_record
    captures = list(regional_images(body))
    if len(captures) != 1:
        return True
    meta = json.loads(Path(record).read_text(encoding='utf-8'))
    identifier = meta['media_id']
    if type(identifier) is not int or identifier <= 0:
        return True
    require_review_capture_record(Path(record), identifier, Path(facts).read_text(encoding='utf-8'))
    block = require_review_capture(body, identifier, require_h3=True)
    src = SRC.search(block)
    return not ('ichigyo-official-shot' in block and src and src[2] == meta.get('url')
                and '料金や内容は変更されることがあるため、申し込み前に公式サイトをご確認ください。' in plain(body)
                and 'href="' + meta['official_home'] + '"' in body)


def school_parts(body, rendered=False):
    headings = [h for h in (HEADINGS if rendered else HEAD).finditer(body) if h[1] in ('2', '3')]
    for n, h in enumerate(headings):
        if h[1] != '3':
            continue
        end = headings[n + 1].start() if n + 1 < len(headings) else len(body)
        section = body[h.end():end]
        name = plain(h[2])
        if (RANK.match(name) or '/maps/embed/v1/place' in section
                or re.search(r'(?:/|src=")shot_|ichigyo-official-shot', section)
                or any(table_headers(t[0]) == ['', '詳細'] for t in TABLE.finditer(section))
                or (not rendered and any(regional_images(section)))):
            yield name, section, end


def boundary(body):
    parts = list(school_parts(body, True))
    if parts:
        h = HEADINGS.search(body, parts[-1][2])
        if h and h[1] == '2':
            return plain(h[2])
        raise ValueError('最後の教室紹介の直後に後半のH2が必要です。')
    return ''


def layout(body, expected=None):
    parts = list(school_parts(body))
    if not parts or (expected is not None and len(parts) != expected):
        raise SystemExit('CAPTURE_TABLE_NG 教室数を照合できません。')
    seen = set()
    for name, section, _ in parts:
        def reject(reason):
            raise SystemExit(f'CAPTURE_TABLE_NG {name[:45]} {reason}')
        block = section.lstrip()
        image = IMAGE.match(block)
        if not image or len(list(regional_images(section))) != 1 or not list(regional_images(image[0])):
            reject('教室名の直下に公式キャプチャを1枚置いてください。')
        src = SRC.search(image[0])
        if not src or src[2] in seen or not re.search(r'<a\b[^>]*href="https?://[^"]+"[^>]*>\s*<img\b', image[0]):
            reject('公式リンク・画像の不足または画像の重複です。')
        seen.add(src[2])
        rest = block[image.end():].lstrip()
        table = TABLE.match(rest)
        headers = ['', '詳細'] if RANK.match(name) else ['項目', '内容']
        if not table or table_headers(table[0]) != headers or not re.search(r'<td\b', table[0]):
            reject('キャプチャの直後に基本情報表が必要です。')
        if sum(table_headers(t[0]) == headers for t in TABLE.finditer(section)) != 1:
            reject('基本情報表が重複しています。')
        rest = rest[table.end():].lstrip()
        p = INTRO.match(rest)
        if p and 'has-small-font-size' in p[0]:
            p = INTRO.match(rest[p.end():].lstrip())
        if not p or not plain(p[1]).strip():
            reject('表の直後に紹介文を置いてください。')
    if sum(1 for _ in regional_images(body)) != len(parts):
        raise SystemExit('CAPTURE_TABLE_NG 教室の外にキャプチャがあります。')
    return len(parts)


def guard_body(path, data, current):
    """本文の関所と外部リンクの関所（配布版 v7.60・v7.57 と同じ道具。オーナーの指摘 2026-12-27
    「大きな変更をかってにAIがやるのであれば、いつの間にかスパムやウイルスサイトをばらまくことになる」）。
    GPT版のブログへの書き込みは全部ここを通るので、ここで止める。スイッチでは外せない。
    - 新しく入ったスクリプト・知らない埋め込み枠・フォーム・on〜=・javascript: などがあれば書かない
    - 公開中の記事で、吹き出し・箇条書き・表・画像が元より減る書き込みはしない
    - 新しく入った外部リンクは link_guard が確かめ、だめなリンクは文字だけ残して外す（本文を書くとき）。
      本文なしの公開では外せないので、だめなリンクが残っていれば公開しない"""
    import body_guard
    import link_guard
    from places_fetch import mask_key
    previous = current['content']['raw'] if current else ''
    body = data.get('content', previous)
    old, new = mask_key(previous), mask_key(body)
    bad = body_guard.danger(new, old if 'content' in data else '')
    if bad:
        raise SystemExit('BODY_GUARD NG 本文に危ない物があります（スクリプト・埋め込み枠・フォームなど）: ' + ' ／ '.join(bad[:3]))
    if 'content' in data:
        if current.get('status') == 'publish' and previous != body:
            lost = body_guard.lost(old, new)
            if lost:
                raise SystemExit('BODY_GUARD NG 公開中の記事から減った物があります（' + ' ／ '.join(lost)
                                 + '）。消さずに、会話の中身や言い回しを変えて直す。記事は1字も変えていません')
            print('ELEMENTS ' + body_guard.line(old, new) + '（報告にこの1行をそのまま書く）')
            try:
                body_guard.log(current.get('id', ''), current.get('link', ''), old, new)
            except OSError:
                pass
        cleaned, _ = link_guard.clean(body, previous, (), pid=str(current.get('id') or ''),
                                      title=(current.get('title') or {}).get('raw', '') if current else '')
        data['content'] = cleaned
        return
    left = [w for _h, w, _f, _t, _s in link_guard.review(previous, '', (), need_source=False,
                                                          src_map=link_guard.posted_map(current.get('id')))
            if w]
    if left:
        raise SystemExit(f'LINK_GUARD NG 公開する下書きに、確かめられない外部リンクが {len(left)}本 あります（{left[0]}）。'
                         '下書きを直してから公開する')


def before_write(wp, path, data):
    """本文なしの公開操作も、保存済み本文と公開記事一覧を取得して検査する。"""
    from gpt_replacement import before as check_replacement
    check_replacement(wp, path, data)
    if 'content' not in data and data.get('status') not in ('publish', 'future'):
        return
    current = {}
    if path.rstrip('/') != '/posts':
        current = wp.req('GET', path, query={'context': 'edit', '_fields':'id,status,categories,content,title,link'})
    guard_body(path, data, current)
    previous = current['content']['raw'] if current else ''
    body = data.get('content', previous)
    from gpt_similarity import check
    check(wp, current.get("id"), body)
    from gpt_intent import before
    before(wp, current.get("id"), body)
    if data.get('status') in ('publish','future') and current.get('status') == 'draft' and is_local(previous):
        if data.get('content', previous) != previous:
            raise SystemExit('下書き本文の変更と公開は同時にできません。')
    if not (is_local(body) or is_local(previous) or os.getenv('ICHIGYO_TAIL_REQUEST')):
        return
    from gpt_prose import require_prose
    from gpt_local_tail import fetch_posts, reference_tail
    layout(body)
    if 'の情報は、それぞれの' in body or os.getenv('ICHIGYO_PLACES_JSON'):
        from places_fetch import load, clean_address
        from official_places import norm
        from html import unescape
        info = load() or {}
        if info.get('origin') == 'official' or 'の情報は、それぞれの' in body:
            if info.get('origin') != 'official' or 'Google マップの公開データ' in body:
                raise SystemExit('OFFICIAL_NG source')
            used = set()
            for heading, section, _ in school_parts(body):
                table = TABLE.search(section)
                shot = IMAGE.match(section.lstrip())
                cells = [norm(plain(td)) for td in re.findall(r'<td\b[^>]*>(.*?)</td>', table[0], re.S)] if table else []
                addresses = [b for a,b in zip(cells,cells[1:]) if a=='住所']
                matches = [x for x in info['places'] if norm(x['name']) in norm(heading)
                           and addresses == [norm(clean_address(x['address']))]
                           and shot and 'href="'+x['website']+'"' in unescape(shot[0])]
                if len(matches)!=1 or matches[0]['id'] in used:
                    raise SystemExit('OFFICIAL_NG heading, address or official capture link')
                used.add(matches[0]['id'])
    require_prose(body)
    req = json.loads(Path(os.environ['ICHIGYO_TAIL_REQUEST']).read_text(encoding='utf-8'))
    site = wp.base.split('/wp-json/')[0]
    category = req['category']
    cats = data.get('categories', current.get('categories', []))
    excluded = current['id'] if current.get('status') == 'publish' else None
    if (site != req['site'] or category not in cats or req['exclude'] != excluded):
        raise SystemExit('LOCAL_TAIL_NG サイト・カテゴリ・除外IDを確認してください。')
    latest = {p['id']: reference_tail(p['content']['rendered']) for p in fetch_posts(site, category)
              if p['id'] != excluded}
    from gpt_local_tail import fingerprint
    expected = {r['id']: fingerprint(r['content']) for r in req['比較先']}
    if {i: fingerprint(rows) for i, rows in latest.items()} != expected:
        raise SystemExit('LOCAL_TAIL_NG 比較先が変わりました。再照合が必要です。')

    check_static_map(body)


def check_static_map(body):
    # オーナー決定。GPT版の地図の目視は公開後にClaudeが点検する。
    # WP.reqによる本文更新と、保存済み本文の公開の双方で静的検査を維持。
    from area_map_check import validate_area_map
    from places_fetch import mask_key
    import sys
    query = os.getenv('ICHIGYO_AREA_MAP_QUERY', '')
    try:
        if not query and '--area-map-query' in sys.argv:
            query = sys.argv[sys.argv.index('--area-map-query') + 1]
        validate_area_map(mask_key(body), query)
        validate_area_map(body, query, inserted=True)
    except (ValueError, IndexError):
        raise SystemExit('AREA_MAP_STATIC_NG 地図HTMLと予定した検索語を確認してください。') from None
    print('AREA_MAP_STATIC_OK')
