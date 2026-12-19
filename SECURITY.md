# Security

## Reporting a vulnerability

Please report security problems privately, not in a public issue. Use
GitHub's **Report a vulnerability** button under this repository's
[Security tab](https://github.com/mekstromjr/openclef/security). Only the
maintainer sees the report.

Say what you found, how to reproduce it, and which version you ran (the
version is shown at `/api/v1/version`). A fix ships as a new release,
and the report is credited in the changelog if you'd like.

## Supported versions

Only the latest release gets security fixes. OpenClef migrates its own
database on start, so updating is the way to get a fix.

## What OpenClef assumes

OpenClef is built for a household or a small group on a private network.
It expects to run behind a reverse proxy that terminates TLS, with
`OPENCLEF_SECRET_KEY` and `OPENCLEF_PEPPER` set (it refuses to start
without them outside `dev`). Every signed-in member can open every piece in
the shared library, by design. Reports about that model itself are welcome
as ideas, but they aren't vulnerabilities.
