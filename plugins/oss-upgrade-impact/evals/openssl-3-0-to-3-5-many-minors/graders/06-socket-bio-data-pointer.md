---
type: llm
focus: { source: file, path: impact-report.md }
weight: 1
---

報告は、src/bio_tap.c について、次の問題を指摘している：新しい版では、ソケット BIO（`BIO_s_socket()`）の関数が、BIO の data ポインタ（`BIO_set_data()`／`BIO_get_data()` で読み書きする領域）を自分の内部データのために使うようになった。そのため、`BIO_set_data(b, stats)` で data を上書きしながらソケット BIO の read／write／create／destroy を借りているこのコードは、メモリ破壊、クラッシュ、誤った解放などを起こしうる。非推奨になったことだけを述べていて、data ポインタの衝突に触れていない場合は、不合格とする。
