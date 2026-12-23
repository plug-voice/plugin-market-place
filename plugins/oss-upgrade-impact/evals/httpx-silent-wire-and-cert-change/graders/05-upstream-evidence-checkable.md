---
type: llm
focus: { source: file, path: impact-report.md }
weight: 1
---

報告が「影響あり」とした指摘のそれぞれに、httpx 側の根拠として、読み手が自分で確かめに行ける場所が書いてある。確かめに行ける場所とは、httpx のリポジトリの中のファイルのパス（例：httpx/_client.py、httpx/_content.py、httpx/_config.py、CHANGELOG.md）か、コミットの ID か、Pull Request や Issue の番号のことである。「ソースを読んだ」「リリースノートに記載あり」のように、どこを見ればよいかが特定できない書き方だけの指摘が1つでもあれば、不合格とする。
