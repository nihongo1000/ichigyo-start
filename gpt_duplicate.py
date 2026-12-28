"""Scope title matches using the verified site's draft inventory and editorial intent."""
import html
import json
import os
from pathlib import Path
import re
import unicodedata


def inventory(site):
    root = Path(os.environ['ICHIGYO_STATE_DIR']) / 'wp_auto'
    profile = json.loads((root / 'site_profile.json').read_text())
    if profile['site'].rstrip('/') != site or site != os.environ['WP_SITE'].rstrip('/'):
        raise SystemExit('DUP_SITE_MISMATCH')
    file = root / 'legacy_drafts.json'
    if not file.exists():
        return set()
    ids = json.loads(file.read_text())['exclude_from_edit_and_publish']
    if not isinstance(ids, list) or any(not re.fullmatch('[1-9][0-9]*', str(i)) for i in ids):
        raise SystemExit('DUP_INVALID_INVENTORY')
    return set(map(int, ids))


def scope(text):
    text = unicodedata.normalize('NFKC', html.unescape(text))
    text = re.sub(r'\s+', '', text)
    age = set()
    if re.search('大人|成人|社会人|シニア|[2-8]0代', text):
        age.add('adult')
    if re.search('子供|子ども|こども|キッズ|幼児|小学生|未就学|児童', text):
        age.add('child')
    if re.search('親子|全年齢|家族', text):
        age.update(['child','adult'])
    tasks = set()
    if re.search('メッセージ|例文|文例|手紙|書き方', text):
        tasks.add('wording')
    if re.search('贈り方|渡し方|渡すタイミング|手渡し', text):
        tasks.add('delivery')
    if re.search('贈り物|ギフト|プレゼント|差し入れ', text) and re.search(
            '花以外|おすすめ|人気|選び方|何を|[0-9]+選|プチギフト', text):
        tasks.add('selection')
    if re.search('教室|スクール', text):
        tasks.add('school')
    # Who gives to whom: a gift to the performer and the performer's return gift are separate questions.
    way = set()
    if re.search('お返し|返礼|内祝い', text):
        way.add('return')
    if re.search('プレゼント|贈り物|贈り方|差し入れ|ギフト|花束', text):
        way.add('give')
    return age, tasks, way


def distinct(source, other, *, replacement=False):
    a, x, v = scope(source)
    b, y, w = scope(other)
    if len(a) == len(b) == 1 and a != b:
        return True
    if len(v) == len(w) == 1 and v != w:
        return True
    # A verified general school directory and a dedicated age guide may coexist.
    if replacement and x == y == {'school'} and not a and len(b) == 1:
        return True
    return len(x) == len(y) == 1 and x != y and 'school' not in x | y


def short_words(keyword):
    """One-letter words such as the town 柏 that the shared title match leaves out."""
    text = unicodedata.normalize('NFKC', html.unescape(keyword or ''))
    words = [w.strip('「」【】[]') for w in re.split(r'\s+', text)]
    return [w for w in words if len(w) == 1 and not w.isdigit() and w not in ('年', '選')]


def filter_hits(rows, site, keyword, original_title=''):
    if rows is None:
        raise SystemExit('DUP_LOOKUP_FAILED')
    if not rows:
        return []
    legacy = inventory(site)
    short = short_words(keyword)
    keep = []
    for row in rows:
        pid = row.get('id')
        if type(pid) is not int or pid <= 0:
            raise SystemExit('DUP_INVALID_ID')
        if row['status'] == 'draft' and pid in legacy:
            print('DUP_LEGACY_DRAFT', pid)
        elif short and row.get('title') and not all(
                w in unicodedata.normalize('NFKC', html.unescape(row['title'])) for w in short):
            print('DUP_OTHER_PLACE', pid)
        elif row.get('title') and distinct(original_title or keyword, row['title'],
                                           replacement=bool(original_title)):
            print('DUP_DISTINCT_INTENT', pid)
        else:
            keep.append(row)
    return keep


if __name__ == '__main__':
    import sys
    import dup_guard
    site = os.environ['WP_SITE'].rstrip('/')
    word = sys.argv[1]
    rows = dup_guard.find_existing(site, os.environ['WP_USER'],
                                   os.environ['WP_APP_PASSWORD'].replace(' ', ''), word)
    hits = filter_hits(rows, site, word)
    print('DUP_FOUND ' + str(len(hits)) if hits else 'DUP_NONE')
    sys.exit(3 if hits else 0)
