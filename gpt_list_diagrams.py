#!/usr/bin/env python3
"""本文の箇条書きと見出し直下の図解を照合する。"""
import argparse
from dataclasses import dataclass
from html import escape, unescape
import json
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

HEAD = re.compile(r'<!--\s*wp:heading(?:\s+[^>]*?)?-->\s*<h([2-6])\b[^>]*>(.*?)</h\1>\s*<!--\s*/wp:heading\s*-->', re.S)
IMAGE = re.compile(r'<!--\s*wp:image\b[^>]*?-->.*?<!--\s*/wp:image\s*-->', re.S)
ITEM = re.compile(r'<li\b[^>]*>(.*?)</li>', re.S)
SRC = re.compile(r'\bsrc=(["\'])(.*?)\1', re.S)


def plain(markup):
    return unescape(re.sub(r'<[^>]+>', '', markup)).strip()


@dataclass(frozen=True)
class Section:
    index: int
    level: int
    title: str
    end_heading: int
    content: str

    @property
    def items(self):
        return tuple(item for match in ITEM.finditer(self.content) if (item := plain(match[1])))


def sections(body):
    headings = list(HEAD.finditer(body))
    return [
        Section(index, int(heading[1]), plain(heading[2]), heading.end(),
                body[heading.end():headings[index + 1].start() if index + 1 < len(headings) else len(body)])
        for index, heading in enumerate(headings)
    ]


def image_role(block):
    src = SRC.search(block)
    if not src:
        return None
    url = urlsplit(unescape(src[2]))
    name = Path(unquote(url.path or url.netloc)).name
    if name.startswith('h3_illust_'):
        return 'h3-diagram'
    if name.startswith('h2_'):
        return 'h2-photo'
    return None


def media_id(block):
    header = re.match(r'<!--\s*wp:image\s+({.*?})\s*-->', block, re.S)
    return str(json.loads(header[1]).get('id')) if header else ''


def missing_diagrams(body, roles=None):
    for section in sections(body):
        if not section.items:
            continue
        image = IMAGE.match(section.content.lstrip())
        if image and (image_role(image[0]) if roles is None else roles.get(media_id(image[0]))) == 'h3-diagram':
            continue
        yield section


def require_list_diagrams(body, roles=None):
    missing = list(missing_diagrams(body, roles))
    if missing:
        names = '\n'.join(f'- H{section.level} {section.title}' for section in missing)
        raise SystemExit('LIST_DIAGRAM_NG 見出し直下に図解が必要です。\n' + names)


def image_block(media, alt):
    identifier = int(media['id'])
    url = escape(media['url'], quote=True)
    label = escape(alt, quote=True)
    return (
        f'<!-- wp:image {{"id":{identifier},"sizeSlug":"large","linkDestination":"none"}} -->\n'
        f'<figure class="wp-block-image size-large"><img src="{url}" alt="{label}" class="wp-image-{identifier}"/></figure>\n'
        '<!-- /wp:image -->'
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('article', type=Path)
    args = parser.parse_args()
    require_list_diagrams(args.article.read_text(encoding='utf-8'))
    print('LIST_DIAGRAM_OK')


if __name__ == '__main__':
    main()
