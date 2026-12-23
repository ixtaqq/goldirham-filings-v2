"""Fail when any commit holds something shaped like a real key or database password."""

import re
import subprocess
import sys

SHAPES = {
    "OpenRouter key": rb"sk-or-v1-[a-f0-9]{16}",
    "Groq key": rb"gsk_[A-Za-z0-9]{20}",
    "Cloudflare token": rb"cf[a-z]{1,3}_[A-Za-z0-9]{30}",
    "Neon password": rb"npg_[A-Za-z0-9]{10}",
    "GitHub token": rb"(ghp|gho|ghs|github_pat)_[A-Za-z0-9_]{20}",
    "private key": rb"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "database address with a password": rb"postgres(ql)?://[^:/\\s\"']+:(?!ci@)[^@\\s\"'.$]+@",
}


def main() -> int:
    log = subprocess.run(
        ["git", "log", "--all", "-p", "--no-color", "--no-ext-diff"],  # noqa: S607
        capture_output=True,
        check=True,
    ).stdout
    found = [name for name, shape in SHAPES.items() if re.search(shape, log)]
    for name in found:
        print(f"A commit contains something that looks like a {name}. Revoke it, then remove it.")
    if not found:
        print(f"Nothing found in {len(log) // 1024} KB of history.")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
