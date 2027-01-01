"""The food command against a real server, as an agent would use it."""

import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from conftest import NOW
from food_diary.app import create_app
from food_diary.demo import fill
from food_diary.services import Diary

CLI = Path(__file__).parents[1] / "cli" / "food"


@pytest.fixture
def food(diary):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(create_app(diary, backups=False), log_level="error"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.01)
    env = {**os.environ, "FOOD_DIARY_URL": f"http://127.0.0.1:{sock.getsockname()[1]}"}
    env.pop("FOOD_DIARY_TIMEZONE", None)

    def run(*args, **extra):
        return subprocess.run([sys.executable, CLI, *args], capture_output=True, text=True, env={**env, **extra})

    yield run
    server.should_exit = True
    thread.join()


SETUP = ("setup", "--timezone", "America/Chicago", "--cal", "2000", "--protein", "120", "--fiber", "30")
OATS = ("log", "Oatmeal, 1 cup", "--cal", "150", "--protein", "5", "--fiber", "4")


def test_a_day_with_the_command(food):
    refused = food(*OATS)
    assert refused.returncode == 2 and "food setup" in refused.stderr and "Traceback" not in refused.stderr
    assert "2000 cal" in food(*SETUP).stdout
    logged = food(*OATS, "--source", "label", "--at", "08:00").stdout
    assert logged.startswith("Logged #1: Oatmeal, 1 cup at 2026-03-20T08:00:00-05:00")
    assert "Left: 1850 cal, 115g protein, 26g fiber" in logged
    twin = food(*OATS)
    assert twin.returncode == 2 and "--force" in twin.stderr
    assert food(*OATS, "--force", "--day", "previous").stdout.count("counted toward 2026-03-19") == 1
    assert "180.5 cal" in food("edit", "1", "--cal", "180.5").stdout
    assert "Deleted #1" in food("delete", "1").stdout
    assert "Total: 180.5 cal" in food("restore", "1").stdout
    assert "logged 1x" in food("prior", "oat").stdout
    assert "not tracked" in food("untrack", "yesterday", "--note", "Trip").stdout
    assert "1900 cal" in food("target", "set", "--cal", "1900").stdout
    assert "(default)" in food("target", "clear").stdout
    assert "1800 cal" in food("target", "set", "--default", "--cal", "1800").stdout


def test_weight_goal_and_trends(food):
    food(*SETUP)
    assert "180.0 lb" in food("weight", "180", "--source", "scale", "--at", "2026-03-20").stdout
    assert "180.0 lb on 2026-03-20 to 170.0 lb by 2026-09-01" in food("goal", "170", "--by", "2026-09-01").stdout
    assert "Weight: 180.0 lb" in food("trends").stdout
    assert "none" in food("goal", "clear").stdout
    assert "Deleted" in food("weight", "--delete", "1").stdout


def test_json_travel_and_an_unreachable_diary(food):
    food(*SETUP)
    sent = json.loads(food(*OATS, "--json", FOOD_DIARY_TIMEZONE="Asia/Tokyo").stdout)
    assert sent["entry"]["day"] == "2026-03-21"
    lost = food("day", FOOD_DIARY_URL="http://127.0.0.1:1")
    assert lost.returncode == 2 and "cannot reach" in lost.stderr


def test_the_demo_has_something_in_every_part_of_the_page(tmp_path):
    diary = fill(tmp_path / "demo.db", now=NOW)
    trends = diary.trends()
    assert trends["weight"]["trend"] and trends["weight"]["goal"]
    assert trends["nutrition"]["logged_days"] >= 10 and diary.day("today")["count"] >= 1
    assert Diary(tmp_path / "demo.db", lambda: NOW).day("2026-03-15")["tracking_status"] == "not_tracked"
