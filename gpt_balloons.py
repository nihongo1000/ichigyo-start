#!/usr/bin/env python3
"""ブログごとのSWELL吹き出しと、新規記事での配置を確認する。"""
import argparse
from html import escape, unescape
import json
import os
from pathlib import Path
import re

from gpt_list_diagrams import sections

ID = r'[1-9][0-9]*'
SHORTCODE = re.compile(r'\[speech_balloon id="(' + ID + r')"\]([^\[\]<>\n]+)\[/speech_balloon\]')
BLOCK = re.compile(r'<!--\s*wp:shortcode\s*-->\s*(' + SHORTCODE.pattern + r')\s*<!--\s*/wp:shortcode\s*-->')
NATIVE = re.compile(
    r'<!--\s*wp:loos/balloon\s+(\{[^\n]+?\})\s*-->\s*<p>(.*?)</p>\s*<!--\s*/wp:loos/balloon\s*-->',
    re.S,
)
ANY_BALLOON = re.compile(r'\[/?(?:speech_balloon|ふきだし)\b|\[\[/?BALLOON_|<!--\s*/?wp:loos/balloon\b', re.I)
INTRO_BLOCK = re.compile(
    r'\s*<!--\s*wp:(paragraph|image|table|html)\b[^>]*-->.*?<!--\s*/wp:\1\s*-->', re.S,
)
CLOSING_HEADING = re.compile(r'FAQ|Q\s*&\s*A|よくある質問|^(?:まとめ|おわりに|さいごに|最後に)', re.I)

WRITING_RULES = """吹き出しは選んだH2の冒頭付近に1組、記事全体で3〜4組。箇条書き・画像の配置や、
表と地図の隣接を保ち、H2の短い導入段落の近くに置く。少なくとも1つのH2とFAQ・結びは省略する。
1組は読者役（生徒）の [[BALLOON_LEFT]] から、案内役（先生）の [[BALLOON_RIGHT]] へ。
各マーカーを閉じ、2つのセリフの間に本文を置かない。各セリフは最大2文、1文30〜50字を目安に短く。
節ごとに違う論点を使い、問い返し・気づき・共感など反応を変える。本文の説明を繰り返さず、
未確認の個人経験・条件や実績を作らない。表示位置と画像は登録済みセットの設定に任せる。"""


def read_settings():
    root = os.environ.get('ICHIGYO_STATE_DIR')
    if not root:
        return None
    path = Path(root) / 'wp_auto' / 'balloon_settings.json'
    if not path.is_file():
        return None
    try:
        config = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(config, dict):
            raise ValueError
        if config.get('enabled') is False:
            return None
        student, teacher = (config.get(key) for key in ('student_id', 'teacher_id'))
        if config.get('enabled') is not True or any(
                type(value) is not int or value < 1 for value in (student, teacher)) or student == teacher:
            raise ValueError
    except (OSError, ValueError):
        raise SystemExit('BALLOON_NG 暗号化記録の吹き出しセット設定を点検してください。') from None
    return student, teacher


def shortcode_block(identifier, speech):
    return f'<!-- wp:shortcode -->\n[speech_balloon id="{identifier}"]{escape(speech)}[/speech_balloon]\n<!-- /wp:shortcode -->'


def convert_native(body):
    def convert(block):
        identifier = str(json.loads(block[1]).get('balloonID', ''))
        text = unescape(re.sub(r'<br\s*/?>', ' ', block[2], flags=re.I)).strip()
        if not re.fullmatch(ID, identifier) or not text or re.search(r'[\[\]<>\n]', text):
            raise SystemExit('BALLOON_NG 本体の吹き出しIDとセリフを確認してください。')
        return shortcode_block(identifier, text)
    return NATIVE.sub(convert, body)


def require_balloons(body, settings=None):
    speakers = settings if settings is not None else read_settings()
    if speakers is None:
        return
    all_blocks = list(BLOCK.finditer(body))
    if ANY_BALLOON.search(BLOCK.sub('', body)):
        raise SystemExit('BALLOON_NG 吹き出しはセットIDだけを指定したショートコードブロックにしてください。')
    headings = sections(body)
    h2 = [section for section in headings if section.level == 2]
    pairs = 0
    for section in h2:
        entries = list(BLOCK.finditer(section.content))
        if not entries:
            continue
        if len(entries) != 2 or CLOSING_HEADING.search(section.title):
            raise SystemExit(f'BALLOON_NG H2「{section.title}」には最大1組です。FAQや結びは省略します。')
        left, right = entries
        if (int(left[2]), int(right[2])) != speakers or section.content[left.end():right.start()].strip():
            raise SystemExit(f'BALLOON_NG H2「{section.title}」で生徒役→先生役を続けて配置してください。')
        intro = section.content[:left.start()]
        prefix = list(INTRO_BLOCK.finditer(intro))
        if INTRO_BLOCK.sub('', intro).strip() or not 1 <= sum(m[1] == 'paragraph' for m in prefix) <= 2:
            raise SystemExit(f'BALLOON_NG H2「{section.title}」の冒頭1〜2段落の後に配置してください。')
        for entry in entries:
            speech = unescape(entry[3]).strip()
            sentences = re.findall(r'[^。！？!?]+', speech)
            if not 1 <= len(sentences) <= 2 or re.search(r'https?://|[<>\[\]]', speech, re.I):
                raise SystemExit(f'BALLOON_NG H2「{section.title}」の各セリフは2文以内の平文にしてください。')
        pairs += 1
    if pairs * 2 != len(all_blocks):
        raise SystemExit('BALLOON_NG 吹き出しはH2の冒頭付近にだけ配置してください。')
    if not 3 <= pairs <= 4 or pairs >= len(h2):
        raise SystemExit(f'BALLOON_NG {pairs}組。記事全体で3〜4組、吹き出しなしのH2も1つ以上必要です。')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('article', type=Path)
    args = parser.parse_args()
    settings = read_settings()
    if settings is None:
        print('BALLOON_DISABLED')
        return
    require_balloons(args.article.read_text(encoding='utf-8'), settings)
    print('BALLOON_OK')


if __name__ == '__main__':
    main()
