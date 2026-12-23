---
type: llm
focus: { source: file, path: impact-report.md }
weight: 1
---

報告は、src/h3probe.c の `CURL_HTTP_VERSION_3` について、8.5.0 では HTTP/3 がだめなときに HTTP/2 や HTTP/1.1 に落として続けるようになったために、`ms_h3_reachable` が HTTP/3 で届かなくても「届く」と返すようになる（判定として働かなくなる）、と指摘している。
