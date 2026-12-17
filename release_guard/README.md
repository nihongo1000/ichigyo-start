# ICHIGYO公開ゲート

この部品は通常記事の下書きと公開を別の権限に分けます。下書きと公開候補は従来のICHIGYOで作ります。制作担当には独立確認用の署名鍵も公開用の署名鍵も渡しません。

## 検査と公開

1. 既存のICHIGYO手順を調査、本文、写真、図解、独立採点、強調の順に進めます。別担当が全文読みの記録、出典、画像、独立採点と強調の応答、下書きの読み戻しを確認します。
2. 独立確認用の端末で review.json に署名し、確認した媒体のSHA-256を登録します。ファイルの型と必須項目は sign_release.py の check_review、check_media、revision に従います。レビュー対象に写真と図解の両方が必要です。
3. 制作担当から分離した実行環境で sign_release.py を実行します。公式の emphasis.py と gpt_article_check.py を再実行し、WordPressから読んだ下書きと強調本文、署名された内容と画像を照合します。公式検査に失敗した場合は公開署名を発行しません。
4. 公開担当は POST /wp-json/ichigyo/v1/release/<投稿ID> に発行されたJSONを送ります。WordPress側でも署名、有効期限、投稿ID、下書きの本文・タイトル・抜粋・スラッグ・分類・アイキャッチを照合します。署名は1回限りです。

この版の署名処理は通常記事の DEFAULT 型に対応します。地域ランキングなど別の検査が必要な型は署名を発行しません。公開済み記事を上書きする経路も設けていません。

## WordPress側の設定

ichigyo-release.php は wp-content/mu-plugins/ へ設置します。PHPのSodium拡張を使用します。WordPress側の wp-config.php には、専用の自動投稿アカウントIDを ICHIGYO_AUTOMATION_USER_ID に、公開用Ed25519公開鍵をBase64で ICHIGYO_RELEASE_PUBLIC_KEY に指定します。

自動投稿アカウントには記事の下書き作業に必要な権限だけを付与します。公開・公開済み記事の編集や削除・プラグインの管理・ユーザー管理の権限は付与しません。旧管理者資格情報を自動投稿環境から外します。本番の秘密鍵は実行者の作業環境やリポジトリに置かず、別の管理環境で運用します。

切り替え前に、専用アカウントで下書きを保存できること、通常の公開が拒否されること、有効な署名で同一の投稿だけを公開できることを検証します。暗号化記録へのアクセスは、記事の公開権限と分離して確認します。

## 開発時の検査

- python3 -m unittest discover -s release_guard
- php -l release_guard/ichigyo-release.php

公開拒否を確認する際は本番記事を使わず、隔離したWordPressにテスト用投稿を作成します。
