"""The public tree stays free of certificates, mailboxes, and household addresses."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    "certs",
    "dist",
}


def _joined(*parts: str) -> str:
    """Keep keystore passwords from appearing as one contiguous string."""
    return "".join(parts)


BANNED = (
    "BEGIN CERTIFICATE",
    "BEGIN PRIVATE KEY",
    "BEGIN RSA PRIVATE KEY",
    _joined("186e9906", "88070325a1c4b0ce275d2388"),
    _joined("multiscreen", "123"),
    _joined("ayd6afbj", "2huf3"),
    _joined("441a14046a67f604", "bb7cdb85b6783c0f"),
    "ts.net",
)
README_BANNED = (
    "38D65DC30F45109A369A86FCE866A85B",
    "h!i@s#$v%i^d&a*a",
    "h*i&s%e!r^v0i1c9",
    "hisenseservice",
    "multimqttservice",
    *BANNED,
)
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PRIVATE_IP = re.compile(
    r"\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}"
    r"|192\.168\.\d{1,3}\.\d{1,3}"
    r"|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})\b"
)


def _files() -> list[Path]:
    found: list[Path] = []
    for path in ROOT.rglob("*"):
        if any(part in SKIP_DIRS or part.endswith(".egg-info") for part in path.parts):
            continue
        if path.name == "test_scrub.py":
            continue
        if path.is_file() and path.suffix not in {".pem", ".key", ".pyc"}:
            found.append(path)
    return found


def test_tree_has_no_secrets_or_private_addresses() -> None:
    failures: list[str] = []
    for path in _files():
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        relative = path.relative_to(ROOT).as_posix()
        for needle in BANNED:
            if needle in text:
                failures.append(f"{relative} contains {needle}")
        if EMAIL.search(text):
            failures.append(f"{relative} contains an email address")
        if PRIVATE_IP.search(text):
            failures.append(f"{relative} contains a private IP address")
    assert failures == []


def test_readme_does_not_reprint_protocol_constants() -> None:
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    leaked = [needle for needle in README_BANNED if needle in text]
    assert leaked == []


def test_console_script_is_installed() -> None:
    import importlib.metadata as metadata

    scripts = metadata.entry_points(group="console_scripts")
    match = [item for item in scripts if item.name == "vidaa"]
    assert match, "vidaa console script is not installed"
    assert match[0].value == "vidaa.cli:main"
