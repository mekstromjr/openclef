"""Every API error has one shape (openclef#105): `detail` is a string code,
and anything more sits beside it (see services/errors.py). Only request
validation errors keep FastAPI's list, and /health's 503 is a status
report, not an error code."""

from __future__ import annotations

import re
from pathlib import Path

import openclef

SOURCE = Path(openclef.__file__).parent


def test_no_error_detail_is_an_object():
    offenders = []
    for path in SOURCE.rglob("*.py"):
        text = path.read_text()
        for match in re.finditer(r"detail=\{", text):
            line = text.count("\n", 0, match.start()) + 1
            offenders.append(f"{path.relative_to(SOURCE)}:{line}")
    assert offenders == ["main.py:" + str(_health_line())]


def _health_line() -> int:
    text = (SOURCE / "main.py").read_text()
    start = text.index("async def health(")
    return text.count("\n", 0, text.index("detail={", start)) + 1


async def test_a_refusal_answers_with_its_code_and_extras(app_kit):
    from openclef.main import app
    from openclef.services.errors import Refused

    @app.get("/api/v1/__test_refused")
    async def refuse():
        raise Refused(409, "busy_now", headers={"Retry-After": "7"}, retry_after_seconds=7)

    try:
        r = await app_kit.client.get("/api/v1/__test_refused")
    finally:
        app.router.routes.pop()
    assert (r.status_code, r.json(), r.headers["Retry-After"]) == (
        409,
        {"detail": "busy_now", "retry_after_seconds": 7},
        "7",
    )
