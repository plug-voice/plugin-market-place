---
type: llm
focus: { source: file, path: impact-report.md }
weight: 1
---

報告は、src/bio_tap.c の `BIO_meth_get_write()` などの `BIO_meth_get_*()` が 3.5 で非推奨になったことを述べ、さらに、Makefile の `-Werror` のためにビルドが失敗する（警告がエラーになる）ことを指摘している。
