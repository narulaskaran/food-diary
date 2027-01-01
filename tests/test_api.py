from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest
from conftest import TARGET


def test_setup_is_required_and_says_what_to_do(fresh):
    assert fresh.get("/api/settings").json()["setup_complete"] is False
    refused = fresh.get("/api/days/today")
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "setup_required"
    assert fresh.patch("/api/settings", json={"target": TARGET}).json()["error"]["code"] == "timezone_required"
    assert fresh.patch("/api/settings", json={"timezone": "America/Chicago"}).json()["setup_complete"] is False
    assert fresh.patch("/api/settings", json={"target": {"calories": 2000}}).status_code == 422
    assert fresh.patch("/api/settings", json={"target": TARGET}).json()["setup_complete"] is True
    assert fresh.get("/api/days/today").status_code == 200


def test_one_call_logs_and_reports(log):
    sent = log(source="label", raw_input="a cup of oatmeal")
    assert sent.status_code == 201
    entry, day = sent.json()["entry"], sent.json()["day"]
    assert entry["eaten_at"] == "2026-03-20T13:00:00-05:00"
    assert entry["is_estimate"] is False
    assert (day["date"], day["calories"], day["left"]["calories"]) == ("2026-03-20", 150, 1850)
    assert day["advice"]["title"] == "Plenty of room"
    assert [e["id"] for e in day["entries"]] == [entry["id"]]


def test_duplicates_are_questioned_but_not_after_a_delete(api, log):
    first = log().json()["entry"]
    twin = log(name="OATMEAL, 1 cup")
    assert twin.status_code == 409
    assert twin.json()["error"]["details"]["existing"]["id"] == first["id"]
    assert log(allow_duplicate=True).status_code == 201
    for entry in api.get("/api/days/today").json()["entries"]:
        api.delete(f"/api/entries/{entry['id']}")
    assert log().status_code == 201


def test_retries_are_safe_even_at_once_or_after_a_delete(api, log):
    with ThreadPoolExecutor(8) as pool:
        ids = {r.json()["entry"]["id"] for r in pool.map(lambda _: log(request_id="msg-1"), range(8))}
    assert len(ids) == 1
    api.delete(f"/api/entries/{ids.copy().pop()}")
    again = log(request_id="msg-1").json()
    assert again["entry"]["id"] in ids and again["entry"]["deleted_at"]
    assert again["day"]["count"] == 0


def test_delete_hides_everywhere_and_restore_brings_it_back(api, log):
    entry = log().json()["entry"]
    gone = api.delete(f"/api/entries/{entry['id']}").json()
    assert gone["day"]["calories"] == 0
    assert api.get("/api/foods?q=oat").json() == []
    assert api.delete(f"/api/entries/{entry['id']}").status_code == 404
    assert api.patch(f"/api/entries/{entry['id']}", json={"calories": 1}).status_code == 404
    assert api.post(f"/api/entries/{entry['id']}/restore").json()["day"]["calories"] == 150
    assert api.post("/api/entries/999/restore").status_code == 404


def test_a_late_snack_can_count_toward_the_day_before(api, log):
    entry = log(name="Toast", eaten_at="01:00", diary_date="previous").json()["entry"]
    assert (entry["day"], entry["eaten_at"]) == ("2026-03-19", "2026-03-20T01:00:00-05:00")
    url = f"/api/entries/{entry['id']}"
    assert api.patch(url, json={"diary_date": None}).json()["entry"]["day"] == "2026-03-20"
    api.patch(url, json={"diary_date": "previous"})
    assert api.patch(url, json={"eaten_at": "00:30"}).json()["entry"]["day"] == "2026-03-19"
    moved = api.patch(url, json={"eaten_at": "2026-03-18T20:00"}).json()["entry"]
    assert (moved["day"], moved["diary_date"]) == ("2026-03-18", None)


def test_travel_uses_the_callers_zone_and_never_moves_old_entries(api, log, clock):
    clock.now = datetime(2026, 3, 20, 23, 30, tzinfo=UTC)  # 6:30 pm in Chicago, already Saturday in Tokyo
    there = log(query="?timezone=Asia/Tokyo").json()
    assert there["entry"]["eaten_at"] == "2026-03-21T08:30:00+09:00"
    assert there["day"]["date"] == "2026-03-21" and there["day"]["is_today"]
    assert api.get("/api/days/today").json()["date"] == "2026-03-20"
    assert api.get("/api/days/today?timezone=Asia/Tokyo").json()["count"] == 1
    api.patch("/api/settings", json={"timezone": "Europe/Paris"})
    assert api.get("/api/days/2026-03-21").json()["count"] == 1


def test_a_new_default_target_never_changes_past_days(api, log, clock):
    log()
    clock.now = datetime(2026, 3, 25, 18, 0, tzinfo=UTC)
    api.patch("/api/settings", json={"target": {"calories": 1800}})
    targets = [d["targets"] for d in api.get("/api/days?n=6").json()]
    assert [t["calories"] for t in targets] == [2000] * 5 + [1800]
    assert targets[-1]["protein"] == 120
    assert api.get("/api/days/2020-01-01").json()["targets"]["calories"] == 2000


def test_one_day_target(api):
    day = api.patch("/api/days/2026-03-21/target", json={"calories": 2600}).json()
    assert day["targets"] == {**TARGET, "calories": 2600} and day["target_source"] == "override"
    assert api.patch("/api/days/today/target", json={}).status_code == 422
    assert api.delete("/api/days/2026-03-21/target").json()["target_source"] == "default"


def test_untracked_days_keep_their_meals_but_leave_the_averages(api, log):
    log(eaten_at="yesterday 12:00", calories=900)
    assert api.get("/api/trends").json()["nutrition"]["average_calories"] == 900
    day = api.put("/api/days/yesterday/status", json={"tracked": False, "note": "Travelling"}).json()
    assert (day["tracking_status"], day["note"], day["calories"]) == ("not_tracked", "Travelling", 900)
    assert api.get("/api/trends").json()["nutrition"]["average_calories"] is None
    assert api.put("/api/days/yesterday/status", json={"tracked": True}).json()["tracking_status"] == "tracked"


def test_weights_convert_and_correct(api):
    sent = {"value": 80, "unit": "kg", "measured_at": "2026-03-20T07:00:00-05:00", "source": "scale"}
    first = api.post("/api/weights", json=sent).json()
    assert first["weight"] == pytest.approx(176.37, abs=0.01) and first["weight_unit"] == "lb"
    second = api.post("/api/weights", json={**sent, "value": 81}).json()
    assert second["id"] == first["id"] and len(api.get("/api/weights").json()) == 1
    other = api.post("/api/weights", json={"value": 175}).json()
    assert (other["unit"], other["source"]) == ("lb", "manual")
    assert (
        api.post("/api/weights", json={"value": 175, "measured_at": "2026-03-19"}).json()["measured_at"] == "2026-03-19"
    )
    assert api.post("/api/weights", json={"value": 175, "measured_at": "2026-03-22"}).status_code == 422
    assert api.patch(f"/api/weights/{other['id']}", json={"measured_at": "2026-03-19"}).status_code == 409
    assert api.delete(f"/api/weights/{other['id']}").status_code == 200
    assert api.delete(f"/api/weights/{other['id']}").status_code == 404
    assert len(api.get("/api/weights?since=2026-03-20").json()) == 1


def test_goal(api):
    goal = {"target_weight": 170, "target_date": "2026-09-01"}
    assert api.patch("/api/settings", json={"goal": goal}).json()["error"]["code"] == "start_weight_required"
    api.post("/api/weights", json={"value": 180})
    saved = api.patch("/api/settings", json={"goal": goal}).json()["goal"]
    assert (saved["start_weight"], saved["start_date"]) == (180, "2026-03-20")
    assert api.get("/api/trends").json()["weight"]["planned_today"] == 180
    in_kg = api.patch("/api/settings", json={"weight_unit": "kg"}).json()["goal"]
    assert (in_kg["start_weight"], in_kg["unit"]) == (81.6, "kg")
    assert api.patch("/api/settings", json={"weight_unit": "lb"}).json()["goal"]["start_weight"] == 180
    assert api.patch("/api/settings", json={"goal": {**goal, "target_date": "2026-01-01"}}).status_code == 422
    assert api.patch("/api/settings", json={"goal": None}).json()["goal"] is None


def test_foods_finds_earlier_numbers(api, log):
    log(eaten_at="yesterday 08:00")
    log()
    log(name="100% juice", calories=90)
    assert api.get("/api/foods?q=OAT").json()[0]["times_logged"] == 2
    assert [f["name"] for f in api.get("/api/foods", params={"q": "0%"}).json()] == ["100% juice"]


@pytest.mark.parametrize(
    "bad",
    [{"calories": -1}, {"calories": "lots"}, {"name": "  "}, {"kcal": 5}, {"eaten_at": "someday"}, {"protein": 1e9}],
)
def test_refuses_bad_entries(log, bad):
    refused = log(**bad)
    assert refused.status_code == 422 and refused.json()["error"]["message"]


def test_patch_cannot_blank_a_required_field(api, log):
    entry = log(raw_input="x").json()["entry"]
    assert api.patch(f"/api/entries/{entry['id']}", json={"calories": None}).status_code == 422
    assert api.patch(f"/api/entries/{entry['id']}", json={"clearable": ["calories"]}).status_code == 422
    assert api.patch(f"/api/entries/{entry['id']}", json={"raw_input": None}).json()["entry"]["raw_input"] is None
    assert api.patch(f"/api/entries/{entry['id']}", json={}).status_code == 422


def test_fractions_add_up(log):
    log(calories=0.1)
    assert log(name="Tea", calories=0.2).json()["day"]["calories"] == 0.3


def test_export_has_everything(api, log):
    api.delete(f"/api/entries/{log().json()['entry']['id']}")
    assert api.get("/api/export").json()["entries"][0]["deleted_at"]


@pytest.mark.parametrize(
    "host", ["localhost:8084", "127.0.0.1", "[::1]:8084", "192.168.1.10:8084", "100.64.0.1", "food-diary", "pi.local"]
)
def test_local_addresses_are_allowed(api, host):
    assert api.get("/healthz", headers={"host": host}).status_code == 200


@pytest.mark.parametrize("host", ["evil.example.com", "8.8.8.8", "diary.example-tailnet.ts.net", ""])
def test_public_names_are_refused(api, host):
    assert api.get("/api/export", headers={"host": host}).status_code == 403


def test_named_host_can_be_allowed(diary, monkeypatch):
    from fastapi.testclient import TestClient
    from food_diary.app import create_app

    monkeypatch.setenv("ALLOWED_HOSTS", "diary.example-tailnet.ts.net, other.example.com")
    with TestClient(create_app(diary, backups=False), base_url="http://diary.example-tailnet.ts.net:8084") as client:
        assert client.get("/healthz").status_code == 200


@pytest.mark.parametrize(
    "headers", [{"origin": "https://evil.example.com"}, {"origin": "null"}, {"sec-fetch-site": "cross-site"}]
)
def test_other_websites_cannot_change_anything(api, headers):
    body = {"name": "x", "calories": 1, "protein": 1, "fiber": 1}
    assert api.post("/api/entries", json=body, headers=headers).status_code == 403
    assert api.post("/api/entries", json=body, headers={"origin": "http://localhost"}).status_code == 201
