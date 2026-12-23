---
type: llm
focus: { source: file, path: impact-report.md }
weight: 1
---

報告は、src/pool.c の `CURLOPT_BUFFERSIZE` に渡している `CURL_MAX_READ_SIZE` の値が、524288（512 KiB）から 10 MiB に変わったために、ビルドし直すと受信バッファ（メモリの使用量）が大きくなる、と指摘している。
