"""The MCP tools over real HTTP requests, through the same access check as everything else."""

import json

import pytest
from conftest import TARGET

HEADERS = {"Accept": "application/json, text/event-stream"}


@pytest.fixture
def rpc(fresh):
    def send(method, params=None, headers=None):
        body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
        return fresh.post("/mcp", json=body, headers={**HEADERS, **(headers or {})})

    return send


@pytest.fixture
def call(rpc):
    def send(tool, **arguments):
        result = rpc("tools/call", {"name": tool, "arguments": arguments}).json()["result"]
        text = result["content"][0]["text"]
        return text if result.get("isError") else json.loads(text)

    return send


@pytest.fixture
def ready(call):
    call("update_settings", home_timezone="America/Chicago", **TARGET)
    return call


OATS = {"name": "Oatmeal, 1 cup", "calories": 150, "protein": 5, "fiber": 4}


def test_connecting_lists_the_tools(rpc):
    client = {"name": "test", "version": "1"}
    hello = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": client}).json()
    assert "past_foods" in hello["result"]["instructions"]
    tools = {t["name"]: t for t in rpc("tools/list").json()["result"]["tools"]}
    assert len(tools) == 14 and all(t["description"] for t in tools.values())
    assert tools["get_day"]["annotations"]["readOnlyHint"] is True
    assert set(tools["log_food"]["inputSchema"]["required"]) == set(OATS)
    assert tools["log_food"]["inputSchema"]["additionalProperties"] is False


def test_setup_then_log_correct_and_undo(call, fresh):
    assert "update_settings" in call("log_food", **OATS)
    assert call("get_settings")["setup_complete"] is False
    assert call("update_settings", home_timezone="America/Chicago", **TARGET)["setup_complete"] is True
    logged = call("log_food", **OATS, eaten_at="08:00", source="label", request_id="m1")
    assert logged["entry"]["eaten_at"] == "2026-03-20T08:00:00-05:00" and logged["day"]["left"]["calories"] == 1850
    assert call("log_food", **OATS, request_id="m1")["entry"]["id"] == logged["entry"]["id"]
    assert "already logged" in call("log_food", **OATS)
    assert call("log_food", **OATS, allow_duplicate=True)["day"]["count"] == 2
    entry_id = logged["entry"]["id"]
    edited = call("edit_food", entry_id=entry_id, calories=180)["entry"]
    assert edited["calories"] == 180 and edited["source"] == "label"
    assert call("delete_food", entry_id=entry_id)["day"]["count"] == 1
    assert call("restore_food", entry_id=entry_id)["day"]["count"] == 2
    assert call("past_foods", query="oat")["foods"][0]["name"] == OATS["name"]
    # The page and the tools show the same day.
    assert call("get_day") == fresh.get("/api/days/today").json()
    assert call("get_trends") == fresh.get("/api/trends").json()


def test_targets_tracking_weight_and_goal(ready):
    assert ready("set_day_target", calories=1900)["targets"] == {**TARGET, "calories": 1900}
    assert ready("set_day_target", use_default=True)["targets"] == TARGET
    assert ready("set_day_tracked", tracked=False, note="Trip")["tracking_status"] == "not_tracked"
    assert ready("set_day_tracked", tracked=True)["tracking_status"] == "tracked"
    weight = ready("log_weight", value=180, source="scale")
    assert ready("list_weights")["weights"] == [weight]
    goal = {"target_weight": 170, "target_date": "2026-09-01"}
    assert ready("update_settings", goal=goal)["goal"]["start_weight"] == 180
    assert ready("update_settings", remove_goal=True)["goal"] is None
    assert ready("delete_weight", weight_id=weight["id"])["id"] == weight["id"]


def test_travel(ready):
    assert ready("log_food", **OATS, timezone="Asia/Tokyo")["entry"]["day"] == "2026-03-21"


@pytest.mark.parametrize(
    ("tool", "arguments", "words"),
    [
        ("log_food", {**OATS, "calories": -1}, "calories"),
        ("log_food", {**OATS, "name": "  "}, "name"),
        ("log_food", {**OATS, "eaten_at": "25:00"}, "Cannot read the time"),
        ("log_food", {**OATS, "time": "08:00"}, "time"),
        ("edit_food", {"entry_id": 99, "calories": 1}, "no entry #99"),
        ("edit_food", {"entry_id": 99}, "no entry #99"),
        ("set_day_target", {}, "Nothing to change"),
        ("set_day_target", {"calories": 1, "use_default": True}, "not both"),
        ("update_settings", {}, "Nothing to change"),
        ("log_weight", {"value": 0}, "value"),
    ],
)
def test_mistakes_explain_themselves(ready, tool, arguments, words):
    answer = ready(tool, **arguments)
    assert isinstance(answer, str) and words in answer


def test_other_websites_and_names_are_refused(rpc):
    assert rpc("tools/list", headers={"Origin": "https://example.com"}).status_code == 403
    assert rpc("tools/list", headers={"Host": "example.com"}).status_code == 403
