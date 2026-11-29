"""MUSE版: ichigyo_ai.py に「待つ形」を足す。

使い方: python apply_wait_mode.py <キットの wp_auto/scripts/ichigyo_ai.py>
ICHIGYO_AI_WAIT=秒数 を付けて本体を動かすと、依頼を出しても止まらず、
親が応答ファイルを書くまで待って続きから進む（最初からの再実行が要らない）。
ICHIGYO_AI_WAIT を付けなければ今までどおり。プロンプトや採点は変えない。
"""
import sys
from pathlib import Path

ANCHOR = '    raise SystemExit(f"親の GPT に依頼があります。{request_path.name}")\n'
BLOCK1 = '    wait = wait_seconds()\n    if wait:\n        # 待つ形: 本体を止めずに、親が応答ファイルを書くまで待つ（最初からの再実行が要らない）。\n        print(f"親に依頼があります（待機中）。{request_path.name}", flush=True)\n        import time\n        deadline = time.monotonic() + wait\n        while time.monotonic() < deadline:\n            time.sleep(2)\n            try:\n                response = response_path.read_text(encoding="utf-8")\n            except FileNotFoundError:\n                continue\n            except (OSError, UnicodeError):\n                raise SystemExit("応答ファイルを UTF-8 で読み取れません。") from None\n            if response.strip():\n                # 書きかけを読まないよう、大きさが落ち着くまで少し待つ。\n                time.sleep(1)\n                again = response_path.read_text(encoding="utf-8")\n                if again != response:\n                    continue\n                check_for_secrets(response)\n                return response\n        raise SystemExit(f"親の応答を {wait} 秒待ちましたが届きませんでした。{request_path.name}")\n'
BLOCK2 = 'def wait_seconds():\n    """ICHIGYO_AI_WAIT=秒数 のとき、止まらずに応答を待つ。未設定なら従来どおり止まる。"""\n    value = os.environ.get("ICHIGYO_AI_WAIT", "").strip()\n    if not value:\n        return 0\n    try:\n        return max(0, int(value))\n    except ValueError:\n        raise SystemExit("ICHIGYO_AI_WAIT には秒数を数字で指定してください。") from None\n\n\n'

path = Path(sys.argv[1])
text = path.read_text(encoding="utf-8")
if "def wait_seconds():" in text:
    print("ALREADY_APPLIED")
    raise SystemExit(0)
if text.count(ANCHOR) != 1 or "def check_for_secrets" not in text:
    raise SystemExit("想定と違う ichigyo_ai.py です。変更しませんでした。")
backup = path.with_name(path.name + ".before_wait")
backup.write_text(text, encoding="utf-8")
text = text.replace(ANCHOR, BLOCK1 + ANCHOR)
text = text.replace("def check_for_secrets", BLOCK2 + "def check_for_secrets", 1)
compile(text, str(path), "exec")
path.write_text(text, encoding="utf-8")
print("APPLIED", backup.name)
