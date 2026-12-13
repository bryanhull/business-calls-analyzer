"""Synthetic tests for the public candidate. No private adapters are imported."""
from __future__ import annotations

import http.client
import io
import json
from pathlib import Path
import sys
import threading
import unittest
from unittest import mock
import wave
from contextlib import contextmanager
import base64
import hashlib
import re

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import portal  # noqa: E402  (candidate module only)


def wav_bytes(frames=800, rate=8000):
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"\0" * frames * 2)
    return out.getvalue()


def fixture():
    calls, audio = {}, {}
    for cid, day, at, title, phone, direction, lines in portal.SAMPLES:
        calls[cid] = {
            "id": cid,
            "date": day,
            "at": at,
            "title": title,
            "phones": [phone],
            "direction": direction,
            "duration": 1.0,
            "segments": [] if cid in portal.PENDING_TRANSCRIPTS else [
                {"start": float(i), "end": float(i + 1), "text": line}
                for i, line in enumerate(lines)
            ],
        }
        audio[cid] = wav_bytes()
    return calls, audio


def filters(**values):
    params = {"q": "", "status": "", "from": "", "to": "", "page": "1",
              "pageSize": str(portal.DEFAULT_PAGE_SIZE)}
    params.update({key: str(value) for key, value in values.items()})
    return portal.SearchFilters.parse(params)


@contextmanager
def live_server(calls, audio):
    with mock.patch.object(portal, "build", return_value=(calls, audio)):
        server = portal.make_server(0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(2)


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.calls, self.audio = fixture()
        self.db = portal.catalog(self.calls)

    def tearDown(self):
        self.db.close()

    def test_phrase_search_cues_the_matching_segment(self):
        page = portal.search_page(self.db, self.calls, filters(q="main entrance", pageSize=2),
                                  summary=True)
        self.assertEqual(page["total"], 1)
        self.assertEqual([call["id"] for call in page["calls"]], ["DEMO-105"])
        call = page["calls"][0]
        self.assertEqual(call["hits"], [1])
        self.assertIn("main entrance", call["hitSummary"]["text"])
        self.assertEqual(call["hitSummary"]["start"], 1.0)

    def test_phone_search_matches_digits_only(self):
        page = portal.search_page(self.db, self.calls, filters(q="(555) 0104"))
        self.assertEqual([call["id"] for call in page["calls"]], ["DEMO-104"])

    def test_status_filter_distinguishes_pending_calls(self):
        page = portal.search_page(self.db, self.calls, filters(status="pending"))
        self.assertEqual([call["id"] for call in page["calls"]], ["DEMO-101"])
        self.assertFalse(page["calls"][0]["hits"])
        self.assertEqual(page["calls"][0]["segments"], [])

    def test_exact_date_and_range_filters(self):
        exact = portal.search_page(self.db, self.calls, filters(date="2026-12-10"))
        self.assertEqual([call["id"] for call in exact["calls"]], ["DEMO-104", "DEMO-103"])
        span = portal.search_page(
            self.db, self.calls, filters(**{"from": "2026-12-09", "to": "2026-12-10"}))
        self.assertEqual([call["id"] for call in span["calls"]],
                         ["DEMO-104", "DEMO-103", "DEMO-102"])

    def test_invalid_dates_and_filters_are_rejected(self):
        for values in (
            {"date": "2026-02-30"},
            {"date": "2026-2-1"},
            {"from": "2026-12-11", "to": "2026-12-10"},
            {"date": "2026-12-10", "from": "2026-12-10"},
            {"status": "processing"},
            {"page": "0"},
            {"page": "-1"},
            {"pageSize": "51"},
            {"pageSize": "0"},
        ):
            with self.subTest(values=values), self.assertRaises(ValueError):
                filters(**values)

    def test_pagination_returns_newest_calls_first(self):
        expected = ["DEMO-106", "DEMO-105", "DEMO-104", "DEMO-103", "DEMO-102", "DEMO-101"]
        seen = []
        for number in (1, 2, 3):
            page = portal.search_page(self.db, self.calls, filters(page=number, pageSize=2))
            self.assertEqual(page["total"], 6)
            self.assertEqual(page["page"], number)
            self.assertEqual(page["pageSize"], 2)
            seen.extend(call["id"] for call in page["calls"])
        self.assertEqual(seen, expected)
        empty = portal.search_page(self.db, self.calls, filters(page=4, pageSize=2))
        self.assertEqual(empty["calls"], [])
        self.assertEqual(empty["total"], 6)

    def test_duplicate_query_values_are_rejected(self):
        with self.assertRaises(ValueError):
            portal._single_values({"q": ["one", "two"]})


class RangeTests(unittest.TestCase):
    def test_closed_and_open_ranges(self):
        self.assertEqual(portal.parse_range(None, 100), (0, 99, False))
        self.assertEqual(portal.parse_range("bytes=0-9", 100), (0, 9, True))
        self.assertEqual(portal.parse_range("bytes=90-", 100), (90, 99, True))
        self.assertEqual(portal.parse_range("bytes=-10", 100), (90, 99, True))
        self.assertEqual(portal.parse_range("bytes=0-999", 100), (0, 99, True))

    def test_invalid_and_unsatisfiable_ranges(self):
        for header in ("bytes=100-", "bytes=abc", "items=0-1", "bytes=0-1,3-4", "bytes=-"):
            with self.subTest(header=header), self.assertRaises(ValueError):
                portal.parse_range(header, 100)
        with self.assertRaises(ValueError):
            portal.parse_range(None, 0)


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.calls, cls.audio = fixture()

    def setUp(self):
        self.server_context = live_server(self.calls, self.audio)
        self.server = self.server_context.__enter__()

    def tearDown(self):
        self.server_context.__exit__(None, None, None)

    def request(self, path, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            connection.request("GET", path, headers=headers or {})
            response = connection.getresponse()
            body = response.read()
            return response.status, {key.lower(): value for key, value in response.getheaders()}, body
        finally:
            connection.close()

    def test_html_csp_and_single_script(self):
        status, headers, body = self.request("/")
        self.assertEqual(status, 200)
        self.assertIn("script-src 'sha256-", headers["content-security-policy"])
        self.assertIn("frame-ancestors 'none'", headers["content-security-policy"])
        self.assertIn("camera=()", headers["permissions-policy"])
        self.assertEqual(headers["cache-control"], "no-store")
        self.assertIn(b"Call Review", body)
        self.assertEqual(body.count(b"<script>"), 1)
        script = re.search(rb"<script>(.*?)</script>", body, re.S).group(1)
        digest = base64.b64encode(hashlib.sha256(script).digest()).decode("ascii")
        self.assertIn(f"'sha256-{digest}'", headers["content-security-policy"])

    def test_css_asset_is_served(self):
        status, _, body = self.request("/assets/tokens.css")
        self.assertEqual(status, 200)
        self.assertIn(b"--cr-ink", body)

    def test_original_favicon_is_embedded(self):
        status, headers, body = self.request("/")
        self.assertEqual(status, 200)
        self.assertIn("img-src data:", headers["content-security-policy"])
        encoded = re.search(rb'href="data:image/svg\+xml;base64,([^"]+)"', body).group(1)
        self.assertEqual(base64.b64decode(encoded), (ROOT / "assets" / "favicon.svg").read_bytes())

    def test_search_api_and_pagination(self):
        status, headers, body = self.request("/api/calls?q=main+entrance")
        self.assertEqual(status, 200)
        self.assertEqual(headers["content-type"], "application/json")
        page = json.loads(body)
        self.assertEqual(page["total"], 1)
        self.assertEqual(page["calls"][0]["id"], "DEMO-105")
        self.assertEqual(page["calls"][0]["hits"], [1])

        status, _, body = self.request("/api/calls?page=2&pageSize=2")
        self.assertEqual(status, 200)
        page = json.loads(body)
        self.assertEqual([call["id"] for call in page["calls"]], ["DEMO-104", "DEMO-103"])

    def test_search_api_rejects_invalid_filters(self):
        for path in (
            "/api/calls?page=0",
            "/api/calls?q=a&q=b",
            "/api/calls?from=2026-12-10&date=2026-12-09",
            "/api/calls?status=processing",
            "/api/calls?date=2026-02-30",
        ):
            with self.subTest(path=path):
                status, _, body = self.request(path)
                self.assertEqual(status, 400)
                self.assertEqual(json.loads(body), {"error": "Invalid filters"})

    def test_host_restrictions(self):
        port = self.server.server_port
        status, _, body = self.request("/", {"Host": f"example.test:{port}"})
        self.assertEqual(status, 403)
        self.assertIn(b"Loopback demo only", body)
        status, _, _ = self.request("/", {"Host": f"127.0.0.1:{port}"})
        self.assertEqual(status, 200)
        status, _, _ = self.request("/", {"Host": f"LOCALHOST:{port}"})
        self.assertEqual(status, 200)

    def test_audio_byte_ranges(self):
        data = self.audio["DEMO-105"]
        status, headers, body = self.request("/audio/DEMO-105.wav")
        self.assertEqual(status, 200)
        self.assertEqual(body, data)
        self.assertEqual(headers["accept-ranges"], "bytes")

        status, headers, body = self.request("/audio/DEMO-105.wav", {"Range": "bytes=0-9"})
        self.assertEqual(status, 206)
        self.assertEqual(body, data[:10])
        self.assertEqual(headers["content-range"], f"bytes 0-9/{len(data)}")

        status, headers, body = self.request("/audio/DEMO-105.wav", {"Range": "bytes=-8"})
        self.assertEqual(status, 206)
        self.assertEqual(body, data[-8:])
        self.assertEqual(headers["content-range"], f"bytes {len(data)-8}-{len(data)-1}/{len(data)}")

        status, headers, body = self.request("/audio/DEMO-105.wav", {"Range": "bytes=999999-"})
        self.assertEqual(status, 416)
        self.assertEqual(headers["content-range"], f"bytes */{len(data)}")
        self.assertEqual(body, b"")

    def test_unknown_route_and_head(self):
        status, _, _ = self.request("/missing")
        self.assertEqual(status, 404)
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            connection.request("HEAD", "/")
            response = connection.getresponse()
            self.assertEqual(response.status, 200)
            self.assertEqual(len(response.read()), 0)
            self.assertGreater(int(response.getheader("Content-Length")), 1000)
        finally:
            connection.close()


if __name__ == "__main__":
    unittest.main()
