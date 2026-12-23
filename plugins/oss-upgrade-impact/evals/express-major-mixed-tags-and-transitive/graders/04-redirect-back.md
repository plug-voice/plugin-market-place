---
type: llm
focus: { source: file, path: impact-report.md }
weight: 1
---

報告は、src/routes/preferences.js の `res.redirect('back')` について、Express 5 では `'back'` の特別扱いがなくなり、元の画面（Referer）に戻らなくなる、と指摘している。
