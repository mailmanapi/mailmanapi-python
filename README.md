# MailmanAPI for Python

Send real US letters, Certified Mail and postcards from Python. We print the letter, mail it by USPS and track it. With
Certified Mail you can get the signed return receipt back as a PDF. (Not related to GNU Mailman, the mailing-list software.)

The package is `mailmanapi-sdk` and you import it as `mailmanapi`. The `mailman-api` package on PyPI is something else.

```sh
pip install mailmanapi-sdk
```

Your program can mail by itself: with a live key and a prepaid balance, `"send": True` prints and mails a letter or postcard
in one call, up to a price you set, and nobody clicks anything. Repeat the call with the same `idempotency_key` and it
never mails twice. We remember the key for 2 years. Or your user pays: a draft is free and needs no account or key, and
its `approval_url` is a hosted checkout page where they check the letter and pay by card. A one-page letter is $1.67 with postage.

## Make a draft (no key needed)

```python
from mailmanapi import MailmanAPI

mailman = MailmanAPI()

letter = mailman.create_mail({
    "product": "letter",
    "service": "certified_err",
    "to": {"name": "R. Okafor", "line1": "700 Poplar St",
           "city": "Macon", "state": "GA", "zip": "31201"},
    "from": {"name": "Sam Rivera", "line1": "206 Washington St SW",
             "city": "Atlanta", "state": "GA", "zip": "30334"},
    "document": {"text": "Dear R. Okafor, ..."},
})

print(letter["total_cents"], letter["approval_url"])
```

A draft is free. Give `approval_url` to whoever is paying: they see every page and the price, and pay by card. Nothing is
mailed until then. Keep `letter["mail_url"]` to check on it later.

## Mail it with nobody clicking

Add funds to your [account](https://mailmanapi.com/account), create a live key, and turn on "Send without human approval"
with a monthly cap. Set the key as `MAILMANAPI_KEY`. The price comes out of your balance.

```python
letter = mailman.create_mail(
    {
        **request,
        "send": True,
        "max_total_cents": 1500,  # never pay more than this
        "hold_on_warning": True,  # a doubtful address or a blank left in waits as a draft
    },
    idempotency_key=f"invoice-{invoice_id}-reminder",  # a retry never mails twice
)
```

If it can't be sent, `MailmanAPIError` says why. When the draft was made, `error.draft["approval_url"]` lets a person
still pay for it. You can cancel for 30 minutes with `mailman.cancel(letter["id"])`. A test key runs the same calls for
free, and nothing is mailed.

One person can pay for up to 100 letters at once: `mailman.bundle_approvals([d["approval_url"] for d in drafts])` returns
one hosted checkout page for all of them.

## Follow it

```python
piece = mailman.get_mail(letter["mail_url"])
print(piece["state"], piece["tracking_number"])
```

Or have your server told. Call `mailman.create_webhook(url)` once, or add its address under
[Webhooks](https://mailmanapi.com/account/webhooks) in your account, and check each request with the `secret` you get:

```python
from mailmanapi import WebhookVerificationError, verify_webhook

@app.post("/hooks/mail")
def mail_hook():
    try:
        event = verify_webhook(request.get_data(), request.headers, WEBHOOK_SECRET)
    except WebhookVerificationError as error:
        print(error)
        return "", 400
    if event["type"] == "mail.receipt_ready":
        save_receipt(event["data"]["id"])
    return "", 204
```

It needs the raw body: `request.get_data()` in Flask, `request.body` in Django, `await request.body()` in FastAPI. The
same event can come twice, so skip an `event["id"]` you have already handled.

## Try the whole trip in a minute

`create_test_key()` answers with a free key, no account needed. Nothing it sends is printed or charged.

```python
from mailmanapi import MailmanAPI

mailman = MailmanAPI(api_key=MailmanAPI().create_test_key()["key"])

letter = mailman.create_mail({
    "product": "letter",
    "service": "certified_err",
    "to": {"name": "R. Okafor", "line1": "700 Poplar St", "city": "Macon", "state": "GA", "zip": "31201"},
    "from": {"name": "Sam Rivera", "line1": "206 Washington St SW", "city": "Atlanta", "state": "GA", "zip": "30334"},
    "document": {"text": "Dear R. Okafor, your lease ends on January 31, 2027."},
    "send": True,
}, idempotency_key="first-letter-0001")

done = mailman.simulate(letter["id"], "receipt_ready")  # every step at once, webhook events included
open("receipt.pdf", "wb").write(mailman.get_receipt(done["id"]))
```

## Good to know

- Requests and answers are plain dicts with the API's own field names. Money is always whole US cents.
- `MailmanAPIError` has `code`, `status`, `message`, `fix`, `field`, `retry_after` and `request_id`. Branch on `code`.
- `get_receipt(id)` is the signed return receipt as PDF bytes, once a `certified_err` letter's `state` is `receipt_ready`.
  USPS has no electronic return receipt for U.S. territories (such as Puerto Rico) and military addresses. Use `certified` there.
- `list_mail(updated_since=...)` lists what changed since then, and `verify_address(address)` checks an address first.
- `list_webhooks`, `delete_webhook`, `quote`, `list_mail_types`, `get_balance` and `approve` cover the rest.
- There is no daily or monthly limit on letters.
- Worked examples by task: [docs/examples.md](https://github.com/mailmanapi/mailmanapi-python/blob/main/docs/examples.md).
- Python 3.9 or later. The only dependency is `certifi`.
- Everything else: [mailmanapi.com/developers](https://mailmanapi.com/developers) and
  [openapi.json](https://mailmanapi.com/openapi.json). Questions: support@mailmanapi.com.
