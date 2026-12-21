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
    return bool(MAP.search(body) or re.search(r'(?:/|src=")shot_|ichigyo-official-shot', body)
                or any(table_headers(t[0]) == ['', '詳細'] for t in TABLE.finditer(body)))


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


def copy_gate(wp, current, data, body):
    """地域の記事の使い回しを、点数に関係なく公開しない（配布版 v7.42 と同じ local_copy.py。オーナーの決め事 2026-12-21）。
    公開・予約にするとき、または公開中の記事の本文を書きかえるときだけ見る。ブログのほかの地域の記事（公開・下書きなど）と
    ほぼ同じ文（地名・店名・数字だけ入れかえた文も同じに数える）が15%以上なら書き込まない。読めないときも書き込まない"""
    live = data.get('status') in ('publish', 'future') or (
        'content' in data and current.get('status') in ('publish', 'future') and data.get('status') in (None, 'publish', 'future'))
    if not live:
        return
    t = data.get('title', current.get('title') or '')
    title = (t.get('raw') or t.get('rendered') or '') if isinstance(t, dict) else str(t or '')
    try:
        import local_copy
    except ImportError as exc:
        raise SystemExit('LOCAL_COPY_NG 使い回しの確かめの道具（local_copy.py）がありません。公開しません。') from exc
    try:
        ng, why = local_copy.gate_body(wp, current.get('id'), title, body)
    except SystemExit as exc:
        raise SystemExit('LOCAL_COPY_NG ほかの地域の記事を読めず、比べられませんでした。公開しません。') from exc
    if ng:
        raise SystemExit(f'LOCAL_COPY_NG ほかの地域の記事とほぼ同じ文が {why.split("=")[1]} あります（15%未満にする）。公開・書き込みはしていません。')


def before_write(wp, path, data):
    """本文なしの公開操作も、保存済み本文と公開記事一覧を取得して検査する。"""
    if 'content' not in data and data.get('status') not in ('publish', 'future'):
        return
    current = {}
    if path.rstrip('/') != '/posts':
        current = wp.req('GET', path, query={'context': 'edit', '_fields':'id,status,categories,content,title'})
    previous = current['content']['raw'] if current else ''
    body = data.get('content', previous)
    copy_gate(wp, current, data, body)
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
