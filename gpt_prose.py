"""WordPress の地の文を検査する。違反には位置と件数を出す。"""

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from html.parser import HTMLParser
import os
from pathlib import Path
import re
import unicodedata


NON_PROSE = {'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'li', 'table',
             'blockquote', 'cite', 'figcaption', 'pre', 'script', 'style', 'dt'}
BRACKETS = {'「': '」', '『': '』', '(': ')', '[': ']', '【': '】', '〈': '〉', '《': '》'}
CLOSE = set(BRACKETS.values())
QUOTES = {'「', '『'}
END_MARK = '。！？!?'
POLITE = re.compile(
    r'(てくださいませ|ください|ございません|ございました|ございます|ありませんでした|ありません|'
    r'ませんでした|ました|でした|ません|ましょう|でしょう|です|ます)(かね|か|よね|ね|よ)?$'
)
PLAIN = re.compile(
    r'(である|であった|ではない|なのだ|だった|だろう|だ|'
    r'できる|できた|する|した|しない|なかった|なければならない|ない|'
    r'ある|あった|いる|いた|'
    r'[一-龯][ぁ-ん]{0,4}[うくぐすつぬぶむる]|[一-龯][ぁ-ん]{0,4}(?:った|いた|いだ|んだ|した|めた|けた|えた))'
    r'(?:よね|よ|ね)?$'
)
PLAIN_ADJ = re.compile(r'(多い|少ない|高い|低い|近い|遠い|長い|短い|早い|遅い|難しい|やすい|にくい|良い|よい|ほしい|欲しい|強い|弱い)$')
FRAGMENT = re.compile(r'(?:[、,：:；;…]|ので|けれど|けど|ものの|場合は|ときは|(?:で)?あれば|なければ|ために|(?:を|が|は|に|で|と|も|へ)|から|まで)$')
DUPLICATE = re.compile(r'(?P<word>[一-龯ァ-ヺー]{2,8}|[ぁ-ん]{3,8})(?P=word)|([をがはへ])\2')
REDUPLICATION = re.compile(r'一人一人|一つ一つ|ひとりひとり|人それぞれ')
TOPIC = re.compile(r'(?<![でにと])は(?:その|この|各|どの)?(?:[一-龯ァ-ヺー]{1,10}|[一-龯]{1,6}の[一-龯]{1,6})は(?![ずじ])')
STOCK_PHRASE = re.compile(
    r'してみてください|ておいてください|確認しておき(?:たい|ます|ましょう)|'
    r'ておくと安心(?:です)?|しておくと(?:安心|よい)|'
    r'必要があります|ことができます|こともあります|場合があります|とは限りません|'
    r'しやすくなります|しやすいでしょう|大切です|確認しましょう|'
    r'目を向けてください|相談してみてください'
)


class Paragraphs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.excluded = []
        self.heading = None
        self.section = '冒頭'
        self.paragraph = None
        self.link_depth = 0
        self.prose_text = False
        self.paragraphs = []

    def handle_starttag(self, tag, attrs):
        if tag in NON_PROSE:
            if not self.excluded and tag in ('h2', 'h3', 'h4'):
                self.heading = []
            self.excluded.append(tag)
        elif not self.excluded and tag == 'p':
            self.paragraph = (self.getpos()[0], self.section, [])
            self.prose_text = False
        elif not self.excluded and tag == 'a' and self.paragraph:
            self.link_depth += 1
        elif not self.excluded and tag == 'br' and self.paragraph:
            self.paragraph[2].append(' ')

    def handle_endtag(self, tag):
        if self.excluded and tag == self.excluded[-1]:
            self.excluded.pop()
            if not self.excluded and self.heading is not None:
                self.section = ''.join(self.heading).strip()
                self.heading = None
        elif tag == 'a' and self.link_depth and not self.excluded:
            self.link_depth -= 1
        elif tag == 'p' and self.paragraph:
            line, section, parts = self.paragraph
            text = ''.join(parts).strip()
            if text and self.prose_text:
                self.paragraphs.append((line, section, text))
            self.paragraph = None
            self.link_depth = 0

    def handle_data(self, data):
        if self.excluded:
            if self.heading is not None:
                self.heading.append(data)
        elif self.paragraph:
            self.paragraph[2].append(data)
            if data.strip() and not self.link_depth:
                self.prose_text = True


@dataclass(frozen=True)
class Sentence:
    line: int
    section: str
    index: int
    text: str
    prose: str

    @property
    def place(self):
        return f'{self.line}行「{self.section}」{self.index}文目'


def paragraphs_with_three_or_more(counts):
    """既存の文体検査とGPT版で共通の段落上限。"""
    return [index for index, count in enumerate(counts) if count >= 3]


def sentences(text, line, section):
    """引用内と括弧内の句点を地の文の区切りに数えない。"""
    text = unicodedata.normalize('NFKC', text)
    stack, result = [], []
    start = 0
    prose = []
    mismatch = False
    for index, char in enumerate(text):
        if char in BRACKETS:
            stack.append(char)
            continue
        if char in CLOSE:
            if stack and BRACKETS[stack[-1]] == char:
                stack.pop()
            else:
                mismatch = True
            continue
        if stack:
            continue
        prose.append(char)
        if char in END_MARK:
            value = ''.join(prose).strip()
            if value.strip(END_MARK + ' '):
                result.append(Sentence(line, section, len(result) + 1, text[start:index + 1].strip(), value))
            start = index + 1
            prose.clear()
    value = ''.join(prose).strip()
    if value:
        result.append(Sentence(line, section, len(result) + 1, text[start:].strip(), value))
    return result, bool(stack or mismatch)


def ending(prose):
    text = prose.rstrip(END_MARK + ' ').strip()
    polite = POLITE.search(text)
    if polite:
        return polite.group(0), 'polite'
    plain = PLAIN.search(text) or PLAIN_ADJ.search(text)
    if plain:
        return plain.group(0), 'plain'
    tail = re.split(r'[、,\s]', text)[-1]
    return (tail[-8:] if len(tail) >= 4 else ''), 'other'


def phrases(text):
    text = text.rstrip(END_MARK + ' ')
    found = [m.group() for m in STOCK_PHRASE.finditer(text)]
    # 句読点で区切られる同一の節を数える。短い語や固有名の頻出とは区別する。
    for clause in re.split(r'[、,；;]', text):
        clause = clause.strip()
        if 9 <= len(clause) <= 50 and re.search(r'[をがはにでと]', clause) and not STOCK_PHRASE.fullmatch(clause):
            found.append(clause)
    return found


# 文末の行き先の候補（丁寧体）。名前は ending() の返す形。
DESTINATIONS = ('ません', 'ました', 'でした', 'でしょう', 'ください', 'ますか', 'ですか',
                'ますね', 'ですね', 'ます', 'です', 'ませんか', 'ですよね', 'ますよ', 'ですよ',
                'くださいね', 'ましょう')
# 配布版 style_check.py の回数の上限（本文全体の出現回数）。行き先の空きにも当てる。
STYLE_LIMITS = (('でしょう', r'でしょう', 8), ('ましょう', r'ましょう', 3),
                ('ですよね', r'ですよね', 5), ('ですね', r'ですね[。！]', 6))
# 読む人に押しつけがましく見えやすい形。採点で減点されやすいので、行き先の最後に回す。
PUSHY = {'ますよ', 'ですよ', 'ませんか', 'くださいね', 'ましょう', 'ですよね'}


def ending_limit(total):
    """1種類の文末が許される最大の文数（全文の12%以内）。"""
    return total * 12 // 100


KINDS = (
    '文体混在', '壊れた文', '3文以上の段落', '1文段落率未達',
    '文末12%超', '同じ文末3連続', '同じ言い回し3回以上',
)


@dataclass
class ProseReport:
    sentence_count: int
    paragraph_count: int
    single_count: int
    issues: dict
    endings: Counter
    stream: tuple = ()
    body: str = ''

    @property
    def counts(self):
        return {kind: len(self.issues[kind]) for kind in KINDS}

    @property
    def passed(self):
        return self.sentence_count > 0 and not any(self.counts.values())

    def score_limits(self):
        c = self.counts
        language = 10 - 2 * (c['文体混在'] + c['壊れた文']) - c['3文以上の段落'] - 2 * c['1文段落率未達']
        repetition = 15 - 2 * c['文末12%超'] - c['同じ文末3連続'] - 2 * c['同じ言い回し3回以上']
        return {'日本語': max(0, language), '同じ形のくり返しが無い': max(0, repetition)}

    def summary(self):
        counts = ' / '.join(f'{kind}={count}' for kind, count in self.counts.items())
        return (f'地の文 {self.sentence_count}文 / 1文段落 {self.single_count}/{self.paragraph_count}\n'
                f'{counts}\n'
                f'文末の最多: ' + '、'.join(f'{key}={n}文' for key, n in self.endings.most_common(6)) + '\n'
                f'文末の上限: 1種類 {ending_limit(self.sentence_count)}文まで（全{self.sentence_count}文の12%）。'
                f'文を足す・消す・つなぐと上限も動きます。')

    def room(self):
        """行き先ごとに、あと何文その文末にしてよいか。"""
        limit = ending_limit(self.sentence_count)
        result = {}
        for key in DESTINATIONS:
            free = limit - self.endings.get(key, 0)
            for name, pattern, cap in STYLE_LIMITS:
                if name == key:
                    free = min(free, cap - len(re.findall(pattern, self.body)))
            result[key] = free
        return result

    def ending_guide(self):
        """文末の偏りを、何文・どの文・どの形へ直すかまで具体的に示す。"""
        over = {key: n - ending_limit(self.sentence_count) for key, n in self.endings.items()
                if n * 100 > self.sentence_count * 12}
        if not over and not self.issues['同じ文末3連続']:
            return []
        stream = list(self.stream)
        tails = [ending(s.prose)[0] for s in stream]
        room = self.room()
        free = [k for k in DESTINATIONS if k not in over and room[k] > 0 and k not in PUSHY]
        free += [k for k in DESTINATIONS if k not in over and room[k] > 0 and k in PUSHY]
        lines = ['直し方の案内（文末）: 指摘の文を全部変えない。下の数だけ、下の行き先へ変える。']
        for key, need in sorted(over.items(), key=lambda item: -item[1]):
            ranked = []
            for i, tail in enumerate(tails):
                if tail != key:
                    continue
                around = sum(1 for j in (i - 2, i - 1, i + 1, i + 2)
                             if 0 <= j < len(tails) and tails[j] == key)
                ranked.append((-around, i))
            picks = [stream[i] for _, i in sorted(ranked)[:need + 2]]
            lines.append(f'- 「{key}」は今{self.endings[key]}文、上限{ending_limit(self.sentence_count)}文。'
                         f'ちょうど{need}文だけ別の形にする（候補{len(picks)}文から、言い直しが自然な{need}文を選ぶ）:')
            lines.extend(f'    {s.place}: {s.text[:60]}' for s in picks)
        start = 0
        while start < len(tails):
            end = start
            while end + 1 < len(tails) and tails[end + 1] and tails[end + 1] == tails[start]:
                end += 1
            if tails[start] and end - start >= 2:
                for middle in range(start + 1, end, 2):
                    lines.append(f'- 「{tails[start]}」の3連続: 真ん中の {stream[middle].place} だけを、'
                                 f'下の空きのある形に変える（上の数に含めてよい）。')
            start = end + 1
        if free:
            lines.append('- 空きのある行き先（あと何文まで）: ' +
                         '、'.join(f'「{k}」{room[k]}' for k in free))
        lines.append('- 上限に達した形（ここへは変えない）: ' +
                     ('、'.join(f'「{k}」' for k in DESTINATIONS if room[k] <= 0 or k in over) or 'なし'))
        lines.append('- 形を変えるときは文の中身を言い直す。例: 「〜が必要です。」→「〜は欠かせません。」、'
                     '「目安は月2回ほどです。」→「目安は月2回ほど。」（名詞で止める形は文ごとに別の形として数える）、'
                     '迷う所だけ問いかけ「〜ますか？」。体験していない事を「〜ました」で作らない。'
                     '「〜ますよ」「〜ませんか」「〜くださいね」は押しつけがましく見え、採点で減点されやすいので最後の手段。')
        lines.append('- 文を足す・消す・つなぐと全体の文数と上限が変わるので、文末を直すときは文の数を変えない。'
                     '直したあと、ほかの文末が上限を超えていないかこの案内で確かめる。')
        return lines

    def render(self):
        lines = [self.summary()]
        for kind, problems in self.issues.items():
            lines.extend(f'FAIL [{kind}] {reason}' for reason in problems)
        lines.extend(self.ending_guide())
        if not self.sentence_count:
            lines.append('FAIL 検査対象の地の文がありません。')
        return '\n'.join(lines + ['PROSE_OK' if self.passed else 'PROSE_NG'])


def analyze(content, tone='polite'):
    hidden = '機密情報省略'
    for name in ('WP_APP_PASSWORD', 'ICHIGYO_PASS', 'MAPS_EMBED_KEY', 'PLACES_API_KEY', 'MUSE_API_KEY',
                 'BRAVE_API_KEY', 'RAKKO_API_KEY'):
        value = os.environ.get(name)
        if value:
            content = content.replace(value, hidden)
    parser = Paragraphs()
    parser.feed(content)
    parser.close()
    issues = {kind: [] for kind in KINDS}
    groups = []
    endings = defaultdict(list)
    wordings = defaultdict(list)
    single = 0
    for line, section, text in parser.paragraphs:
        if hidden in text or hidden in section:
            issues['壊れた文'].append(f'{line}行: 地の文や見出しに機密情報が含まれています。')
            continue
        sentences_in_paragraph, unmatched = sentences(text, line, section)
        place = f'{line}行「{section}」'
        if unmatched:
            issues['壊れた文'].append(f'{place}: 括弧が対応していません')
        if not sentences_in_paragraph:
            continue
        groups.append(sentences_in_paragraph)
        single += len(sentences_in_paragraph) == 1
        for sentence in sentences_in_paragraph:
            prose = sentence.prose.rstrip(END_MARK + ' ').strip()
            tail, style = ending(sentence.prose)
            if style in ('polite', 'plain') and style != tone:
                issues['文体混在'].append(f'{sentence.place}: {sentence.text}')
            reasons = []
            if sentence.prose[-1] not in END_MARK or FRAGMENT.search(prose):
                reasons.append('途中で切れた文または助詞・読点で終わる文')
            if DUPLICATE.search(REDUPLICATION.sub('', prose)):
                reasons.append('同じ語の連続')
            if TOPIC.search(prose):
                reasons.append('同じ節の「は」の重なり')
            if reasons:
                issues['壊れた文'].append(f'{sentence.place}: {"、".join(reasons)}: {sentence.text}')
            if tail:
                endings[tail].append(sentence)
            for phrase in sorted(phrases(sentence.prose)):
                wordings[phrase].append(sentence)

    stream = [sentence for group in groups for sentence in group]
    for index in paragraphs_with_three_or_more([len(group) for group in groups]):
        group = groups[index]
        issues['3文以上の段落'].append(f'{group[0].place}: 段落に{len(group)}文')
    if single * 2 < len(groups):
        locations = '、'.join(group[0].place for group in groups if len(group) != 1)
        issues['1文段落率未達'].append(f'{single}/{len(groups)}: {locations}')
    for key, found in endings.items():
        if len(found) * 100 > len(stream) * 12:
            at = '、'.join(s.place for s in found)
            issues['文末12%超'].append(f'「{key}」{len(found)}/{len(stream)}文: {at}')
    run = []
    previous = None
    for sentence in stream + [None]:
        tail = ending(sentence.prose)[0] if sentence else ''
        if not tail or tail != previous:
            if len(run) >= 3:
                at = '、'.join(s.place for s in run)
                issues['同じ文末3連続'].append(f'「{previous}」{len(run)}文: {at}')
            run = []
        if tail:
            run.append(sentence)
        previous = tail
    longer = set(wordings)
    for wording, found in wordings.items():
        if len(found) >= 3 and not any(
            wording != other and wording in other and found == wordings[other] for other in longer
        ):
            places = list(dict.fromkeys(s.place for s in found))
            unit = '文' if len(places) == len(found) else '回'
            issues['同じ言い回し3回以上'].append(f'「{wording}」{len(found)}{unit}: ' + '、'.join(places))
    return ProseReport(len(stream), len(groups), single, issues,
                       Counter({key: len(found) for key, found in endings.items()}),
                       tuple(stream), '\n'.join(text for _, _, text in parser.paragraphs))


def check_regional_review(content):
    request = os.getenv('ICHIGYO_TAIL_REQUEST')
    response = os.getenv('ICHIGYO_TAIL_RESPONSE')
    from gpt_regional import is_local, layout
    if not (request or response or is_local(content)):
        return
    layout(content)
    if not request or not response:
        raise SystemExit('LOCAL_TAIL_NG 地域記事の後半を先に照合してください。')
    from gpt_local_tail import verify_tail
    try:
        verify_tail(content, Path(request), Path(response))
    except (KeyError, AttributeError, KeyError, OSError, TypeError, ValueError) as exc:
        raise SystemExit('LOCAL_TAIL_NG 後半の照合結果を再確認してください。') from exc


def require_prose(content):
    check_regional_review(content)
    report = analyze(content)
    if not report.passed:
        raise SystemExit(report.render())
    return report


def check_both(article, scripts, facts=None, tone="polite", expected=None, header_end=0):
    """Report both gates for the same input, even when one fails."""
    import subprocess
    import sys
    article = Path(article).resolve()
    source = article.read_text(encoding="utf-8")
    if expected is not None and source != expected:
        raise SystemExit("CHECK_INPUT_CHANGED")
    check_regional_review(source)
    report = analyze(source[header_end:], tone)
    print(report.render(), flush=True)
    cmd = [sys.executable, str(Path(scripts).resolve() / "style_check.py"),
           str(article), "--gpt-prose"]
    if facts is not None:
        facts = Path(facts).resolve()
        if not facts.is_file():
            raise SystemExit("CHECK_FACTS_MISSING")
        cmd.extend(["--facts", str(facts)])
    result = subprocess.run(cmd, cwd=article.parent, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    print(result.stdout, end="")
    if article.read_text(encoding="utf-8") != source:
        raise SystemExit("CHECK_INPUT_CHANGED")
    if (not report.passed or result.returncode or
            re.findall(r"^結果: FAIL (\d+)件", result.stdout, re.M) != ["0"]):
        raise SystemExit("PROSE_STYLE_NG")
    print("PROSE_STYLE_OK")
    return result.stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('article', type=Path)
    parser.add_argument('--tone', choices=('polite', 'plain'), default='polite')
    parser.add_argument("--scripts", type=Path, help="配布キットのscripts。文体検査も同時に実施")
    parser.add_argument("--facts", type=Path)
    args = parser.parse_args()
    if args.scripts:
        check_both(args.article, args.scripts, args.facts, args.tone)
        return 0
    if args.facts:
        parser.error("--facts requires --scripts")
    source = args.article.read_text(encoding='utf-8')
    check_regional_review(source)
    report = analyze(source, args.tone)
    print(report.render())
    return 0 if report.passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
