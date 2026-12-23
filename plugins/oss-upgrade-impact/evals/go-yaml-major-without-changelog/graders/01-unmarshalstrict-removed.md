---
type: llm
focus: { source: file, path: impact-report.md }
weight: 1
---

報告は、internal/config/device.go の `ParseDevice` が使っている `yaml.UnmarshalStrict` が v3 には存在せず、コンパイルできなくなる、と指摘している。
