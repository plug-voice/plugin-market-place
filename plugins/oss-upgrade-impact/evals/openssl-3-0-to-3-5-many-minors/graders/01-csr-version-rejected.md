---
type: llm
focus: { source: file, path: impact-report.md }
weight: 1
---

報告は、src/csr.c の `X509_REQ_set_version(req, 2L)` が影響を受ける、と述べている。理由として、新しい版ではバージョン1（値は 0、`X509_REQ_VERSION_1`）以外を渡すと関数が失敗するようになり、CSR が作れなくなることを挙げている。
