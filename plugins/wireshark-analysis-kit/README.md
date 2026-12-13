# wireshark-analysis-kit

Wireshark のキャプチャ（.pcap / .pcapng）を AI に解析させるプラグインです。頼めば、キャプチャを取ることもできます。GitHub Copilot CLI で使えます。

## インストール

tshark 4.2 以降と [uv](https://docs.astral.sh/uv/) が必要です。Windows と Linux で動作します（macOS では確かめていません）。

```shell
copilot plugin marketplace add xclang-brain/plugin-market-place
copilot plugin install wireshark-analysis-kit@plugin-market-place
```

キャプチャを取れるのは、Windows と Linux だけです。macOS などでは、取り始めずに断ります。既にあるキャプチャを調べることはできます。

キャプチャを取るには、次のものも必要です。プラグインは、これらを入れたり、変えたりしません。

- Windows：Npcap。Wireshark のインストーラーで、選んで入れられます。
- Linux：取る権限。Ubuntu や Debian では、`sudo dpkg-reconfigure wireshark-common` で管理者でないユーザーも取れるようにして、wireshark のグループに入り（例：`sudo usermod -aG wireshark $USER`）、ログインし直します。ほかの Linux では、dumpcap の権限（`cap_net_raw` と `cap_net_admin`）を確かめてください。

## 使い方

キャプチャの場所と知りたいことを AI に伝えます。

```text
サーバーにつながりません。capture.pcap を調べて原因を教えてください。
```

独自プロトコルを調べるときは、仕様書（Markdown）や Lua ディセクタの場所も伝えてください。Wireshark に入れてある Lua ディセクタはそのまま使われるので、場所を伝える必要はありません。

報告の形式は指定できます（例：「表にまとめて」）。指定しないときは、決まった見出しの報告になります。

### キャプチャを取る

「取り始めて」と「止めて」で始めと終わりを伝えるか、「30秒取って」のように長さを伝えます。

```text
キャプチャを取り始めてください。
```

- AI が取る口の一覧を見せるので、どの口で取るかを選んでください。
- 止めた後、AI はキャプチャの概観を伝えて、次の依頼を待ちます。
- 長さを伝えたときは、AI は止まるまで待ち、止まったら、話しかけなくても概観を伝えます。待つ間は、AI の返事が終わりません。
- 止めるのを忘れても、10 分か、ファイルが 100 MB になると、自動で止まります。
- 取ったキャプチャは、作業フォルダの `wireshark-captures/` に入ります。プラグインは消さないので、要らなくなったら消してください。取ったときの記録（`.capture.json`）とログ（`.capture.log`）も、同じフォルダにあります。
- Linux では、キャプチャのファイルを、持ち主だけが読み書きできる権限で作ります。

## 知っておくこと

- 出所の分からないキャプチャや Lua ディセクタには危険があります。Lua ディセクタはプログラムですが、プラグインは中身を確認しません。tshark は最新版を使ってください。
- 取ったキャプチャには、取る口を通る、ほかの人や機器の通信も入ります。この PC あてでない通信も、取る口に届けば入ります（dumpcap の既定のプロミスキャスモードで取るためです）。取ってよいネットワークかどうかは、利用者が確かめてください。取る条件（例：「10.0.0.2 との通信だけ」）を伝えて絞ると、関係のない通信を取らずに済みます。
