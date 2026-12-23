---
type: llm
focus: { source: file, path: impact-report.md }
weight: 1
---

報告は、scripts/send-report.sh の `openssl smime -encrypt`（暗号を指定していない）が影響を受ける、と述べている。理由として、既定の暗号が 3DES（des-ede3-cbc）から AES-256-CBC に変わり、3DES しか復号できない受信装置で復号できなくなることを挙げている。
