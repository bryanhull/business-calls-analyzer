"""Loopback-only Call Review demo with fictional calls and generated audio.

The runtime uses only the Python standard library. Running the demo also needs
an FFmpeg build that includes the ``flite`` filter and the ``kal``/``slt``
voices. No real recordings, transcripts, credentials, or external services are
used by this module.
"""
from __future__ import annotations

import argparse
import base64
from contextlib import closing
from dataclasses import dataclass
from datetime import date, time
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit
import wave

HERE = Path(__file__).resolve().parent
DEFAULT_PAGE_SIZE = 5
MAX_PAGE_SIZE = 50
MAX_PAGE = 10_000
MAX_EXCERPT = 180
SEARCH_FIELDS = frozenset(("q", "status", "date", "from", "to", "page", "pageSize"))
PENDING_TRANSCRIPTS = frozenset(("DEMO-101",))
SAMPLES = (
    ("DEMO-106", "2026-12-11", "16:20", "Delivery window", "5555550106", "Outbound", (
        "Hello, this is a courtesy call about your delivery window.",
        "The courier expects to arrive between four and six.",
        "Please call back if that window does not work.",
    )),
    ("DEMO-105", "2026-12-11", "09:05", "Office directions", "5555550105", "Inbound", (
        "Good morning. Which entrance should I use?",
        "Use the main entrance on the north side.",
        "The elevator is just inside to your left.",
    )),
    ("DEMO-104", "2026-12-10", "14:36", "Invoice question", "5555550104", "Inbound", (
        "I have a question about the invoice I received.",
        "The invoice number is on the top right of the statement.",
        "Thank you. I will look for it there.",
    )),
    ("DEMO-103", "2026-12-10", "10:42", "Callback request", "5555550103", "Inbound", (
        "I am calling to ask for a callback this afternoon.",
        "We can call you back after three o'clock.",
        "That works. Thank you for checking.",
    )),
    ("DEMO-102", "2026-12-09", "11:08", "Opening hours", "5555550102", "Inbound", (
        "Could you confirm your opening hours for Friday?",
        "We are open from nine until four on Friday.",
    )),
    ("DEMO-101", "2026-12-08", "12:30", "Product availability", "5555550101", "Outbound", (
        "Hello, I am calling to check whether the item is available.",
        "We expect it to be back in stock on Monday.",
        "Thank you. I will check again then.",
    )),
)


def synthesize(lines):
    """Return a mono 16 kHz WAV and timestamped segments for fictional lines."""
    rate = 16000
    segments = []
    pcm = bytearray(b"\0" * (rate // 2))
    with TemporaryDirectory(prefix="call-review-demo-") as tmp:
        for i, line in enumerate(lines):
            Path(tmp, "line.txt").write_text(line, encoding="utf-8")
            voice = "slt" if i % 2 else "kal"
            try:
                speech = subprocess.run(
                    ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                     f"flite=voice={voice}:textfile=line.txt", "-ac", "1", "-ar", str(rate),
                     "-f", "s16le", "pipe:1"],
                    cwd=tmp, check=True, capture_output=True, timeout=10,
                ).stdout
            except FileNotFoundError as exc:
                raise RuntimeError(
                    "FFmpeg is required to build the demo audio. Install FFmpeg with the flite filter."
                ) from exc
            except subprocess.CalledProcessError as exc:
                raise RuntimeError(
                    "FFmpeg could not synthesize speech. Install an FFmpeg build with the flite filter "
                    "and the kal/slt voices."
                ) from exc
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError("FFmpeg timed out while synthesizing the demo audio") from exc
            if not speech or len(speech) % 2:
                raise RuntimeError("FFmpeg returned invalid synthetic PCM audio")
            start = len(pcm) / (2 * rate)
            pcm.extend(speech)
            segments.append({"start": start, "end": len(pcm) / (2 * rate), "text": line})
            pcm.extend(b"\0" * rate)
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        wav.writeframes(pcm)
    return out.getvalue(), segments, len(pcm) / (2 * rate)


def build():
    """Build the in-memory fictional catalog and its generated WAV audio."""
    calls, audio = {}, {}
    for cid, day, at, title, phone, direction, lines in SAMPLES:
        audio[cid], timed, duration = synthesize(lines)
        calls[cid] = {
            "id": cid,
            "date": day,
            "at": at,
            "title": title,
            "phones": [phone],
            "direction": direction,
            "duration": duration,
            "segments": [] if cid in PENDING_TRANSCRIPTS else timed,
        }
    return calls, audio


def catalog(calls):
    """Create an in-memory FTS5 index over the fictional transcript segments."""
    db = sqlite3.connect(":memory:")
    try:
        db.execute("CREATE VIRTUAL TABLE segments USING fts5(call_id UNINDEXED, seq UNINDEXED, body)")
        db.executemany(
            "INSERT INTO segments VALUES(?,?,?)",
            ((cid, n, seg["text"]) for cid, call in calls.items()
             for n, seg in enumerate(call["segments"])),
        )
    except sqlite3.OperationalError as exc:
        db.close()
        raise RuntimeError("SQLite with FTS5 support is required") from exc
    return db


def _date_filter(value):
    if value:
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise ValueError("invalid date")
        date.fromisoformat(value)  # Enforce calendar validity, not only the shape.
    return value


def _positive_decimal(value, maximum):
    if not re.fullmatch(r"[0-9]+", value):
        raise ValueError("invalid page parameter")
    significant = value.lstrip("0")
    if not significant or len(significant) > len(str(maximum)) or int(significant) > maximum:
        raise ValueError("invalid page parameter")
    return int(significant)


@dataclass(frozen=True)
class SearchFilters:
    q: str
    status: str
    from_day: str
    to_day: str
    page: int
    page_size: int

    @classmethod
    def parse(cls, params):
        if not isinstance(params, dict) or params.keys() - SEARCH_FIELDS or any(
                not isinstance(value, str) for value in params.values()):
            raise ValueError("invalid filter")
        day, from_day, to_day = (_date_filter(params.get(key, "")) for key in ("date", "from", "to"))
        status = params.get("status", "")
        if ((day and (from_day or to_day)) or (from_day and to_day and from_day > to_day)
                or status not in ("", "ready", "pending")):
            raise ValueError("invalid filter")
        q = params.get("q", "").strip()[:100]
        if "\0" in q:
            raise ValueError("invalid filter")
        q.encode("utf-8")  # Reject unpaired JSON Unicode surrogates before querying FTS.
        return cls(q, status, day or from_day, day or to_day,
                   _positive_decimal(params.get("page", "1"), MAX_PAGE),
                   _positive_decimal(params.get("pageSize", str(DEFAULT_PAGE_SIZE)), MAX_PAGE_SIZE))


def _single_values(query):
    if any(len(values) != 1 for values in query.values()):
        raise ValueError("invalid filter")
    return {key: values[0] for key, values in query.items()}


def _call_order(cid, call):
    """Newest day and time first; ascending opaque ID breaks ties.

    Demo times use a zero-padded 24-hour clock, so no timezone conversion is
    needed. Invalid metadata sorts after valid rows.
    """
    try:
        day = date.fromisoformat(call["date"])
        wall = time.fromisoformat(call["at"])
    except (KeyError, TypeError, ValueError):
        return 0, 0, cid
    seconds = wall.hour * 3600 + wall.minute * 60 + wall.second
    return -day.toordinal(), -seconds, cid


def _matching_calls(db, calls, filters):
    q = filters.q
    digits = re.sub(r"\D", "", q)
    phone_query = bool(digits and re.fullmatch(r"[+() .\-0-9]+", q))
    matches = {}
    phrase = None
    if q and not phone_query and any(ch.isalnum() for ch in q):
        phrase = '"' + q.replace('"', '""') + '"'
        for cid, seq, rowid in db.execute(
                "SELECT call_id, seq, rowid FROM segments WHERE body MATCH ? ORDER BY seq", (phrase,)):
            matches.setdefault(cid, []).append((seq, rowid))
    result = []
    for cid, call in calls.items():
        day = call["date"]
        if (filters.from_day or filters.to_day) and (
                not day or (filters.from_day and day < filters.from_day)
                or (filters.to_day and day > filters.to_day)):
            continue
        if filters.status and filters.status != ("ready" if call["segments"] else "pending"):
            continue
        if q and not (any(digits in phone for phone in call.get("phones", [])) if phone_query
                      else cid in matches):
            continue
        result.append((cid, call, matches.get(cid, [])))
    result.sort(key=lambda row: _call_order(row[0], row[1]))
    return result, phrase


def _excerpt(db, phrase, rowid, segments, seq):
    raw = segments[seq]["text"]
    text = raw.strip()
    if len(text) <= MAX_EXCERPT and not any(
            i != seq and s["text"].strip() for i, s in enumerate(segments)):
        return None  # A short, sole nonblank segment would disclose the whole transcript.

    # FTS5 uses its own tokenizer and accent folding. Bind its delimiters and
    # choose a pair absent from this segment, with distinct start/end characters
    # so markers cannot be forged at an insertion boundary.
    suffix = 0
    while True:
        opening, closing = f"\ue000{suffix}\ue001", f"\ue002{suffix}\ue003"
        if opening not in raw and closing not in raw:
            break
        suffix += 1
    marked = db.execute(
        "SELECT highlight(segments, 2, ?, ?) FROM segments WHERE body MATCH ? AND rowid = ?",
        (opening, closing, phrase, rowid),
    ).fetchone()
    if not marked or marked[0].replace(opening, "").replace(closing, "") != raw:
        return None
    before, has_open, rest = marked[0].partition(opening)
    match, has_close, _ = rest.partition(closing)
    left = len(before) - (len(raw) - len(raw.lstrip()))
    right = left + len(match)
    if not (has_open and has_close and 0 <= left < right <= len(text)):
        return None
    if len(text) <= MAX_EXCERPT:
        return text

    width = MAX_EXCERPT - 2  # Reserve room for both ellipses.
    if right - left > width:
        return None  # Never label part of the matched phrase as the hit excerpt.
    start = min(max(0, left - (width - (right - left)) // 2), len(text) - width)
    end = start + width
    return ("…" if start else "") + text[start:end].strip() + ("…" if end < len(text) else "")


def search_page(db, calls, filters, *, summary=False):
    rows, phrase = _matching_calls(db, calls, filters)
    offset = (filters.page - 1) * filters.page_size
    page = rows[offset:offset + filters.page_size]
    if summary:
        results = []
        for _, call, matches in page:
            row = {key: call[key] for key in ("id", "date", "at", "title", "phones", "direction",
                                              "duration") if key in call}
            segments = call["segments"]
            hit_summary = None
            if matches:
                seq, rowid = matches[0]
                hit = segments[seq]
                hit_summary = {"start": hit["start"], "end": hit["end"],
                               "text": _excerpt(db, phrase, rowid, segments, seq)}
            row.update(hasText=bool(segments), hits=[seq for seq, _ in matches],
                       hitSummary=hit_summary)
            results.append(row)
    else:
        results = [{**call, "hits": [seq for seq, _ in matches]} for _, call, matches in page]
    return {"calls": results, "total": len(rows), "page": filters.page,
            "pageSize": filters.page_size}


def search(db, calls, filters):
    """Unpaginated helper with parse_qs-style filters."""
    rows, _ = _matching_calls(db, calls, SearchFilters.parse(_single_values(filters)))
    return [{**call, "hits": [seq for seq, _ in matches]} for _, call, matches in rows]


def parse_range(header, length):
    """Parse one byte range. Return (first, last, partial) or raise ValueError."""
    if not isinstance(length, int) or length <= 0:
        raise ValueError("empty resource")
    if header is None:
        return 0, length - 1, False
    match = re.fullmatch(r"bytes=(\d{0,15})-(\d{0,15})", header)
    if not match or not any(match.groups()):
        raise ValueError("invalid range")
    first, last = match.groups()
    if first:
        lo, hi = int(first), min(int(last), length - 1) if last else length - 1
    else:
        lo, hi = max(0, length - int(last)), length - 1
    if lo > hi:
        raise ValueError("unsatisfiable range")
    return lo, hi, True


def content_security_policy(script_source="'none'"):
    return (f"default-src 'none'; script-src {script_source}; style-src 'self' 'unsafe-inline'; "
            "connect-src 'self'; media-src 'self'; img-src data:; object-src 'none'; "
            "base-uri 'none'; form-action 'self'; frame-ancestors 'none'")


def review_script_source(trusted_template):
    """Authorize the one developer-authored inline script, never dynamic HTML."""
    script, = re.findall(r"<script>(.*?)</script>", trusted_template, re.S)
    digest = base64.b64encode(sha256(script.encode("utf-8")).digest()).decode("ascii")
    return f"'sha256-{digest}'"


class Handler(BaseHTTPRequestHandler):
    server_version = "CallReviewDemo"
    sys_version = ""

    def version_string(self):
        return self.server_version

    def log_message(self, *_):
        pass

    def send_data(self, status, mime, data, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        headers = dict(extra or {})
        self.send_header("Content-Security-Policy",
                         headers.pop("Content-Security-Policy", content_security_policy()))
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        port = self.server.server_port
        host = (self.headers.get("Host") or "").lower()
        if host not in (f"localhost:{port}", f"127.0.0.1:{port}"):
            return self.send_data(403, "text/plain; charset=utf-8", b"Loopback demo only\n")
        route = urlsplit(self.path)
        if route.path == "/":
            return self.send_data(200, "text/html; charset=utf-8", self.server.html,
                                  {"Content-Security-Policy": self.server.review_policy})
        if route.path == "/assets/tokens.css":
            return self.send_data(200, "text/css; charset=utf-8", self.server.css)
        if route.path == "/api/calls":
            try:
                query = parse_qs(route.query, keep_blank_values=True,
                                 max_num_fields=len(SEARCH_FIELDS))
                filters = SearchFilters.parse(_single_values(query))
                with closing(catalog(self.server.calls)) as db:
                    page = search_page(db, self.server.calls, filters)
            except ValueError:
                return self.send_data(400, "application/json", b'{"error":"Invalid filters"}')
            return self.send_data(200, "application/json", json.dumps(page).encode("utf-8"))
        match = re.fullmatch(r"/audio/(DEMO-\d{3})\.wav", route.path)
        data = self.server.audio.get(match[1]) if match else None
        if data:
            try:
                first, last, partial = parse_range(self.headers.get("Range"), len(data))
            except ValueError:
                return self.send_data(416, "audio/wav", b"",
                                      {"Content-Range": f"bytes */{len(data)}"})
            headers = {"Accept-Ranges": "bytes"}
            if partial:
                headers["Content-Range"] = f"bytes {first}-{last}/{len(data)}"
            return self.send_data(206 if partial else 200, "audio/wav",
                                  data[first:last + 1], headers)
        return self.send_data(404, "text/plain; charset=utf-8", b"Not found\n")


def render_html():
    template = (HERE / "index.html").read_text(encoding="utf-8")
    icon = base64.b64encode((HERE / "assets" / "favicon.svg").read_bytes()).decode("ascii")
    link = f'<link rel="icon" type="image/svg+xml" sizes="any" href="data:image/svg+xml;base64,{icon}">'
    return template.replace('</head>', link + '</head>', 1)


def make_server(port=0):
    calls, audio = build()
    with closing(catalog(calls)) as db:
        assert len(search(db, calls, {})) == len(calls)
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    server.calls, server.audio = calls, audio
    template = render_html()
    server.html = template.encode("utf-8")
    server.css = (HERE / "assets" / "tokens.css").read_text(encoding="utf-8").encode("utf-8")
    server.review_policy = content_security_policy(review_script_source(template))
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=int(os.environ.get("CALL_REVIEW_PORT", "8787")))
    args = parser.parse_args()
    try:
        server = make_server(args.port)
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from exc
    try:
        with server:
            print(f"Synthetic Call Review demo: http://127.0.0.1:{server.server_port}/", flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
