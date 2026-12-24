"""Opt-in full regional layout. Use only in a dedicated source and kit copy."""
import re
import sys
from pathlib import Path


def trial_unavailable(value):
    text = re.sub(r'\s+', '', value or '')
    # A restriction on viewing alone does not cancel an explicit trial fee.
    if re.search(r'体験(?:レッスン)?(?:は|料)?[0-9,]+円', text):
        return False
    return bool(re.search(r'(?:^|体験(?:レッスン|制度|クラス)?|見学|無料相談)(?:は|が|も|を)?(?:一切)?(?:なし|無し|不可|できません|できない|ありません|ございません|お断り|行っていません|受け付けていません)', text))


def lesson_prices(facts):
    import unicodedata
    prices = {}
    shop = None
    for line in facts.splitlines():
        if line.startswith('## '):
            m = re.fullmatch(r'## 公式サイト（(.+)）', line.strip())
            shop = m[1] if m else None
        if not shop:
            continue
        text = unicodedata.normalize('NFKC', line.split('｜')[0])
        m = re.match(r'^-\s*(料金|基本の料金|費用|都度払い|単発|1回料金|1回券):\s*(.+)', text)
        if not m:
            continue
        part = re.split(r'[。;]', m[2])[0]
        if re.search(r'体験|初回限定|キャンペーン|月謝|月\d+回|入会金|改定|から適用', part):
            continue
        if m[1] in ('都度払い','単発','1回料金','1回券'):
            part = '単発' + part
        hits = re.findall(r'(?:(?<![0-9週月年])1回(?:券|あたり)?|都度払い|単発|ビジター)\s*[:は]?\s*([0-9,]+)円(?!〜|~|から)', part)
        for value in hits:
            prices.setdefault(shop, set()).add(int(value.replace(',', '')))
    return {k: next(iter(v)) for k,v in prices.items() if len(v)==1 and 0 not in v}


def install(scripts):
    rank = Path(scripts) / 'local_rank.py'
    guard = Path(__file__).with_name('gpt_regional.py')
    changes = [
        (rank, '        forms.append(f)', '        forms.append("A")  # full school profile'),
        (guard, '    return len(parts)', '    from gpt_full_school import check\n    check(body, parts)\n    return len(parts)'),
    ]
    axes = rank.with_name('local_axes.py')
    changes.extend([
        (rank, 'def score(gid, places, facts, focus):',
         'from gpt_full_school import lesson_prices, trial_unavailable\n\ndef score(gid, places, facts, focus):'),
        (rank, '        if tr and has_trial:', '        if tr and has_trial and not trial_unavailable(tr):'),
        (rank, '        if re.search(FREE, t):\n            return \'無料\'\n        v = yen_all(t)',
         '        if trial_unavailable(t):\n            return \'なし\'\n        if re.search(FREE, t):\n            return \'無料\'\n        v = yen_all(t)'),
        (rank, '    known = sorted(v for v in vals.values() if v)', '''    single = lesson_prices(facts) if gid == 'lesson' else {}
    for name in single:
        if name in vals and not vals[name] and not fields.get(name, {}).get('月謝'):
            vals[name] = single[name]
    known = sorted(v for v in vals.values() if v)'''),
        (rank, '        if price_key and fx.get(price_key):', '''        one = single.get(n) if not fx.get('月謝') else None
        calc = calc_of(facts, n)
        if one:
            calc.setdefault('1回あたり', one)
        if (price_key and fx.get(price_key)) or one:'''),
        (rank, "'calc': calc_of(facts, n),", "'calc': calc, 'single': one,"),
        (rank, "plain(r['fx'].get(fee)), plan(r['fx'].get(fee))", "('都度払い' if r['single'] else plain(r['fx'].get(fee))), ('1回' if r['single'] else plan(r['fx'].get(fee)))"),
        (axes, "def build(places, facts, region, kind, seed, deai=''):", "def build(places, facts, region, kind, seed, deai='', focus=''):"),
        (axes, 'seed, deai=a.deai)', 'seed, deai=a.deai, focus=a.focus)'),
        (axes, '        if ages:', '''        if ages and re.search(r'大人|成人|社会人|シニア|[2-9]0代', focus):
            Q('class_age', 87, [f'{region}の「{next(iter(ages))}」は成人だけのクラスですか？'], evidence(ages))
        elif ages:'''),
    ])
    # Upgrade a dedicated kit installed with the previous version too.
    previous = "{region}で大人になってから{kind}に通う場合、年齢の条件はありますか？"
    if previous in axes.read_text():
        changes.insert(0, (axes, previous, "{region}の「{next(iter(ages))}」は成人だけのクラスですか？"))
    # Compatibility with kits that reference the map placeholder without defining it.
    places = rank.with_name("places_fetch.py")
    if not re.search(r"^KEY_MARK\s*=", places.read_text(), re.M):
        changes.append((places, "def places_key():", 'KEY_MARK = "{{MAPS_KEY}}"\n\ndef places_key():'))
    if "else None" in guard.read_text() and "req['exclude'] != excluded" in guard.read_text():
        changes.append((guard, "req['exclude'] != excluded", "(req['exclude'] or None) != excluded"))
    for path, old, new in changes:
        data = path.read_text()
        if new in data:
            continue
        if data.count(old) != 1:
            raise SystemExit('FULL_SCHOOL_NG incompatible kit')
        data = data.replace(old, new)
        compile(data, str(path), 'exec')
        path.write_text(data)
    print('FULL_SCHOOL_INSTALLED')

def check(body, parts):
    from gpt_regional import HEAD, TABLE, INTRO, MAP, plain
    def need(ok, msg):
        if not ok:
            raise SystemExit('FULL_SCHOOL_NG ' + msg)
    h = list(HEAD.finditer(body))
    major = [x for x in h if x[1]=='2']
    titles = [plain(x[2]) for x in major]
    need(len(major)>=6 and re.search('料金|費用|月謝',titles[0]), '料金章')
    first = major[0].start()
    table = TABLE.search(body[:first])
    maps = list(MAP.finditer(body))
    need(table and INTRO.search(body[:table.start()]) and len(maps)==1 and table.end()<maps[0].start()<first,'導入・比較表・地図')
    price = body[first:major[1].start()]
    need(TABLE.search(price) and not re.search(r'<h[34]\b',price),'料金表を簡潔に')
    need('目的別' in titles[-3] and re.search('質問|FAQ',titles[-2]) and 'まとめ' in titles[-1],'目的別・FAQ・まとめ')
    schools = [x for x in h if x[1]=='3' and major[1].end()<x.start()<major[2].start()]
    need(len(schools)==len(parts) and len(parts)>=3,'教室紹介の位置・数')
    for hd,(name,section,end) in zip(schools,parts):
        need(plain(hd[2])==name and end<=major[2].start(),'教室順')
        subs = [m for m in HEAD.finditer(section) if m[1]=='4']
        need(len(subs)==2 and plain(subs[0][2])!=plain(subs[1][2]),'特徴と料金条件のH4')
        need(INTRO.search(section[subs[0].end():subs[1].start()]) and INTRO.search(section[subs[1].end():]),'H4本文')
        need(re.search('円|月謝|費|料金|入会|体験|受講|振替|チケット|予約|条件|支払|回数|月額',plain(subs[1][2])),'料金・受講条件')
    print('FULL_SCHOOL_OK schools=%d h4=%d' % (len(parts),2*len(parts)))

if __name__ == '__main__':
    if sys.argv[1]=='install':
        install(sys.argv[2])
    elif sys.argv[1]=='check':
        from gpt_regional import layout
        body = Path(sys.argv[2]).read_text()
        layout(body,int(sys.argv[3]))
        from gpt_regional import school_parts
        check(body,list(school_parts(body)))
    else:
        sys.exit('install SCRIPTS | check HTML COUNT')
