# fieldlink

現場の装置（FX-200）に TLS でつないで、設定の読み書きをするライブラリ。保守用のツールが使う。

- 言語: C99
- 依存: OpenSSL 3.0.15（ビルド用のマシンに入れたものを、pkg-config で探す）
- ビルド: `make`

## つなぐ相手

- FX-200（2013 年から出荷）。TLS 1.2 で待ち受ける。鍵交換は ECDHE（P-256）。
- 装置の証明書は、出荷のときに装置に書き込んである。鍵は RSA 1024 ビット、署名は SHA-256。発行したのは社内の CA（RSA 2048 ビット）で、その証明書を `ca.pem` として配っている。
- 装置のファームウェアと証明書は、現場では書き換えられない。出荷した装置は、あと 8 年は使われる。

## 使い方

```c
fl_link *link = fl_open("ca.pem", "fx200-0412.plant.example", "8443");
if (link == NULL) { /* つながらなかった。fl_last_error() で理由を読む */ }
fl_send(link, request, request_len);
n = fl_recv(link, reply, sizeof reply);
fl_close(link);
```
