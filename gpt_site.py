"""Run one job against an explicitly selected WordPress URL."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import ichigyo_state as state

FIELDS = ('WP_SITE', 'WP_USER', 'WP_APP_PASSWORD')
MARKER = 'wp_auto/site_profile.json'
AUTH = 'wp_auto/gsc_oauth.json'
GSC_OPERATIONS = ('check', 'queries', 'candidates', 'cannibal', 'rewrite_check', 'title_check',
                  'boost_candidates', 'boost_check', 'fallback', 'new_check', 'kw_weekly_run', 'kw_weekly_next')
GSC_URL_OPERATIONS = ('queries', 'rewrite_check', 'title_check', 'boost_check')
GSC_HISTORY = ('rewrite_log.csv', 'skip_urls.txt', 'title_log.csv', 'rewrite_first.csv', 'rewrite_weekly.csv')
GSC_HISTORY_DIRS = ('kw_weekly',)


def select(url, env):
    target = url.strip().rstrip('/')
    if not re.fullmatch(r'https://[a-zA-Z0-9.-]+', target):
        state.die('SITE_INVALID')
    matches = [k[:-len('WP_SITE')] for k, value in env.items()
               if re.fullmatch(r'(?:[A-Z][A-Z0-9_]*_)?WP_SITE', k)
               and value.strip().rstrip('/') == target]
    if len(matches) != 1:
        state.die('SITE_NOT_UNIQUE')
    prefix = matches[0]
    values = {key: env.get(prefix + key, '').strip() for key in FIELDS}
    if not all(values.values()):
        state.die('SITE_INCOMPLETE')
    values['WP_SITE'] = target
    return prefix, values


def bind(directory, url, secondary):
    marker = directory / MARKER
    oauth = directory / AUTH
    if secondary and (not marker.is_file() or oauth.exists()):
        state.die('SITE_STATE_MISMATCH')
    if not secondary and marker.exists():
        state.die('SITE_STATE_MISMATCH')
    source = marker if secondary else oauth
    if not source.is_file() or json.loads(source.read_text()).get('site') != url + '/':
        state.die('SITE_STATE_MISMATCH')


def verify(url):
    with state.OPENER.open(url + '/wp-json/?_fields=home,namespaces', timeout=30) as response:
        info = json.load(response)
    if info['home'].rstrip('/') != url or 'wp/v2' not in info['namespaces']:
        state.die('SITE_HOME_MISMATCH')
    me = state.call('GET', 'users/me', query={'context': 'edit', '_fields': 'id,capabilities'})
    if not me.get('id') or not me.get('capabilities', {}).get('edit_posts'):
        state.die('SITE_ACCESS_DENIED')
    print('SITE_WP_OK', flush=True)


def initialize(directory, url):
    if state.find_page() is not None:
        state.die('SITE_ALREADY_EXISTS')
    auto = directory / 'wp_auto'
    auto.mkdir(parents=True)
    (directory / MARKER).write_text(json.dumps({'site': url + '/'}) + '\n')
    (auto / 'queue_order.txt').write_text('fifo\n')
    headers = {
        'keywords_queue.csv': 'キーワード,月間検索数,SEO難易度,種,カテゴリ,追加日,メモ',
        'post_log.csv': '日時,キーワード,タイトル,status,URL,文字数,result',
        'keyword_failures.csv': 'キーワード,実行ID,失敗回数,理由,日時',
        'keywords_rejected.csv': 'キーワード,外した理由,日付',
        'rewrite_log.csv': '日時,記事URL,ID,選んだ理由,打ち手,反映,前の28日クリック,直近28日クリック,メモ',
        'rewrite/backup/index.csv': '日時,投稿ID,控えのファイル,版の履歴の番号,文字数',
    }
    for name, header in headers.items():
        path = auto / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(header + '\r\n', encoding='utf-8-sig')


def save(directory, url, secondary, create=False):
    bind(directory, url, secondary)
    state.push(directory, create_only=create)
    with TemporaryDirectory() as tmp:
        back = Path(tmp)
        state.pull(tmp)
        bind(back, url, secondary)
        for path in directory.rglob('*'):
            if path.is_file() and path.suffix in state.KEEP_EXT:
                other = back / path.relative_to(directory)
                if not other.is_file() or path.read_bytes() != other.read_bytes():
                    state.die('SITE_READBACK_MISMATCH')
    print('SITE_STATE_VERIFIED')


def search(directory, url, secondary, original_env, args):
    if len(args) < 2 or args[1] not in GSC_OPERATIONS:
        state.die('SITE_GSC_ARGUMENTS')
    if args[1] in GSC_URL_OPERATIONS and (len(args) != (3 if args[1] == 'queries' else 4)
                                          or not args[2].startswith(url + '/')):
        state.die('SITE_QUERY_MISMATCH')
    kit = Path(args[0]).resolve()
    with TemporaryDirectory() as tmp:
        # Keep each site's history and skip list separate, even with a shared kit.
        local = Path(tmp) / 'reader'
        scripts = local / 'wp_auto/scripts'
        scripts.mkdir(parents=True)
        # gsc_fetch.py uses search_bridge.py / ichigyo_ai.py for the same-meaning check (code only, no site data).
        for code in (kit / 'wp_auto/scripts').glob('*.py'):
            shutil.copyfile(code, scripts / code.name)
        for name in GSC_HISTORY:
            history = directory / 'wp_auto' / name
            if history.is_file():
                shutil.copyfile(history, scripts.parent / name)
        for name in GSC_HISTORY_DIRS:
            if (directory / 'wp_auto' / name).is_dir():
                shutil.copytree(directory / 'wp_auto' / name, scripts.parent / name)
        source = directory
        if secondary:
            # Only the credential is shared. Never persist it on the other site.
            primary = original_env['WP_SITE'].strip().rstrip('/')
            prefix, keys = select(primary, original_env)
            if prefix:
                state.die('SITE_PRIMARY_INVALID')
            primary_env = dict(os.environ, **keys)
            primary_env.pop('ICHIGYO_STATE_DIR', None)
            private = Path(tmp) / 'primary'
            subprocess.run([sys.executable, '-I', str(ROOT / 'ichigyo_state.py'),
                            'pull', str(private)], env=primary_env, check=True)
            bind(private, primary, False)
            auth = json.loads((private / AUTH).read_text())['credentials']
            source = Path(tmp) / 'session'
            (source / AUTH).parent.mkdir(parents=True)
            (source / AUTH).write_text(json.dumps({'site': url + '/', 'credentials': auth}))
        code = subprocess.run([sys.executable, '-I', str(ROOT / 'gpt_gsc.py'),
                               str(source), str(local), *args[1:]]).returncode
        # The rewrite gate in wp_post.py update reads these records from the kit it runs from.
        # Each record carries the article URL, and wp_post.py compares it with the post it changes.
        work = scripts.parent / 'rewrite' / 'work'
        if work.is_dir():
            target = kit / 'wp_auto' / 'rewrite' / 'work'
            for record in work.glob('*.json'):
                target.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(record, target / record.name)
        for name in ('rewrite_first.csv', 'rewrite_weekly.csv'):
            if (scripts.parent / name).is_file():
                shutil.copyfile(scripts.parent / name, directory / 'wp_auto' / name)
        for name in GSC_HISTORY_DIRS:
            if (scripts.parent / name).is_dir():
                shutil.copytree(scripts.parent / name, directory / 'wp_auto' / name, dirs_exist_ok=True)
        return code


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('site')
    parser.add_argument('directory', type=Path)
    parser.add_argument('action', choices=['check', 'init', 'pull', 'push', 'run', 'gsc'])
    parser.add_argument('args', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    original = dict(os.environ)
    prefix, keys = select(args.site, original)
    url = keys['WP_SITE']
    directory = args.directory.resolve()
    if directory.is_relative_to(ROOT) or directory == Path('/'):
        state.die('SITE_WORKDIR_INVALID')
    for key in original:
        if key.startswith(('WP_', 'GSC_')) or key.endswith(tuple('_' + k for k in FIELDS)) or key in (
                'ICHIGYO_STATE_DIR', 'ICHIGYO_AI_DIR', 'ICHIGYO_PLACES_JSON'):
            os.environ.pop(key, None)
    os.environ.update(keys, ICHIGYO_STATE_DIR=str(directory), ICHIGYO_AI='gpt',
                      ICHIGYO_AI_DIR=str(directory.parent / (directory.name + '-ai')))
    if args.action in ('init', 'pull'):
        if directory.exists() and any(directory.iterdir()):
            state.die('SITE_DIR_NOT_EMPTY')
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        directory.chmod(0o700)
    elif args.action != 'check':
        bind(directory, url, bool(prefix))
    verify(url)
    if args.action == 'init':
        if not prefix:
            state.die('SITE_PRIMARY_INIT_DENIED')
        initialize(directory, url)
        save(directory, url, True, create=True)
    elif args.action == 'pull':
        state.pull(str(directory))
        bind(directory, url, bool(prefix))
    elif args.action == 'push':
        save(directory, url, bool(prefix))
    elif args.action == 'gsc':
        return search(directory, url, bool(prefix), original, args.args)
    elif args.action == 'run':
        if not args.args:
            state.die('SITE_COMMAND_MISSING')
        Path(os.environ['ICHIGYO_AI_DIR']).mkdir(mode=0o700, exist_ok=True)
        return subprocess.run(args.args).returncode
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as exc:
        state.die('SITE_ERROR ' + type(exc).__name__)
