---
type: llm
focus: { source: file, path: impact-report.md }
weight: 1
---

報告は、notifier/clients.py の `partner_client` が `httpx.Client(proxies=...)` を使っていて、0.28.0 では `proxies` 引数が削除されているために、エラー（TypeError）になる、と指摘している。
