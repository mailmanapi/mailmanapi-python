import json
import threading
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from mailmanapi import MailmanAPI, MailmanAPIError, parse_mail_ref


@pytest.fixture
def api(monkeypatch):
    """A local server that keeps each request and answers with the next prepared reply."""
    monkeypatch.delenv("MAILMANAPI_KEY", raising=False)
    monkeypatch.delenv("MAILMANAPI_BASE_URL", raising=False)
    seen, replies = [], []

    class Handler(BaseHTTPRequestHandler):
        def answer(self):
            size = int(self.headers.get("content-length") or 0)
            seen.append({"method": self.command, "path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()},
                         "body": json.loads(self.rfile.read(size)) if size else None})
            status, headers, body = replies.pop(0) if replies else (200, {}, {"ok": True})
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = do_DELETE = answer

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    server.seen, server.replies, server.url = seen, replies, f"http://127.0.0.1:{server.server_port}"
    yield server
    server.shutdown()
    server.server_close()


def test_create_mail_sends_the_api_body_and_a_fresh_key(api):
    client = MailmanAPI(base_url=api.url)
    client.create_mail({"product": "letter"}, found_via="my-app", ref="my-app")
    client.create_mail({"product": "letter", "found_via": "own"}, found_via="my-app")
    one, two = api.seen
    assert (one["method"], one["path"]) == ("POST", "/v1/mail?ref=my-app")
    assert one["body"] == {"product": "letter", "found_via": "my-app"}
    assert two["body"]["found_via"] == "own"
    assert len(one["headers"]["idempotency-key"]) >= 16
    assert one["headers"]["idempotency-key"] != two["headers"]["idempotency-key"]
    assert one["headers"]["user-agent"].startswith("mailman-sdk-python/")
    assert "authorization" not in one["headers"]


def test_send_needs_your_own_key_and_an_unsent_draft_comes_back(api):
    client = MailmanAPI("mm_test_x", base_url=api.url)
    with pytest.raises(TypeError, match="idempotency_key"):
        client.create_mail({"send": True})
    assert api.seen == []
    draft = {"id": "mp_abc", "approval_url": "https://x/l/mp_abc/approve?t=1", "approval_hash": "h", "total_cents": 1316}
    api.replies.append((409, {}, {"error": {"code": "over_max_total", "message": "It costs more.", "fix": "Raise it.", "draft": draft}}))
    with pytest.raises(MailmanAPIError) as caught:
        client.create_mail({"send": True, "max_total_cents": 100}, idempotency_key="invoice-1042-reminder")
    assert (caught.value.code, caught.value.status, caught.value.draft) == ("over_max_total", 409, draft)
    assert str(caught.value) == "It costs more. Raise it."
    assert api.seen[0]["headers"]["idempotency-key"] == "invoice-1042-reminder"
    assert api.seen[0]["headers"]["authorization"] == "Bearer mm_test_x"


def test_a_mail_url_carries_its_token(api):
    client = MailmanAPI(base_url=api.url)
    client.get_mail("https://mailmanapi.com/l/mp_abc234?t=tok%2B1")
    client.get_mail("mp_abc234")
    client.cancel("https://mailmanapi.com/l/mp_abc234?t=tok")
    client.approve("mp_abc234", "hash")
    assert [(r["method"], r["path"]) for r in api.seen] == [
        ("GET", "/v1/mail/mp_abc234?t=tok%2B1"), ("GET", "/v1/mail/mp_abc234"),
        ("POST", "/v1/mail/mp_abc234/cancel?t=tok"), ("POST", "/v1/mail/mp_abc234/approve")]
    assert api.seen[3]["body"] == {"approval_hash": "hash"}
    with pytest.raises(MailmanAPIError):
        parse_mail_ref("https://mailmanapi.com/prices")


def test_bundle_approvals_sends_every_link(api):
    api.replies.append((200, {}, {"approval_url": "https://mailmanapi.com/b?o=abc", "total_cents": 334, "pieces": []}))
    links = ["https://mailmanapi.com/l/mp_a?t=1", "https://mailmanapi.com/l/mp_b?t=2"]
    assert MailmanAPI(base_url=api.url).bundle_approvals(links)["approval_url"] == "https://mailmanapi.com/b?o=abc"
    assert (api.seen[0]["method"], api.seen[0]["path"], api.seen[0]["body"]) == (
        "POST", "/v1/approvals/bundle", {"approval_urls": links})


def test_approve_order_pays_for_the_order_it_was_given(api):
    api.replies += [(200, {}, {"approved": 2, "total_cents": 250, "balance_cents": 750, "pieces": []}),
                    (409, {}, {"error": {"code": "held_on_warning", "message": "Nothing was charged."},
                               "check_first": [{"id": "mp_a", "reference": "INV-1", "message": "No such street."}]})]
    client = MailmanAPI(base_url=api.url, api_key="mm_test_x")
    assert client.approve_order("https://mailmanapi.com/b?o=abc", 250)["balance_cents"] == 750
    assert (api.seen[0]["method"], api.seen[0]["path"], api.seen[0]["body"]) == (
        "POST", "/v1/approvals/bundle/approve", {"approval_url": "https://mailmanapi.com/b?o=abc", "total_cents": 250})
    with pytest.raises(MailmanAPIError) as held:
        client.approve_order("https://mailmanapi.com/b?o=abc", 250, hold_on_warning=True)
    assert held.value.body["check_first"][0]["reference"] == "INV-1"
    assert api.seen[1]["body"]["hold_on_warning"] is True


def test_failures_say_what_happened(api):
    client = MailmanAPI(base_url=api.url)
    api.replies += [(429, {"Retry-After": "30"}, {"error": {"code": "rate_limited", "message": "Too many."}}),
                    (502, {"request-id": "req_1"}, b"<html>bad gateway"), (200, {}, b"not json"),
                    (302, {"Location": "https://elsewhere.example.com/"}, b"")]
    with pytest.raises(MailmanAPIError) as limited:
        client.quote({})
    assert (limited.value.code, limited.value.retry_after) == ("rate_limited", 30)
    for status in (502, 200, 302):
        with pytest.raises(MailmanAPIError) as failed:
            client.quote({})
        assert (failed.value.code, failed.value.status) == ("http_error", status)
    with pytest.raises(MailmanAPIError) as gone:
        MailmanAPI(base_url="http://127.0.0.1:9", timeout=2).quote({})
    assert (gone.value.code, gone.value.status) == ("network_error", 0)


def test_the_key_comes_from_the_environment_and_stays_out_of_repr(api, monkeypatch):
    monkeypatch.setenv("MAILMANAPI_KEY", " mm_test_secret ")
    client = MailmanAPI(base_url=api.url)
    client.get_balance()
    assert api.seen[0]["headers"]["authorization"] == "Bearer mm_test_secret"
    assert "mm_test_secret" not in repr(client)


def test_list_receipt_and_address_check(api):
    client = MailmanAPI(base_url=api.url, api_key="mm_test_example")
    api.replies += [(200, {}, {"mail": [], "next_cursor": None}), (200, {"content-type": "application/pdf"}, b"%PDF-1.7 receipt"),
                    (200, {}, {"status": "deliverable"}), (200, {}, {"results": []}), (404, {}, {"error": {"code": "receipt_not_ready", "message": "Not yet."}})]
    assert client.list_mail(limit=5, reference="INV-1042", updated_since=datetime(2026, 12, 23, 5, tzinfo=timezone(timedelta(hours=-5))),
                            created_since=date(2026, 12, 1), created_before="2027-01-01")["mail"] == []
    assert client.get_receipt("mp_abcdefghijklmnopqrst") == b"%PDF-1.7 receipt"
    assert client.verify_address({"line1": "700 Poplar St"})["status"] == "deliverable"
    assert client.verify_addresses(row for row in [{"line1": "24 Beacon St", "line2": "", "zip": 2108}]) == {"results": []}
    with pytest.raises(MailmanAPIError) as failed:
        client.get_receipt("mp_abcdefghijklmnopqrst")
    assert failed.value.code == "receipt_not_ready"
    assert [r["path"] for r in api.seen[:3]] == ["/v1/mail?limit=5&updated_since=2026-12-23T10%3A00%3A00.000000Z&created_since=2026-12-01&created_before=2027-01-01&reference=INV-1042",
                                                 "/v1/mail/mp_abcdefghijklmnopqrst/receipt", "/v1/addresses/verify"]
    assert api.seen[2]["body"] == {"address": {"line1": "700 Poplar St"}}
    with pytest.raises(TypeError, match="time zone"):
        client.list_mail(updated_since=datetime(2026, 12, 23))


def test_a_test_key_a_move_and_a_webhook_reach_their_calls(api):
    client = MailmanAPI("mm_test_x", base_url=api.url)
    api.replies.extend([(201, {}, {"key": "mm_test_x"}), (200, {}, {"id": "x"}), (201, {}, {"id": "we_1"}),
                    (200, {}, {"webhooks": [{"id": "we_1"}]}), (200, {}, {"id": "we_1"})])
    client.create_test_key()
    client.simulate("mp_abcdefghijklmnopqrst", "delivered")
    client.create_webhook("https://example.com/hooks")
    assert client.list_webhooks() == [{"id": "we_1"}]
    client.delete_webhook("we_1")
    assert [(r["method"], r["path"], r["body"]) for r in api.seen] == [
        ("POST", "/v1/test-keys", None),
        ("POST", "/v1/mail/mp_abcdefghijklmnopqrst/simulate", {"to": "delivered"}),
        ("POST", "/v1/webhooks", {"url": "https://example.com/hooks"}),
        ("GET", "/v1/webhooks", None),
        ("DELETE", "/v1/webhooks/we_1", None),
    ]


def test_notices_need_a_stable_key_to_send_and_keep_the_token_in_the_job_id(api):
    client = MailmanAPI(api_key="mm_test_x", base_url=api.url)
    job_id = "job_" + "a" * 32 + "." + "b" * 41 + "_-"
    job = {"state": "FL", "site": "300 S Adams St, Tallahassee, FL 32301"}
    send = {**job, "send": True, "max_total_cents": 5000}
    with pytest.raises(TypeError):
        client.create_notice(send)
    assert not api.seen
    client.create_notice(job)
    client.create_notice(send, idempotency_key="job-1042")
    client.get_notice(job_id)
    client.approve_notice(job_id, "hash")
    client.cancel_notice(job_id)
    assert len(api.seen[0]["headers"]["idempotency-key"]) >= 16
    assert api.seen[1]["headers"]["idempotency-key"] == "job-1042"
    assert all(r["headers"]["authorization"] == "Bearer mm_test_x" for r in api.seen)
    assert [(r["method"], r["path"], r["body"]) for r in api.seen] == [
        ("POST", "/v1/notices", job),
        ("POST", "/v1/notices", send),
        ("GET", f"/v1/notices/{job_id}", None),
        ("POST", f"/v1/notices/{job_id}/approve", {"approval_hash": "hash"}),
        ("POST", f"/v1/notices/{job_id}/cancel", {}),
    ]
