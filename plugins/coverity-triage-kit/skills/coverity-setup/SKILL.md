---
name: coverity-setup
description: Coverity の警告を処置するための準備を行う。設定ファイル（.coverity-triage/config.yaml）を作成し、設定、認証情報（環境変数 COV_USER と COV_AUTH_KEY）、Coverity への接続を確認する。/coverity-triage-kit:coverity-setup に Coverity Connect の URL とストリームを付けて入力されたとき、「Coverity の準備をして」「設定を確認して」「Coverity に接続できるか確認して」と依頼されたとき、設定ファイルがないと表示されたときに使う。
allowed-tools: ["shell(uv run:*)"]
---

# Coverity の準備

設定ファイル `<リポジトリ>/.coverity-triage/config.yaml` を作成し、設定、認証情報、Coverity への接続を確認します。

Coverity Connect の URL とストリームが入力されたとき（設定ファイルを作成して、確認します）：

```
uv run --native-tls --quiet "<このスキルのフォルダー>/scripts/setup.py" init --repo "<リポジトリの最上位フォルダー>" --url "<URL>" --stream "<ストリーム>"
```

入力がないとき（確認だけを行います）：

```
uv run --native-tls --quiet "<このスキルのフォルダー>/scripts/setup.py" check --repo "<リポジトリの最上位フォルダー>"
```

コマンドは JSON を1つ返します。

- `message` と、`checks` のうち `ok` が `false` の項目を、利用者に伝えます。
- `credentials` があれば、利用者の OS に合うコマンド（`powershell` または `bash`）をそのまま示し、自分のターミナルで実行してから、同じ依頼をもう一度入力するよう伝えます。認証キーは、チャットでは受け取りません。
- `fetch` があれば、そのツールを呼び出して、結果を伝えます。
