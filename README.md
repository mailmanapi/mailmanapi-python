# MailmanAPI for Python

Mail a physical letter from Python or an AI agent: no signup, no account, no API key. How an agent does it, with a whole
example:
https://mailmanapi.com/guides/ai-agent-send-letter-no-account

The agent writes a prefilled URL with the letter and both addresses in it, or calls the API or MCP server and gets a payment
link back. A person checks the pages and pays by card at checkout, and [MailmanAPI](https://mailmanapi.com) prints the letter
and mails it by USPS.

One page is $1.49 by First-Class, $9.80 by USPS Certified Mail, $13.16 with the signed return receipt as USPS's PDF or $16.04
with the paper green card, postage included and no monthly fee. You can cancel for 30 minutes after paying. An agent that can only open web pages needs no POST
request: it [writes the link](#mail-one-letter-with-nothing-to-install). The whole job as an agent skill, in plain text:
https://raw.githubusercontent.com/mailmanapi/postal-mail-mcp/main/skills/send-postal-mail/SKILL.md

Building it into something? You or your AI agent can build the whole system and prove it with a test letter before anybody
signs up: the test key needs no account, no email address and no card. You need an account only for webhooks and for a
program that mails by itself from a prepaid balance. From 25 First-Class letters in one order, one page is $1.25.
[Test a letter](#test-a-letter-from-your-code-without-an-account), then see
[From Python](#from-python). It's `pip install mailmanapi-sdk` and `import mailmanapi`.

## Test a letter from your code, without an account

`pip install mailmanapi-sdk`, then run this as it is. It gets a free test key, sends one letter and takes it to delivered. You see the PDF we'd
print. Nothing is printed or charged.

```python
import uuid
from mailmanapi import MailmanAPI

key = MailmanAPI().create_test_key()["key"]  # free, no sign-up
mailman = MailmanAPI(api_key=key)

letter = mailman.create_mail({
    "product": "letter",
    "service": "first_class",
    "from": {"name": "Alder Bike Works", "line1": "300 S Adams St", "city": "Tallahassee", "state": "FL", "zip": "32301"},
    "to": {"name": "Nora Feld", "line1": "1600 Pennsylvania Ave NW", "city": "Washington", "state": "DC", "zip": "20500"},
    "document": {"text": "Dear Nora,\n\nYour bike is ready.\n\nAlder Bike Works"},
    "send": True,
}, idempotency_key=str(uuid.uuid4()))

done = mailman.simulate(letter["id"], "delivered")
print(done["state"], done["preview_url"])  # delivered, and the PDF we'd print
```

Your text goes in as it is, so there's no PDF or template to build. HTML, Word files and PDFs work too. Already wrote the code for
Lob's API? [It runs here after two changes](https://mailmanapi.com/guides/lob-code-without-lob-account).

## Mail one letter, with nothing to install

Open a link to the order form with the letter and both addresses already in it. ChatGPT, Claude or any other assistant can
write that link for you from this example:

```text
https://mailmanapi.com/send?ref=ai-link#to_name=R.%20Okafor&to_line1=700%20Poplar%20St&to_city=Macon&to_state=GA&to_zip=31201&from_name=Sam%20Rivera&from_line1=300%20S%20Adams%20St&from_city=Tallahassee&from_state=FL&from_zip=32301&letter=Dear%20R.%20Okafor%2C%0A%0AI%20moved%20out%20of%2012%20Elm%20Court%20on%20November%2030.%20Please%20return%20my%20%241%2C450%20deposit%20within%2014%20days.%0A%0ASincerely%2C%0ASam%20Rivera
```

The form asks how to send it. If the person already said so, add `service=first_class`, `service=certified` or
`service=certified_err` (Certified Mail with the return receipt) to the part after the `#`. Percent-encode every value. You
check the pages and pay there; nothing is mailed or charged before that. The form fills in when a person opens the link in a
browser. An assistant that opens it sees an empty form, because only a browser reads the part after the `#`.

## From Python

```sh
pip install mailmanapi-sdk
```

You install it as `mailmanapi-sdk` and import it as `mailmanapi`. The `mailman-api` package on PyPI is something else, and
none of this is related to GNU Mailman, the mailing-list software. With Certified Mail you can get the signed return receipt
back as USPS's PDF, or on the paper green card.

### Try it in a minute

`create_test_key()` answers with a free key, no account needed. Nothing it sends is printed or charged.

```python
from mailmanapi import MailmanAPI

mailman = MailmanAPI(api_key=MailmanAPI().create_test_key()["key"])

letter = mailman.create_mail({
    "product": "letter",
    "service": "certified_err",
    "to": {"name": "R. Okafor", "line1": "700 Poplar St", "city": "Macon", "state": "GA", "zip": "31201"},
    "from": {"name": "Sam Rivera", "line1": "300 S Adams St", "city": "Tallahassee", "state": "FL", "zip": "32301"},
    "document": {"text": "Dear R. Okafor, your lease ends on January 31, 2027."},
    "send": True,
}, idempotency_key="first-letter-0001")

done = mailman.simulate(letter["id"], "receipt_ready")  # every step at once, webhook events included
open("receipt.pdf", "wb").write(mailman.get_receipt(done["id"]))
```

### Who pays

Your program can mail by itself: with a live key and a prepaid balance, `"send": True` prints and mails a letter or postcard
in one call, up to a price you set, and nobody clicks anything. Repeat the call with the same `idempotency_key` and it
never mails twice. We remember the key for 2 years. Or your user pays: a draft is free and needs no account or key, and
its `approval_url` is a hosted checkout page with the print preview and the price. We mail it once they pay there. An AI with a
wallet of its own, such as Stripe's Link, can mail a letter and pay for it in one call to `POST /v1/pay`, without an account, or
pay for a draft at its `pay_url`: [how an AI pays](https://mailmanapi.com/llms.txt).

In between: your staff look at each letter in your own program, press Approve, and your balance pays. See
[the example](https://github.com/mailmanapi/mailmanapi-python/blob/main/docs/examples.md#let-your-staff-approve-letters-in-your-own-program).

## Get a payment link (no key, no account)

```python
from mailmanapi import MailmanAPI

mailman = MailmanAPI()

letter = mailman.create_mail({
    "product": "letter",
    "service": "certified_err",
    "to": {"name": "R. Okafor", "line1": "700 Poplar St",
           "city": "Macon", "state": "GA", "zip": "31201"},
    "from": {"name": "Sam Rivera", "line1": "300 S Adams St",
             "city": "Tallahassee", "state": "FL", "zip": "32301"},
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
        "hold_on_warning": True,  # a doubtful address, a blank left in or a repeat waits as a draft
    },
    idempotency_key=f"invoice-{invoice_id}-reminder",  # a retry never mails twice
)
```

If it can't be sent, `MailmanAPIError` says why. When the draft was made, `error.draft["approval_url"]` lets a person
still pay for it. You can cancel for 30 minutes with `mailman.cancel(letter["id"])`. A test key runs the same calls for
free, and nothing is mailed.

A First-Class letter has no tracking number. USPS still reports most of them as `in_transit` and `delivered`, worked out from the carrier's route, so it isn't proof, and don't wait for it. We can't promise word of one that comes back, and postcards end at `mailed`. When you need to know, send Certified. The recipient's name picks how a test ends: `Test Returned`, `Test Refused`, `Test Empty Balance` (your send is
refused, as with no money left) and [others](https://mailmanapi.com/developers#test-recipients).

For mail that goes out on a day, add `"send_date": "2027-01-20"`, up to 180 days ahead. It is paid when you send it, and you
can cancel until it prints, the mailing day before, and get everything back. `"document": {"text": ..., "attachments":
[{"pdf_base64": ...}]}` prints an invoice, a contract or a photo behind the letter. `"document":
{"docx_base64": ...}` mails a Word file as it looks in Word, with its letterhead, pictures and tables.
`"document": {"text": ..., "design": "handwritten"}` prints your text in handwriting; by First-Class
within the U.S. it goes on heavy ivory paper with a real stamp.
`"letterhead": {"name": ..., "phone": ..., "logo_url": ...}` puts your business's letterhead over it.

One person can pay for up to 500 letters at once: `mailman.bundle_approvals([d["approval_url"] for d in drafts])` returns
one hosted checkout page for all of them. From 25 letters of a kind in one order, each costs less. Nobody should have to click?
`mailman.approve_order(order["approval_url"], order["total_cents"])` pays for all of them from your balance.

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

## Good to know

- Requests and answers are plain dicts with the API's own field names. Money is always whole US cents.
- `MailmanAPIError` has `code`, `status`, `message`, `fix`, `field`, `retry_after` and `request_id`. Branch on `code`.
- `get_receipt(id)` is the signed return receipt as PDF bytes, once a `certified_err` letter's `state` is `receipt_ready`.
- `get_record(id)` is one PDF for your files: the letter, both addresses, the payment, every USPS scan and the receipt. `get_record(id, for_customer=True)` is a copy for your own customer, without the price or our name. `get_preview(id)` is the letter as it will print, and `get_page_image(id, 1)` one page of it as a PNG.
- Before your prepaid balance runs out, your live webhook gets `balance.low`, and `balance.empty` when a letter had to wait. `test_webhook(id, "balance.low")` sends you one now.
- `test_webhook(id)` sends your server a signed event now and says what it answered. `list_webhook_deliveries(id)` shows what was sent lately, `resume_webhook(id)` starts a paused one again, and `rotate_webhook_secret(id)` makes a new secret.
  USPS has no electronic return receipt for U.S. territories (such as Puerto Rico) and military addresses. Use `certified` there.
- `options={"duplex": True}` prints a First-Class or Certified letter on both sides of the paper. It never costs more.
- `list_mail(reference="INV-1042")` finds a letter by your own number, `list_mail(updated_since=...)` lists what changed since then, `list_mail(created_since="2027-01-01", created_before="2027-02-01")` lists a month, `verify_address(address)` checks an address first, and `verify_addresses(rows)` up to 300 in one call.
- Every call of the API has its own method: also `set_reference`, `create_sample_copy`, `list_webhooks`, `delete_webhook`, `quote`, `list_mail_types`, `get_balance`, `top_up` and `approve`.
- There is no daily or monthly limit on letters.
- `create_notice`, `get_notice`, `approve_notice` and `cancel_notice` work for a Florida
  [Notice to Owner](https://github.com/mailmanapi/mailmanapi-python/blob/main/docs/examples.md#send-a-florida-notice-to-owner-for-each-job)
  or a California 20-day preliminary notice.
- Worked examples by task: [docs/examples.md](https://github.com/mailmanapi/mailmanapi-python/blob/main/docs/examples.md).
- Python 3.9 or later. The only dependency is `certifi`.
- Everything else: [mailmanapi.com/developers](https://mailmanapi.com/developers) and
  [openapi.json](https://mailmanapi.com/openapi.json). Questions: support@mailmanapi.com.
