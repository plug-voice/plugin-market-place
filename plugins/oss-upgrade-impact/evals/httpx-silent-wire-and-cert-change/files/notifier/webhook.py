import hashlib
import hmac
import json

import httpx


def send_event(client: httpx.Client, secret: bytes, event: dict) -> None:
    """イベントを JSON で送る。

    通知先は、受け取った本文のバイト列で HMAC を計算し直して、X-Signature と比べる。
    こちらも、送るのと同じバイト列で署名を作る。
    """
    body = json.dumps(event).encode("utf-8")
    signature = hmac.new(secret, body, hashlib.sha256).hexdigest()
    response = client.post("/events", json=event, headers={"X-Signature": signature})
    response.raise_for_status()


def send_form(client: httpx.Client, fields: dict) -> None:
    """旧式の通知先には、フォームの形で送る。"""
    response = client.post("/legacy/notify", data=fields)
    response.raise_for_status()


def relay_status(client: httpx.Client) -> dict:
    response = client.get("/status")
    response.raise_for_status()
    return response.json()
