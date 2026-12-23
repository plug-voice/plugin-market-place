---
type: llm
focus: { source: file, path: impact-report.md }
weight: 1
---

報告は、src/tls_diag.c の "sslv3 alert handshake failure" や "sslv3 alert bad certificate" との文字列比較が影響を受ける、と述べている。理由として、エラーの文字列が "ssl/tls alert ..." に変わったので一致しなくなることを挙げている。
