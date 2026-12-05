#!/usr/bin/env python3
"""復元した暗号化記録の設定を使って Search Console を読み取る。"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlsplit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('state', type=Path, help='ichigyo_state.py で復元した先')
    parser.add_argument('kit', type=Path, help='wp_auto を含む、展開済みのキット')
    parser.add_argument('operation', choices=('check', 'queries', 'candidates', 'cannibal'))
    parser.add_argument('arguments', nargs=argparse.REMAINDER)
    args = parser.parse_args()

    config_path = args.state / 'wp_auto' / 'gsc_oauth.json'
    if not config_path.is_file():
        parser.exit(1, 'GSC_NOT_CONFIGURED 暗号化記録に接続設定がありません。\n')
    try:
        config = json.loads(config_path.read_text(encoding='utf-8'))
        credential = config['credentials']
        registered = config['site']
        wp_url = urlsplit(os.environ.get('WP_SITE') or os.environ.get('WP_URL', ''))
        if wp_url.scheme != 'https' or not wp_url.hostname:
            raise ValueError
        wp_prefix = f'https://{wp_url.netloc}{wp_url.path.rstrip("/")}/'
        if registered != wp_prefix or credential.get('type') != 'authorized_user':
            raise ValueError
        if not all(credential.get(key) for key in ('client_id', 'client_secret', 'refresh_token')):
            raise ValueError
    except (AttributeError, KeyError, OSError, TypeError, ValueError):
        parser.exit(1, 'GSC_CONFIG_INVALID WordPress と URL 単位の登録先の一致を確認してください。\n')
    login = Path(__file__).resolve().with_name('sc_login.py')
    subprocess.run([sys.executable, '-I', str(login), 'patch', str(args.kit)],
                   check=True, stdout=subprocess.DEVNULL)
    reader = args.kit / 'wp_auto' / 'scripts' / 'gsc_fetch.py'
    env = dict(os.environ, GSC_SA_JSON=json.dumps(credential), GSC_SITE=registered)
    return subprocess.run([sys.executable, str(reader), args.operation, *args.arguments], env=env).returncode


if __name__ == '__main__':
    raise SystemExit(main())
