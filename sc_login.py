"""サーチコンソールを「Google でログイン」型でつなぐための道具（SETUP_SC.md から使う）。

使い方（鍵や中身は表示しない）:
  python3 -I sc_login.py url                  -> お客さんに押してもらうリンクを出す
  python3 -I sc_login.py exchange '<貼られた文>' -> 貼られた文（ichigyo-sc:... ）を鍵に換え、
                                                 /tmp/kit/gsc_user.json に保存し、見えるプロパティの一覧を出す
  python3 -I sc_login.py save <$W> '<GSC_SITE>' -> /tmp/kit/gsc_user.json を合言葉で鍵をかけて <$W>/wp_auto/gsc_login.txt にしまい、
                                                 /tmp/kit/gsc_user.json を消す（環境の設定には入れない。記録と一緒に WordPress の非公開ページへ）
  python3 -I sc_login.py patch <$W>           -> 作業フォルダの gsc_fetch.py を、この鍵でも動くようにする（毎回 R章で）
                                                 （環境に GSC_SA_JSON が無ければ、gsc_login.txt を合言葉で開いて使う）

v3（2026-12-22）：今の Claude は鍵を環境の設定（update_environment）に入れられないため、鍵は gsc_login.txt にしまう。

入口の情報（client_id / client_secret）は sc_client.enc に合言葉（ICHIGYO_PASS）で鍵をかけてある。
"""
import json
import os
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

# プロジェクト（ベータ）版：合言葉は環境の設定ではなく ~/.ichigyo_pass に置く（SETUP_PROJECT.md P1）。環境に無いときだけ読む
_PF = Path.home() / '.ichigyo_pass'
if not os.environ.get('ICHIGYO_PASS', '').strip() and _PF.is_file():
    os.environ['ICHIGYO_PASS'] = _PF.read_text(encoding='utf-8').strip()

HERE = Path(__file__).resolve().parent
REDIRECT = 'https://ichigyo.com/sc/'
SCOPE = 'https://www.googleapis.com/auth/webmasters.readonly'
OUT = Path('/tmp/kit/gsc_user.json')


def client():
    if not os.environ.get('ICHIGYO_PASS'):
        sys.exit('ERROR: ICHIGYO_PASS がありません')
    enc = HERE / 'sc_client.enc'
    if not enc.exists():
        sys.exit('ERROR: sc_client.enc がありません')
    raw = subprocess.run(['openssl', 'enc', '-d', '-aes-256-cbc', '-pbkdf2', '-iter', '200000',
                          '-in', str(enc), '-pass', 'env:ICHIGYO_PASS'], capture_output=True)
    if raw.returncode:
        sys.exit('ERROR: sc_client.enc を開けません（合言葉ちがい）')
    return json.loads(raw.stdout)


def url():
    c = client()
    q = {'client_id': c['client_id'], 'redirect_uri': REDIRECT, 'response_type': 'code',
         'scope': SCOPE, 'access_type': 'offline', 'prompt': 'consent select_account'}
    print('https://accounts.google.com/o/oauth2/v2/auth?' + urllib.parse.urlencode(q))


def exchange(text):
    t = text.strip().strip('「」"\' ')
    if 'code=' in t:  # アドレスごと貼られたとき
        t = urllib.parse.parse_qs(urllib.parse.urlparse(t).query).get('code', [''])[0]
    if t.startswith('ichigyo-sc:'):
        t = t[len('ichigyo-sc:'):]
    t = urllib.parse.unquote(t.strip())
    if not t:
        sys.exit('ERROR: 文が空です')
    c = client()
    body = urllib.parse.urlencode({'code': t, 'client_id': c['client_id'], 'client_secret': c['client_secret'],
                                   'redirect_uri': REDIRECT, 'grant_type': 'authorization_code'}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request('https://oauth2.googleapis.com/token', data=body), timeout=30) as r:
            tok = json.loads(r.read())
    except urllib.error.HTTPError as e:
        msg = e.read().decode()[:200]
        sys.exit('ERROR: 換えられません（古い・使用済みの可能性。リンクから、もう一度）: ' + ('invalid_grant' if 'invalid_grant' in msg else msg))
    if not tok.get('refresh_token'):
        sys.exit('ERROR: refresh_token が出ませんでした（リンクから、もう一度）')
    info = {'type': 'authorized_user', 'client_id': c['client_id'], 'client_secret': c['client_secret'],
            'refresh_token': tok['refresh_token']}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(info))
    os.chmod(OUT, 0o600)
    req = urllib.request.Request('https://searchconsole.googleapis.com/webmasters/v3/sites',
                                 headers={'Authorization': 'Bearer ' + tok['access_token']})
    with urllib.request.urlopen(req, timeout=30) as r:
        sites = [s['siteUrl'] for s in json.loads(r.read()).get('siteEntry', [])]
    print('SC_LOGIN_OK')
    print('SITES ' + json.dumps(sites, ensure_ascii=False))


SAVED = Path('wp_auto') / 'gsc_login.txt'
SAVED_HEAD = 'ICHIGYO_GSC_V1'


def save(w, site):
    site = site.strip()
    if not (site.startswith('sc-domain:') or site.startswith('http')):
        sys.exit('ERROR: GSC_SITE の形がちがいます（sc-domain:〜 か https://〜/）')
    if not OUT.is_file():
        sys.exit('ERROR: 先に exchange をしてください（/tmp/kit/gsc_user.json がありません）')
    cred = json.loads(OUT.read_text())
    if cred.get('type') != 'authorized_user' or not cred.get('refresh_token'):
        sys.exit('ERROR: 鍵の形がちがいます（exchange からやり直す）')
    client()  # 合言葉が正しいか
    plain = json.dumps({'credentials': cred, 'site': site}).encode()
    r = subprocess.run(['openssl', 'enc', '-aes-256-cbc', '-pbkdf2', '-iter', '200000', '-a', '-A',
                        '-pass', 'env:ICHIGYO_PASS'], input=plain, capture_output=True)
    if r.returncode:
        sys.exit('ERROR: 鍵をかけられませんでした')
    f = Path(w) / SAVED
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(SAVED_HEAD + '\n' + r.stdout.decode().strip() + '\n', encoding='utf-8')
    os.chmod(f, 0o600)
    OUT.unlink()
    print('SC_SAVED ' + str(f))


OLD = "    cred = service_account.Credentials.from_service_account_info(json.loads(raw), scopes=[SCOPE])\n"
NEW = ("    _info = json.loads(raw)\n"
       "    if _info.get('type') == 'authorized_user':\n"
       "        from google.oauth2.credentials import Credentials as _UC\n"
       "        cred = _UC.from_authorized_user_info(_info, [SCOPE])\n"
       "    else:\n"
       "        cred = service_account.Credentials.from_service_account_info(_info, scopes=[SCOPE])\n")


# 環境に GSC_SA_JSON が無いとき、wp_auto/gsc_login.txt（save でしまった鍵）を合言葉で開いて使う（v3）
OLD2 = "SCOPE = 'https://www.googleapis.com/auth/webmasters.readonly'\n"
NEW2 = OLD2 + '''

def _sc_saved():
    """sc_login.py save でしまった鍵を、環境の GSC_SA_JSON・GSC_SITE の代わりに入れる（中身は表示しない）"""
    _pf = os.path.expanduser('~/.ichigyo_pass')
    if not os.environ.get('ICHIGYO_PASS', '').strip() and os.path.isfile(_pf):
        os.environ['ICHIGYO_PASS'] = open(_pf, encoding='utf-8').read().strip()
    if os.environ.get('GSC_SA_JSON') or os.environ.get('GSC_SA_KEY') or not os.environ.get('ICHIGYO_PASS'):
        return
    f = KIT / 'gsc_login.txt'
    if not f.is_file():
        return
    try:
        import subprocess as _sp
        head, _, body = f.read_text(encoding='utf-8').partition('\\n')
        if head.strip() != 'ICHIGYO_GSC_V1':
            return
        r = _sp.run(['openssl', 'enc', '-d', '-aes-256-cbc', '-pbkdf2', '-iter', '200000', '-a', '-A',
                     '-pass', 'env:ICHIGYO_PASS'], input=body.strip().encode(), capture_output=True)
        if r.returncode:
            print('WARN: サーチコンソールの鍵（gsc_login.txt）を開けません（合言葉ちがい）', file=sys.stderr)
            return
        d = json.loads(r.stdout)
        os.environ['GSC_SA_JSON'] = json.dumps(d['credentials'])
        if d.get('site') and not os.environ.get('GSC_SITE'):
            os.environ['GSC_SITE'] = d['site']
    except Exception:
        print('WARN: サーチコンソールの鍵（gsc_login.txt）を読めません', file=sys.stderr)


_sc_saved()
'''


def patch(w):
    f = Path(w) / 'wp_auto' / 'scripts' / 'gsc_fetch.py'
    s = f.read_text(encoding='utf-8')
    done = []
    if "authorized_user" not in s:
        if OLD not in s:
            sys.exit('ERROR: gsc_fetch.py の形が想定とちがいます')
        s = s.replace(OLD, NEW)
        done.append(1)
    if "def _sc_saved" not in s:
        if OLD2 not in s or "\nKIT = " not in s.split(OLD2)[0]:
            sys.exit('ERROR: gsc_fetch.py の形が想定とちがいます（SCOPE）')
        s = s.replace(OLD2, NEW2, 1)
        done.append(2)
    if not done:
        print('PATCH_ALREADY')
        return
    f.write_text(s, encoding='utf-8')
    print('PATCH_OK')


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['url']:
        url()
    elif a[:1] == ['exchange'] and len(a) > 1:
        exchange(' '.join(a[1:]))
    elif a[:1] == ['save'] and len(a) > 2:
        save(a[1], a[2])
    elif a[:1] == ['patch'] and len(a) > 1:
        patch(a[1])
    else:
        sys.exit(__doc__)
