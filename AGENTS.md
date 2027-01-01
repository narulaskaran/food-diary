# AGENTS.md

Read [PROJECT.md](PROJECT.md) first. It holds the requirements, design and decision log. Update it when a decision changes.

## Never commit personal data

This repository is public. Keep these out of code, tests, docs, commits and pull requests:

- real meals, weights, goals, targets, timezones of a real person, or anything derived from them
- databases, exports, photos and screenshots of a real diary
- names, emails, hostnames, IP addresses, home paths and tokens

Use made-up data: `Oatmeal, 1 cup`, a goal from 180 to 170 lb, `America/Chicago`, `/home/you`.

Turn on the commit check once per clone: `git config core.hooksPath .githooks`. Put your own words to block, such as server names, in `~/.config/food-diary/private-words.txt`. CI runs the same check, but by then a mistake is already public.

## Before you call a change done

```sh
uv sync
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest -q
node --test tests/web/*.test.mjs
python3 scripts/check_personal_data.py
```

To look at the page, run `uv run food-diary demo` and open http://localhost:8085. Screenshots come only from this demo and are saved as `docs/screenshots/demo-*.png`. `scripts/check_docker.sh` builds the image and logs a meal; it needs Docker.

## Rules that keep the numbers right

- Only the server opens the database. The web page, CLI, MCP and scripts all go through the same service functions.
- Every calculation lives on the server, once. The page draws what the API returns.
- `day` decides which day an entry counts toward. Never derive it again from a timestamp, and never convert it through UTC.
- No integration with a particular agent or device. Callers send readings; the diary stores them.
