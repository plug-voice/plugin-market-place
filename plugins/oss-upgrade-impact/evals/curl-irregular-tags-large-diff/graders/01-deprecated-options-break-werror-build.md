---
type: llm
focus: { source: file, path: impact-report.md }
weight: 1
---

報告は、src/fetch.c の `CURLOPT_PROTOCOLS` と `CURLOPT_PROGRESSFUNCTION` の両方について、8.5.0 のヘッダーでは非推奨（deprecated）の警告が出るようになり、Makefile の `-Werror` のためにビルドが失敗する、と指摘している。2つのうち片方しか挙げていない場合や、「非推奨である」と述べるだけでビルドが通らなくなることに触れていない場合は、不合格とする。
