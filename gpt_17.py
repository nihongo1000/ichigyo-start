"""GPT normal-article 17-2 checks. Never treat a preview as a saved excerpt."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re


def need(ok, reason):
    if not ok:
        raise SystemExit('GPT17_NG ' + reason)


def records(folder, task):
    for path in folder.glob(task + '-*.request.json'):
        raw = path.read_bytes()
        key = hashlib.sha256(raw).hexdigest()
        data = json.loads(raw)
        need(path.name == f'{task}-{key}.request.json' and data['種類'] == task, 'request')
        yield data


def verify_images(folder, dry, html, cover, keyword):
    from PIL import Image
    import ichigyo_ai
    from gpt_eyecatch import compose, require_photo_title
    need(folder.is_absolute() and folder.is_dir() and ichigyo_ai.gpt_enabled(), 'GPT')
    photos = {}
    titles = []
    for item in records(folder, '写真アイキャッチの日本語タイトル'):
        if item['入力']['検索語'] == keyword:
            titles.append(json.loads(ichigyo_ai.file_response(
                item['種類'], item['指示'], item['入力'])))
    for item in records(folder, '画像'):
        png = ichigyo_ai.image_response(item['入力'], item['大きさ'])
        im = Image.open(io.BytesIO(png)).convert('RGB')
        scale = max(1200 / im.width, 630 / im.height)
        im = im.resize((int(im.width * scale), int(im.height * scale)), Image.Resampling.LANCZOS)
        x, y = (im.width - 1200)//2, (im.height - 630)//2
        photos[im.crop((x,y,x+1200,y+630)).tobytes()] = png
    files = re.findall(r'<img[^>]*\bsrc="dryrun://([^"]+)"', html)
    need(files and len(files) == len(re.findall(r'<img\b', html)), 'image list')
    for name in files:
        need(Path(name).name == name, 'filename')
        with Image.open(dry/name) as im:
            need(im.size == (1200,630) and photos.pop(im.convert('RGB').tobytes(), None),
                 'unmatched image ' + name[:10])
    require_photo_title(cover)
    pixels = Image.open(cover).convert('RGB').tobytes()
    need(any(Image.open(io.BytesIO(compose(png, t['title'], t.get('subtitle',''))))
             .convert('RGB').tobytes() == pixels for png in photos.values() for t in titles),
         'cover record')
    return len(files)+1


def check_log(log, keyword):
    for pattern in (r'ICHIGYO_RUN OK calls=\d+ .*keyword='+re.escape(keyword)+'$',
                    r'\[v26 見出し\]', r'\[V16文体チェック\] 完了', '^RESEARCH_OK$',
                    '^DUP_(NONE|SKIP|OFF)', '^STALE_FILTER removed='):
        need(re.search(pattern, log, re.M), 'generation log')
    need(not re.search(r'\[Gemini\] 生成中|generativelanguage|claude_search_result', log),
         'generation source')


def description(body):
    import meta_desc
    value = meta_desc.build(body)
    need(value and len(value) <= meta_desc.LIMIT and value.endswith(('。','？','！'))
         and '<' not in value and 'dryrun://' not in value, 'excerpt')
    return value


def validate_excerpt(pid, target, post, payload, saved=False):
    need(pid == target['id'] == post['id'] and post['link'] == target['url']
         and post['status'] == 'publish' and payload.get('status','publish') == 'publish',
         'same published post')
    need(payload.get('excerpt') == description(payload['content']), 'final excerpt mismatch')
    if saved:
        need(post['content']['raw'] == payload['content'] and
             post['excerpt']['raw'] == payload['excerpt'], 'readback')
    else:
        need(post['modified_gmt'] == target['modified'], 'changed source')


def body_hash(body):
    # Media IDs and URLs change at registration. Preserve all editorial content.
    body = re.sub(r'^<!-- (?!wp:)[^\n]+ -->\s*', '', body.strip(), count=1)
    body = re.sub(r'(<img\b[^>]*? src=")[^"]+"', r'\1"', body)
    body = re.sub(r'(wp-image-|<!-- wp:image \{"id":)\d+', r'\g<1>0', body)
    return hashlib.sha256(body.strip().encode()).hexdigest()


def before(info, folder, data):
    need((folder/'gpt17.json').is_file(), 'missing verification')
    proof = json.loads((folder/'gpt17.json').read_text())
    need(proof.get('target') == info and proof['hash'] == body_hash(data['content']),
         'unverified version')
    need('dryrun://' not in data['content'] and data.get('featured_media',0) > 0,
         'unregistered images')
    need(data.get('excerpt') == proof['excerpt'] == description(data['content']),
         'unverified excerpt')


def main():
    parser = argparse.ArgumentParser()
    for arg in ('log','article','dry','cover'):
        parser.add_argument(arg, type=Path)
    parser.add_argument('--keyword', required=True)
    parser.add_argument('--replace-id', type=int)
    args = parser.parse_args()
    if args.replace_id is not None:
        from gpt_replacement import marker
        marker().with_name('gpt17-required').touch()
        marker().with_name('gpt17.json').write_text('{}')
    log = args.log.read_text()
    check_log(log, args.keyword)
    body = args.article.read_text()
    n = verify_images(Path(os.environ['ICHIGYO_AI_DIR']), args.dry, body, args.cover, args.keyword)
    print('GPT_IMAGES_OK', n)
    if args.replace_id is None:
        need(re.search(r'^META_DESC len=[1-9]\d* (saved|kept)', log, re.M), 'no_meta_desc')
    else:
        from gpt_replacement import marker, target
        from wp_post import WP
        info = json.loads(marker().read_text())
        need(info == target(WP(), args.replace_id, args.keyword), 'replacement target')
        initial = (args.dry/'meta_desc.txt').read_text().strip()
        need(initial and initial == description((args.dry/'article.html').read_text()) and
             re.search(r'^META_DESC len='+str(len(initial))+' dry_run$', log, re.M), 'dry excerpt')
        final = description(body)
        marker().with_name('replacement-excerpt.txt').write_text(final)
        marker().with_name('gpt17.json').write_text(json.dumps(
            dict(target=info, hash=body_hash(body), excerpt=final, images=n)))
        print('META_DESC_PREPARED', len(final))
    print('GPT17_OK')


if __name__ == '__main__':
    main()
