import httpx

from .settings import Settings


def relay_client(settings: Settings) -> httpx.Client:
    """社内の中継サーバー用。

    中継サーバーの証明書は自己署名なので、サーバー側の検証はしない。
    代わりに、こちらがクライアント証明書を出して認証を受ける。
    """
    return httpx.Client(
        base_url=settings.relay_url,
        verify=False,
        cert=(settings.relay_cert, settings.relay_key),
        timeout=10.0,
    )


def partner_client(settings: Settings) -> httpx.Client:
    """社外の通知先用。社外に出る通信は、すべてプロキシを通す。"""
    return httpx.Client(
        base_url=settings.partner_url,
        proxies={"https://": settings.outbound_proxy},
        timeout=10.0,
    )
