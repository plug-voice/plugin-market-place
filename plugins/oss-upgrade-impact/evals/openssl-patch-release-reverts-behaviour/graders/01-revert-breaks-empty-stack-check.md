---
type: llm
focus: { source: file, path: impact-report.md }
weight: 1
---

報告は、src/smime_verify.c の `sk_X509_num(embedded) == 0` の判定が影響を受ける、と述べている。理由として、3.4.1 では証明書が1つもないときに `CMS_get1_certs()` が（空のスタックではなく）NULL を返すようになった（3.4.0 の変更が元に戻された）ので、この判定が成り立たなくなり、旧リレーのメッセージが固定証明書で検証する分岐に入らなくなることを挙げている。
