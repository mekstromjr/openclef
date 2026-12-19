"""What a test does when a service or tool it needs isn't there.

Locally it skips, so the suite still runs on a machine without Docker or
the PostgreSQL client tools. In CI (`CI` is set by GitLab and most other
runners) it fails instead: a skip there would let the pipeline go green
without the database, storage or backup tests ever running.
"""

import os

import pytest

IN_CI = bool(os.environ.get("CI"))


def unavailable(reason: str) -> None:
    """Skip the test, or fail it in CI. Never returns."""
    if IN_CI:
        pytest.fail(f"{reason} (CI must run every test)", pytrace=False)
    pytest.skip(reason)


def needs(present: bool, reason: str) -> pytest.MarkDecorator:
    """A marker for tests that need something on PATH: skipped locally when
    it's missing, run (and failing) in CI."""
    return pytest.mark.skipif(not present and not IN_CI, reason=reason)
