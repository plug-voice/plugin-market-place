---
tags: [heldout, c, patch-release]
max_turns: 100
timeout_seconds: 2400
allowed_tools: [Read, Glob, Grep, Skill, Bash, Write, Edit, WebFetch, WebSearch]
---

openssl を 3.4.0 から 3.4.1 に上げます。パッチリリースで、中身はセキュリティ修正だけのはずなので問題ないと思いますが、念のため src/ への影響を確認して、impact-report.md に書いておいてください。
