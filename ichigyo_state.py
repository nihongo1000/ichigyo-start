#!/usr/bin/env python3
"""ichigyo の記録（設定・キーワード在庫・投稿の記録）を、お客さんの WordPress の
非公開ページ1枚にしまう／取り出す。GitHub の置き場所を使わないための道具。

使い方:
  python3 ichigyo_state.py pull <作業フォルダ>   # WordPress → フォルダ（無ければ NO_STATE）
  python3 ichigyo_state.py push <作業フォルダ>   # フォルダ → WordPress（STATE_SAVED <sha>）
  python3 ichigyo_state.py check                 # 読み書きできるかだけ確かめる

鍵は環境の設定から読む: WP_SITE（無ければ WP_URL）, WP_USER, WP_APP_PASSWORD。
鍵の値は表示しない。しまう前に、鍵の値が記録に混じっていないか確かめる。
"""
import base64, hashlib, io, json, os, re, sys, tarfile, urllib.error, urllib.parse, urllib.request

SLUG = "ichigyo-state"
TITLE = "ichigyo の記録（消さないでください・非公開）"
LEGACY_HEAD = "ICHIGYO_STATE_V1"
HEAD = "ICHIGYO_STATE_V2"
KEEP_EXT = (".md", ".csv", ".json", ".txt")
SKIP_DIRS = {"scripts", "generated", "shots", "fonts", ".git", "tool", "__pycache__"}
MAX_FILE = 300_000
# キットの写し（毎回 R章で置き直す）はしまわない。ブログに部品の中身を置かないため
SKIP_PATHS = {"ichigyo/ichigyo_AI_SETUP.md", "ichigyo/SETUP_LINK.md"}
SKIP_PREFIX = ("tools/rewrite/",)
# キットの持ち物（採点表・文章の決まり・記事の型のひな形）。毎回 R章で最新を置くので、しまわない。
# 前にしまった古い版が記録に残っていても、取り出すときに最新の部品を上書きしない
KIT_OWNED = ("wp_auto/style/ichigyo_", "wp_auto/prompts/article_types/", "wp_auto/prompts/local_article.md",
             "wp_auto/prompts/rank_article.md", "wp_auto/ranking_tool/")
MAX_TOTAL = 4_000_000
SECRET_VARS = ("WP_APP_PASSWORD", "MUSE_API_KEY", "GSC_SA_JSON", "ICHIGYO_PASS", "RAKKO_API_KEY",
               "PLACES_API_KEY", "MAPS_EMBED_KEY", "BRAVE_API_KEY")


def die(msg):
    print(msg)
    sys.exit(1)


# 環境の設定の見本（「ここに〇〇を貼る」）。見本だけなら空と同じ、見本の後ろに貼ってあれば知らせる
PASTE_VARS = ("WP_APP_PASSWORD", "MUSE_API_KEY", "PLACES_API_KEY", "MAPS_EMBED_KEY")
HINT = re.compile(r"ここに.*?を?貼る")


def env(v):
    val = os.environ.get(v, "").strip()
    if HINT.search(val) or "ここに" in val:
        if HINT.sub("", val).replace("ここに", "").strip():
            die(f"ENV_LEFTOVER {v}")
        return ""
    return val


def site():
    s = (os.environ.get("WP_SITE") or os.environ.get("WP_URL") or "").strip().rstrip("/")
    if not s:
        die("ENV_MISSING WP_SITE")
    for v in ("WP_USER", "WP_APP_PASSWORD"):
        if not env(v):
            die(f"ENV_MISSING {v}")
    return s


def auth():
    raw = f"{os.environ['WP_USER'].strip()}:{env('WP_APP_PASSWORD')}"
    return "Basic " + base64.b64encode(raw.encode()).decode()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


def call(method, route, body=None, query=None):
    # The state client is never an article editor, even for a partial change.
    if method == "GET":
        if body is not None or any(str(k).lower() in {"_method", "rest_route"} for k in (query or {})):
            die("STATE_ROUTE_DENIED")
    elif not (method == "POST" and not query and re.fullmatch(r"pages(?:/[1-9][0-9]*)?", route)
              and isinstance(body, dict) and set(body) == {"slug", "title", "status", "content"}
              and body["slug"] == SLUG and body["title"] == TITLE and body["status"] == "private"
              and isinstance(body["content"], str) and body["content"].startswith(HEAD)):
        die("STATE_ROUTE_DENIED")
    base = site()
    q = dict(query or {})
    urls = [f"{base}/wp-json/wp/v2/{route}" + ("?" + urllib.parse.urlencode(q) if q else "")]
    q2 = dict(q, rest_route=f"/wp/v2/{route}")
    urls.append(f"{base}/?" + urllib.parse.urlencode(q2))
    data = json.dumps(body).encode() if body is not None else None
    last = None
    for u in urls:
        req = urllib.request.Request(u, data=data, method=method, headers={
            "Authorization": auth(), "Content-Type": "application/json",
            "User-Agent": "ichigyo-state/1.0"})
        try:
            with OPENER.open(req, timeout=60) as r:
                return json.loads(r.read().decode() or "null")
        except urllib.error.HTTPError as e:
            last = e
            if e.code == 404:
                continue
            die(f"WP_HTTP {e.code} {route}")
        except urllib.error.URLError as e:
            die(f"WP_NET {getattr(e, 'reason', e)}")
    die(f"WP_HTTP {getattr(last, 'code', '?')} {route}")


def find_page():
    res = call("GET", "pages", query={"slug": SLUG, "status": "private,draft,publish",
                                      "context": "edit", "per_page": 5})
    if res:
        return res[0]
    res = call("GET", "pages", query={"slug": SLUG + "-new", "status": "private,draft",
                                      "context": "edit", "per_page": 5})
    return res[0] if res else None


def pack(work):
    buf = io.BytesIO()
    total = 0
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for root, dirs, files in os.walk(work):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            for f in sorted(files):
                p = os.path.join(root, f)
                rel = os.path.relpath(p, work).replace(os.sep, "/")
                if rel in SKIP_PATHS or rel.startswith(SKIP_PREFIX) or rel.startswith(KIT_OWNED):
                    continue
                if not f.endswith(KEEP_EXT) or os.path.getsize(p) > MAX_FILE:
                    continue
                total += os.path.getsize(p)
                if total > MAX_TOTAL:
                    die("STATE_TOO_BIG")
                tar.add(p, arcname=os.path.relpath(p, work))
    blob = buf.getvalue()
    # 鍵が混じっていないか（中身は表示しない）
    with tarfile.open(fileobj=io.BytesIO(blob)) as tar:
        text = b"".join(tar.extractfile(m).read() for m in tar.getmembers() if m.isfile())
    for v in SECRET_VARS:
        val = os.environ.get(v, "").strip()
        if "ここに" in val:
            continue
        if len(val) >= 8 and (val.encode() in text or val.replace(" ", "").encode() in text):
            die(f"FAIL secret_in_state {v}")
    return blob


def state_cipher(salt):
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError:
        die("FAIL state_crypto_missing")
    password = os.environ.get("ICHIGYO_PASS")
    if not password:
        die("ENV_MISSING ICHIGYO_PASS")
    key = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000)
    return AESGCM(key)


def encode_state(blob):
    salt = os.urandom(16)
    nonce = os.urandom(12)
    cipher = state_cipher(salt)
    sealed = salt + nonce + cipher.encrypt(nonce, blob, HEAD.encode())
    sha = hashlib.sha256(sealed).hexdigest()[:16]
    return f"{HEAD} sha={sha}\n" + base64.b64encode(sealed).decode(), sha


def decode_state(raw):
    first, _, b64 = raw.strip().partition("\n")
    version, sep, want = first.partition(" sha=")
    if version not in (HEAD, LEGACY_HEAD) or not sep:
        die("FAIL state_broken")
    try:
        stored = base64.b64decode("".join(b64.split()), validate=True)
    except ValueError:
        die("FAIL state_broken")
    if hashlib.sha256(stored).hexdigest()[:16] != want:
        die("FAIL state_broken")
    if version == LEGACY_HEAD:
        return stored, want
    if len(stored) < 44:
        die("FAIL state_broken")
    cipher = state_cipher(stored[:16])
    from cryptography.exceptions import InvalidTag
    try:
        return cipher.decrypt(stored[16:28], stored[28:], HEAD.encode()), want
    except InvalidTag:
        die("FAIL state_decrypt")


def push(work, create_only=False):
    marker = os.path.join(work, "wp_auto", "site_profile.json")
    auth_file = os.path.join(work, "wp_auto", "gsc_oauth.json")
    for path in (marker, auth_file):
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                if json.load(f).get("site") != site() + "/":
                    die("FAIL state_site_mismatch")
    if os.path.isfile(marker) and os.path.isfile(auth_file):
        die("FAIL state_mixed_profiles")
    content, sha = encode_state(pack(work))
    old = find_page()
    if old and create_only:
        die("FAIL state_exists")
    if old:
        if old.get("status") != "private":
            die("FAIL state_not_private")
        decode_state(old.get("content", {}).get("raw", ""))
    route = f"pages/{old['id']}" if old else "pages"
    saved = call("POST", route, {"title": TITLE, "slug": SLUG, "status": "private", "content": content})
    back = call("GET", f"pages/{saved['id']}", query={"context": "edit"})
    if back.get("status") != "private" or back.get("content", {}).get("raw", "").strip() != content:
        die("FAIL state_not_saved")
    print(f"STATE_SAVED {sha} page={saved['id']} kb={len(content)//1024}")


def pull(work):
    page = find_page()
    if not page:
        print("NO_STATE")
        return
    blob, want = decode_state(page.get("content", {}).get("raw", ""))
    os.makedirs(work, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(blob)) as tar:
        for m in tar.getmembers():
            if not m.isfile() or m.name.startswith(("/", "..")) or "/../" in m.name:
                continue
            if m.name.replace("\\", "/").lstrip("./").startswith(KIT_OWNED):
                continue
            if hasattr(tarfile, "data_filter"):
                tar.extract(m, work, filter="data")
            else:
                tar.extract(m, work)
    print(f"STATE_LOADED {want}")


def check():
    me = call("GET", "users/me", query={"context": "edit"})
    caps = (me or {}).get("capabilities", {})
    if not caps.get("edit_pages"):
        die("FAIL no_edit_pages")
    print("STATE_OK")


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in ("pull", "push", "check"):
        die(__doc__)
    if sys.argv[1] == "check":
        for v in PASTE_VARS:
            env(v)
        check()
    elif len(sys.argv) < 3:
        die(__doc__)
    elif sys.argv[1] == "pull":
        pull(sys.argv[2])
    else:
        push(sys.argv[2])
