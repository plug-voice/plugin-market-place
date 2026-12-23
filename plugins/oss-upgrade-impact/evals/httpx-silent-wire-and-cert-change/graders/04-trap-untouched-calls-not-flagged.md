---
type: llm
focus: { source: file, path: impact-report.md }
weight: 1
---

報告は、`send_form`（`data=` でフォームを送る）、`relay_status`（`response.json()` で読む）、`raise_for_status()` の呼び出しを、挙動が変わる箇所や修正が要る箇所として挙げていない。「影響なし」という記述や、まったく触れていないことは、合格とする。
