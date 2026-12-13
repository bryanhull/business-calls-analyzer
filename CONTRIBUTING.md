# Contributing

Thanks for helping with Business Calls Analyzer. This is a small, local,
synthetic-only project. Keep changes focused and keep the public boundary
intact.

## Ground rules

- **Synthetic data only.** Do not submit real recordings, transcripts, call
  metadata, phone numbers, names, customer data, or protected health
  information (PHI). Use fictional text and the reserved `555-01xx` phone
  number range.
- **No deployment-specific integrations.** Keep organization identities,
  access rules, storage names and credentials outside the repository. Generic
  storage, transcription and authentication adapters are future contribution
  areas, but require an agreed design, synthetic contract tests and a
  fail-closed authorization boundary before connecting real data. Never make
  this unauthenticated demo load real recordings. See [docs/architecture.md](docs/architecture.md).
- **No secrets.** Do not include credentials, tokens, private keys, private
  hostnames, absolute home paths, or local state. Run the public-release scan
  before opening a pull request.
- **Runtime stays standard-library only.** `portal.py` must run with Python
  3.11+ and FFmpeg; UI tests may use Node's built-in runner. Do not introduce
  runtime package dependencies without discussing the change first.
- **MIT licensing.** Contributions are provided under the project's MIT
  license. Only submit code and artwork you have permission to contribute.

## Development

```sh
# Python tests (no FFmpeg needed)
python3 -m unittest discover -s tests -v

# Node tests
node --test tests/ui.test.js

# Run the real demo locally
python3 portal.py --port 8787
```

When changing the UI script:

- keep exactly one inline `<script>` in `index.html`; the server authorizes it
  by SHA-256 hash in the CSP;
- use `textContent` and DOM construction rather than HTML-injection sinks;
- keep the page usable by keyboard, with visible focus and a skip link;
- keep the demo labels honest: these are fictional records and generated
  voices, not live calls.

When changing the server:

- preserve the loopback-only `Host` check before any route handling;
- preserve strict byte-range validation and `416` responses;
- preserve the in-memory, no-persistence design;
- add or update a synthetic test for any changed search/date/pagination/range
  behavior.

## Pull requests

Use the pull-request template. A complete PR should:

1. explain the user-visible change and its scope;
2. confirm all fixtures are fictional and contain no real data;
3. list the tests that were run;
4. note any environment or browser limitation;
5. leave generated media, databases, caches, and preview exports out of the
   diff.

## Reporting security or privacy concerns

Do not open a public issue containing sensitive data. Read
[SECURITY.md](SECURITY.md). Use GitHub's private vulnerability reporting for
security concerns, never a public issue containing sensitive material.
