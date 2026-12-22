"""Read-only starter for related searches. Retain failures and never mark a review complete."""
import argparse
import html
import json
import os
from pathlib import Path
import re
import time
import requests

from gpt_intent import need


def parse(text):
    def clean(s):
        return ' '.join(html.unescape(re.sub('<[^>]+>', '', s)).split())
    area = re.search(r'関連検索：</dt>(.*?)</dl>', text, re.S)
    links = re.findall('<a [^>]*>(.*?)</a>',area[1],re.S) if area else []
    results = [(html.unescape(url),clean(title),clean(snippet))
               for url,title,snippet in re.findall(
                   r'<li><a href="([^"]+)"[^>]*>(.*?)</a>(.*?)</li>',text,re.S)]
    return {'area':bool(area),'related':[clean(s) for s in links], 'results':results}


def collect(keyword, queries, root):
    need(len(set(''.join(q.split()).casefold() for q in queries))>=5,'five searches')
    root.mkdir(parents=True,exist_ok=True)
    path=root/'capture.json'
    rows=json.loads(path.read_text()) if path.exists() else []
    wanted=[('suggest',keyword)]+[('web',q) for q in queries]+[
        ('qa',keyword+' site:detail.chiebukuro.yahoo.co.jp')]
    for kind,q in wanted:
        if any(r['kind']==kind and r['q']==q and r.get('ok') for r in rows):
            continue
        row=dict(kind=kind,q=q,at=int(time.time()),ok=False)
        try:
            if kind=='suggest':
                response=requests.get('https://suggestqueries.google.com/complete/search',
                    params={'client':'firefox','hl':'ja','q':q},timeout=10)
                response.raise_for_status()
                row['suggest']=json.loads(response.content)[1]
                row['ok']=isinstance(row['suggest'],list)
            else:
                response=requests.get('https://search.yahoo.co.jp/search',params={'p':q},timeout=12)
                response.raise_for_status()
                row.update(parse(response.content.decode('utf8')))
                row['ok']=bool(row['results'])
        except (requests.RequestException,ValueError,IndexError,KeyError,TypeError) as e:
            row['error']=type(e).__name__
            if isinstance(e,requests.HTTPError):
                row["status"]=e.response.status_code
        rows.append(row)
        temp=path.with_suffix('.tmp')
        temp.write_text(json.dumps(rows,ensure_ascii=False,indent=2))
        temp.replace(path)
        if row.get("status") in (403,429):
            break
        time.sleep(2)
    print('CAPTURE_ONLY web=',sum(r['kind']=='web' and r['ok'] for r in rows),
          'related=',len({q for r in rows for q in r.get('related',[])}),
          'failed=',sum(not r['ok'] for r in rows))


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('queries',nargs='+')
    a=p.parse_args()
    folder=Path(os.environ['ICHIGYO_INTENT_DIR'])
    need(folder.is_absolute() and not folder.resolve().is_relative_to(Path(__file__).resolve().parent),
         'external work directory')
    collect(a.queries[0],a.queries,folder)
