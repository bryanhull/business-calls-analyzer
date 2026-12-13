"""Best-effort public-release hygiene scan for the candidate tree.

This is a guardrail, not a complete secret guarantee. It checks source text,
file names, and obvious runtime artifacts. Manual review is still required
before publication.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
TEXT_SUFFIXES = {
    ".css", ".html", ".ini", ".js", ".json", ".md", ".py", ".sh", ".svg",
    ".toml", ".txt", ".yaml", ".yml",
}
RUNTIME_SUFFIXES = {
    ".aac", ".aif", ".aiff", ".csv", ".db", ".db-shm", ".db-wal", ".flac",
    ".log", ".m4a", ".mkv", ".mov", ".mp3", ".mp4", ".ogg", ".opus",
    ".parquet", ".pyc", ".pyo", ".sqlite", ".sqlite3", ".tsv", ".wav", ".webm",
}
IGNORED_DIRS = {".git", "__pycache__", ".pytest_cache", ".venv", "node_modules", "venv"}

# User-reviewed synthetic screenshots only. Hashes bind publication to the
# exact approved bytes; they do not replace visual/data-provenance review.
APPROVED_SCREENSHOTS = {
    "docs/screenshots/01-desktop-overview.png": "0af98d5b2efee88024bd4e76bb34ff908bdb466160f5250d67ea4f539d8d2761",
    "docs/screenshots/02-search-timestamp.png": "97534902bb7bdd9e4a0523cbb3d6fa9f4c8fac042a500e833f5da571410a950c",
    "docs/screenshots/03-mobile-search.png": "3f88cf551990937b53b3afc241f861c36fb4b2ddfe214b19fc5877ff7c845456",
}

CREDENTIAL_PATTERNS = (
    ("AWS access key", "AKIA" + r"[0-9A-Z]{16}"),
    ("GitHub token", "gh" + "p_[A-Za-z0-9]{36}"),
    ("API secret", "sk" + "-[A-Za-z0-9]{20,}"),
    ("private key", "BEGIN " + r"(?:RSA |EC |OPENSSH )?PRIVATE KEY"),
    ("password assignment", r"password" + r"\s*[:=]\s*['\"][^'\"]+"),
    ("api key assignment", r"api[_-]?key" + r"\s*[:=]\s*['\"][^'\"]+"),
)

PATH_PATTERNS = (
    ("Unix home path", "/ho" + "me/"),
    ("macOS home path", "/Us" + "ers/"),
    ("Windows home path", r"C:\\" + "Users"),
    ("local state", r"\.local/" + "state"),
    ("private CGNAT address", r"\b100\.(?:6[4-9]|[7-9][0-9]|1[01][0-9]|12[0-7])\."),
    ("private RFC1918 address", r"\b(?:10|192\.168)\."),
)


def compiled(items):
    return tuple((label, re.compile(pattern, re.IGNORECASE)) for label, pattern in items)


PATTERNS = compiled(CREDENTIAL_PATTERNS + PATH_PATTERNS)


def candidate_files():
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(ROOT)
        if any(part in IGNORED_DIRS for part in relative.parts):
            continue
        yield path, relative


class PublicReleaseScan(unittest.TestCase):
    def test_no_private_identifiers_credentials_or_home_paths(self):
        findings = []
        for path, relative in candidate_files():
            name = relative.as_posix()
            for label, pattern in PATTERNS:
                if pattern.search(name):
                    findings.append(f"{name}: file name matches {label}")
            if path.name in {".gitignore", "LICENSE"}:
                text = path.read_text(encoding="utf-8")
            elif path.suffix.lower() in TEXT_SUFFIXES:
                text = path.read_text(encoding="utf-8")
            elif name in APPROVED_SCREENSHOTS:
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),
                                 APPROVED_SCREENSHOTS[name], f"{name}: image changed; approval required")
                continue
            elif path.suffix.lower() in {".png", ".ico"} and path.name in {"favicon.png", "favicon.ico"}:
                continue
            else:
                findings.append(f"{name}: unexpected non-text or binary file")
                continue
            for line_number, line in enumerate(text.splitlines(), 1):
                for label, pattern in PATTERNS:
                    if pattern.search(line):
                        # Do not echo the matched text; it may be sensitive.
                        findings.append(f"{name}:{line_number}: matches {label}")
        self.assertEqual(findings, [], "\n".join(findings))

    def test_no_runtime_media_database_or_preview_artifacts(self):
        findings = []
        for path, relative in candidate_files():
            if path.suffix.lower() in RUNTIME_SUFFIXES:
                findings.append(f"{relative}: runtime/media/database extension")
            if path.suffix.lower() == ".html" and "preview" in path.name.lower():
                findings.append(f"{relative}: generated preview")
        self.assertEqual(findings, [], "\n".join(findings))

    def test_no_symlinks_in_candidate_sources(self):
        findings = [str(path.relative_to(ROOT)) for path in ROOT.rglob("*")
                    if not any(part in IGNORED_DIRS for part in path.relative_to(ROOT).parts)
                    and path.is_symlink()]
        self.assertEqual(findings, [], "symlinks require explicit release review")

    def test_approved_screenshots_are_present_and_documented(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for name, digest in APPROVED_SCREENSHOTS.items():
            with self.subTest(name=name):
                data = (ROOT / name).read_bytes()
                self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
                self.assertEqual(hashlib.sha256(data).hexdigest(), digest)
                self.assertIn(name, readme)
        self.assertIn("entirely fictional calls", readme)

    def test_mit_license_is_present(self):
        license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("MIT License", license_text)
        self.assertIn("Permission is hereby granted, free of charge", license_text)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("[LICENSE](LICENSE)", readme)

    def test_workflow_is_read_only_and_runs_both_suites(self):
        workflow = (ROOT / ".github" / "workflows" / "test.yml").read_text(encoding="utf-8")
        self.assertRegex(workflow, r"permissions:\s*\n\s+contents:\s*read")
        self.assertNotIn("contents: write", workflow)
        self.assertIn("python -m unittest discover -s tests", workflow)
        self.assertIn("node --test tests/ui.test.js", workflow)

    def test_gitignore_excludes_runtime_and_generated_files(self):
        ignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
        for pattern in ("*.wav", "*.db", "*.sqlite", "__pycache__/", ".venv/",
                        "node_modules/", "demo-preview.html", ".env"):
            self.assertIn(pattern, ignore)

    def test_templates_prohibit_real_data(self):
        templates = [
            ROOT / ".github" / "ISSUE_TEMPLATE" / "bug_report.yml",
            ROOT / ".github" / "ISSUE_TEMPLATE" / "feature_request.yml",
            ROOT / ".github" / "pull_request_template.md",
        ]
        for template in templates:
            text = template.read_text(encoding="utf-8").lower()
            self.assertIn("real", text, template.name)
            self.assertTrue("phi" in text or "personal data" in text, template.name)
        config = (ROOT / ".github" / "ISSUE_TEMPLATE" / "config.yml").read_text(encoding="utf-8")
        self.assertIn("blank_issues_enabled: false", config)

    def test_security_documents_private_reporting(self):
        security = (ROOT / "SECURITY.md").read_text(encoding="utf-8")
        self.assertIn("/security/advisories/new", security)
        self.assertNotIn("TBD", security)
        self.assertIn("Do not", security)


if __name__ == "__main__":
    unittest.main()
