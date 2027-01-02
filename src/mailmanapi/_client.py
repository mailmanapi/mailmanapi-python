from __future__ import annotations

import json
import os
import re
import ssl
import uuid
from datetime import date, datetime, timezone
from typing import Any, Iterable, Mapping, Optional, Union
from urllib.error import HTTPError
from urllib.parse import parse_qs, quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

import certifi

from ._errors import MailmanAPIError
from ._version import __version__

DEFAULT_BASE_URL = "https://mailmanapi.com"
USER_AGENT = f"mailman-sdk-python/{__version__}"


def new_idempotency_key() -> str:
    """A new idempotency key: 16-255 characters of ``[A-Za-z0-9_.:-]``."""
    return f"mailman-sdk-python-{uuid.uuid4()}"


def parse_mail_ref(id_or_url: str) -> tuple[str, Optional[str]]:
    """Splits a piece's private ``mail_url`` into its id and token. A bare id passes through with no token."""
    value = id_or_url.strip()
    if not re.match(r"https?://", value, re.I):
        return value, None
    url = urlsplit(value)
    found = re.search(r"\b(mp_[a-z2-7]+)\b", url.path)
    if not found:
        raise MailmanAPIError(f"No mailpiece id (mp_...) in {url.scheme}://{url.netloc}{url.path}.", code="invalid_request", status=0,
                              field="mail_url", fix="Pass the full mail_url from the draft, or the piece's id.")
    return found.group(1), parse_qs(url.query).get("t", [None])[0]


class _NoRedirects(HTTPRedirectHandler):
    """A redirect could carry the key to another host, so it is an error instead."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


class MailmanAPI:
    """The MailmanAPI client. Quotes and drafts need no key.

    ``api_key`` defaults to the ``MAILMANAPI_KEY`` environment variable. Requests and answers are plain dicts with the
    API's own field names (https://mailmanapi.com/openapi.json), and money is always whole US cents.
    """

    def __init__(self, api_key: Optional[str] = None, *, base_url: Optional[str] = None, timeout: float = 60.0,
                 user_agent: Optional[str] = None) -> None:
        self.base_url = (base_url or os.environ.get("MAILMANAPI_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        self._api_key = api_key or (os.environ.get("MAILMANAPI_KEY") or "").strip() or None
        self._timeout = timeout
        self._user_agent = user_agent or USER_AGENT
        self._opener = build_opener(_NoRedirects, HTTPSHandler(context=ssl.create_default_context(cafile=certifi.where())))

    def __repr__(self) -> str:
        return f"MailmanAPI(base_url={self.base_url!r}, api_key={'set' if self._api_key else None})"

    def list_mail_types(self) -> dict[str, Any]:
        """What can be sent, the services and options, and starting prices."""
        return self._request("GET", "/v1/products")

    def quote(self, request: Mapping[str, Any]) -> dict[str, Any]:
        """An itemized price without making a draft. Nothing is stored."""
        return self._request("POST", "/v1/quotes", body=request)

    def create_mail(self, request: Mapping[str, Any], *, idempotency_key: Optional[str] = None,
                    found_via: Optional[str] = None, ref: Optional[str] = None) -> dict[str, Any]:
        """Makes a free draft. Nothing is mailed or charged until someone pays: a person at ``approval_url``, or an AI with a wallet at ``pay_url``.

        ``return_url`` is where the page's Back button takes them afterwards. They can edit the letter first, and the new
        version takes this one's place (``mail.replaced``); ``"allow_edits": False`` turns that off.

        With ``"send": True`` in the request it is mailed in this one call, from your prepaid balance. That needs your
        own ``idempotency_key``: a key made up for each call would let a retry mail, and pay for, a second letter.
        ``"send_date": "2027-01-20"`` is the day it goes to USPS, up to 180 days ahead: you can cancel until it prints, the
        mailing day before. ``"attachments"`` in the document are PDFs or photos that print behind a letter.
        ``"design": "handwritten"`` in the document prints a letter sent as text in handwriting, by First-Class within the
        U.S. on heavy ivory paper with a real stamp (``"classic"`` sets it in book type). The answer has the price.
        ``max_total_cents`` is the most it may cost. With ``"hold_on_warning": True`` a letter whose addresses we couldn't
        confirm, or with a blank such as [Your Name] left in, isn't mailed: the call raises ``held_on_warning`` and
        ``error.draft`` has the saved draft.
        """
        if request.get("send") and not idempotency_key:
            raise TypeError('create_mail with "send": True needs an idempotency_key, such as f"invoice-{id}-reminder", '
                            "so a retry never mails the letter twice.")
        body = dict(request)
        if found_via and body.get("found_via") is None:
            body["found_via"] = found_via
        return self._request("POST", "/v1/mail", body=body, query={"ref": ref} if ref else None,
                             headers={"Idempotency-Key": idempotency_key or new_idempotency_key()})

    def create_notice(self, request: Mapping[str, Any], *, idempotency_key: Optional[str] = None) -> dict[str, Any]:
        """Makes a free draft of a Florida Notice to Owner or California 20-day preliminary notice.

        With ``"send": True`` it pays from your prepaid balance and mails every copy. Reuse your own
        ``idempotency_key`` on retries. If we looked up the Florida owner, the call normally raises
        ``held_on_warning``. Read the notice with the id in ``error.draft`` before approving it.
        """
        if request.get("send") and not idempotency_key:
            raise TypeError('create_notice with "send": True needs an idempotency_key so a retry never mails the notice twice.')
        return self._request("POST", "/v1/notices", body=dict(request),
                             headers={"Idempotency-Key": idempotency_key or new_idempotency_key()})

    def get_notice(self, id: str) -> dict[str, Any]:
        """Reads the notice and where each copy is."""
        return self._request("GET", f"/v1/notices/{quote(id, safe='')}")

    def approve_notice(self, id: str, approval_hash: str) -> dict[str, Any]:
        """Pays for every copy together. Pass the draft's exact ``approval_hash``."""
        return self._request("POST", f"/v1/notices/{quote(id, safe='')}/approve", body={"approval_hash": approval_hash})

    def cancel_notice(self, id: str) -> dict[str, Any]:
        """Cancels a draft, or every paid copy until ``cancel_until``."""
        return self._request("POST", f"/v1/notices/{quote(id, safe='')}/cancel", body={})

    def get_mail(self, id_or_mail_url: str, *, token: Optional[str] = None) -> dict[str, Any]:
        """Reads a piece by its full private ``mail_url``, or by id with the key that made it."""
        mail_id, found = parse_mail_ref(id_or_mail_url)
        t = token or found
        return self._request("GET", f"/v1/mail/{quote(mail_id, safe='')}", query={"t": t} if t else None)

    def cancel(self, id_or_mail_url: str) -> dict[str, Any]:
        """Cancels a draft, or a letter that hasn't gone to print: until its ``cancel_until``. The money goes back."""
        mail_id, t = parse_mail_ref(id_or_mail_url)
        return self._request("POST", f"/v1/mail/{quote(mail_id, safe='')}/cancel", body={}, query={"t": t} if t else None)

    def bundle_approvals(self, approval_urls: list[str]) -> dict[str, Any]:
        """Puts up to 500 drafts on one checkout page, so one person pays for all of them once.

        Pass each draft's ``approval_url`` and send them the ``approval_url`` you get back.
        """
        return self._request("POST", "/v1/approvals/bundle", body={"approval_urls": list(approval_urls)})

    def approve_order(self, approval_url: str, total_cents: int, *, hold_on_warning: Optional[bool] = None) -> dict[str, Any]:
        """Mails every letter of an order and pays for all of them at once from your prepaid balance, with nobody clicking.

        Pass the ``approval_url`` and ``total_cents`` you got from ``bundle_approvals``. It needs the live key that made
        the drafts, with sending without approval turned on; with a test key nothing is mailed or charged. All letters are
        paid for, or none. The same order is never paid twice, so repeat the call if it got no answer. With
        ``hold_on_warning=True``, letters that need a look stop it (409 ``held_on_warning``), and the error's
        ``body["check_first"]`` names them; 409 ``still_checking`` means addresses are still being checked, so call it
        again after ``retry_after`` seconds. Without it, only an envelope that would show another street than the one
        you gave stops the order, and with ``hold_on_warning=False`` nothing does. Each paid piece's ``warning`` says
        what was doubtful.
        """
        body: dict[str, Any] = {"approval_url": approval_url, "total_cents": total_cents}
        if hold_on_warning is not None:
            body["hold_on_warning"] = hold_on_warning
        return self._request("POST", "/v1/approvals/bundle/approve", body=body)

    def list_mail(self, *, limit: Optional[int] = None, cursor: Optional[str] = None,
                  updated_since: Optional[Union[str, datetime]] = None, reference: Optional[str] = None,
                  created_since: Optional[Union[str, date]] = None, created_before: Optional[Union[str, date]] = None) -> dict[str, Any]:
        """The pieces made with your key, newest first. Pass ``next_cursor`` back as ``cursor`` until it is None.

        ``updated_since`` lists only pieces that changed after that time. A ``datetime`` needs a time zone.
        ``created_since`` and ``created_before`` list a stretch, such as a month: a ``date`` or ``"2027-01-01"`` starts at midnight UTC.
        ``reference`` lists only pieces with exactly that reference: your own invoice or matter number.
        """
        def when(name: str, value: Optional[Union[str, date]]) -> Optional[str]:
            if not isinstance(value, datetime):
                return value.isoformat() if isinstance(value, date) else value
            if value.tzinfo is None:
                raise TypeError(f"{name} needs a time zone, such as datetime.now(timezone.utc).")
            return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")

        query = {"limit": str(limit) if limit is not None else None, "cursor": cursor, "updated_since": when("updated_since", updated_since),
                 "created_since": when("created_since", created_since), "created_before": when("created_before", created_before),
                 "reference": reference}
        return self._request("GET", "/v1/mail", query={k: v for k, v in query.items() if v})

    def get_receipt(self, id_or_mail_url: str) -> bytes:
        """The USPS electronic return receipt as PDF bytes, for ``certified_err`` once ``state`` is ``receipt_ready``."""
        return self._file(id_or_mail_url, "receipt")

    def get_record(self, id_or_mail_url: str, *, for_customer: bool = False) -> bytes:
        """The mailing record as PDF bytes: the letter, both addresses, the payment, every USPS scan, and the receipt once there is one.

        ``for_customer`` leaves out the price, the payment, your reference and our name, so you can hand it to your own customer."""
        return self._file(id_or_mail_url, "record", {"for": "customer"} if for_customer else {})

    def get_preview(self, id_or_mail_url: str) -> bytes:
        """The piece as it will print, as PDF bytes. It is there as soon as the draft is."""
        return self._file(id_or_mail_url, "preview")

    def get_page_image(self, id_or_mail_url: str, page: int = 1) -> bytes:
        """One page of the piece as a PNG. Pages start at 1; 0 is the address sheet, when ``proof["pages"]`` has one."""
        return self._file(id_or_mail_url, f"pages/{int(page)}.png")

    def set_reference(self, id_or_mail_url: str, reference: Optional[str]) -> dict[str, Any]:
        """Sets your own reference on a piece, before or after it is paid. ``None`` clears it. It is never printed."""
        mail_id, t = parse_mail_ref(id_or_mail_url)
        return self._request("POST", f"/v1/mail/{quote(mail_id, safe='')}/reference", body={"reference": reference},
                             query={"t": t} if t else None)

    def create_sample_copy(self, id_or_mail_url: str) -> dict[str, Any]:
        """A First-Class draft of the same letter, addressed to its sender. It has its own price and approval."""
        mail_id, t = parse_mail_ref(id_or_mail_url)
        return self._request("POST", f"/v1/mail/{quote(mail_id, safe='')}/sample", query={"t": t} if t else None)

    def verify_address(self, address: Mapping[str, Any]) -> dict[str, Any]:
        """Checks a US address before you draft (it needs no name): deliverable, corrected, unconfirmed or undeliverable."""
        return self._request("POST", "/v1/addresses/verify", body={"address": dict(address)})

    def verify_addresses(self, addresses: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
        """Checks up to 300 addresses in one call, such as a spreadsheet's rows. ``results`` has an answer for each, in the same order."""
        return self._request("POST", "/v1/addresses/verify-list", body={"addresses": [dict(address) for address in addresses]})

    def approve(self, id_or_mail_url: str, approval_hash: str) -> dict[str, Any]:
        """Approves a draft with a key whose owner allowed that. Pass the draft's exact ``approval_hash``."""
        mail_id, t = parse_mail_ref(id_or_mail_url)
        return self._request("POST", f"/v1/mail/{quote(mail_id, safe='')}/approve", body={"approval_hash": approval_hash},
                             query={"t": t} if t else None)

    def get_balance(self) -> dict[str, Any]:
        """The key owner's prepaid balance. Needs a key."""
        return self._request("GET", "/v1/balance")

    def top_up(self, *, amount_cents: Optional[int] = None) -> dict[str, Any]:
        """``account_url``, the page where the key's owner signs in and adds funds. This call charges nothing."""
        return self._request("POST", "/v1/balance/top-up", body={} if amount_cents is None else {"amount_cents": amount_cents})

    def create_test_key(self) -> dict[str, Any]:
        """A free test key, without an account. Every call works with ``key`` and nothing is printed, mailed or charged.

        It can have one webhook, and stops working after 30 days without mail.
        """
        return self._request("POST", "/v1/test-keys")

    def simulate(self, id_or_mail_url: str, to: str) -> dict[str, Any]:
        """Moves an approved test piece to a step now, so your webhook gets each event within seconds.

        ``to`` is ``printed``, ``mailed``, ``in_transit``, ``delivered``, ``receipt_ready``, ``delivery_attempted``,
        ``refused``, ``unclaimed``, ``address_problem``, ``recipient_moved`` or ``returned``. First-Class and postcards end
        at ``mailed``; ``receipt_ready`` needs ``certified_err``. ``refused``, ``unclaimed`` or ``recipient_moved``, then
        ``returned``, rehearse a letter that comes back: ``delivery_problem`` on the piece says why. Real mail can't be moved.
        """
        mail_id, t = parse_mail_ref(id_or_mail_url)
        return self._request("POST", f"/v1/mail/{quote(mail_id, safe='')}/simulate", body={"to": to}, query={"t": t} if t else None)

    def create_webhook(self, url: str) -> dict[str, Any]:
        """Tells your server about each change. Store the ``secret`` you get back: ``verify_webhook`` needs it."""
        return self._request("POST", "/v1/webhooks", body={"url": url})

    def list_webhooks(self) -> list[dict[str, Any]]:
        """Your webhooks."""
        found: list[dict[str, Any]] = self._request("GET", "/v1/webhooks")["webhooks"]
        return found

    def delete_webhook(self, webhook_id: str) -> dict[str, Any]:
        """Stops a webhook and removes it."""
        return self._request("DELETE", f"/v1/webhooks/{quote(webhook_id, safe='')}")

    def test_webhook(self, webhook_id: str, type: Optional[str] = None) -> dict[str, Any]:
        """Sends a signed test event to your server now, and says what it answered: ``delivered`` and ``status_code``.

        ``type`` can be ``balance.low`` or ``balance.empty``, to try what your program does before its balance runs out."""
        return self._request("POST", f"/v1/webhooks/{quote(webhook_id, safe='')}/test", body={"type": type} if type else None)

    def list_webhook_deliveries(self, webhook_id: str) -> list[dict[str, Any]]:
        """What we sent lately, what your server answered, and when we try again."""
        found: list[dict[str, Any]] = self._request("GET", f"/v1/webhooks/{quote(webhook_id, safe='')}/deliveries")["deliveries"]
        return found

    def resume_webhook(self, webhook_id: str) -> dict[str, Any]:
        """Starts a paused webhook again and sends every event of the last 30 days that your server hasn't taken."""
        return self._request("POST", f"/v1/webhooks/{quote(webhook_id, safe='')}/resume")

    def rotate_webhook_secret(self, webhook_id: str) -> dict[str, Any]:
        """A new signing ``secret``, shown once. For 24 hours events carry a signature from the old one too."""
        return self._request("POST", f"/v1/webhooks/{quote(webhook_id, safe='')}/rotate")

    def _file(self, id_or_mail_url: str, path: str, more: Mapping[str, str] = {}) -> bytes:
        mail_id, t = parse_mail_ref(id_or_mail_url)
        data: bytes = self._call("GET", f"/v1/mail/{quote(mail_id, safe='')}/{path}", query={**({"t": t} if t else {}), **more} or None, raw=True)
        return data

    def _request(self, method: str, path: str, **sent: Any) -> dict[str, Any]:
        data: dict[str, Any] = self._call(method, path, **sent)
        return data

    def _call(self, method: str, path: str, *, body: Optional[Mapping[str, Any]] = None,
              query: Optional[Mapping[str, str]] = None, headers: Optional[Mapping[str, str]] = None,
              raw: bool = False) -> Any:
        url = self.base_url + path + (f"?{urlencode(query)}" if query else "")
        send = {"Accept": "application/pdf, application/json" if raw else "application/json", "User-Agent": self._user_agent, **(headers or {})}
        if body is not None:
            send["Content-Type"] = "application/json"
        if self._api_key:
            send["Authorization"] = f"Bearer {self._api_key}"
        request = Request(url, method=method, headers=send, data=None if body is None else json.dumps(body).encode())
        try:
            try:
                response = self._opener.open(request, timeout=self._timeout)
            except HTTPError as error:
                response = error
            with response:
                status, got, text = response.status, response.headers, response.read()
        except OSError as error:
            raise MailmanAPIError(f"Could not reach {self.base_url}: {error}", code="network_error", status=0,
                                  fix="Check the network connection and base URL, then retry with the same idempotency key.") from error
        if raw and 200 <= status < 300:
            return text
        try:
            data = json.loads(text) if text else None
        except ValueError:
            data = None
        if 200 <= status < 300 and isinstance(data, dict):
            return data
        detail = data.get("error") if isinstance(data, dict) else None
        if isinstance(detail, dict) and isinstance(detail.get("code"), str):
            wait = detail.get("retry_after")
            if wait is None and (got.get("retry-after") or "").isdigit():
                wait = int(got["retry-after"])
            raise MailmanAPIError(detail.get("message") or detail["code"], code=detail["code"], status=status, fix=detail.get("fix"),
                                  field=detail.get("field"), reason=detail.get("reason"), retry_after=wait,
                                  request_id=detail.get("request_id") or got.get("request-id"), draft=detail.get("draft"), body=data)
        raise MailmanAPIError(f"{method} {path} answered HTTP {status}{' with no JSON body' if 200 <= status < 300 else ''}.",
                              code="http_error", status=status, request_id=got.get("request-id"), body=text[:2000].decode("utf-8", "replace"),
                              fix="Retry once with the same idempotency key; if it fails again, contact support@mailmanapi.com with the request ID.")
