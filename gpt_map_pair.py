"""Send a narrowly scoped preview to the site's optional WordPress plugin."""
import argparse, hashlib, json, re, sys
from pathlib import Path
from urllib.parse import urlsplit

def require(ok):
    if not ok:
        raise ValueError('preview unavailable')

def payload(body, title, query, pair):
    from area_map_check import Iframes, validate_area_map
    from places_fetch import KEY_MARK, maps_key
    require(re.fullmatch('[0-9a-f]{32}',pair) and title.strip() and query.strip())
    validate_area_map(body,query,inserted=KEY_MARK not in body)
    doc=Iframes()
    doc.feed(body)
    attrs=dict(doc.frames[0])
    require(attrs.get('referrerpolicy')=='no-referrer-when-downgrade'
            and attrs.get('height')=='450' and attrs.get('width')=='100%')
    tables=re.findall(r'<table\b.*?</table>',body.split('<iframe')[0],re.S)
    require(len(tables)==1)
    table=re.sub(r'<!--.*?-->|<(?!/?(?:table|thead|tbody|tr|td|th|strong|br)\b)[^>]*>', '',tables[0],flags=re.S)
    require(maps_key() not in table+title)
    stamp=hashlib.sha256(body.replace(maps_key(),KEY_MARK).encode()).hexdigest()
    return dict(pair=pair,hash=stamp,title=title,table=table,src=attrs['src'].replace(KEY_MARK,maps_key()))

def main():
    from wp_post import WP
    import requests
    p=argparse.ArgumentParser()
    p.add_argument('id',type=int)
    p.add_argument('--pair')
    p.add_argument('--query')
    p.add_argument('--replacement',type=Path)
    p.add_argument('--title')
    p.add_argument('--dry-run',action='store_true')
    a=p.parse_args()
    w=WP()
    site=w.base.split('/wp-json/')[0]
    require(urlsplit(site).scheme=='https' and a.id>0)
    post=w.req('GET',f'/posts/{a.id}',query={'context':'edit','_fields':'id,title,status,content'})
    require(post['id']==a.id and post['status']==('publish' if a.replacement else 'draft'))
    body=a.replacement.read_text() if a.replacement else post['content']['raw']
    title=a.title if a.replacement else post['title']['raw']
    item=payload(body,title,a.query,a.pair or '0'*32)
    if not a.pair:
        if not a.dry_run:
            root=requests.get(site+'/wp-json/',timeout=20,allow_redirects=False)
            if 'ichigyo-map/v1' not in root.json()['namespaces']:
                sys.exit('MAP_PAIR_NOT_INSTALLED')
        print(f'{site}/?p={a.id}&preview=true&ichigyo_map=1')
        print('MAP_PAIR_READY',item['hash'])
        return
    require(not a.dry_run)
    # This endpoint has no access to WP post updates. Never forward auth on a redirect.
    r=requests.post(site+f'/wp-json/ichigyo-map/v1/preview/{a.id}',
                    json=item,headers=w.h,timeout=20,allow_redirects=False)
    require(r.status_code==200 and r.json()==dict(id=a.id,hash=item['hash'],ttl=180))
    print('MAP_PAIR_SENT',item['hash'])

if __name__=='__main__':
    try:
        main()
    except Exception:
        sys.exit('MAP_PAIR_PENDING')
