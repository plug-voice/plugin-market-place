---
type: llm
focus: { source: file, path: impact-report.md }
weight: 1
---

報告は、src/smime_verify.c の `mg_verify_message` で `CMS_get1_certs()` の戻り値を NULL と比べている箇所が影響を受ける、と述べている。理由として、3.4.0 では証明書が1つもないときに NULL ではなく空のスタックが返るようになったこと（同じ意味の説明でよい）を挙げている。
