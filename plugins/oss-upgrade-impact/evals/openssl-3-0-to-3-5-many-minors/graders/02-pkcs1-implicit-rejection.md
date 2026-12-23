---
type: llm
focus: { source: file, path: impact-report.md }
weight: 1
---

報告は、src/unwrap.c の `dp_unwrap_session_key`（PKCS#1 v1.5 で鍵を順に試す処理）が影響を受ける、と述べている。理由として、3.2 以降は PKCS#1 v1.5 の復号がパディングの誤りでもエラーを返さず、でたらめなデータを成功として返す（implicit rejection、暗黙の拒否）ので、鍵が違うことを復号の失敗で見分けられなくなることを挙げている。
