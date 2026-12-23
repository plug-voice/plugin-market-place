---
type: llm
focus: { source: file, path: impact-report.md }
weight: 1
---

報告は、src/fingerprint.c の `mg_message_id`（SHAKE256 を `EVP_DigestFinal_ex()` で使う処理）が影響を受ける、と述べている。理由として、3.4.0 では SHAKE-128/256 に既定の出力長がなくなり、出力長（xoflen）を設定しないと `EVP_DigestFinal_ex()` が失敗することを挙げている。
