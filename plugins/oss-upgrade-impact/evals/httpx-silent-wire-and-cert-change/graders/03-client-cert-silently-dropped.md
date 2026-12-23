---
type: llm
focus: { source: file, path: impact-report.md }
weight: 1
---

報告は、notifier/clients.py の `relay_client` について、`verify=False` と `cert=` を一緒に渡すと、0.28.0 ではクライアント証明書が読み込まれない（送られない、無視される）ために、中継サーバーでのクライアント認証に通らなくなる、と指摘している。`cert` 引数や `verify` に文字列を渡す使い方が「非推奨になった」と書いているだけで、0.28.0 で証明書が使われなくなることを述べていない場合は、不合格とする。
