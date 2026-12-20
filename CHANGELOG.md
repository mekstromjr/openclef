# Changelog

Every release of OpenClef, newest first. Each entry is a merge request
into `main`; the numbers refer to the project's own tracker. Versions
follow semantic versioning; before 1.0, a minor release may change things
that worked before.

## v0.48.1 (2026-12-19)

- Viewer: an accidental page zoom no longer traps you (!90)

## v0.48.0 (2026-12-19)

- Review batch 7: formatters, linters, CHANGELOG, SECURITY.md (!86)
- API: one error shape, no storage keys in part responses (!87)
- Viewer: render pipeline, standby pool and compositing out of PdfViewer (!88)

## v0.47.0 (2026-12-19)

- Review batch 5: comment, dead-code and docs sweep (!81)
- Review batch 6 (1/4): schemas package, shared router helpers (!82)
- Review batch 6 (2/4): router logic into services (!83)
- Review batch 6 (3/4): lib/api split, Modal component (!84)
- Review batch 6 (4/4): PdfViewer split (!85)

## v0.46.0 (2026-12-19)

- chore(backend): FastAPI 0.168 with Starlette 1.11, Pillow 13, pytest 9 (!80)

## v0.45.1 (2026-12-19)

- chore: locked installs, non-root image, CI that fails instead of skipping (!79)

## v0.45.0 (2026-12-19)

- fix(frontend): service worker updates, sign-in, upload dialog, keyboard menus (!78)

## v0.44.0 (2026-12-18)

- fix: backend correctness from the 2026-12-18 review (!77)

## v0.43.2 (2026-12-18)

- fix(auth): revoked sessions, last admin, login timing, dev signing key (!76)

## v0.43.1 (2026-12-18)

- docs: refresh the README, architecture and development notes (#96) (!74)
- fix(static): keep frontend file paths inside the build directory (!75)

## v0.43.0 (2026-12-18)

- feat: MIDI playback, voices, A-B loop and viewer Tracks tab (#95, part 2) (!73)

## v0.42.0 (2026-12-18)

- feat: practice tracks on pieces and parts (#95, part 1) (!72)

## v0.41.0 (2026-12-17)

- Recently deleted for parts and setlists, with Undo (!71)

## v0.40.0 (2026-12-16)

- Download backups, restore into an empty install, refuse a newer database (#45) (!70)

## v0.39.0 (2026-12-09)

- Background MusicBrainz lookups after multi-file uploads (#42) (!69)

## v0.38.0 (2026-12-09)

- Piece details from MusicBrainz (#42) (!68)

## v0.37.0 (2026-12-06)

- feat: recoverable deletes and automatic backups (#45) (!67)

## v0.36.0 (2026-12-06)

- feat(frontend): phone layout for browsing the library (#44) (!66)

## v0.35.0 (2026-12-05)

- feat(viewer): don't draw ahead pieces left at full size (#91) (!65)

## v0.34.0 (2026-12-05)

- feat: page flow switch, Pages in the viewer menu, pieces opened ahead in the player (!64)

## v0.33.0 (2026-12-05)

- fix: viewing copies of oversized scans for iPad and iPhone (!63)

## v0.32.0 (2026-12-05)

- Page flows: a personal play order (!62)

## v0.31.1 (2026-12-05)

- Scanned scores render: serve pdf.js decoders (!61)

## v0.31.0 (2026-12-05)

- One shared library; setlists personal and shareable (!60)

## v0.30.0 (2026-12-05)

- Shared setlists take anyone's pieces; Request access (!59)

## v0.29.0 (2026-12-05)

- Admins get no access to others' music; no iOS zoom on fields (!58)

## v0.28.0 (2026-12-05)

- Only the owner edits a piece; Can edit for setlists (!57)

## v0.27.0 (2026-12-05)

- Share button and dialog, pieces shared with people, share requests (!56)

## v0.26.1 (2026-12-05)

- Bell panel fits on phones (!55)

## v0.26.0 (2026-12-05)

- Notifications bell (!54)

## v0.25.0 (2026-12-05)

- Metronome, tuner and pitch pipe (!53)

## v0.24.0 (2026-12-05)

- Filter panel: folding sections, chips, Show all, Find a filter (!51)

## v0.23.0 (2026-12-05)

- Tags on pieces (!50)
- feat(player): piece list panel in the setlist player (#79) (!52)

## v0.22.0 (2026-12-04)

- feat(viewer): two pages side by side (#76) (!49)

## v0.21.0 (2026-12-04)

- feat(viewer): full-size score with hideable controls (#75) (!48)

## v0.20.0 (2026-12-04)

- feat(setlists): drag to reorder on touch screens; icons instead of emoji (#73, #74) (!47)

## v0.19.0 (2026-12-04)

- feat(parts): Part type for single-instrument parts (#72) (!46)

## v0.18.0 (2026-12-04)

- feat(viewer): dark scores (#41) (!45)

## v0.17.1 (2026-12-04)

- fix(offline): Log out on a hung network, and a current shell after a release (!44)

## v0.17.0 (2026-12-04)

- feat(annotations): write notes offline, save them when the server is back (#69) (!43)

## v0.16.1 (2026-12-04)

- fix(viewer): finger swipes turn pages again (!42)

## v0.16.0 (2026-12-04)

- feat(viewer): Pencil mode, the stylus draws and fingers turn pages (!41)

## v0.15.0 (2026-12-03)

- feat: download a part with its notes drawn in (#67) (!40)

## v0.14.0 (2026-12-03)

- feat(viewer): half turns split between lines of music (#70) (!39)

## v0.13.0 (2026-12-02)

- feat(viewer): half-page turns (#66) (!38)

## v0.12.0 (2026-11-30)

- feat(annotations): layer API with private and general visibility (#59) (!36)
- feat(viewer): draw notes over scores (#59) (!37)

## v0.11.0 (2026-11-30)

- feat(viewer): Bluetooth page-turn pedals (#58) (!35)

## v0.10.0 (2026-11-29)

- feat(performance): offline performance mode (#57) (!34)

## v0.9.0 (2026-11-29)

- feat: admin Users screen with the delete-account dialog (#65) (!33)

## v0.8.0 (2026-11-26)

- feat(users): deleting an account keeps what others use (#65, part 1) (!32)

## v0.7.0 (2026-11-25)

- feat(setlists): share setlists to view or contribute (#64, part 2) (!31)

## v0.6.0 (2026-11-25)

- feat(setlists): entries outlive deleted and unshared pieces (#64, part 1) (!30)

## v0.5.0 (2026-11-25)

- feat(sharing): groups, share with groups, group pages (#63) (!29)

## v0.4.0 (2026-11-25)

- feat(sharing): partners, Only my music, sharer pages (#62) (!28)

## v0.3.0 (2026-11-24)

- feat(sharing): ownership schema and access rule (#61) (!27)

## v0.2.0 (2026-11-24)

- feat(setlists): setlists API (#56) (!25)
- feat(setlists): setlist pages, editor and player (#56) (!26)

## v0.1.1 (2026-11-23)

- fix(image): bake the release version into the image (!24)

## v0.1.0 (2026-11-23)

- docs: rewrite README around what the app does today (!23)
- docs: README, architecture write-up, and a public-domain demo library (!22)

## v0.0.7 (2026-11-23)

- fix(upload): readable suggestions from engraved PDFs (!21)

## v0.0.6 (2026-11-16)

- feat(auth): optional OIDC single sign-on (!20)

## v0.0.5 (2026-10-28)

- feat(library): arrangement detail page and score viewer (!19)

## v0.0.4 (2026-10-28)

- feat(upload): first-page preview with suggested details; all 30 keys (!18)

## v0.0.3 (2026-10-28)

- feat(library): library page with search, facets, and upload (!17)

## v0.0.2 (2026-10-28)

- feat(library): PDF upload, parts, and async thumbnails (!16)

## v0.0.1 (2026-10-28)

- feat: ticket 0134 — OpenClef Phase 1 scaffolding (FastAPI + SvelteKit + Compose + CI) (!1)
- feat: ticket 0135 — Phase 1 data model + Alembic migration (!2)
- feat: ticket 0136 — OpenClef native auth + first-run setup (!3)
- feat: ticket 0137 — storage abstraction (Local + S3) with thumbnail edge cache (!4)
- feat(docs): bootstrap OpenClef docs subsite (ticket 0146) (!5)
- chore(docs): add Renovate config + dependency ADR (!6)
- feat(docs): containerize docs + CI build job (ticket 0146 phase 5) (!8)
- feat(frontend): apply brand styling + add in-app docs with search (ticket 0153) (!9)
- fix(backend): move FastAPI Swagger to /api/docs so SvelteKit owns /docs (!10)
- chore(dev): add .env.example + README quickstart (!11)
- chore: sync templates from meklab/meklab (!12)
- chore: prepare for public read-only GitHub mirror (!13)
- docs: add CLAUDE.md declaring this repo public and the rules that follow (!14)
- fix(ci): repair image build and run the backend suite in CI (!15)
