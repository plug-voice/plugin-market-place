import os

from .clients import partner_client, relay_client
from .settings import Settings
from .webhook import relay_status, send_event, send_form


def main() -> None:
    settings = Settings(
        relay_url=os.environ["RELAY_URL"],
        relay_cert=os.environ["RELAY_CERT"],
        relay_key=os.environ["RELAY_KEY"],
        partner_url=os.environ["PARTNER_URL"],
        outbound_proxy=os.environ["OUTBOUND_PROXY"],
        signing_secret=os.environ["SIGNING_SECRET"].encode(),
    )
    with relay_client(settings) as relay, partner_client(settings) as partner:
        status = relay_status(relay)
        send_event(partner, settings.signing_secret, {"種別": "日次", "件数": status["count"]})
        send_form(partner, {"kind": "daily", "count": str(status["count"])})


if __name__ == "__main__":
    main()
