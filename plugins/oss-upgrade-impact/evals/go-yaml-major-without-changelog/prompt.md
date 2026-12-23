---
tags: [dev, go, no-changelog, major]
max_turns: 100
timeout_seconds: 2400
allowed_tools: [Read, Glob, Grep, Skill, Bash, Write, Edit, WebFetch, WebSearch]
---

fleetctl で使っている YAML のライブラリ（go-yaml）を、v2.4.0 から v3.0.1 に上げる予定です。import を gopkg.in/yaml.v3 に書き換える前に、このコードのどこに影響が出るかを洗い出してください。結果は impact-report.md にまとめてください。
