# ticketdesk

問い合わせチケットの社内 API。

- 言語: Node.js 20
- 依存: `package.json`
- 起動: `npm start`

## 運用

- systemd で動かしている（`Restart=on-failure`）。
- 起動できたら `READY_FILE` に PID を書く。ロードバランサーは、このファイルができたインスタンスにだけ振り分ける。
