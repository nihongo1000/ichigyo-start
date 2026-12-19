"""Content rollback for published posts. Use inside gpt_site.py run."""
import argparse
import csv
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
import requests


def require(ok):
    if not ok:
        raise SystemExit("BACKUP_MISMATCH")


def encode(record):
    return json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()


def digest(record):
    return hashlib.sha256(encode(record)).hexdigest()


def checked(path, site, pid, sha):
    data = json.loads(path.read_bytes())
    require(digest(data) == sha and data['site'] == site and data['id'] == pid
            and data['status'] == 'publish' and data['content'])
    return data


def payload(old, current):
    for key in old:
        if key not in ('content', 'modified_gmt'):
            require(old[key] == current[key])
    return {'content': old['content']}


def main():
    p = argparse.ArgumentParser()
    p.add_argument('mode', choices=['save', 'verify', 'restore'])
    p.add_argument('id', type=int)
    p.add_argument('hashes', nargs='*')
    a = p.parse_args()
    pid = a.id
    require(pid > 0 and len(a.hashes) == ['save','verify','restore'].index(a.mode)
            and all(re.fullmatch('[a-f0-9]{64}', h) for h in a.hashes))
    site = os.environ['WP_SITE'].rstrip('/')
    root = Path(os.environ['ICHIGYO_STATE_DIR']) / 'wp_auto'
    require(site.startswith('https://') and json.loads((root/'site_profile.json').read_text())['site'].rstrip('/') == site)
    legacy = root / 'legacy_drafts.json'
    if legacy.exists():
        require(str(pid) not in map(str, json.loads(legacy.read_text())['exclude_from_edit_and_publish']))
    dest = root / 'rewrite/backup'
    folder = dest / 'snapshots'
    def file(sha):
        return folder / f'{pid}_{sha}.json'
    def request(change=None):
        r = requests.request('GET' if change is None else 'POST',
            f'{site}/wp-json/wp/v2/posts/{pid}', params={'context':'edit'},
            auth=(os.environ['WP_USER'], os.environ['WP_APP_PASSWORD']),
            json=change, timeout=35, allow_redirects=False)
        require(r.status_code == 200)
        data = r.json()
        require(data['id']==pid and data['status']=='publish' and data['link'].startswith(site+'/'))
        result = {k:data[k] for k in ('id','link','status','modified_gmt','slug','categories','tags','featured_media','meta','author','date_gmt','comment_status','ping_status','template','format','sticky')}
        result.update({k:data[k]['raw'] for k in ('title','content','excerpt')})
        require(result['content'] and not data.get('password'))
        return dict(result, site=site)
    current = request()
    if a.mode == 'save':
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        sha = digest(current)
        path = file(sha)
        require(len(encode(current)) <= 300000)
        if not path.exists():
            with path.open('xb') as f:
                f.write(encode(current))
        checked(path, site, pid, sha)
        index = dest / 'index.csv'
        # The legacy restore command treats index paths as raw HTML.
        html = path.with_suffix('.html.txt')
        if not html.exists():
            with html.open('xb') as f:
                f.write(current['content'].encode())
        require(html.read_bytes() == current['content'].encode())
        name = str(html.relative_to(dest))
        with index.open('a+', encoding='utf-8-sig', newline='') as f:
            f.seek(0)
            rows = list(csv.reader(f))
            writer = csv.writer(f)
            if not rows:
                writer.writerow(['日時','投稿ID','控えのファイル','版の履歴の番号','文字数'])
            if not any(len(row)>2 and row[2]==name for row in rows):
                writer.writerow([datetime.now(timezone.utc).isoformat(),pid,name,'',len(current['content'])])
        print('BACKUP_SAVED', sha)
        return
    sha = a.hashes[0]
    old = checked(file(sha), site, pid, sha)
    require(file(sha).with_suffix('.html.txt').read_bytes() == old['content'].encode())
    if a.mode == 'verify':
        test = dict(current, content='dry-run')
        require(old == current == dict(test, **payload(old, test)))
        print('BACKUP_VERIFIED', pid, len(old['content']))
        return
    before = a.hashes[1]
    require(checked(file(before),site,pid,before) == current)
    patch = payload(old,current)
    require(request() == current)
    if old['content'] != current['content']:
        request(patch)
    after = request()
    require(after == dict(old, modified_gmt=after['modified_gmt']))
    print('RESTORED', pid)


if __name__ == '__main__':
    main()
