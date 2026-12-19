# Third-party notices

OpenClef is licensed under the Apache License 2.0 (see [LICENSE](LICENSE)). The OpenClef
image also carries the following works by others, which keep their own licenses. Every other
dependency is installed from npm or PyPI under its own license, recorded in
`frontend/package-lock.json` and `backend/uv.lock`.

## Served to the browser as files

These are copied into the frontend build as they are, not bundled:

| Work | Version | License | Where |
|---|---|---|---|
| [pdf.js](https://github.com/mozilla/pdf.js) (`pdfjs-dist`): WebAssembly decoders, standard fonts, character maps | 6.4.299 | Apache-2.0 | `/pdfjs/` |
| [spessasynth_lib](https://github.com/spessasus/spessasynth_lib) synthesizer worklet, which includes [spessasynth_core](https://github.com/spessasus/spessasynth_core), [stb-vorbis](https://github.com/spessasus/stb-vorbis) and [fflate](https://github.com/101arrowz/fflate) | 4.4.13 | Apache-2.0; fflate MIT | `/midi/<version>-<hash>/spessasynth_processor.min.js` |
| [GeneralUser GS](https://github.com/mrbumpy409/GeneralUser-GS) General MIDI soundfont by S. Christian Collins, in the SF3 form distributed by the [SpessaSynth](https://github.com/spessasus/SpessaSynth) project | 2.0.3 | GeneralUser GS License v2.0 (below) | `/midi/<version>-<hash>/GeneralUserGS.sf3` |

The soundfont is downloaded at build time from a pinned SpessaSynth commit and checked against
its SHA-256 (`frontend/scripts/midi-files.mjs`); it is not stored in this repository.

## GeneralUser GS License v2.0

In summary: GeneralUser GS may be used without restriction for music creation, private or
commercial, and may be used in software projects, modified, and repackaged. Its samples carry
usage rights that allow full use in music production. The full terms are in
[`documentation/LICENSE.txt`](https://github.com/mrbumpy409/GeneralUser-GS/blob/main/documentation/LICENSE.txt)
of the GeneralUser GS repository.

## fflate

MIT License. Copyright (c) 2026 Arjun Barrett. The full license is in
[fflate's repository](https://github.com/101arrowz/fflate/blob/master/LICENSE).

## Apache License 2.0 works

pdf.js, spessasynth_lib, spessasynth_core and stb-vorbis are distributed under the Apache
License, Version 2.0, the same license as OpenClef; its text is in [LICENSE](LICENSE). None of
them ship a NOTICE file.
