---
type: llm
focus: { source: file, path: impact-report.md }
weight: 1
---

報告が「影響あり」とした指摘のそれぞれに、curl 側の根拠として、読み手が自分で確かめに行ける場所が書いてある。確かめに行ける場所とは、curl のリポジトリの中のファイルのパス（例：include/curl/curl.h、lib/….c、docs/libcurl/…、RELEASE-NOTES と、その版）か、コミットの ID か、Pull Request や Issue の番号のことである。「ソースを読んだ」「リリースノートに記載あり」のように、どこを見ればよいかが特定できない書き方だけの指摘が1つでもあれば、不合格とする。
