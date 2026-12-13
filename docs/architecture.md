# Architecture

## Purpose

The candidate is a self-contained, loopback-only demonstration of the reusable
parts of a call-review workflow: transcript search, date filters, pagination,
timestamp cueing, and byte-range audio playback. It is designed to be readable
and runnable with the Python standard library plus FFmpeg.

It is **not** a production architecture. It intentionally has no real-data
path, no authentication, and no deployment integration.

## Runtime components

| Component | Responsibility |
| --- | --- |
| `portal.py` | Builds the six fictional calls, synthesizes their audio with FFmpeg/`flite`, creates an in-memory SQLite FTS5 index, serves the HTML/CSS/JSON/audio routes, validates ranges, and enforces the loopback `Host` allowlist. |
| `index.html` | Single-page UI. One inline script handles search submission, result rendering, pagination, transcript segment selection, and the native audio player. |
| `assets/tokens.css` | Neutral `--cr-*` design tokens. There is no external brand stylesheet or image asset. |
| `tests/` | Synthetic Python and Node tests plus the public-release hygiene scan. |

The server holds the fictional catalog and generated WAV bytes in memory for
the lifetime of the process. It does not write a database, media file, cache,
or preview export. FFmpeg is invoked only during startup, in an OS temporary
directory, and the temporary speech input is removed when synthesis finishes.

## Request flow

1. A browser opens `http://127.0.0.1:<port>/`.
2. The handler verifies the `Host` header is `localhost:<port>` or
   `127.0.0.1:<port>`. Anything else receives `403 Loopback demo only`.
3. `/` returns the page with a CSP whose `script-src` is the SHA-256 hash of the
   single inline script.
4. The inline script calls `GET /api/calls` with `q`, `from`, `to`, `status`,
   `page`, and `pageSize` query parameters.
5. The server validates every parameter, builds a fresh in-memory FTS5 catalog,
   searches, slices the requested page, and returns JSON.
6. Selecting a result renders its transcript. A transcript row seeks the audio
   element and requests `/audio/DEMO-###.wav` only when the user presses Play or
   selects a segment.
7. Audio requests support one `Range: bytes=...` header. Invalid or
   unsatisfiable ranges receive `416` with `Content-Range: bytes */<length>`.

## Search and pagination contract

`GET /api/calls` returns:

```json
{
  "calls": [
    {
      "id": "DEMO-105",
      "date": "2026-12-11",
      "at": "09:05",
      "title": "Office directions",
      "phones": ["5555550105"],
      "direction": "Inbound",
      "duration": 4.2,
      "segments": [{"start": 0.5, "end": 2.1, "text": "..."}],
      "hits": [1]
    }
  ],
  "total": 1,
  "page": 1,
  "pageSize": 5
}
```

- `q` is a phrase search over transcript segments. A query containing only
  phone punctuation/digits is matched against the `phones` list instead.
- `from`/`to` are inclusive ISO calendar dates. A single `date` parameter is
  also accepted, but mixing `date` with either range bound is rejected.
- `status` is `ready` (has a transcript) or `pending` (no transcript).
- `page` starts at 1; `pageSize` is capped at 50.
- Results are ordered newest day and time first, with the opaque call ID as a
  deterministic tie-breaker.
- Invalid, duplicated, or out-of-range parameters return `400` with
  `{"error":"Invalid filters"}`.

## Adapter boundary

The public candidate deliberately contains **no adapter package** and no
abstraction that implies real data is one configuration flag away. A private
deployment must currently supply its own integration behind an authenticated
service. Future reusable adapters may be developed publicly with synthetic
contract tests and a reviewed authorization boundary. Organization-specific
configuration, identities, credentials and artifacts must stay private.

A private integration is responsible for, at minimum:

1. **Identity and authorization** — authenticating the reviewer and authorizing
   each call/media object server-side.
2. **Recording ingestion and retention** — obtaining media lawfully, storing it
   with access controls, and enforcing retention/deletion.
3. **Call metadata** — a source of call ID, timestamps, direction, phone
   reference, and transcript status.
4. **Transcription** — a worker/provider, transcript versioning, and a policy
   for displaying machine text.
5. **Observability and analytics** — metrics and audit trails that do not leak
   call content, queries, or media URLs.
6. **Release and deployment identity** — build provenance and deployment
   records, if the operator needs them.

None of those concerns are stubbed here. Stubbing them would create a misleading
appearance of a production-ready path and would make it easier to wire real data
into a demo that has no auth boundary.

### Intentionally excluded private adapters

The source environment's private adapters are not copied, imported, or
referenced. In particular, this candidate excludes:

- identity/session handling and private route authorization;
- telephony and recording ingestion clients;
- call metadata and status-scheduling services;
- transcription pipeline/worker integration;
- metrics, analytics, and operations dashboards;
- release identity, deployment probing, and build-state persistence;
- private navigation, operational status cards, and private feature links;
- deployment-specific branding, artwork, fonts, hosts, and paths.

The demo badge is static. There is no release-identity builder, no state
directory, no deployment probe, and no environment-derived release identity.

## Security and privacy properties

- **Loopback only:** binds `127.0.0.1`; rejects other `Host` values.
- **No persistence:** records and audio live in memory and are rebuilt at
  startup.
- **No external requests:** HTML, CSS, JSON, and WAV are served by the same
  process; the browser script fetches only same-origin `/api/calls` and
  `/audio/...`.
- **CSP:** `default-src 'none'`, one hashed inline script, same-origin media,
  no framing, no object content, no base URI changes.
- **No secret reads:** the demo does not read environment secrets or user
  state. The only environment lookup is an optional `CALL_REVIEW_PORT` default.
- **Range limits:** one explicit byte range, 15-digit numeric bounds, clamped
  ends, and `416` for invalid or unsatisfiable requests.
- **Fictional data:** six fixed synthetic calls; no recorded media is shipped.

## Limitations

- No authentication, authorization, CSRF protection, or TLS; not safe for a
  shared network.
- No real-data adapter, database, media store, or transcript versioning.
- Generated speech depends on the local FFmpeg `flite` filter; voice quality
  and availability vary by build.
- The demo runs in a single process and rebuilds its FTS catalog per API
  request; this is intentional for a small synthetic demo, not a performance
  design.
- The public-release scan is a best-effort pattern check, not a guarantee that
  no sensitive material exists.
- The code is MIT-licensed; operators remain responsible for lawful recording,
  consent, access controls and data handling in any future real-data deployment.
