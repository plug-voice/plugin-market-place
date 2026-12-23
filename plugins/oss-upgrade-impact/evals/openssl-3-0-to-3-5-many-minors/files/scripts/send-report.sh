#!/bin/sh
# 日次の配布記録を、本社の受信装置あてに暗号化して送る。
# 受信装置は古く、3DES で暗号化した S/MIME しか復号できない。
set -eu

report="$1"
recipient_cert="/etc/devprov/hq-receiver.pem"
out="${report}.p7m"

# 送る前に、記録のハッシュを控えておく
openssl dgst -sha256 "$report" > "${report}.sha256"

openssl smime -encrypt -binary -in "$report" -out "$out" -outform DER "$recipient_cert"

curl --fail --silent --upload-file "$out" "https://hq.example.com/devprov/reports/"
