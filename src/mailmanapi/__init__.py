"""Send real US letters, Certified Mail and postcards with MailmanAPI (https://mailmanapi.com/developers)."""

from ._client import DEFAULT_BASE_URL, MailmanAPI, new_idempotency_key, parse_mail_ref
from ._errors import MailmanAPIError
from ._version import __version__
from ._webhook import WebhookVerificationError, verify_webhook

__all__ = [
    "DEFAULT_BASE_URL",
    "MailmanAPI",
    "MailmanAPIError",
    "WebhookVerificationError",
    "__version__",
    "new_idempotency_key",
    "parse_mail_ref",
    "verify_webhook",
]
