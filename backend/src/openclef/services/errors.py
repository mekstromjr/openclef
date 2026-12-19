"""Refusals a service raises for the router to answer with.

A service decides that a request can't go ahead (a piece is missing, a
setlist changed meanwhile) without knowing about HTTP. The app answers a
`Refused` exactly as it answers FastAPI's HTTPException: the status, and
`{"detail": code}` as the body (see main.py).
"""

from __future__ import annotations


class Refused(Exception):
    def __init__(self, status: int, code: str) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
