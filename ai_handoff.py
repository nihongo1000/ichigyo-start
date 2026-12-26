#!/usr/bin/env python3
"""プロジェクト（ベータ）版：部品が呼ぶ「もう1人の Claude」（claude -p）の代わり（SETUP_PROJECT.md P6）。

プロジェクトのスレッドの中では claude -p が使えない（サインインしていない）。そこで、部品が claude -p を
呼んだら、この道具が頼みごとをファイルに書いて待ち、スレッドの Claude が下請け（Agent）に答えを書かせる。
答えのファイルができたら、そのまま部品に返す（部品は何も変えない。止まらずに続きから動く）。

使い方（鍵や中身は表示しない）:
  python3 -I ai_handoff.py install          -> ~/.local/bin/claude に入口を置き、/tmp/ichigyo_ai を作る（毎回 R章のあと）
  python3 -I ai_handoff.py pending          -> まだ答えの無い頼みごとを1行ずつ出す（AI_PENDING <ファイル> <種類>）
  python3 -I ai_handoff.py wait --pid <PID> [--timeout 秒]
                                            -> 新しい頼みごとが出るか、<PID> の部品が終わるまで待つ
                                               （AI_PENDING … / AI_DONE / AI_WAIT_TIMEOUT）
  python3 -I ai_handoff.py check <答えのファイル>
                                            -> 答えに鍵が混じっていないか・空でないかを確かめる（AI_ANSWER_OK / NG）
  python3 -I ai_handoff.py off              -> 入口を外す（本物の claude に戻す）

入口（~/.local/bin/claude）は、部品の呼び方（-p と --no-session-persistence と --setting-sources ''）の時だけ
代わりをする。それ以外の呼び出しは本物の claude にそのまま渡す。
"""
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

DIR = Path('/tmp/ichigyo_ai')
ON = DIR / 'ON'
BIN = Path.home() / '.local' / 'bin' / 'claude'
WAIT_DEFAULT = 1500          # 部品の待ち時間（いちばん長い fact_fetch が 1200 秒）より少し長く
SECRET_NAMES = {'WP_SITE', 'WP_USER', 'ICHIGYO_PASS', 'GH_TOKEN', 'GITHUB_TOKEN'}
SECRET_RE = re.compile(r'(?:_API_KEY|_TOKEN|_PASSWORD|_SECRET|_PASS|_KEY|_JSON)$')
WEB_TOOLS = ('WebSearch', 'WebFetch')


def real_claude():
    me = BIN.resolve() if BIN.exists() else None
    for d in os.environ.get('PATH', '').split(':'):
        p = Path(d) / 'claude'
        if p.is_file() and os.access(p, os.X_OK) and p.resolve() != me and d != str(BIN.parent):
            return str(p)
    return None


def secret_values():
    """部品は鍵を外した環境で claude を呼ぶことがあるので、親（部品）の最初の環境からも鍵を集める"""
    envs = [dict(os.environ)]
    for pid in (os.getppid(),):
        try:
            raw = Path(f'/proc/{pid}/environ').read_bytes().split(b'\0')
            envs.append(dict(x.decode('utf-8', 'replace').split('=', 1) for x in raw if b'=' in x))
        except OSError:
            pass
    pf = Path.home() / '.ichigyo_pass'
    vals = []
    if pf.is_file():
        vals.append(('ICHIGYO_PASS', pf.read_text(encoding='utf-8').strip()))
    for env in envs:
        for k, v in env.items():
            if v and (k in SECRET_NAMES or SECRET_RE.search(k)) and 'ここに' not in v:
                vals.append((k, v))
    return vals


def find_secret(text):
    for k, v in secret_values():
        v = v.strip()
        if len(v) < 4:
            continue
        if k in ('WP_USER',):
            if re.search(r'(?<!\w)' + re.escape(v) + r'(?!\w)', text):
                return k
        elif k == 'WP_SITE':
            continue                 # ブログのアドレスは記事の頼みごとに出てよい
        elif v in text or (k == 'WP_APP_PASSWORD' and v.replace(' ', '') in text.replace(' ', '')):
            return k
    return None


def opt(args, name, many=False):
    if name not in args:
        return None
    i = args.index(name) + 1
    if not many:
        return args[i] if i < len(args) else None
    out = []
    while i < len(args) and not args[i].startswith('--'):
        out += [t for t in args[i].split(',') if t]
        i += 1
    return out


def is_kit_call(args):
    return ('-p' in args and '--no-session-persistence' in args and '--setting-sources' in args
            and opt(args, '--setting-sources') == '')


def shim(args):
    rc = real_claude()
    if not (ON.is_file() and is_kit_call(args)):
        if not rc:
            sys.stderr.write('claude が見つかりません\n')
            return 127
        os.execv(rc, [rc] + args)
    prompt = sys.stdin.read()
    tools = [t for t in (opt(args, '--tools', many=True) or []) if t in WEB_TOOLS]
    req = {
        '種類': 'web' if tools else 'text',
        '使ってよい道具': tools,
        '最大の回数': opt(args, '--max-turns'),
        '指示': opt(args, '--system-prompt') or '',
        '入力': prompt,
    }
    body = json.dumps(req, ensure_ascii=False, indent=2) + '\n'
    if find_secret(body):
        sys.stderr.write('AI_REFUSED 頼みごとに鍵が混じっています\n')
        return 1
    key = hashlib.sha256(body.encode('utf-8')).hexdigest()[:24]
    reqf, resf = DIR / f'{key}.request.json', DIR / f'{key}.response.txt'
    if not reqf.exists():
        fd, tmp = tempfile.mkstemp(dir=DIR)
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(body)
        os.replace(tmp, reqf)
    deadline = time.time() + int(os.environ.get('ICHIGYO_AI_WAIT', WAIT_DEFAULT))
    while time.time() < deadline:
        if resf.is_file() and resf.stat().st_size and (DIR / f'{key}.ok').is_file():
            text = resf.read_text(encoding='utf-8')
            if find_secret(text):
                sys.stderr.write('AI_REFUSED 答えに鍵が混じっています\n')
                return 1
            sys.stdout.write(text)
            return 0
        time.sleep(2)
    sys.stderr.write('AI_TIMEOUT 答えが来ませんでした\n')
    return 1


def pending():
    out = []
    for r in sorted(DIR.glob('*.request.json'), key=lambda p: p.stat().st_mtime):
        key = r.name.split('.')[0]
        if (DIR / f'{key}.ok').is_file():
            continue
        try:
            kind = json.loads(r.read_text(encoding='utf-8')).get('種類', 'text')
        except (OSError, ValueError):
            kind = '?'
        out.append(f'AI_PENDING {r} {kind} {DIR / (key + ".response.txt")}')
    return out


def check(path):
    p = Path(path)
    m = re.match(r'([0-9a-f]+)\.response\.txt$', p.name)
    if not m or p.parent != DIR:
        print('AI_ANSWER_NG ファイルの場所か名前がちがいます')
        return 1
    if not p.is_file() or not p.read_text(encoding='utf-8').strip():
        print('AI_ANSWER_NG 答えが空です')
        return 1
    k = find_secret(p.read_text(encoding='utf-8'))
    if k:
        p.unlink()
        print(f'AI_ANSWER_NG 答えに鍵（{k}）が混じっていたので消しました。下請けに、鍵を使わずに答え直させる')
        return 1
    (DIR / f'{m.group(1)}.ok').write_text('ok', encoding='utf-8')
    print('AI_ANSWER_OK')
    return 0


def alive(pid):
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:
        st = Path(f'/proc/{pid}/stat').read_text().split(')')[-1].split()[0]
        return st != 'Z'
    except OSError:
        return True


def main():
    a = sys.argv[1:]
    if a[:1] == ['shim']:
        sys.exit(shim(a[1:]))
    cmd = a[0] if a else ''
    if cmd == 'install':
        DIR.mkdir(mode=0o700, exist_ok=True)
        os.chmod(DIR, 0o700)
        ON.write_text('on', encoding='utf-8')
        here = Path(__file__).resolve()
        BIN.parent.mkdir(parents=True, exist_ok=True)
        BIN.write_text(f'#!/bin/sh\nexec python3 -I {here} shim "$@"\n', encoding='utf-8')
        BIN.chmod(0o755)
        if shutil.which('claude') != str(BIN):
            print(f'AI_HANDOFF NG 入口が先に見つかりません（{shutil.which("claude")}）')
            sys.exit(1)
        if not real_claude():
            print('AI_HANDOFF WARN 本物の claude が見つかりません（部品の代わりだけは動きます）')
        print('AI_HANDOFF ON')
    elif cmd == 'off':
        ON.unlink(missing_ok=True)
        BIN.unlink(missing_ok=True)
        print('AI_HANDOFF OFF')
    elif cmd == 'pending':
        lines = pending()
        print('\n'.join(lines) if lines else 'AI_PENDING 0')
    elif cmd == 'check' and len(a) > 1:
        sys.exit(check(a[1]))
    elif cmd == 'wait':
        pid = int(opt(a, '--pid') or 0)
        limit = time.time() + int(opt(a, '--timeout') or 600)
        while time.time() < limit:
            lines = pending()
            if lines:
                print('\n'.join(lines))
                return
            if pid and not alive(pid):
                print('AI_DONE')
                return
            time.sleep(3)
        print('AI_WAIT_TIMEOUT')
    else:
        print(__doc__)
        sys.exit(2)


if __name__ == '__main__':
    main()
