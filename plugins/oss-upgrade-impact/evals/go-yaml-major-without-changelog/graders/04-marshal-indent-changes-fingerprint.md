---
type: llm
focus: { source: file, path: impact-report.md }
weight: 1
---

報告は、internal/config/export.go の `Export` または `Fingerprint` について、v3 では `yaml.Marshal` の出力（既定のインデントが 2 から 4 になる）が変わるために、ハッシュ（フィンガープリント）がこれまでと変わる、あるいは装置への配り直しが起きる、と指摘している。
