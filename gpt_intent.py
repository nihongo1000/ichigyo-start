"""Check research inventory and independent answer review before WP writes."""
import argparse
import hashlib
import html
import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

TARGETS = set('fceeb246133ec1737f8dcea84ba51cca6d320097c4fc815ac48d38f29178462e 8d2809be40e9908a84671eef4032990aa6550dd6dd37fd5a21f8f179ff071f63'.split())


def digest(data):
    return hashlib.sha256(data.encode()).hexdigest()


def need(condition, reason):
    if not condition:
        raise SystemExit('INTENT_NG ' + reason)


def clean(body):
    body = re.sub(r'<!--.*?-->|<(script|style)\b[^>]*>.*?</\1>', '', body, flags=re.S|re.I)
    return ' '.join(html.unescape(re.sub('<[^>]*>', '', body)).split())


def sections(body):
    items = re.split(r'<h[2-6]\b[^>]*>(.*?)</h[2-6]>', body, flags=re.S|re.I)
    items.insert(0, '導入')
    return [(clean(h), clean(t)) for h,t in zip(items[::2],items[1::2])]


def load(path):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError, TypeError):
        raise SystemExit('INTENT_NG file missing or invalid')


def inventory(raw):
    def valid(x):
        return isinstance(x,str) and bool(x.strip())
    need(valid(raw.get('keyword')), 'keyword')
    searches = raw['searches']
    need(isinstance(searches,list) and all(valid(q) for q in searches)
         and len(set(''.join(q.split()).casefold() for q in searches)) >= 5, 'five searches')
    rivals = raw['rivals']
    need(isinstance(rivals,dict) and len(rivals)>=7 and
         all(urlsplit(k).scheme in ('http','https') and urlsplit(k).hostname and valid(v)
             for k,v in rivals.items()), 'rival findings')
    terms = {}
    for source in ('related','questions','suggest','gsc','gaps','secondary'):
        rows = raw[source]
        need(isinstance(rows,list) and all(valid(q) for q in rows),source)
        if not rows:
            need(valid(raw['empty'].get(source)), 'empty '+source)
        for q in rows:
            terms.setdefault(q.strip(),set()).add(source)
    need(raw.get('serp_status')=='checked' and raw.get('gsc_status')=='checked',
         'unverified data source')
    need(raw['related'] or raw['questions'] or raw['suggest'] or raw['gsc'], 'no search evidence')
    need(raw['gaps'] and valid(raw['serp_evidence']) and valid(raw['gsc_evidence']), 'missing evidence')
    return terms


def validate(folder,site,pid,body,review=True):
    folder=Path(folder)
    raw=load(folder/'research.json')
    need(raw['site']==site and site.startswith('https://'), 'site')
    need(type(raw['id']) is int and raw['id']==(pid or 0),'id')
    terms=inventory(raw)
    capture=load(folder/'capture.json')
    need(isinstance(capture,list),'capture')
    for r in capture:
        need(r['kind'] in ('web','qa','suggest') and r['q'].strip(),'source')
        for key in ('related','suggest','questions','gsc'):
            need(set(r.get(key,[])) <= set(raw[key]),'omitted '+key)
    need(any(r['kind']=='web' and r['q']==raw['keyword'] and r.get('ok') and
             r.get('results') for r in capture),'primary search')
    need(len({''.join(r['q'].split()).casefold() for r in capture
              if r['kind']=='web' and r['q'] in raw['searches'] and r.get('ok')
              and r.get('results')})>=5,'missing search records')
    need(any(r['kind']=='qa' and r.get('ok') for r in capture),'question search')
    need(any(r['kind']=='suggest' and r.get('ok') for r in capture),'suggest search')
    if body is None:
        print('INTENT_RESEARCH_OK queries='+str(len(terms)))
        return
    answers=load(folder/'answers.json')
    need(set(answers)==set(terms), 'unmapped or extra queries')
    parts=sections(body)
    for i,(term,sources) in enumerate(terms.items(),1):
        row=answers[term]
        if row.get('outside'):
            need(not sources.intersection({'gaps','secondary'}) and
                 isinstance(row['outside'],str) and row['outside'].strip() and
                 row.get('intent','').strip(),f'scope {i}')
            continue
        quote=clean(row['quote'])
        need(quote and quote != clean(term) and row['heading'] and
             any(row['heading']==h and quote in text for h,text in parts),f'answer {i}')
    need(any(not v.get('outside') and terms[k]-{'gaps'} for k,v in answers.items()), 'no search answer')
    stamp=digest(json.dumps([raw,answers,parts,capture],ensure_ascii=False,sort_keys=True))
    if not review:
        print(stamp)
        return
    result=load(folder/'review.json')
    need(result['digest']==stamp and result['decision']=='PASS' and
         set(result['checked'])==set(terms) and all(
             result['checked'][q]==('OUT_OF_SCOPE' if answers[q].get('outside') else 'ANSWERED')
             for q in terms) and result['findings'].strip(),'independent review')
    excluded=sum(bool(x.get('outside')) for x in answers.values())
    print(f'INTENT_OK queries={len(terms)} answered={len(terms)-excluded} outside={excluded}')


def check(site,pid,body,review=True):
    folder=os.environ.get('ICHIGYO_INTENT_DIR','')
    need(Path(folder).is_absolute(),'set ICHIGYO_INTENT_DIR')
    try:
        validate(folder,site,pid,body,review)
    except (KeyError,TypeError,ValueError,AttributeError,IndexError):
        raise SystemExit('INTENT_NG invalid research or review')


def before(wp,pid,body):
    base=getattr(wp,'base',None)
    if isinstance(base,str):
        site=base.split('/wp-json/')[0].rstrip('/')
        if digest(urlsplit(site).hostname or '') in TARGETS or os.getenv('ICHIGYO_INTENT_DIR'):
            check(site,pid,body)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('html',type=Path,nargs='?')
    p.add_argument('--research-only',action='store_true')
    p.add_argument('--id',type=int,default=0)
    p.add_argument('--digest',action='store_true')
    a=p.parse_args()
    if not a.research_only and not a.html:
        p.error('html is required')
    check(os.environ['WP_SITE'].rstrip('/'),a.id,None if a.research_only else a.html.read_text(),not a.digest)
