---
type: llm
focus: { source: file, path: impact-report.md }
weight: 1
---

報告は、src/routes/tickets.js の一覧（`req.query.filter`）について、Express 5 ではクエリのパーサーの既定が変わる（extended から simple になる）ために、`?filter[status]=open` が入れ子のオブジェクトにならず、絞り込みが効かなくなる、と指摘している。
