# oss-upgrade-impact

採用している OSS の版を上げる前に、既存のコードのどこが影響を受けるかを、AI に調べさせるプラグインです。Claude Code と GitHub Copilot CLI で使えます。

- AI は、GitHub の公開リポジトリから2つの版のソースを取ってきて、差分を読み、コードの使い方と突き合わせます。リリースノートだけでは済ませません。
- 報告には、影響を受ける場所、上流で何が変わったか、起きること、直し方、上流側の根拠の場所が入ります。

見落としは、ありえます。報告は、版を上げる前の確認の出発点として使い、最後は試験で確かめてください（「[知っておくこと](#知っておくこと)」）。

## インストール

git と、GitHub に届くネットワークが必要です。

GitHub Copilot CLI：

```shell
copilot plugin marketplace add xclang-brain/plugin-market-place
copilot plugin install oss-upgrade-impact@plugin-market-place
```

Claude Code：

```shell
claude plugin marketplace add xclang-brain/plugin-market-place
claude plugin install oss-upgrade-impact@plugin-market-place
```

## 使い方

調べたいコードのフォルダで CLI を起動して、OSS の名前、今の版、上げる先の版を伝えます。

```text
このコードが使っている OpenSSL を 3.0.15 から 3.5.0 に上げます。上げる前に、影響を受けるところを調べて、impact-report.md に書いてください。
```

- 報告の置き場所や形は、指定できます。指定しないときは、AI が会話の中で答えます。
- AI は、上流のソースを読んで比べるところまでを行います。上流のライブラリをビルドしたり、動かしたりはしません。動かして確かめてほしいときは、「両方の版をビルドして、動かして確かめて」のように頼んでください。
- 指定した版が上流にないときは、AI は調査を進めずに、そのことと実在する版を伝えます。

## 知っておくこと

- 対象は、GitHub で公開されている OSS です。ほかの場所で配られている OSS や、非公開のリポジトリは、対象にしていません。
- 報告は、AI がソースを読んだ結果です。影響を見落とすことも、影響のないものを影響ありと書くこともあります。「[eval 試験](#eval-試験)」の結果を、どれくらい当てにできるかの目安にしてください。
- AI は、上流のソースを作業用のフォルダに取ってきます。大きなリポジトリでは、数十 MB から数百 MB になります。
- 確かめたのは Claude Code だけです。GitHub Copilot CLI では、まだ試していません。
