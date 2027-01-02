"""ICHIGYO NOTE版：鍵のかかった部品（note_kit.enc）を開いて、プロジェクトのキットに入れる。

使い方（プロジェクトのスレッドで）:
  python3 -I note_unpack.py <キットの置き場所 例 /mnt/project-files/note_kit>

- 合言葉は ~/.ichigyo_note_pass（なければ環境の ICHIGYO_NOTE_PASS）から読む。画面には出さない
- 会員さんのデータ（設定・ネタ帳・記録・書いた記事・投稿待ち・投稿済み）は上書きしない。
  初めてのときだけ、空のひな形を置く
- 最後の行: NOTE_KIT_OK <版> / NG PASS / NG ENC
"""
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENC = HERE / "note_kit.enc"
KEEP_FILES = {"my_settings.txt", "keywords.txt", "post_log.csv", "drawer_rotation.json"}
KEEP_DIRS = {"generated", "投稿待ち", "投稿済み", "rakko_cache"}


def passphrase():
    p = Path.home() / ".ichigyo_note_pass"
    if p.exists() and p.read_text(encoding="utf-8").strip():
        return p.read_text(encoding="utf-8").strip()
    return os.environ.get("ICHIGYO_NOTE_PASS", "").strip()


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    dest = Path(sys.argv[1])
    pw = passphrase()
    if not pw:
        print("NG PASS")
        return 2
    if not ENC.exists():
        print("NG ENC")
        return 3
    env = dict(os.environ, ICHIGYO_NOTE_PASS=pw)
    r = subprocess.run(["openssl", "enc", "-d", "-aes-256-cbc", "-pbkdf2", "-iter", "200000",
                        "-in", str(ENC), "-pass", "env:ICHIGYO_NOTE_PASS"],
                       capture_output=True, env=env)
    if r.returncode != 0 or not r.stdout.startswith(b"PK"):
        print("NG PASS")
        return 2
    z = zipfile.ZipFile(io.BytesIO(r.stdout))
    dest.mkdir(parents=True, exist_ok=True)
    version = "?"
    for info in z.infolist():
        name = info.filename
        if name.startswith("/") or ".." in name.split("/"):
            continue
        top = name.split("/")[0]
        target = dest / name
        if info.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        if (top in KEEP_FILES and "/" not in name) or top in KEEP_DIRS:
            if target.exists():
                continue
        target.parent.mkdir(parents=True, exist_ok=True)
        data = z.read(info)
        target.write_bytes(data)
        if name == "VERSION.txt":
            version = data.decode("utf-8").strip()
    for d in KEEP_DIRS - {"rakko_cache"}:
        (dest / d).mkdir(exist_ok=True)
    print(f"NOTE_KIT_OK {version}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
