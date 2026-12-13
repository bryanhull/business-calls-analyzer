# Security policy

## Status and scope

Business Calls Analyzer is a **synthetic local demo**, not a production service. It
binds to `127.0.0.1`, serves only generated fictional audio and in-memory
synthetic records, and has:

- no authentication or authorization;
- no TLS;
- no real-data loader, telephony client, or cloud integration;
- no persistence, analytics, or logging of request content.

Do not deploy it as a public or multi-user service. Do not connect it to real
recordings or real call metadata.

## Never report sensitive data publicly

Do **not** put any of the following in a public issue, pull request, discussion,
commit, test fixture, log, or screenshot:

- real call recordings, transcripts, or call metadata;
- names, phone numbers, customer data, or protected health information (PHI);
- credentials, tokens, private keys, session values, or private hostnames;
- internal paths, deployment details, or customer identifiers.

If you believe real data or a credential was exposed, do not post it. Stop,
avoid copying the material further, preserve only the minimum evidence needed
for the owner, and use a private channel.

## Reporting contact

Use [GitHub private vulnerability reporting](https://github.com/bryanhull/business-calls-analyzer/security/advisories/new)
to contact the maintainer privately. Do not upload real call data even to a
private report; describe the issue with a minimal synthetic reproduction.
Do not open a public issue for a sensitive report. For non-sensitive demo bugs,
use the issue templates.

## Safeguards in the demo

- The server checks the `Host` header against `localhost:<port>` and
  `127.0.0.1:<port>` before routing.
- The page is served with `Cache-Control: no-store`,
  `X-Content-Type-Options: nosniff`, and a restrictive Content Security Policy
  that authorizes the one developer-authored inline script by SHA-256 hash.
- Audio responses accept one byte range at a time and return `416` for invalid
  or unsatisfiable ranges.
- The catalog is in-memory and rebuilt from fictional constants; the demo does
  not read a database, media directory, environment secret, or user home path.
- A best-effort public-release scan rejects private identifiers, home paths,
  common credential shapes, and media/database/runtime files.

These controls reduce accidental disclosure; they do **not** make the demo
suitable for PHI, real call data, or production use, and no secret scan can
guarantee that a tree is free of sensitive material. Manual review is still
required before publication.

## Supported versions

There are no supported production releases yet. This is an early community
starter and its behavior may change without notice.
