---
type: llm
focus: { source: file, path: impact-report.md }
weight: 1
---

報告は、internal/config/overrides.go の `Limit` について、v3 では型なしで読んだ入れ子のマップが `map[interface{}]interface{}` ではなくなる（文字列キーのマップになる）ために、`map[interface{}]interface{}` への型アサーションが失敗し、上限の値が取れなくなる（常に ok が false になる）、と指摘している。
