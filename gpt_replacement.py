"""Same-ID generation only. Scope duplicate checks without changing the distribution."""
from contextlib import contextmanager
from gpt_duplicate import filter_hits
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit


def require(condition):
    if not condition:
        raise SystemExit('REPLACEMENT_NG site, published ID, keyword or duplicate check')


def marker():
    directory = Path(os.environ.get('ICHIGYO_INTENT_DIR', ''))
    require(directory.is_absolute() and directory.is_dir())
    return directory / 'replacement-target.json'


def target(wp, pid, keyword):
    site = os.environ['WP_SITE'].rstrip('/')
    profile = Path(os.environ['ICHIGYO_STATE_DIR']) / 'wp_auto'
    require(site.startswith('https://') and wp.base == site + '/wp-json/wp/v2')
    require(json.loads((profile / 'site_profile.json').read_text())['site'].rstrip('/') == site)
    legacy = profile / 'legacy_drafts.json'
    if legacy.exists():
        require(pid not in map(int, json.loads(legacy.read_text())['exclude_from_edit_and_publish']))
    post = wp.req('GET', '/posts/' + str(pid), query={
        'context': 'edit', '_fields': 'id,status,link,modified_gmt'})
    require(post['id'] == pid and post['status'] == 'publish')
    require(urlsplit(post['link']).netloc == urlsplit(site).netloc)
    return dict(site=site, id=pid, url=post['link'], modified=post['modified_gmt'], keyword=keyword)


def others(rows, info):
    require(rows is not None)
    result = []
    for row in rows:
        require(type(row['id']) is int and row['id'] > 0)
        if row['id'] == info['id']:
            require(row['status'] == 'publish' and row['link'] == info['url'])
            print('DUP_SELF_EXCLUDED', info['id'])
        else:
            result.append(row)
    if not result:
        return []
    from wp_post import WP
    post = WP().req('GET', '/posts/' + str(info['id']), query={
        'context':'edit', '_fields':'id,status,title,modified_gmt'})
    require(post['id'] == info['id'] and post['status'] == 'publish'
            and post['modified_gmt'] == info['modified'])
    return filter_hits(result, info['site'], info['keyword'], post.get('title', {}).get('raw', ''))


@contextmanager
def generation(args):
    if '--replace-id' not in args:
        if os.getenv('ICHIGYO_INTENT_DIR'):
            require(not marker().exists())
        if not os.getenv('ICHIGYO_STATE_DIR') or '--keyword' not in args:
            yield
            return
        import dup_guard
        original = dup_guard.find_existing
        def scoped(site, user, password, word, *a, **k):
            rows = original(site, user, password, word, *a, **k)
            return filter_hits(rows, site.rstrip('/'), word)
        dup_guard.find_existing = scoped
        try:
            yield
        finally:
            dup_guard.find_existing = original
        return
    require(args.count('--replace-id') == args.count('--keyword') == 1)
    index = args.index('--replace-id')
    require(index + 1 < len(args) and re.fullmatch('[1-9][0-9]*', args[index + 1]))
    pid = int(args[index + 1])
    del args[index:index + 2]
    require('--publish' not in args and '--research-only' not in args)
    keyword = args[args.index('--keyword') + 1]
    require(keyword.strip() and os.environ.get('ICHIGYO_AI') == 'gpt')
    from wp_post import WP
    import dup_guard
    require(dup_guard.enabled())
    info = target(WP(), pid, keyword)
    path = marker()
    if path.exists():
        require(json.loads(path.read_text()) == info)
    else:
        with path.open('x') as out:
            json.dump(info, out, ensure_ascii=False)
    original = dup_guard.find_existing

    def checked(site_url, username, app_password, kw, *a, **k):
        require(site_url.rstrip('/') == info['site'])
        require(kw == re.sub(r'[\[\]【】]', ' ', keyword))
        return others(original(site_url, username, app_password, kw, *a, **k), info)

    dup_guard.find_existing = checked
    try:
        status, _ = dup_guard.check(keyword)
        require(status == 'none')
        if '--dry-run' not in args:
            args.append('--dry-run')
        yield
    finally:
        dup_guard.find_existing = original


def before(wp, path, data):
    if not os.getenv('ICHIGYO_INTENT_DIR') or not marker().exists():
        return
    info = json.loads(marker().read_text())
    require(path.rstrip('/') == '/posts/' + str(info['id']))
    require(data.get('status', 'publish') == 'publish')
    require(target(wp, info['id'], info['keyword']) == info)
    if (marker().with_name('gpt17-required').exists() or marker().with_name('gpt17.json').exists()):
        from gpt_17 import before as check17
        check17(info, marker().parent, data)
    import dup_guard
    require(dup_guard.enabled())
    rows = dup_guard.find_existing(info['site'], os.environ['WP_USER'],
                                   os.environ['WP_APP_PASSWORD'].replace(' ', ''),
                                   re.sub(r'[\[\]【】]', ' ', info['keyword']))
    require(not others(rows, info))
