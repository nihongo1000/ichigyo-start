// 地図の目視用の画像を作る（Claude 側）。鍵はサイトの公開記事から実行時に読み、どこにも書かない。
// 使い方: node map_check.js <request.json> <出力.png> <サイトのURL>（記号→URLの対応は依頼ファイルに書かない）
// 出力: 標準出力に JSON {tiles:{status:count}, embed:status}
const fs = require('fs');
const { chromium } = require('playwright');
(async () => {
  const [reqPath, outPng, siteUrl] = process.argv.slice(2);
  const req = JSON.parse(fs.readFileSync(reqPath, 'utf8'));
  const site = new URL(siteUrl).origin;
  if (!/^https:\/\/[a-z0-9.-]+$/.test(site) || !(req.id > 0)) throw new Error('bad request');
  const query = String(req.query || '').trim();
  if (!query || query.length > 100) throw new Error('bad query');
  const src0 = 'https://www.google.com/maps/embed/v1/search?key={{MAPS_KEY}}&q=' + encodeURIComponent(query) + '&language=ja';
  // 公開中の記事から、同じサイトの地図埋め込み専用の鍵を読む（公開情報）
  const posts = await (await fetch(site + '/wp-json/wp/v2/posts?per_page=30&_fields=content')).json();
  let key = null;
  for (const p of posts) {
    const m = /maps\/embed\/v1\/search\?key=([A-Za-z0-9_-]+)/.exec(p.content.rendered);
    if (m) { key = m[1]; break; }
  }
  if (!key) throw new Error('no published embed key on site');
  const src = src0.replace('{{MAPS_KEY}}', key);
  const esc = s => s.replace(/&/g, '&amp;').replace(/"/g, '&quot;');
  const html = `<!doctype html><html lang="ja"><meta charset="utf-8"><title>地図プレビュー</title><style>body{max-width:900px;margin:2em auto;font:16px sans-serif}iframe{width:100%}</style><iframe title="地域の教室地図" width="100%" height="450" style="border:0" allowfullscreen referrerpolicy="no-referrer-when-downgrade" src="${esc(src)}"></iframe></html>`;
  const b = await chromium.launch();
  const page = await b.newPage({ viewport: { width: 1000, height: 600 } });
  const tiles = {}; let embed = null;
  page.on('response', r => {
    const u = r.url();
    if (u.startsWith('https://www.google.com/maps/embed/')) embed = r.status();
    if (/\/maps\/vt\b/.test(u)) tiles[r.status()] = (tiles[r.status()] || 0) + 1;
  });
  const previewUrl = `${site}/?p=${req.id}&preview=true&ichigyo_map=1`;
  // 専用プレビューと同じ URL・見出し・iframe 属性で開く（参照元は対象サイトそのもの）
  await page.route(previewUrl, route => route.fulfill({ status: 200, headers: {
    'content-type': 'text/html; charset=UTF-8',
    'content-security-policy': "default-src 'none'; style-src 'unsafe-inline'; frame-src https://www.google.com; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
    'referrer-policy': 'strict-origin-when-cross-origin', 'cache-control': 'private, no-store, max-age=0' }, body: html }));
  await page.goto(previewUrl);
  await page.waitForTimeout(10000);
  await (await page.$('iframe')).screenshot({ path: outPng });
  await b.close();
  console.log(JSON.stringify({ embed, tiles }));
})().catch(e => { console.error('MAP_CHECK_ERROR ' + e.message); process.exit(1); });
