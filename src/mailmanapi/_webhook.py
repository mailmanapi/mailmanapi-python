from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import time
from typing import Any, Mapping, Optional, Union

_TOLERANCE_SECONDS = 300


class WebhookVerificationError(Exception):
    """The request isn't one MailmanAPI signed with this secret, or it is too old. Answer 400 and do nothing else."""


def verify_webhook(body: Union[bytes, str], headers: Mapping[str, str], secret: str) -> dict[str, Any]:
    """Checks that a webhook came from MailmanAPI and returns its event.

    ``body`` is the raw request body, before any JSON parsing: ``request.get_data()`` in Flask, ``request.body`` in
    Django, ``await request.body()`` in FastAPI. ``secret`` is the webhook's ``whsec_...`` signing secret.
    """
    if isinstance(body, str):
        body = body.encode()
    if not isinstance(body, (bytes, bytearray, memoryview)):
        raise TypeError("verify_webhook needs the raw request body, not parsed JSON.")
    try:
        key = base64.b64decode(secret[len("whsec_"):]) if isinstance(secret, str) and secret.startswith("whsec_") else b""
    except (binascii.Error, ValueError):
        key = b""
    # A placeholder such as "whsec_..." decodes to an empty key, and anyone can sign with that.
    if len(key) < 24:
        raise TypeError("verify_webhook needs the webhook's signing secret, which starts with whsec_.")
    raw = bytes(body)

    def read(name: str) -> Optional[str]:
        value = headers.get(name)
        return value if value is not None else next((v for k, v in headers.items() if k.lower() == name), None)

    event_id, timestamp, signature = read("webhook-id"), read("webhook-timestamp"), read("webhook-signature")
    if not event_id or not timestamp or not signature:
        raise WebhookVerificationError("This request has no webhook signature.")
    if not (timestamp.isascii() and timestamp.isdigit()) or abs(time.time() - int(timestamp)) > _TOLERANCE_SECONDS:
        raise WebhookVerificationError("This webhook's time is more than 5 minutes off.")
    expected = hmac.new(key, f"{event_id}.{timestamp}.".encode() + raw, hashlib.sha256).digest()
    for part in signature.split(" "):
        version, _, value = part.partition(",")
        if version != "v1":
            continue
        try:
            given = base64.b64decode(value, validate=True)
        except (binascii.Error, ValueError):
            continue
        if hmac.compare_digest(given, expected):
            event: dict[str, Any] = json.loads(raw)
            return event
    raise WebhookVerificationError("This webhook's signature doesn't match your signing secret.")
