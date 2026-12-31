# MailmanAPI examples for Python

Print and mail real US letters from an app: USPS Certified Mail with a return receipt, First-Class letters and postcards.
Every example here runs with a free test key (`curl -X POST https://mailmanapi.com/v1/test-keys`, no account needed),
which does the whole trip on a simulated print partner. Nothing is printed, mailed or charged until you use a live key,
or someone opens an `approval_url` and pays.

```sh
pip install mailmanapi-sdk
```

The later examples share these:

```python
from pathlib import Path

from mailmanapi import MailmanAPI, MailmanAPIError, WebhookVerificationError, verify_webhook

mailman = MailmanAPI()  # reads MAILMANAPI_KEY if it is set

sender = {"name": "Sam Rivera", "line1": "300 S Adams St", "city": "Tallahassee", "state": "FL", "zip": "32301"}
to = {"name": "R. Okafor", "line1": "700 Poplar St", "city": "Macon", "state": "GA", "zip": "31201"}
```

## Mail an overdue invoice reminder automatically

Your app pays, and nobody clicks anything. Add funds at [mailmanapi.com/account](https://mailmanapi.com/account), create
a live key, and turn on "Send without human approval" with a monthly cap. The price comes out of your balance.

```python
def mail_reminder(invoice):
    return mailman.create_mail(
        {
            "product": "letter",
            "service": "first_class",
            "from": sender,
            "to": invoice["address"],
            "document": {
                "text": f"Dear {invoice['customer']},\n\nInvoice {invoice['number']} for {invoice['total']} was due on "
                        f"{invoice['due']}. Please send payment, or call us if you have already paid.\n\nSam Rivera"
            },
            "reference": invoice["number"],  # comes back with the letter and in webhooks, and is never printed
            "send": True,
            "max_total_cents": 300,          # refuse to pay more than $3.00
            "hold_on_warning": True,         # a doubtful address, a blank left in or a repeat waits as a draft
        },
        idempotency_key=f"invoice-{invoice['number']}-reminder",  # a retry never mails it twice
    )


reminder = mail_reminder({"number": "INV-1042", "customer": "R. Okafor", "address": to,
                          "total": "$480.00", "due": "November 20, 2026"})
print(reminder["id"], reminder["state"], reminder["total_cents"])
```

Save `reminder["id"]` on the invoice. You can cancel until `reminder["cancel_until"]`, 30 minutes after it was sent.

## Mail invoices that go out on a date

A billing job can make its letters on any day, and each one goes to USPS on its `send_date`. The invoice prints behind the
letter. Run the job twice and nothing mails twice: the same key gives you the letter it already made, also when the PDF was
built again.

```python
import base64
from datetime import date, timedelta


def mail_invoice(invoice):
    return mailman.create_mail(
        {
            "product": "letter",
            "service": "first_class",
            "from": sender,
            "to": invoice["customer_address"],
            "document": {
                "text": f"Dear {invoice['customer_name']},\n\nYour invoice {invoice['number']} is behind this page.\n\nSam Rivera",
                "attachments": [{"pdf_base64": base64.b64encode(invoice["pdf"]).decode()}],  # or pdf_url. Up to 10, photos too
            },
            "reference": invoice["number"],
            "send": True,
            "send_date": invoice["mail_on"],  # the day USPS gets it, up to 180 days ahead
            "max_total_cents": 500,
            "hold_on_warning": True,
        },
        idempotency_key=f"invoice-{invoice['number']}",
    )


dated = mail_invoice({
    "number": "INV-1043", "customer_name": "R. Okafor", "customer_address": to, "pdf": Path("letter.pdf").read_bytes(),
    "mail_on": (date.today() + timedelta(days=21)).isoformat(),
})
print(dated["status"]["person"])  # It goes to USPS on Wed, Jan 20. You can cancel until Jan 19, 9:00 AM Eastern.

mailman.cancel(dated["id"])  # until then, everything goes back to your balance

january = mailman.list_mail(created_since="2027-01-01", created_before="2027-02-01", limit=100)
```

The price comes out of your balance when you send it. Sundays and postal holidays move to the next mailing day.

## Let your staff approve letters in your own program

Leave `send` out and you get a draft: every page as a PDF, the price, and a word about the address if it's doubtful. Show them
that. When they press Approve, call `approve` with the draft's `approval_hash`, and the letter is paid from your balance. The
hash covers the pages and the price, so what they saw is what we mail. A live key needs "My program" under "Who approves each
letter?" for this. A test key does it as it is.

```python
draft = mailman.create_mail({
    "product": "letter",
    "service": "certified_err",
    "from": sender,
    "to": to,
    "document": {"text": "Rent for unit 12 is past due..."},
    "reference": "unit-12",
}, idempotency_key="notice-unit-12-january")

pdf = mailman.get_preview(draft["id"])       # show them the pages
print(draft["total_cents"])                  # and the price
if "address_warning" in draft:               # and what's doubtful
    print(draft["address_warning"]["message"])

letter = mailman.approve(draft["id"], draft["approval_hash"])  # they pressed Approve
print(letter["state"], letter["cancel_until"])                 # paid, and until when it can be stopped

mailman.cancel(letter["id"])                 # they changed their mind within 30 minutes
```

For your customer, `mailman.get_record(letter["id"], for_customer=True)` is the proof as one PDF, without the price and
without our name.

## Let each user pay for their own letter

This needs no payment code. Make a draft on your server and send the user to `approval_url`, a hosted checkout page. They see
every page and the price, pay by card there, and we mail it. With a live key, which is free and needs no balance, your webhook
hears when they pay. It works without a key too.

```python
draft = mailman.create_mail({
    "product": "letter",
    "service": "certified",
    "from": sender,
    "to": to,
    "document": {"text": "Dear R. Okafor,\n\nPlease return my security deposit.\n\nSam Rivera"},
    "reference": "deposit-1042",                           # your own ID for it
    "return_url": "https://app.example.com/letters/1042",  # the page's "Back to app.example.com" button
})

print(draft["approval_url"])  # redirect the user here
print(draft["mail_url"])      # keep this to read the letter's status later
```

`mail_url` is private and works without a key: `mailman.get_mail(draft["mail_url"])`.

They can edit the letter before they pay. The new version keeps your `reference` and your webhooks: `mail.replaced` comes for
the letter you made, with the new ID in `data["replaced_by"]`. Send `"allow_edits": False` to keep the letter as your app
wrote it.

## Let one person pay for many letters at once

Make a draft for each letter, then put up to 500 of them on one hosted checkout page. One card payment covers them all.

```python
drafts = [
    mailman.create_mail({
        "product": "letter",
        "service": "first_class",
        "from": sender,
        "to": customer["address"],
        "document": {"text": customer["letter"]},
    })
    for customer in customers
]

order = mailman.bundle_approvals([d["approval_url"] for d in drafts])
print(order["approval_url"])  # one page: they check every letter and pay once
print(order["total_cents"])
```

## Send USPS Certified Mail with a return receipt

`certified_err` is Certified Mail with an electronic return receipt: a tracking number, and a PDF of the signature once
USPS has it.
USPS has no electronic return receipt for U.S. territories (such as Puerto Rico) and military addresses. Use `certified` there.

```python
notice = mailman.create_mail(
    {
        "product": "letter",
        "service": "certified_err",
        "from": sender,
        "to": to,
        "document": {"text": "Dear R. Okafor,\n\nThis is formal notice under section 12 of the lease.\n\nSam Rivera"},
        "reference": "Unit 4B notice",
        "send": True,
        "max_total_cents": 1500,
        "hold_on_warning": True,
    },
    idempotency_key="notice-unit-4b-2026-12",
)

now = mailman.get_mail(notice["id"])
print(now["state"], now["tracking_number"])  # the number is there once the letter has gone to print
```

## Send a Florida Notice to Owner for each job

Leave out `owner_name` and `owner_address` and we'll look up the owner by the job's address.
When we find one, `held_on_warning` means nothing went out. The error's draft has the id and price.
Read the notice to check the owner and any other warnings before you approve it.
`owner_needed` means nothing was made: we found no owner, or the property is public and the job needs another notice. The
message says which.

```python
def send_notice(job):
    try:
        return mailman.create_notice({
            "state": "FL", "first_day": job["first_day"], "site": job["site"],
            "hired_by": "contractor", "hired_by_name": job["customer"],
            "work": "Lumber and building materials", "reference": job["number"],
            "company_name": "Example Supply Co", "signer": "Maria Example",
            "company_address": "300 S Adams St, Tallahassee, FL 32301",
            "send": True, "max_total_cents": 5000,
        }, idempotency_key=f"nto-{job['number']}")
    except MailmanAPIError as error:
        if error.code != "held_on_warning" or not error.draft:
            raise
        draft = error.draft
        notice = mailman.get_notice(draft["id"])
        print(notice["site"], notice["owner"], notice["warnings"], draft["total_cents"])
        if input("Mail every copy? Type yes to approve: ") == "yes":
            return mailman.approve_notice(draft["id"], draft["approval_hash"])
        return notice
```

## Save the signed return receipt as a PDF

```python
def save_receipt(mail_id):
    if mailman.get_mail(mail_id)["state"] != "receipt_ready":
        return False  # not signed for yet, or the receipt isn't in
    Path(f"{mail_id}-receipt.pdf").write_bytes(mailman.get_receipt(mail_id))
    return True


save_receipt(notice["id"])
```

If the letter was refused or nobody picked it up, there is no receipt. `delivery_problem` says which it was, and `state` becomes
`returned` when USPS sends it back.

## Get a webhook when a letter is delivered

Add your server's address under [Webhooks](https://mailmanapi.com/account/webhooks) and keep the signing secret it shows
once. `verify_webhook` needs the raw body: `request.get_data()` in Flask, `request.body` in Django, or
`await request.body()` in FastAPI.

```python
import os

from flask import Flask, request

app = Flask(__name__)


@app.post("/hooks/mail")
def mail_hook():
    try:
        event = verify_webhook(request.get_data(), request.headers, os.environ["WEBHOOK_SECRET"])
    except WebhookVerificationError as error:
        print(error)
        return "", 400
    letter = event["data"]
    if event["type"] == "mail.delivered":
        print(letter["reference"], "was delivered", letter["tracking_number"])
    elif event["type"] == "mail.returned":
        print(letter["reference"], "came back")
    elif event["type"] == "mail.receipt_ready":
        save_receipt(letter["id"])
    return "", 204
```

The same event can arrive twice, so skip an `event["id"]` you have already handled.

Events: `mail.paid`, `mail.submitted`, `mail.printed`, `mail.mailed`, `mail.in_transit`, `mail.delivered`,
`mail.receipt_ready`, `mail.returned`, `mail.canceled`, `mail.replaced`, `mail.failed`, `mail.refunded`, `mail.delivery_attempted`,
`mail.refused`, `mail.unclaimed` and `mail.address_problem`. In those and in `mail.returned`,
`data["delivery_problem"]["code"]` says why: `refused`, `unclaimed`, `recipient_moved` or `address_problem`.

## Send a test event to your webhook

No letter needed: your server gets one signed event now, and you see what it answered.

```python
webhook = mailman.create_webhook("https://example.com/hooks/mail")  # webhook["secret"] is shown once
test = mailman.test_webhook(webhook["id"])
print(test["delivered"], test["status_code"])  # True 200

mailman.test_webhook(webhook["id"], "balance.low")  # what your program does before the balance runs out
```

## Check on letters from a scheduled job

If you can't take webhooks, ask for what changed since your last run.

```python
from datetime import datetime, timedelta, timezone


def changed_since(last_run):
    cursor = None
    while True:
        page = mailman.list_mail(updated_since=last_run, limit=100, cursor=cursor)
        yield from page["mail"]
        cursor = page["next_cursor"]
        if not cursor:
            return


for letter in changed_since(datetime.now(timezone.utc) - timedelta(hours=1)):
    print(letter.get("reference"), letter["state"], letter["tracking_number"])
```

## Mail a letter from your own HTML

Render your template (Jinja, Django) to one string. Put the CSS in a `<style>` tag and pictures in as `data:` addresses.
Nothing loads from outside and scripts don't run. It prints on US Letter with 1-inch margins unless your CSS sets
others. The addresses print on their own page, so leave no space for them.

Nobody signs a letter we print by hand. If it needs a signature, put a picture of it in your HTML or PDF, or type the name under the closing.

```python
html = """<!doctype html><html><head><style>
  body { font: 12pt Arial, sans-serif } td { padding: 4pt 12pt 4pt 0 }
</style></head><body>
  <h1>Statement</h1>
  <table><tr><td>Invoice INV-1042</td><td>$480.00</td></tr></table>
</body></html>"""

statement = mailman.create_mail({"product": "letter", "service": "first_class", "from": sender, "to": to,
                                 "document": {"html": html}})
print(statement["pages"], statement["total_cents"], statement["approval_url"])
```

## Mail a PDF

Portrait US Letter, up to 10 MB. Use `pdf_url` instead when the file already has a public https link.
A share link from Google Docs, Google Drive or Dropbox works too, if anyone with the link can open it.

```python
import base64

pdf = base64.b64encode(Path("letter.pdf").read_bytes()).decode()
from_pdf = mailman.create_mail({"product": "letter", "service": "certified", "from": sender, "to": to,
                                "document": {"pdf_base64": pdf}})
print(from_pdf["pages"], from_pdf["approval_url"])
```

## Mail this month's letters from your balance, with nobody clicking

Each letter says something different, and all of them go out as one order: from 25 letters, one page is $1.25 instead of $1.49.
With a test key this runs free and nothing is mailed. For real letters it needs your live key with "Send without human
approval" turned on, a monthly cap and enough balance. `rows` come from your own system.

```python
from mailmanapi import MailmanAPIError

drafts, not_mailed = [], []
for row in rows:
    try:
        drafts.append(mailman.create_mail({
            "product": "letter", "service": "first_class", "from": sender, "to": row["to"],
            "document": {"text": row["letter"]}, "reference": row["id"],
        }, idempotency_key=f"january-{row['id']}"))  # run it again after a crash: no letter is made or paid for twice
    except MailmanAPIError as error:
        not_mailed.append((row["id"], error.message))  # an address USPS can't deliver to, for example

order = mailman.bundle_approvals([d["mail_url"] for d in drafts])  # up to 500 letters
mailed = mailman.approve_order(order["approval_url"], order["total_cents"])
print(mailed["approved"], mailed["total_cents"], mailed["order_url"], not_mailed)
```

`mailed["pieces"]` gives each letter's `warning`, such as an address USPS doesn't list, and you have 30 minutes to cancel that
letter. Pass `hold_on_warning=True` to `approve_order` if doubtful letters should stop the order instead. Then nothing is
paid, and `error.body["check_first"]` names each letter and says why: bundle the others and approve that order. With
`error.code == "still_checking"` nothing is wrong. We are still checking addresses, so call it again after a minute.

## Mail the same PDF to everyone on a list

One finished PDF, a list of names and addresses, one payment for up to 500 letters. A one-page letter is $1.49, or
$1.25 each from 25 letters, with no minimum. `list.csv` has the columns id, name, street, city, state and zip.

```python
import base64, csv

notice = base64.b64encode(Path("notice.pdf").read_bytes()).decode()
letters = [
    mailman.create_mail({
        "product": "letter", "service": "first_class", "from": sender,
        "to": {"name": row["name"], "line1": row["street"], "city": row["city"], "state": row["state"], "zip": row["zip"]},
        "document": {"pdf_base64": notice},
    }, idempotency_key=f"february-notice-{row['id']}")
    for row in csv.DictReader(open("list.csv", newline=""))
]
everyone = mailman.bundle_approvals([letter["approval_url"] for letter in letters])
print(everyone["approval_url"], everyone["total_cents"])  # one page to check every letter and pay once
```

No code? Do the same in the browser: [mailmanapi.com/letters/list](https://mailmanapi.com/letters/list).

## Send a postcard

The front is a PNG, a JPEG or a one-page PDF. Sizes are `4x6`, `6x9` and `6x11`.

```python
front = base64.b64encode(Path("front.png").read_bytes()).decode()
card = mailman.create_mail({
    "product": "postcard", "service": "first_class", "options": {"size": "4x6"}, "from": sender, "to": to,
    "document": {"front": {"pdf_base64": front}, "back": {"text": "We moved! Come see the new shop."}},
})
print(card["total_cents"], card["approval_url"])
```

## Show the price before sending

A quote stores nothing and needs no key.

```python
quote = mailman.quote({"product": "letter", "service": "certified_err", "pages": 2})
print(quote["total_cents"], quote["line_items"])
```

## Check an address first

A draft runs the same check, so this is for a form where you want to tell the user right away.

```python
check = mailman.verify_address(to)
if check["status"] == "undeliverable":
    print(check["message"])  # it can't be mailed
elif check["status"] == "corrected":
    print(check["address"])  # use this one
```

### A whole spreadsheet

One call checks up to 300 rows, and each row gets its own answer. An empty `line2`, a state in small letters and a ZIP Code
that lost its first zero in Excel are fine, and other columns are left out.

```python
import csv

with open("tenants.csv", newline="", encoding="utf-8-sig") as file:  # columns: name, line1, line2, city, state, zip
    rows = list(csv.DictReader(file))

checked = mailman.verify_addresses(rows)
print(checked["counts"])
for row, result in zip(rows, checked["results"]):
    if result["status"] in ("unconfirmed", "undeliverable", "unchecked"):
        print(row["name"], "-", result["message"])
```

## How many letters can I mail?

As many as you want. There is no daily or monthly limit on letters, and no minimum. The only cap on spending is the
monthly one you set on your own live key. One person can pay for up to 500 letters at once with `bundle_approvals`.

If your server makes the drafts for many users, set a live key. It's free, and a draft needs no balance.

## Handle errors and retries

Every error has a `code` to branch on and a `fix` that says what to change. After a timeout or a 5xx, call again with the
same `idempotency_key` and body: you get the same letter, never a second one. A key is remembered for 2 years, not just 24 hours.

```python
try:
    mailman.create_mail({"product": "letter", "service": "first_class", "from": sender,
                         "to": {**to, "name": "Test Address Refused"}, "document": {"text": "Hello"}})
except MailmanAPIError as error:
    if error.code == "address_undeliverable":
        print("Ask for a better address:", error)
    elif error.code == "rate_limited":
        print("Try again in", error.retry_after, "seconds")
    else:
        print(error.code, error.fix, error.draft)  # with "send": True, a person can still pay at the draft's approval_url
```

## Cancel a letter

Free for a draft, and for 30 minutes after a letter is paid for. After that it has gone to print.

```python
canceled = mailman.cancel(reminder["id"])
print(canceled["state"])  # canceled
```

## Test without mailing anything

Use a test key, and pick what happens by the recipient's name:

| Recipient name | What happens |
| --- | --- |
| Test Delivered | Printed, mailed, in transit, delivered, then the receipt for `certified_err` |
| Test Refused | The recipient refuses it, and it comes back (Certified and Priority) |
| Test Unclaimed | USPS leaves a notice, nobody picks it up, and it comes back (Certified) |
| Test Returned | The recipient has moved, and it comes back (Certified and Priority) |
| Test Undeliverable | A draft with `address_warning`: the street could not be found. Sent anyway, Certified and Priority come back as `returned` |
| Test Address Refused | The address is refused, so there is no draft |
| Test Print Failure | The print partner rejects it |
| Test Empty Balance | Your send is refused with `insufficient_balance`, as with no money left. The draft is saved |

The 30-minute cancel window applies in test mode too. After it, a Certified letter with a return receipt takes about 25
minutes to reach `receipt_ready`, and your test webhook hears each step. To skip the wait, `mailman.simulate(id, "receipt_ready")`
takes the piece through every step now. A First-Class test letter stops at `mailed` until you move it on.

Practise a letter that comes back, too. `certified` is the body of any Certified letter:

```python
letter = mailman.create_mail({**certified, "send": True}, idempotency_key="refused-1")
mailman.simulate(letter["id"], "refused")          # your webhook gets mail.refused
back = mailman.simulate(letter["id"], "returned")  # and mail.returned
print(back["delivery_problem"]["code"])            # refused
```

`unclaimed`, `address_problem` and `delivery_attempted` work the same way.
