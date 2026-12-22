"""Bind a manual visual check to an exact WP preview. Never log iframe URLs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from urllib.parse import urlsplit, parse_qs


def need(ok):
    if not ok:
        raise SystemExit('MAP_PREVIEW_PENDING 地図の表示確認が必要です。公開・差し替えを保留します。')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def binding(site, pid, body, query, photo, observations):
    from area_map_check import validate_area_map
    from places_fetch import maps_key, KEY_MARK
    from PIL import Image
    need(pid and query.strip() and maps_key())
    validate_area_map(body, query, inserted=KEY_MARK not in body)
    need(len(observations)==3 and all(x.strip() for x in observations))
    with Image.open(photo) as im:
        im.verify()
    return dict(site=site,id=pid,body=digest(body.replace(maps_key(),KEY_MARK).encode()),
                query=query,image=digest(photo.read_bytes()),observations=observations)


def guard(wp, current, data, body):
    status=data.get('status',current.get('status','draft'))
    if status in ('draft','pending') and current.get('status','draft') in ('draft','pending'):
        return
    try:
        file=Path(os.environ['ICHIGYO_MAP_REVIEW'])
        record=json.loads(file.read_text())
        site=wp.base.split('/wp-json/')[0]
        need(record==binding(site,current.get('id'),body,record['query'],
                             file.with_suffix('.png'),record['observations']))
    except Exception:
        need(False)
    print('MAP_PREVIEW_OK')


def main():
    from wp_post import WP
    p=argparse.ArgumentParser()
    p.add_argument('id',type=int)
    p.add_argument('--query')
    p.add_argument('--preview')
    p.add_argument('--seen',nargs=3,metavar=('ROAD','AREA','PIN'))
    p.add_argument('--replacement',type=Path)
    a=p.parse_args()
    w=WP()
    site=w.base.split('/wp-json/')[0]
    if not a.preview:
        post=w.req('GET',f'/posts/{a.id}',query={'context':'edit','_fields':'id,status'})
        need(post['id']==a.id and post['status']=='draft')
        print(f'{site}/?p={a.id}&preview=true')
        return
    need(a.query and a.seen)
    u=urlsplit(a.preview)
    q=parse_qs(u.query)
    need(u.scheme=='https' and u.netloc==urlsplit(site).netloc and q.get('preview')==['true']
         and (q.get('preview_id') or q.get('p'))==[str(a.id)])
    post=w.req('GET',f'/posts/{a.id}',query={'context':'edit','_fields':'id,status,content'})
    need(post['id']==a.id and post['status']==('publish' if a.replacement else 'draft'))
    body=a.replacement.read_text() if a.replacement else post['content']['raw']
    file=Path(os.environ['ICHIGYO_MAP_REVIEW'])
    need(file.suffix=='.json')
    proof=binding(site,a.id,body,a.query,file.with_suffix('.png'),a.seen)
    file.write_text(json.dumps(proof,ensure_ascii=False))
    print('MAP_REVIEW_SAVED')


if __name__=='__main__':
    try:
        main()
    except Exception:
        need(False)
