#!/usr/bin/env python3
"""Fail if anything that looks like personal data is about to be committed.

    check_personal_data.py            every tracked file
    check_personal_data.py --staged   what is staged, for the pre-commit hook
    check_personal_data.py --message FILE   a commit message
    check_personal_data.py --history  every commit ever made

Your own words to block (server names, a surname) go in ~/.config/food-diary/private-words.txt,
one per line. That file is never part of the repository. Standard library only.
"""

import os
import re
import subprocess
import sys
from pathlib import Path

WORDS_FILE = Path(os.environ.get("FOOD_DIARY_PRIVATE_WORDS", "~/.config/food-diary/private-words.txt")).expanduser()

DATA_FILES = re.compile(r"(^|/)data/|\.(db|sqlite3?|csv|ndjson|tar|zip|gz)(-\w+)?$|(^|/)\.env(?!\.example$)", re.I)
IMAGES = re.compile(r"\.(png|jpe?g|webp|heic|gif|pdf)$", re.I)
ALLOWED_IMAGES = re.compile(r"^docs/screenshots/demo-[a-z-]+\.png$")

PATTERNS = {
    "email address": (
        re.compile(r"[\w.+-]+(?:\[bot\])?@[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}", re.I),
        # support at github.com is how Dependabot signs its commits.
        re.compile(
            r"@(?:[\w-]+\.)*(?:example\.(?:com|org)|noreply\.github\.com|anthropic\.com)$|^support@github\.com$", re.I
        ),
    ),
    "home folder path": (
        re.compile(r"(?:/Users|/home)/[A-Za-z][\w.-]*"),
        re.compile(r"/(?:you|app)$"),
    ),
    "private address": (
        re.compile(
            r"(?<![\d.])(?:10\.\d+|192\.168|172\.(?:1[6-9]|2\d|3[01])|100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7]))"
            r"\.\d+\.\d+(?![\d.]*/)"
        ),
        re.compile(r"^(?:192\.168\.1\.10|10\.0\.0\.5|172\.16\.0\.5|100\.64\.0\.1)$"),
    ),
    "tailnet name": (
        re.compile(r"[\w-]+(?:\.[\w-]+)*\.ts\.net", re.I),
        re.compile(r"(?:^|\.)example-tailnet\.ts\.net$", re.I),
    ),
    "phone number": (re.compile(r"(?<!\w)\+1\d{10}\b"), re.compile(r"^\+1555")),
}


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, check=True).stdout


def private_words():
    if not WORDS_FILE.exists():
        return []
    lines = (line.strip() for line in WORDS_FILE.read_text(encoding="utf-8").splitlines())
    return [line for line in lines if line and not line.startswith("#")]


def check_name(path):
    if DATA_FILES.search(path):
        yield f"{path}: data files do not belong in the repository"
    elif IMAGES.search(path) and not ALLOWED_IMAGES.match(path):
        yield f"{path}: only docs/screenshots/demo-*.png images are allowed"


def check_text(where, text, words):
    for number, line in enumerate(text.splitlines(), 1):
        for kind, (pattern, allowed) in PATTERNS.items():
            for match in pattern.finditer(line):
                if not allowed.search(match.group()):
                    yield f"{where}:{number}: looks like a real {kind}"
        for word in words:
            if re.search(rf"(?<![A-Za-z0-9]){re.escape(word)}(?![A-Za-z0-9])", line, re.I):
                # Never print the word: this output can end up in a public log.
                yield f"{where}:{number}: contains a word from your private list"


def without_diff_markers(log):
    """Otherwise a plus sign followed by a Python decorator reads as an email address."""
    return re.sub(r"^[+-]", " ", log, flags=re.M)


def main(argv):
    words = private_words()
    problems = []
    if argv[:1] == ["--message"]:
        problems += check_text("commit message", Path(argv[1]).read_text(encoding="utf-8"), words)
    elif argv[:1] == ["--history"]:
        log = git("log", "--all", "-p", "--no-color", "--format=commit %h%n%B").decode("utf-8", "replace")
        problems += check_text("history", without_diff_markers(log), words)
        names = git("log", "--all", "--name-only", "--format=").decode().split("\n")
        problems += [p for name in sorted(set(filter(None, names))) for p in check_name(name)]
    else:
        staged = argv[:1] == ["--staged"]
        listing = ("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z") if staged else ("ls-files", "-z")
        for path in filter(None, git(*listing).decode().split("\0")):
            problems += check_name(path)
            blob = git("show", f":{path}")
            if b"\0" not in blob:
                problems += check_text(path, blob.decode("utf-8", "replace"), words)
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        print(f"\n{len(problems)} possible personal details found. Replace them with made-up data.", file=sys.stderr)
        return 1
    print("No personal data found.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
