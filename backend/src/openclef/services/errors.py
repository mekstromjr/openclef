"""Refusals, and the one shape every API error has.

A service decides that a request can't go ahead (a piece is missing, a
setlist changed meanwhile) without knowing about HTTP. The app answers a
`Refused` with its status and `{"detail": code}`, the shape HTTPException
gives too, so `detail` is always a string code (openclef#105). Anything more
a client may use (`retry_after_seconds`, a `message` for people) goes next
to it at the top level. Request validation errors keep FastAPI's own list.
"""

from __future__ import annotations


class Refused(Exception):
    def __init__(
        self, status: int, code: str, *, headers: dict[str, str] | None = None, **extra: object
    ) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.headers = headers
        self.extra = extra

    def body(self) -> dict[str, object]:
        return {"detail": self.code, **self.extra}
