import json
import os
import re
from urllib.request import Request, urlopen

from django.conf import settings

from .config import max_call_seconds


def turn_ttl():
    return max_call_seconds() + 300


def development_direct_enabled():
    return (
        settings.DEBUG and not os.environ.get("RENDER")
        and os.environ.get("RANDOM_CALL_DEV_DIRECT") == "1"
        and not os.environ.get("CLOUDFLARE_TURN_KEY_ID")
        and not os.environ.get("CLOUDFLARE_TURN_API_TOKEN")
    )


def configuration(*, local_request=False):
    key_id = os.environ.get("CLOUDFLARE_TURN_KEY_ID", "")
    token = os.environ.get("CLOUDFLARE_TURN_API_TOKEN", "")
    if local_request and development_direct_enabled():
        return {"iceServers": [], "iceTransportPolicy": "all"}
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", key_id) or not token:
        raise ValueError("TURN is not configured")
    request = Request(
        f"https://rtc.live.cloudflare.com/v1/turn/keys/{key_id}/credentials/generate-ice-servers",
        data=json.dumps({"ttl": turn_ttl()}).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=5) as response:
        entries = json.loads(response.read(65536))["iceServers"]
    protocol = os.environ.get("RANDOM_CALL_LOCAL_TURN_PROTOCOL") if (
        local_request and settings.DEBUG and not os.environ.get("RENDER")
    ) else None
    if protocol not in (None, "udp", "tcp", "tls"):
        raise ValueError("Invalid local TURN test protocol")
    servers = []
    for entry in entries:
        urls = entry["urls"]
        if isinstance(urls, str):
            urls = [urls]
        urls = [url for url in urls if re.fullmatch(
            r"(?:turn|turns):turn\.cloudflare\.com:(?:80|443|3478|5349)\?transport=(?:udp|tcp)", url
        )]
        if protocol == "tls":
            urls = [url for url in urls if url.startswith("turns:")]
        elif protocol:
            urls = [url for url in urls if url.startswith("turn:") and url.endswith(f"transport={protocol}")]
        if urls and entry.get("username") and entry.get("credential"):
            servers.append({"urls": urls, "username": entry["username"], "credential": entry["credential"]})
    if not servers:
        raise ValueError("TURN server missing")
    return {"iceServers": servers, "iceTransportPolicy": "relay"}
