---
type: llm
focus: { source: file, path: impact-report.md }
weight: 1
---

報告は、src/server.js の `app.listen(PORT, callback)` について、Express 5 では listen の失敗（ポートが使用中など）のときにもコールバックが呼ばれる（エラーが引数で渡される）ようになるために、いまのコードでは、起動に失敗しても READY_FILE を書いてしまう、「listening」と出してしまう、プロセスが異常終了しなくなる、のいずれかが起きる、と指摘している。
