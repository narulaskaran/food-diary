# API

JSON over HTTP. The full machine-readable description is at `/api/openapi.json`.

Errors look like `{"error": {"code": "...", "message": "...", "details": ...}}`, and the message says what to do. Unknown fields are refused, so a typo never loses data silently.

Add `?timezone=Asia/Tokyo` to any call when the person is away from home. It decides what "today" and a time without an offset mean. Otherwise the home timezone is used.

## Log a meal

```sh
curl http://localhost:8084/api/entries -H 'Content-Type: application/json' -d '{
  "name": "Oatmeal, 1 cup", "calories": 150, "protein": 5, "fiber": 4
}'
```

The answer has the saved `entry` and the whole `day`: totals, target, what is left and advice.

| Optional field | Meaning |
|---|---|
| `eaten_at` | `13:30`, `yesterday 21:00`, or a full date and time. Default: now |
| `diary_date` | Count it toward another day: `previous`, `next` or a date at most one day away |
| `source` | Where the numbers come from, such as `label`, `photo` or `estimate` (default) |
| `is_estimate` | Default: judged from `source` |
| `raw_input` | The person's own words |
| `request_id` | Any unique text. Sending it again returns the first entry and never logs twice |
| `allow_duplicate` | The same name twice in a day answers `409 possible_duplicate` unless this is `true` |

## Everything else

| Call | What it does |
|---|---|
| `GET /api/days/today` | One day with its entries. Also `yesterday` or a date |
| `GET /api/days?end=today&n=30` | Totals for each of several days |
| `PATCH /api/entries/12` | Change the fields you send |
| `DELETE /api/entries/12`, `POST /api/entries/12/restore` | Delete, and undo |
| `GET /api/foods?q=oat` | How a food was logged before |
| `GET /api/trends` | 14-day averages, and the weight trend, plan and pace |
| `PATCH /api/days/today/target`, `DELETE` | Change one day's target, or go back to the default |
| `PUT /api/days/today/status` | `{"tracked": false, "note": "Travel day"}` leaves a day out of the averages |
| `GET /api/export` | Everything |

## Weight

```sh
curl http://localhost:8084/api/weights -H 'Content-Type: application/json' -d '{
  "value": 180.5, "unit": "lb", "measured_at": "2026-03-20T07:00:00-05:00", "source": "scale"
}'
```

Only `value` is required. Sending the same `source` and `measured_at` again corrects that reading, so a script can safely repeat itself. `GET /api/weights?since=2026-03-01` lists them; `PATCH` and `DELETE /api/weights/3` change one.

## MCP

The same diary is an MCP server at `/mcp` (streamable HTTP, no sign-in). Its tools do what the calls here do, with the same checks:

`log_food`, `past_foods`, `get_day`, `get_trends`, `edit_food`, `delete_food`, `restore_food`, `log_weight`, `list_weights`, `delete_weight`, `set_day_target`, `set_day_tracked`, `get_settings`, `update_settings`

## Settings

`GET /api/settings`, and `PATCH` with any of:

```json
{
  "timezone": "America/Chicago",
  "weight_unit": "lb",
  "target": {"calories": 2000, "protein": 120, "fiber": 30},
  "goal": {"target_weight": 170, "target_date": "2026-09-01"}
}
```

Until `timezone` and `target` are set, other calls answer `409 setup_required`. A new target applies from today; past days keep theirs. `"goal": null` removes the goal.
