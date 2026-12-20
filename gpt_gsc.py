#!/usr/bin/env python3
"""復元した暗号化記録の設定を使って Search Console を読み取る。"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from urllib.parse import urlsplit

# 読み取り（check〜cannibal）と、リライト・新記事の前の確かめ（配布版 v7.22〜v7.37 の gsc_fetch.py）
OPERATIONS = ('check', 'queries', 'candidates', 'cannibal', 'rewrite_check', 'title_check', 'boost_candidates',
              'boost_check', 'fallback', 'new_check', 'kw_weekly_run', 'kw_weekly_next')
# 週1回の語の点検（配布版 v7.29・v7.30 の kw_weekly.py）。同じ Google の認証で読む
WEEKLY = {'kw_weekly_run': 'run', 'kw_weekly_next': 'next'}
# 記録（暗号化記録に入る小さいファイル）。読む前にキットへ写し、道具が書いた分は記録へ戻す
HISTORY_IN = ('rewrite_log.csv', 'skip_urls.txt', 'title_log.csv', 'rewrite_first.csv', 'rewrite_weekly.csv', 'kw_weekly')
HISTORY_OUT = ('rewrite_first.csv', 'rewrite_weekly.csv', 'kw_weekly')


def copy_history(source, target, names):
    for name in names:
        src, dst = source / name, target / name
        if not src.exists() or (dst.exists() and src.resolve() == dst.resolve()):
            continue
        if src.is_dir():
            shutil.copytree(src, dst, dirs_exist_ok=True)
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('state', type=Path, help='ichigyo_state.py で復元した先')
    parser.add_argument('kit', type=Path, help='wp_auto を含む、展開済みのキット')
    parser.add_argument('operation', choices=OPERATIONS)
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
    scripts = args.kit / 'wp_auto' / 'scripts'
    if args.operation in WEEKLY:
        command = [str(scripts / 'kw_weekly.py'), WEEKLY[args.operation]]
    else:
        command = [str(scripts / 'gsc_fetch.py'), args.operation]
    env = dict(os.environ, GSC_SA_JSON=json.dumps(credential), GSC_SITE=registered)
    copy_history(args.state / 'wp_auto', args.kit / 'wp_auto', HISTORY_IN)
    code = subprocess.run([sys.executable, *command, *args.arguments], env=env).returncode
    copy_history(args.kit / 'wp_auto', args.state / 'wp_auto', HISTORY_OUT)
    return code


if __name__ == '__main__':
    raise SystemExit(main())
