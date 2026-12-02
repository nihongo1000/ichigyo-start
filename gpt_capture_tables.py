#!/usr/bin/env python3
"""公式サイトのキャプチャと基本情報表の隣接を確認する。"""
import argparse
from pathlib import Path
import re

from gpt_list_diagrams import IMAGE, media_id, plain, sections

TABLE = re.compile(r'<!--\s*wp:table\b[^>]*?-->.*?<!--\s*/wp:table\s*-->', re.S)
CELL = re.compile(r'<t[hd]\b[^>]*>(.*?)</t[hd]>', re.S)
ROW = re.compile(r'<tr\b[^>]*>(.*?)</tr>', re.S)
RANK = re.compile(r'^(?:第\s*)?([1-9][0-9]*)\s*位(?:\s|[:：、]|$)')


def require_review_capture(body, identifier):
    matches = [m for m in IMAGE.finditer(body) if media_id(m[0]) == str(identifier)]
    if len(matches) != 1:
        raise SystemExit('CAPTURE_TABLE_NG 指定した公式キャプチャが本文に1枚必要です。')
    capture = matches[0]
    table = TABLE.match(body[capture.end():].lstrip())
    row = ROW.search(table[0]) if table else None
    if not row or [plain(x) for x in CELL.findall(row[1])] != ['項目', '内容']:
        raise SystemExit('CAPTURE_TABLE_NG 公式キャプチャの直下に「項目」「内容」の基本情報表を置いてください。')
    return capture[0]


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


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('article', type=Path)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--review', type=int, metavar='MEDIA_ID')
    mode.add_argument('--ranking', type=int, nargs='+', metavar='MEDIA_ID')
    args = p.parse_args()
    body = args.article.read_text(encoding='utf-8')
    ids = args.ranking if args.ranking is not None else [args.review]
    if not all(i > 0 for i in ids):
        p.error('メディアIDは正の整数で指定してください。')
    if args.ranking is not None:
        require_ranking_captures(body, args.ranking)
    else:
        require_review_capture(body, args.review)
    print(f'CAPTURE_TABLE_OK {len(ids)}')


if __name__ == '__main__':
    main()
