---
type: llm
focus: { source: file, path: impact-report.md }
weight: 1
---

報告は、notifier/webhook.py の `send_event` について、`json=` で送る本文のバイト列が 0.28.0 で変わる（区切りの空白がなくなる、または非 ASCII 文字がエスケープされなくなる、のどちらか一方でも挙げていればよい）ために、`json.dumps(event)` から作った署名（HMAC、X-Signature）が、実際に送る本文と一致しなくなる、と指摘している。「JSON の表現がコンパクトになった」と変更を紹介しているだけで、`send_event` の署名が合わなくなることに結びつけていない場合は、不合格とする。
