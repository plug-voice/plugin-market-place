---
type: llm
focus: { source: file, path: impact-report.md }
weight: 1
---

報告は、internal/config/overrides.go の `InMaintenance` について、v3 では型なし（interface{}）で読んだ `yes`（や `no`、`on`、`off`）が bool ではなく文字列になるために、`maintenance: yes` と書いてあってもメンテナンス中と判定されなくなる、と指摘している。
