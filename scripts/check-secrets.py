#!/usr/bin/env python3
"""Prevent weak default credentials, hardcoded secrets, or committed .env files."""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import subprocess
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]

_BANNED_DEFAULT_PW = "".join(["admin", "@", "123"])
_IGNORED_FILES = {
    "audit_findings.md",
    "PRODUCTION_BUILD.md",
    "scripts/check-secrets.py",
}
_IGNORED_PREFIXES = (
    ".git/",
    "backend/.venv/",
    "backend/uploads/",
    "backend/test_uploads/",
    "frontend/node_modules/",
    "frontend/.next/",
    "docs/",
)
_BINARY_SUFFIXES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".ico",
    ".pdf",
    ".woff",
    ".woff2",
    ".pyc",
    ".dump",
    ".gz",
    ".zip",
}

_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Banned default admin password literal", re.compile(re.escape(_BANNED_DEFAULT_PW), re.IGNORECASE)),
    ("Placeholder 'change-me' credential pattern", re.compile(r"\bchange-me\b|changeme", re.IGNORECASE)),
    ("Hardcoded weak password 'password123'", re.compile(r"\bpassword123\b", re.IGNORECASE)),
    ("Private key material detected", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----")),
)


def _git_files(*args: str) -> list[Path]:
    res = subprocess.run(
        ["git", "-C", str(REPO_ROOT), *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return [REPO_ROOT / line.strip() for line in res.stdout.splitlines() if line.strip()]


def _should_check(path: Path) -> bool:
    if not path.is_file() or path.suffix.lower() in _BINARY_SUFFIXES:
        return False
    try:
        rel = path.resolve().relative_to(REPO_ROOT.resolve()).as_posix()
    except ValueError:
        rel = path.as_posix()
    if rel in _IGNORED_FILES or any(rel.startswith(prefix) for prefix in _IGNORED_PREFIXES):
        return False
    return True


def scan_file(path: Path) -> list[str]:
    findings: list[str] = []
    try:
        rel = path.resolve().relative_to(REPO_ROOT.resolve()).as_posix()
    except ValueError:
        rel = path.as_posix()

    if path.name == ".env" or (path.name.startswith(".env.") and path.name != ".env.example"):
        findings.append(f"{rel}:1: Raw .env secrets file must not be tracked or staged")
        return findings

    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        findings.append(f"{rel}:0: Unable to read file ({exc})")
        return findings

    for lineno, line in enumerate(text.splitlines(), start=1):
        if "pragma: allowlist secret" in line:
            continue
        for label, pattern in _RULES:
            if pattern.search(line):
                findings.append(f"{rel}:{lineno}: {label}")
    return findings


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Check staged or tracked files for weak defaults or secret leaks.")
    parser.add_argument("--staged", action="store_true", help="Inspect only git staged files.")
    parser.add_argument("files", nargs="*", help="Explicit file paths to inspect.")
    args = parser.parse_args(argv)

    if args.files:
        candidates = [Path(f) for f in args.files]
    elif args.staged:
        candidates = _git_files("diff", "--cached", "--name-only", "--diff-filter=ACMR")
    else:
        candidates = _git_files("ls-files", "--cached", "--others", "--exclude-standard")

    all_findings: list[str] = []
    for path in candidates:
        if _should_check(path):
            all_findings.extend(scan_file(path))

    if all_findings:
        print("Secret / weak-default check failed:", file=sys.stderr)
        for item in all_findings:
            print(f"  - {item}", file=sys.stderr)
        return 1
    print(f"Secret check passed ({sum(1 for p in candidates if _should_check(p))} files scanned).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
