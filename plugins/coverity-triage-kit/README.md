# coverity-triage-kit

Coverity Connect の警告を調べて、CID ごとに次の2つを作成する GitHub Copilot CLI 用のプラグインです。対象は C / C++ です。この README では、警告を調べてこの2つを作成することを「処置」と呼びます。

1. **修正コード**（リポジトリにそのまま適用できる差分）
2. **逸脱コメント**（修正しない場合に Coverity に登録する、200文字以内のコメント）

作業は、次の順に進みます。リポジトリのフォルダー（svn では、手元の作業コピー）と Coverity が変わるのは、3 で「OK」と答えた後だけです。

1. **取得**：設定ファイルの[条件](#取得する条件)に合う警告を、Coverity から取得します。
2. **処置**：取得した警告の CID ごとに、修正コードと逸脱コメントを作成します。
3. **OK**：結果の一覧を確認して「OK」と答えると、プラグインが修正をリポジトリに取り込み、逸脱コメントを Coverity に登録します。

## 準備（最初の1回）

必要なものは、GitHub Copilot CLI、[uv](https://docs.astral.sh/uv/)、git（2.32 以降）または svn、Coverity Connect のアカウントと認証キーです。

**1. プラグインをインストールします。**

```shell
copilot plugin marketplace add xclang-brain/plugin-market-place
copilot plugin install coverity-triage-kit@plugin-market-place
```

**2. Coverity のユーザー名と認証キーを、環境変数に設定します。** PowerShell で実行します。認証キーは、チャットには入力しません。認証キーは、Coverity Connect で作成します。ダウンロードされたファイルの `"key"` の値を入力します。

```powershell
[Environment]::SetEnvironmentVariable('COV_USER', '<ユーザー名>', 'User')
$k = Read-Host 'COV_AUTH_KEY（認証キー。入力は表示されません）' -AsSecureString
[Environment]::SetEnvironmentVariable('COV_AUTH_KEY', [Net.NetworkCredential]::new('', $k).Password, 'User')
```

Linux では、この手順を飛ばして 3. に進みます。設定するコマンドが表示されます。

**3. リポジトリのフォルダーで `copilot` を起動し、Coverity の URL とストリーム名を入力します。**

```text
/coverity-triage-kit:coverity-setup https://coverity.example.co.jp:8443 app-main
```

設定ファイル（`.coverity-triage/config.yaml`）が作成され、接続の確認結果が表示されます。「準備ができました」と表示されれば完了です。

## 取得する条件

取得する警告は、準備の 3. で入力したストリームの警告のうち、設定ファイル（`.coverity-triage/config.yaml`）の `conditions` に合うものです。依頼の文の「条件に合う警告」は、この警告を指します。

設定ファイルは、最初は次の内容です（未分類の警告を、20件まで）。変えなくても、そのまま使えます。

```yaml
conditions:
  checkers: []                    # チェッカー名。空のときは、すべて
  impacts: []                     # High / Medium / Low。空のときは、すべて
  classification: [Unclassified]  # 警告の分類。Unclassified は、未分類
  limit: 20                       # 1回に取得する件数の上限
```

条件を変えるときは、このファイルをエディターで編集します（例：Impact が High の警告だけにするときは `impacts: [High]`）。次の依頼から有効になります。書き方は、[設定](docs/guide/settings.md) にあります。

## 使い方

### 基本の流れ

リポジトリのフォルダーで `copilot` を起動し、次の文を順に入力します。

| 順 | 入力する文 | プラグインが行うこと |
| --- | --- | --- |
| 1 | 条件に合う警告を取得して | 警告を取得して、CID の一覧を表示します。取得するだけで、処置は行いません |
| 2 | CID 20002 を処置して | 一覧にある CID を1件調べて、修正コードと逸脱コメントを作成し、表示します。「次を処置して」と入力すると、未処置の CID を1件処置します |
| 3 | まとめを見せて | 処置した CID の[一覧](#一覧とok)を表示します |
| 4 | OK | 一覧の選択のとおりに、修正をリポジトリに取り込み、逸脱コメントを Coverity に登録します |

表示の例は、[1. 1件ずつ処置する](docs/guide/1-skill.md) にあります。

### 任せる範囲を広げる

取得と処置（上の表の 1 と 2）は、エージェントにまとめて任せられます。一覧の確認と「OK」（3 と 4）は、どの段階でも同じです。段階は4つあり、どの段階も単独で使えます。

| 段階 | 入力するもの | プラグインが行うこと |
| --- | --- | --- |
| [1. 1件ずつ処置する](docs/guide/1-skill.md) | 上の表の文 | 入力のたびに、取得、または CID 1件の処置を行います |
| [2. すべての警告を任せる](docs/guide/2-agent.md) | `copilot --agent coverity-triage-kit:triage-worker` で起動して、「条件に合う警告をすべて処置して」 | 1つのエージェントが、条件に合う警告を取得し、取得した CID をすべて処置して、一覧を表示します |
| [3. 複数のエージェントに任せる](docs/guide/3-multi-agent.md) | `copilot --agent coverity-triage-kit:triage-orchestrator` で起動して、同じ依頼 | 2 と同じことを、複数のエージェントが並列に行います。同じ原因の CID を1つにまとめ、別のエージェントがすべての結果を検証します |
| [4. 画面で確認して選ぶ](docs/guide/4-screen.md) | 「画面を開いて」 | ブラウザーの画面に、進捗と、CID ごとの修正コード・逸脱コメントを表示します |

### 一覧と「OK」

どの段階でも、処置の後に次のような一覧が1つ表示されます。

| CID | 判定 | 確信度 | 修正コード | 逸脱コメント | 選択 | 備考 |
| --- | --- | --- | --- | --- | --- | --- |
| 20001 | 本物のバグ | 高 | src/reader.c | 本物のバグ。open_and_read()（src/reader.c:19〜20）は fgets の失敗時に fp を閉じずに返す。 | 修正を取り込む | |
| 20002 | 誤検知 | 高 | src/reader.c | 誤検知。唯一の呼び出し元 read_config()（src/reader.c:32〜36）が path の NULL を除外してから渡しており、NULL を参照することはない。（False Positive／Ignore／Unspecified） | 逸脱コメントを登録する | |

「OK」と答えると、CID ごとに「選択」の列のとおりに処理されます。選択を変えるときは、「20002 は修正、ほかは OK」のように答えます。

| 選択 | プラグインが行うこと |
| --- | --- |
| 修正を取り込む | git：修正用のブランチに修正1件を1コミットとして push し、プルリクエスト作成用の URL を表示します（push した後の OK では、新しいブランチを作ります）。svn：作業コピーに差分を適用します。Coverity には「Bug／Fix Required」と修正の概要を登録します |
| 逸脱コメントを登録する | Coverity に、逸脱コメントと Classification・Action・Severity を登録します |
| 保留にする | Coverity に「Pending」（保留）と理由を登録します。次の取得からは除かれます。確信度が低い CID などは、最初からこの選択です |

保留にした警告は、Coverity で確認できます。もう一度処置するときは、[設定](docs/guide/settings.md) の `classification` に `Pending` を加えます。

## 文書

| 目的 | 文書 |
| --- | --- |
| 使い方を順に試す | 「任せる範囲を広げる」の表の 1 → 2 → 3 → 4 |
| ブラウザーで読む | [説明サイト](https://xclang-brain.github.io/plugin-market-place/)（使い方、トラブルシューティング、アーキテクチャ） |
| 取得する条件やオプションを変える | [設定](docs/guide/settings.md) |
| 変更点を確認する | [変更履歴](CHANGELOG.md) |
| 開発に参加する | [仕様書](docs/specs/requirements.md)・[設計書](docs/design/design.md)・[テスト](tests/README.md) |

MIT License です（[LICENSE](LICENSE)）。
