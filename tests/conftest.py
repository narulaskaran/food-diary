from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from food_diary.app import create_app
from food_diary.services import Diary

NOW = datetime(2026, 3, 20, 18, 0, tzinfo=UTC)  # 1 pm on Friday in Chicago
TARGET = {"calories": 2000, "protein": 120, "fiber": 30}


class Clock:
    now = NOW

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def diary(tmp_path, clock):
    return Diary(tmp_path / "food-diary.db", clock)


@pytest.fixture
def fresh(diary):
    """A server that nobody has set up yet."""
    with TestClient(create_app(diary, backups=False), base_url="http://localhost") as client:
        yield client


@pytest.fixture
def api(fresh):
    assert fresh.patch("/api/settings", json={"timezone": "America/Chicago", "target": TARGET}).status_code == 200
    return fresh


@pytest.fixture
def log(api):
    def send(name="Oatmeal, 1 cup", calories=150, protein=5, fiber=4, query="", **extra):
        body = {"name": name, "calories": calories, "protein": protein, "fiber": fiber, **extra}
        return api.post(f"/api/entries{query}", json=body)

    return send
