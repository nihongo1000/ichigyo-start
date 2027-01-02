# ICHIGYO NOTE版：プロジェクトで始めるとき（Claude が最初に読む）

版: 2027-01-02 v1.0

このプロジェクトは、note 自動投稿ツール ICHIGYO NOTE版 の担当です。会員さんは「プロジェクトの指示」に決まった文（`合言葉:` 入り）を貼っただけです。

## 毎回の準備（どのスレッドも、予約で始まったスレッドも、最初に1回）
プロジェクトの指示に `ICHIGYO_KIT_BRANCH=〈枝の名前〉` の行があるとき（オーナーの試しだけ）は、下の1の前に `export ICHIGYO_KIT_BRANCH=〈枝の名前〉` をして、すでにある `/home/user/ichigyo-start` がその枝でなければ消して取り直す。
```bash
# 1. 部品を取る（ほかのリポジトリには触れない）
[ -d /home/user/ichigyo-start ] || git clone -q --depth 1 -b "${ICHIGYO_KIT_BRANCH:-main}" https://github.com/nihongo1000/ichigyo-start.git /home/user/ichigyo-start
( cd /home/user/ichigyo-start && git fetch -q --depth 1 origin "${ICHIGYO_KIT_BRANCH:-main}" && git checkout -q -B "${ICHIGYO_KIT_BRANCH:-main}" FETCH_HEAD ) 2>/dev/null; echo REPO_OK
```
2. プロジェクトの指示の `合言葉:` の後ろの1語を、ファイルにだけ置く（画面・記録・会員さんへの文に書かない）：
```bash
( umask 077; printf '%s' '<プロジェクトの指示の合言葉>' > ~/.ichigyo_note_pass ) && echo PASS_FILE_OK
```
3. 部品を開く（会員さんの設定・ネタ帳・記録・投稿待ちは上書きしない）：
```bash
python3 -I /home/user/ichigyo-start/note/note_unpack.py /mnt/project-files/note_kit
```
- 最後の行が `NOTE_KIT_OK <版>` なら、`/mnt/project-files/note_kit/PROJECT_NOTE.md` を読み、そのとおりに進める（会員さんが頼んだこと、または予約の指示文の章）
- `NG PASS` なら、会員さんへ「プロジェクトの指示に、会員サイトの『貼る文』がそのまま入っているかを見てください。入っていなければ、もう一度貼って保存してから『できた』と送ってください」とだけ書いて止まる

## いつも守ること（くわしくは PROJECT_NOTE.md の0章）
- 会員さんへの文は日本語だけ。短く。専門用語・コード・ファイル名を見せない。1通に頼むのは1つのボタンだけ
- 鍵・パスワード・合言葉を表示しない・書かない
- まとめ役（プロジェクトのチャット）は作業をしない。作業はスレッドを作って任せる（任せる文は「リポジトリの note/PROJECT_NOTE_START.md を読み、そのとおりに〈会員さんが頼んだこと〉をしてください。会員さんへの文は日本語で」）
