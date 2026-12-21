"""Article-wide comparison using the distribution kit's sentence rules."""
import argparse
from pathlib import Path


def check(wp, pid, body):
    try:
        import local_copy as c
        def split(raw):
            return c.sentences(c.text_of_html(raw), c.shop_names(raw))
        mine = split(body)
        if not mine:
            raise ValueError('empty candidate')
        query = dict(status=c.STATUSES, context='edit', orderby='id', order='asc')
        posts = wp.all('/posts', dict(query, _fields='id,content.raw'))
        ids = [p['id'] for p in posts]
        if len(ids) != len(set(ids)) or ids != [p['id'] for p in wp.all('/posts', dict(query, _fields='id'))]:
            raise ValueError('inconsistent inventory')
        if pid is not None and int(pid) not in ids:
            raise ValueError('unknown target')
        others = [(p['id'], '', split(p['content']['raw'])) for p in posts
                  if str(p['id']) != str(pid)]
        if not any(row[2] for row in others):
            raise ValueError('no reference')
        _, hits = c.compare(mine, others)
    except (Exception, SystemExit) as exc:
        raise SystemExit('SIMILARITY_NG 比較先・本文・検査環境を確認できません ' + type(exc).__name__) from None
    n, total = len(hits), len(mine)
    detail = f'references={len(others)} hits={n}/{total} rate={100*n/total:.4f}%'
    if 100*n >= 15*total:
        raise SystemExit('SIMILARITY_NG LOCAL_COPY_NG ' + detail)
    print('SIMILARITY_OK ' + detail, flush=True)
    return n, total


if __name__ == '__main__':
    from wp_post import WP
    parser = argparse.ArgumentParser()
    parser.add_argument('html', type=Path)
    parser.add_argument('--exclude', type=int)
    args = parser.parse_args()
    check(WP(), args.exclude, args.html.read_text(encoding='utf-8'))
