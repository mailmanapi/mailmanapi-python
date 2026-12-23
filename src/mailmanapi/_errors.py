from __future__ import annotations

from typing import Any, Optional


class MailmanAPIError(Exception):
    """The API refused the request, or it never got an answer.

    ``code`` is stable and safe to branch on; ``fix`` says what to do about it. After a refused ``send``, ``draft`` has
    the ``id``, ``approval_url``, ``approval_hash`` and ``total_cents`` of the draft that was made, so a person can still
    check it and pay. ``reason`` names what was wrong with an address or a held letter, as
    ``{"code": ..., "fields": [...]}``.
    """

    def __init__(self, message: str, *, code: str, status: int, fix: Optional[str] = None, field: Optional[str] = None,
                 reason: Optional[dict[str, Any]] = None, retry_after: Optional[float] = None,
                 request_id: Optional[str] = None,
                 draft: Optional[dict[str, Any]] = None, body: Any = None) -> None:
        super().__init__(f"{message} {fix}" if fix else message)
        self.message = message
        self.code = code
        self.status = status
        self.fix = fix
        self.field = field
        self.reason = reason
        self.retry_after = retry_after
        self.request_id = request_id
        self.draft = draft
        self.body = body
