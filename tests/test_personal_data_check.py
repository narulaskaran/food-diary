"""The check that keeps real data out of a public repository has to actually catch it."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "scripts" / "check_personal_data.py"
spec = importlib.util.spec_from_file_location("check_personal_data", SCRIPT)
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

# Joined at run time so that this file passes the check itself.
BAD = [
    "sam" + "@gmail.com",
    "/Users" + "/sam/diary",
    "192.168" + ".4.20",
    "sam-pc.tail1234" + ".ts.net",
    "+1" + "2065550100",
]


@pytest.mark.parametrize("text", BAD)
def test_catches_personal_details(text):
    assert list(check.check_text("x", f"see {text} for more", []))


def test_allows_only_the_address_dependabot_signs_with():
    address = "support" + "@github.com"
    assert not list(check.check_text("x", f"Signed-off-by: dependabot[bot] <{address}>", []))
    assert list(check.check_text("x", f"sam.{address}", []))


@pytest.mark.parametrize(
    "text", ["me@example.com", "/home/you/diary", "192.168.1.10", "100.64.0.0/10", "diary.example-tailnet.ts.net"]
)
def test_allows_placeholders(text):
    assert not list(check.check_text("x", f"see {text} for more", []))


@pytest.mark.parametrize(
    "name", ["food.db", "backups/food.sqlite-wal", "data/token", "me.jpg", ".env", "docs/photo.png"]
)
def test_blocks_files(name):
    assert list(check.check_name(name))


@pytest.mark.parametrize("name", [".env.example", "docs/screenshots/demo-phone.png", "server/food_diary/db.py"])
def test_allows_files(name):
    assert not list(check.check_name(name))


def test_private_words_are_caught_but_never_printed():
    problems = list(check.check_text("x", "runs on Zanzibar.", ["zanzibar"]))
    assert len(problems) == 1 and "zanzibar" not in problems[0].lower()


def test_history_ignores_diff_markers_but_not_their_lines():
    log = check.without_diff_markers("+" + "@pytest.mark.parametrize\n-" + BAD[0])
    assert [p.split(":")[1] for p in check.check_text("history", log, [])] == ["2"]
