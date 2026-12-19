"""Every API route, as (METHOD, path) pairs, for tests that check each route
taking some id has been covered.

Read from the OpenAPI schema: since FastAPI 0.16x, `app.routes` holds an
included router as one wrapper entry instead of its routes. The schema
lists every route that isn't hidden from it, and the only hidden one is the
SPA fallback (main.py), which takes no ids.
"""

from openclef.main import app

_METHODS = {"get", "put", "post", "delete", "patch"}


def api_routes() -> set[tuple[str, str]]:
    return {
        (method.upper(), path)
        for path, operations in app.openapi()["paths"].items()
        for method in operations
        if method in _METHODS
    }
