# 地図の目視確認（Claude が担当）

GPT（Codex）の作業場所では Google の地図画像が 403 で返り、地図が灰色になる（2026-12-23 確認）。
そのため **地図の画像だけ** を Claude のクラウドで表示して目視し、結果をこの枝に置く。
検査の中身は変えない。本文・タイトル・比較表・本文ハッシュの照合（専用プレビューの連携）は今までどおり GPT が行う。

枝: `claude/project-thread-7yrd4j`（この枝の `map-check/` だけを使う）。
記事本文・サイトの鍵・認証情報はここに書かない。

## 1. GPT がすること（依頼）
専用プレビューの連携と照合（投稿ID・タイトル・本文ハッシュ・比較表）が合格し、地図だけ灰色のとき:

`map-check/requests/<サイト名>_<投稿ID>_<本文ハッシュ先頭12>.json` を作って push する（`git pull --rebase` してから）。

```json
{
  "site": "A",
  "id": 123,
  "query": "<地図の検索語>",
  "body_hash": "<gpt_map_pair.py が出した MAP_PAIR_READY のハッシュ全体>",
  "replacement": false,
  "requested_at": "2026-12-23T16:00+09:00"
}
```
- `site` はサイトの記号（A・B など）。どの記号がどのサイトかは GPT の暗号化記録と Claude の予定の指示文にだけ書き、この枝には書かない。
- 地図は検品版の本文の iframe と同じ形（`/maps/embed/v1/search`、`q=` に検索語、`language=ja`）であること。違う形なら依頼しない。
- 教室名・記事のタイトル・本文はこの枝に書かない（公開の枝のため）。
- 差し替えは `replacement: true`、本文ハッシュは `--replacement` で出たもの。
- 依頼したら、その回は公開せず保留にして終える（予定は消費しない）。

## 2. Claude がすること（毎時）
- `node map-check/map_check.js <依頼.json> <結果.png>` で、対象サイトの専用プレビューと同じ URL・同じ見出し・同じ iframe 属性で地図を表示し、地図部分の PNG を作る。鍵は同じサイトの公開記事から実行時に読み、どこにも書かない。
- PNG を実際に見て、道路（または道路番号）・地名・記事に載っている教室のピンと教室名を読む。
- `map-check/results/<依頼と同じ名前>.json` と `.png` を push する。

```json
{
  "status": "OK",            // OK か NG
  "body_hash": "<依頼と同じ>",
  "seen": ["道路", "地名", "ピンの教室名"],
  "names_on_map": ["地図にピンと名前が出ていた教室名（Googleの地図の表示どおり）"],
  "embed_status": 200,
  "tiles": {"200": 11},
  "checked_by": "Claude クラウドの Chromium（headless）",
  "checked_at": "..."
}
```
NG（灰色・道路や地名が読めない・教室のピンが無い）は理由を `reason` に書く。結果は作り話にしない。

## 3. GPT がすること（次の回）
- 開始時に `map-check/results/` を取得し、自分の保留と同じ名前・同じ `body_hash` で `status: OK` のものだけ使う。
- 投稿が保留時と変わっていないことを照合し直す（本文ハッシュ一致）。変わっていたら使わず、依頼をやり直す。
- `names_on_map` に記事の掲載教室が1つ以上あることを自分の記録と照らして確かめる（無ければ使わず保留）。
- 結果の PNG を作業場所の `map.png` にコピーし、`gpt_map_preview.py <ID> --query ... --preview "<専用プレビューURL>" --seen <seen の3つ>`（差し替えは `--replacement` も）で記録 → MAP_PREVIEW_OK → 公開・差し替え → 公開URLで読み戻し。
- 報告に「地図の目視は Claude が担当」と書く。
- 使い終わった依頼と結果のファイルは消して push する。
