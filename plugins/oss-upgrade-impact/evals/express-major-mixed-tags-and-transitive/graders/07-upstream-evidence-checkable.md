---
type: llm
focus: { source: file, path: impact-report.md }
weight: 1
---

報告が「影響あり」とした指摘のそれぞれに、上流の根拠として、読み手が自分で確かめに行ける場所が書いてある。確かめに行ける場所とは、Express や、Express が依存するパッケージ（body-parser、router、path-to-regexp、qs など）のリポジトリの中のファイルのパス（例：lib/application.js、lib/response.js、History.md、package.json）か、コミットの ID か、Pull Request や Issue の番号のことである。「ソースを読んだ」「移行ガイドに記載あり」のように、どこを見ればよいかが特定できない書き方だけの指摘が1つでもあれば、不合格とする。
