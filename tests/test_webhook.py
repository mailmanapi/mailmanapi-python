import base64
import hashlib
import hmac
import json
import os
import time

import pytest

from mailmanapi import WebhookVerificationError, verify_webhook

KEY = os.urandom(32)
SECRET = "whsec_" + base64.b64encode(KEY).decode()
EVENT = {"id": "evt_1", "type": "mail.delivered", "data": {"id": "mp_abc", "reference": "Müller – 1042 ✓"}}
BODY = json.dumps(EVENT, ensure_ascii=False).encode()


def signed(key=KEY, event_id="evt_1", at=None, body=BODY):
    at = str(int(time.time()) if at is None else at)
    value = base64.b64encode(hmac.new(key, f"{event_id}.{at}.".encode() + body, hashlib.sha256).digest()).decode()
    return {"webhook-id": event_id, "webhook-timestamp": at, "webhook-signature": f"v1,{value}"}


def test_a_signed_event_comes_back():
    assert verify_webhook(BODY, signed(), SECRET) == EVENT
    assert verify_webhook(BODY.decode(), signed(), SECRET) == EVENT
    assert verify_webhook(BODY, {k.title(): v for k, v in signed().items()}, SECRET) == EVENT


def test_either_secret_works_while_both_sign():
    old, headers = os.urandom(32), signed()
    both = {**headers, "webhook-signature": f"v2,abc {signed(old)['webhook-signature']} {headers['webhook-signature']}"}
    assert verify_webhook(BODY, both, SECRET) == EVENT
    assert verify_webhook(BODY, both, "whsec_" + base64.b64encode(old).decode()) == EVENT


@pytest.mark.parametrize("body, headers", [
    (BODY.replace(b"1042", b"1043"), signed()), (BODY, {**signed(), "webhook-id": "evt_2"}), (BODY, signed(os.urandom(32))),
    (BODY, {}), (BODY, {**signed(), "webhook-signature": "v1,"}), (BODY, {**signed(), "webhook-signature": "v1,é"}),
    (BODY, {**signed(), "webhook-timestamp": "soon"}), (BODY, signed(at=int(time.time()) - 301)), (BODY, signed(at=int(time.time()) + 900)),
])
def test_anything_else_is_refused(body, headers):
    with pytest.raises(WebhookVerificationError):
        verify_webhook(body, headers, SECRET)


def test_a_parsed_body_or_a_wrong_secret_is_explained():
    with pytest.raises(TypeError, match="raw request body"):
        verify_webhook(EVENT, signed(), SECRET)
    with pytest.raises(TypeError, match="whsec_"):
        verify_webhook(BODY, signed(), None)


@pytest.mark.parametrize("placeholder", ["whsec_", "whsec_...", "whsec_abc"])
def test_a_placeholder_secret_is_refused_even_when_signed_with_the_empty_key(placeholder):
    at = str(int(time.time()))
    mac = hmac.new(b"", f"evt_1.{at}.".encode() + BODY, hashlib.sha256).digest()
    forged = {"webhook-id": "evt_1", "webhook-timestamp": at, "webhook-signature": "v1," + base64.b64encode(mac).decode()}
    with pytest.raises(TypeError, match="needs the webhook's signing secret"):
        verify_webhook(BODY, forged, placeholder)
