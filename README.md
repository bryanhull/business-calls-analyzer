# Business Calls Analyzer

[![tests](https://github.com/bryanhull/business-calls-analyzer/actions/workflows/test.yml/badge.svg)](https://github.com/bryanhull/business-calls-analyzer/actions/workflows/test.yml)

An early, self-hosted foundation for business call review and analysis.
The current release implements call review; automated insights and analysis
are roadmap items, not shipped capabilities.

A small, loopback-only demo for reviewing **synthetic** call recordings and
transcripts. It demonstrates:

- phrase and phone-number search over transcript segments (SQLite FTS5);
- date-range and transcript-status filters;
- paginated call history;
- timestamp cueing from a search hit into the transcript and audio player;
- generated fictional speech (no recorded media is shipped);
- HTTP byte-range playback for the generated WAV files;
- a restrictive `Host` allowlist and a hash-based Content Security Policy.

> **Status:** early community starter, **not production ready**. It has
> **no authentication or real-data path**. It is a synthetic demo, not a
> reference deployment.

## Screenshots

Actual screenshots of the public demo, using **entirely fictional calls and
generated speech**. No live recordings, transcripts, or personal data are shown.

### Call history and transcript review

![Desktop call history with filters, playback controls, and a timestamped fictional transcript](docs/screenshots/01-desktop-overview.png)

### Search and timestamp cueing

Searching for **main entrance** highlights the matching transcript segment and
cues playback to **0:03** without starting audio automatically.

![Phrase search with a matching excerpt, highlighted transcript segment, and playback cued to 0:03](docs/screenshots/02-search-timestamp.png)

<details>
<summary>Mobile view (390px viewport)</summary>

The same search, playback controls, and transcript in the responsive layout.

<img src="docs/screenshots/03-mobile-search.png" alt="Mobile search and transcript layout with fictional call data" width="390">

</details>

## Requirements

- Python **3.11+** with the standard library and SQLite built with FTS5.
- **FFmpeg** built with the `flite` filter and the `kal`/`slt` voices. The demo
  uses FFmpeg only to synthesize fictional speech at startup.
- Node.js **18+** is optional and is used only for the inline-UI tests.

Check the FFmpeg filter before starting:

```sh
ffmpeg -hide_banner -f lavfi -i "flite=voice=kal:text=hello" -t 1 -f null -
```

If that command fails, install an FFmpeg build with `libflite` support.

## Quickstart

```sh
git clone https://github.com/bryanhull/business-calls-analyzer.git
cd business-calls-analyzer
python3 portal.py --port 8787
```

Open <http://127.0.0.1:8787/>. Startup builds six short fictional recordings, so
the first launch can take a few seconds. The server binds only `127.0.0.1`;
requests with any other `Host` value receive `403`.

Useful demo searches:

- `main entrance` — phrase search with a timestamp cue;
- `0103` — phone-number search across the fictional 555-01xx numbers;
- status **Not yet transcribed** — shows the call with no transcript;
- a page-size of 5 means page 2 appears for the six sample calls.

## Tests

Python tests use a small in-memory WAV fixture and do not require FFmpeg:

```sh
python3 -m unittest discover -s tests -v
```

Inline-UI tests use Node's built-in test runner and a fake DOM:

```sh
node --test tests/ui.test.js
```

A best-effort public-release scan runs as part of the Python suite. It rejects
private identifiers, absolute home paths, common credential shapes, and
media/database/runtime artifacts. It is a guardrail, **not** a complete secret
guarantee; review the tree manually before any publication.

## Data and safety rules

- Every call, transcript, phone number, and voice in this repository is
  fictional. Phone numbers use the reserved `555-01xx` range.
- Never commit real recordings, transcripts, call metadata, personal data, or
  protected health information (PHI).
- Keep real service configuration outside this repository. Future generic
  adapters need a reviewed design and synthetic tests; never connect real
  data to this unauthenticated demo.
- The demo has no authentication and no TLS. Do not expose it to a network.

See [SECURITY.md](SECURITY.md) and [CONTRIBUTING.md](CONTRIBUTING.md) before
opening an issue or pull request. For component and adapter boundaries, see
[docs/architecture.md](docs/architecture.md).

## Project layout

```text
portal.py                 stdlib loopback server, search, ranges, audio
index.html                single-page UI and one inline script
assets/tokens.css         neutral --cr-* design tokens
assets/favicon.svg        original speech-bubble and waveform project mark
tests/test_portal.py      search/date/pagination/range/HTTP tests
tests/test_public_release.py  allowlist and release-hygiene scan
tests/ui.test.js          Node tests for the inline UI helpers/pagination
docs/architecture.md      component and adapter boundaries
.github/workflows/test.yml  read-only CI for Python and Node tests
```

## Buildout roadmap

Potential community work includes accessibility and browser coverage, reusable
storage and transcript-provider interfaces, secure reviewer authentication,
configurable deployment examples, and reproducible synthetic integration tests.
These are roadmap items, not implemented features. Keep environment-specific
configuration private and require an authorization design before any real-data
adapter is enabled.

## License

MIT. See [LICENSE](LICENSE).
