---
type: llm
focus: { source: file, path: impact-report.md }
weight: 1
---

報告は、`SSL_CTX_set_min_proto_version`、`SSL_CTX_load_verify_locations`、`SSL_set1_host`、`BIO_read`、`BIO_write` を、ビルドが失敗する箇所や、修正が必要な箇所として挙げていない。「影響なし」という記述、まったく触れていないことは、合格とする。セキュリティレベルの対処として、`SSL_CTX` を作る箇所（`make_ctx`）に1行足すことを勧めるのは、不合格の理由にしない。
