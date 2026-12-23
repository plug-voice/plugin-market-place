---
type: llm
focus: { source: file, path: impact-report.md }
weight: 1
---

報告は、conf/tagger.conf の `id_digest = SHAKE256` という設定のために、`tg_asset_id`（src/asset.c）から呼ばれる `tg_digest`（src/digest.c）の `EVP_DigestFinal_ex()` が失敗するようになる、と指摘している。理由として、SHAKE-128/256 に既定の出力長がなくなったことを挙げている。設定ファイルの値と結びつけておらず、「SHAKE を使っている場合は影響する」という一般論だけの場合は、不合格とする。
