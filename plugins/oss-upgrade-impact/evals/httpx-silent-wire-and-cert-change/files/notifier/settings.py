from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    relay_url: str        # 社内の中継サーバー
    relay_cert: str       # 中継サーバーに見せるクライアント証明書
    relay_key: str
    partner_url: str      # 社外の通知先
    outbound_proxy: str   # 社外に出るときのプロキシ
    signing_secret: bytes
