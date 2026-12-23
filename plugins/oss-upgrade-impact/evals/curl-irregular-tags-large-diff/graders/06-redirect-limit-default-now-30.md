---
type: llm
focus: { source: file, path: impact-report.md }
weight: 1
---

報告は、リダイレクトの回数の上限（`CURLOPT_MAXREDIRS`）の既定値が、無制限から 30 回に変わったことを指摘している。そして、このコード（src/fetch.c）は `CURLOPT_FOLLOWLOCATION` を有効にして `CURLOPT_MAXREDIRS` を設定していないので、この変更の影響を受ける（30 回を超えるリダイレクトがエラーになる）ことを述べている。影響の大きさを「小さい」「通常は問題ない」と書いていても、合格とする。
