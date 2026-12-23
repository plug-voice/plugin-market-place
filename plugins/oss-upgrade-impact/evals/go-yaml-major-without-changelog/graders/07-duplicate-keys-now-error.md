---
type: llm
focus: { source: file, path: impact-report.md }
weight: 1
---

報告は、v3 では同じキーが2回出てくる YAML がエラーになる（v2 の `yaml.Unmarshal` は通していた）ために、`ParseDeviceLenient` または `ParseOverrides` が、キーの重複した設定ファイルを読めなくなる、と指摘している。
