# Food Diary: project plan

Living document. A choice is final only once it is in the [decision log](#5-decision-log).

## 1. Investigation and research

The starting point is an older private app: a FastAPI server, one SQLite file, a single-page web UI, and a command-line tool used by an AI agent. It works. The problems are in how the pieces connect.

| Finding | Consequence |
|---|---|
| The CLI inserts into SQLite directly. The web app only reads and deletes | Validation, duplicate checks and day rules live in the CLI, so no other client gets them |
| The schema is created in two places, and the web app reads three tables it never creates | A fresh install fails until the CLI has run |
| Default targets are copied in two files. The weight goal is a constant in the page's JavaScript | Changing a goal is a code change |
| Averages, pace and projections are computed in the browser | An agent cannot ask "am I on track?" and get the page's answer |
| Timezone comes from a file owned by another project | The app cannot run alone |
| Any website open in a browser on the same network could try to call the API | It needs browser protection even without a password |
| Code sits in the same folder as the database | It could not safely be put in Git |

The importer must cope with data written by several earlier versions: times with and without an offset, with a space instead of `T`, with fractional seconds or without seconds; weights with only a date; fractional amounts; negative corrections; old `status` values; and weigh-ins that share a source and date.

Scale: one person's meals, at most a few thousand rows a year. SQLite in one process is enough.

## 2. Product requirements

**Promise:** tell any agent what you ate, and see an honest picture of your day and your trend.

### v1

- Log, edit, delete and restore meals: name, calories, protein, fiber, time, source and the original words.
- Count a meal toward the previous or next day without changing its real time.
- Log, edit and delete weigh-ins in lb or kg, from any source.
- Daily targets, with overrides for single days. Changing the default never changes past days.
- An optional weight goal, with the planned path, current pace and projection.
- Mark a day as not tracked, which keeps its meals but leaves it out of averages.
- Look up how a food was logged before, to reuse its numbers.
- The current web page, including its desktop and phone layouts, plus first-run setup, settings and undo after delete.
- A `food` command, an MCP server, a skill file that can be handed to any agent, and an importer for the existing database.
- Export everything as JSON, and a daily local backup.

### Later

- Webhooks, an optional password, more nutrients.
- Page ideas already raised: a simpler day strip, more visible unlogged days, time-of-day patterns.

### Out

- Estimating nutrition, reading photos or calling a model. The agent does that.
- A food database or barcode lookup.
- Integrations with particular wearables or agents. They call the API.
- Several people in one install, social features, medical advice.

## 3. Technical design

### 3.1 Shape

One container and one process, with one SQLite file in a mounted `/data`.

```
any agent ── food CLI ──┐
scripts, shortcuts ─────┼── HTTP API ── services ── SQLite (/data/food-diary.db)
MCP clients ────────────┤                  │
web page ───────────────┘                  └── calculations
```

```
server/food_diary/
  app.py          routes, browser protection, static files
  models.py       what callers may send, and its limits
  mcp_tools.py    the MCP tools
  services.py     every read and write; the only code that runs SQL
  calc.py         pure functions: totals, stats, advice, trend, pace
  times.py        pure functions: parsing, zones, day rules
  db.py           connection, numbered migrations, backup
  importer.py     one-time import of the older database
  demo.py         the made-up diary
web/              index.html and plain JavaScript, no build step
cli/food          one Python file, standard library only
skills/food-diary/SKILL.md
tests/
Dockerfile  compose.yaml
```

Python 3.13 and FastAPI, as today. Dependencies are pinned. The page keeps plain JavaScript.

### 3.2 Data

```sql
entries(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  calories REAL NOT NULL, protein REAL NOT NULL, fiber REAL NOT NULL,  -- the API requires >= 0
  eaten_at TEXT NOT NULL,        -- 2027-01-01T19:30:00-06:00, always with an offset
  diary_date TEXT,               -- set only when it counts toward another day
  day TEXT GENERATED,            -- COALESCE(diary_date, date part of eaten_at), indexed
  source TEXT NOT NULL,          -- free text, e.g. estimate, photo, label, restaurant
  is_estimate INTEGER NOT NULL,
  raw_input TEXT, request_id TEXT UNIQUE,
  created_at, updated_at, deleted_at )
weights(
  id, value REAL, unit TEXT,     -- stored as entered, converted when read
  measured_at TEXT,              -- with an offset, or a date alone when that is all we know
  source TEXT NOT NULL, created_at, updated_at,
  UNIQUE(source, measured_at) )
target_defaults(effective_from TEXT PRIMARY KEY, calories, protein, fiber)
target_overrides(day TEXT PRIMARY KEY, calories, protein, fiber)
day_status(day TEXT PRIMARY KEY, tracked INTEGER, note)
settings(key TEXT PRIMARY KEY, value TEXT)   -- timezone, weight unit, goal
```

A day's target is its override, otherwise the newest default with `effective_from` on or before that day, otherwise the oldest default.

SQLite runs in WAL mode with a busy timeout. Migrations use `PRAGMA user_version`, each in a transaction, after an automatic backup.

**Backups** use SQLite's backup API, never a file copy, because copying a live WAL database can produce a broken one. The server makes one a day and keeps the newest 14 in `/data/backups`. To undo a failed upgrade: stop the container, put back the pre-migration backup, and run the previous image.

**Deleted entries** are ignored by every read, total, lookup and duplicate check. Only restore and `request_id` retries can see them.

### 3.3 Time and days

- **Time is optional.** Without one, the server uses the current time.
- **Zone:** the request's `timezone`, otherwise the default chosen at setup. A time with its own offset is used as given. A local time without an offset is read in that zone.
- **Travel:** the caller sends `timezone`, on reads of `today` and trends as well as on writes. The diary keeps no travel state. The web page sends the device's zone, so "today" is right on a phone that has travelled.
- **Stored once:** an entry keeps the offset it was logged with, and its day never moves when a zone setting changes.
- **Rejected with a clear message:** times more than 5 minutes in the future, local times skipped by a clock change, and a `diary_date` more than one day from the real date. For a local time that happens twice, the first is used.

### 3.4 API

JSON under `/api`. Examples are in [docs/api.md](docs/api.md). Errors are `{"error": {"code", "message", "details"}}`, with messages an agent can act on.

| Endpoint | Purpose |
|---|---|
| `POST /api/entries` | Log a meal |
| `PATCH /api/entries/{id}`, `DELETE /api/entries/{id}` | Change the given fields; soft delete |
| `POST /api/entries/{id}/restore` | Undo a delete |
| `GET /api/foods?q=` | Earlier entries of a food, with their numbers |
| `GET /api/days/{day}` | Entries, totals, target, what is left and advice. `today` is accepted |
| `GET /api/days?end=&n=` | Totals per day for the strip and chart |
| `PUT /api/days/{day}/status` | Tracked or not tracked |
| `PATCH`, `DELETE /api/days/{day}/target` | Override a day, keeping fields not given; or go back to the default |
| `GET /api/trends` | Everything the two trend cards draw: 14-day stats, weigh-ins since the goal began, smoothed line, plan, pace, pace needed, projection |
| `GET`, `POST /api/weights`; `PATCH`, `DELETE /api/weights/{id}` | Weigh-ins |
| `GET`, `PATCH /api/settings` | Timezone, units, default target, goal |
| `GET /api/export`, `GET /healthz` | Full JSON export; liveness |

- **One call to log and report:** writes to entries return the entry and the updated day.
- **Safe retries:** `request_id` is optional. Repeating one returns the original entry, even if it has since been deleted or two requests arrive at once.
- **Likely duplicates:** the same name on the same day, ignoring case, returns `409` with the full existing entry in `error.details`. `allow_duplicate: true` logs it anyway.
- **Moving days:** `diary_date` can be set or cleared on create and edit. Changing an entry's date clears it unless the same request sets it.
- **Weights:** repeating a `source` and `measured_at` updates the value and unit of that reading.
- **Day lists** give each day's `calories`, `protein`, `fiber`, `count`, `targets` and `tracking_status` (`tracked` or `not_tracked`). Totals still include the meals of an untracked day.
- **New default target:** applies from today in the request's zone. Past days keep theirs.
- **Setup:** until a timezone and default target are set, `GET /api/settings` returns `200` with `setup_complete: false`, and other data calls return `409 setup_required`.  The page and an agent finish setup with the same `PATCH`.

### 3.5 Calculations

`calc.py` is a port of the current JavaScript, checked against the same cases before the JavaScript is removed. The rules stay the same:

- On target allows 5% over. Averages use finished, logged, tracked days only.
- One weigh-in per day, the latest. Pace is a straight-line fit over 30 days. It needs 3 weigh-in days spanning 14 days, the latest within the past 7.
- Without a goal, the page shows weight and pace but no plan or needed pace.

### 3.6 Access

There is no password in v1. The app is for a laptop or a home server, and **anyone who can reach the port can read and change the diary**. The README says so plainly.

- Compose publishes on `127.0.0.1`. `BIND_ADDRESS` opens it to a home network or a private network such as Tailscale. The docs warn against port forwarding, public servers and public proxies.
- **Other websites stay out.** The server accepts a `Host` only if it is `localhost`, a private address, or listed in `ALLOWED_HOSTS`. A browser request that changes data must come from the same origin. There is no CORS. Agents and scripts are unaffected, and the user never sees any of this.
- All stored text is untrusted. The page escapes every string it shows, and a content security policy blocks inline scripts.
- The container runs as a normal user with a read-only system. Data lives in a Docker volume, or in a folder when `DATA_DIR` is set, with `DIARY_USER` saying who owns it. Meals and weights are never logged.
- Backups hold the whole diary. The docs say to protect them like the diary itself.
- All routes pass through one access check, so a password can be added later without changing them.

### 3.7 CLI, skill and MCP

`food` keeps its current commands (`log`, `day`, `prior`, `edit`, `delete`, `weight`, `target`, `now`) so an existing agent needs little change, and adds `restore`, `trends`, `goal`, `untrack` and `track`, a standing default for `target`, and `--json`. `food weight` also takes `--unit`, `--at` and `--source`, for scripts. It reads `FOOD_DIARY_URL` and an optional `FOOD_DIARY_TIMEZONE`, and holds no rules of its own.

`SKILL.md` covers how to log, estimate and correct. Personal shorthand ("my usual coffee") stays in the agent's own memory.

The MCP tools at `/mcp` mirror the API, without the list of days, the export and editing a weigh-in. They refuse unknown arguments, and the server keeps no session, so a restart never disconnects an agent.

### 3.8 Import and switch-over

`food-diary import-legacy old.db --timezone <zone>` opens the old file read-only and writes a new database.

- Keeps entry ids, diary dates, source labels, target overrides and untracked days. Every entry is kept, whatever its old `status`, including negative corrections.
- Takes the old default target as an option and applies it from the first day, so past days keep the target they showed.
- Adds the given zone's offset to times that lack one, keeping the clock time and day. Dates without a time stay dates.
- Where weigh-ins share a source and timestamp, keeps the one with the highest id, which is the one the old chart drew. The import lists the others.
- Compares counts, calories, protein, fiber and target **for every day**, to four decimal places, and the weight used for each day. Any difference fails the import.

Switch-over: rehearse on a copy, stop the writers, import, compare, start the new app on the old port, then move the agent to the new CLI. The old app and database stay untouched for rollback. Meals logged after the switch would have to be re-entered if it is rolled back.

### 3.9 Keeping personal data out

- Databases, exports and backups are ignored by Git, and the importer writes only to the data folder.
- Tests use a small synthetic database that has every quirk listed in section 1. Checks against a real diary run locally and are never committed, including their output.
- A test run in CI and before each commit fails on database files, email addresses, home paths, private addresses and tailnet names. Each contributor can add their own private word list, kept outside the repository.

### 3.10 Repository checks

- **Every pull request:** tests, lint and type checks; the personal-data check; and a Docker build that starts empty, logs a meal and reads it back.
- **Security:** GitHub secret scanning, CodeQL, and weekly Dependabot updates. Minor updates merge once checks pass; major ones wait for review. Workflows are read-only by default and pin third-party actions.
- **`main`:** changes arrive by pull request with passing checks.

### 3.11 Phases

1. **Server:** repository checks first, then schema, services, calculations, API, browser protection, importer and tests.
2. **Clients and README:** web page on the new API with setup, settings and undo; CLI; skill; Compose. Made-up demo data that one command loads, screenshots taken from it, and a short README a person can follow.
3. **Switch the private deployment over.**
4. **MCP:** streamable HTTP at `/mcp`, using the same services. It does not depend on phase 3.

There are no versioned releases or published images. People clone the repository and run Compose, which builds the image.

Done means: a fresh clone runs with one command; an agent given only the skill and the URL can log, correct and report a meal; the API, page and CLI show the same numbers; and the import matches every day.

## 4. Tradeoffs

| Choice | Alternative | What it costs |
|---|---|---|
| Keep Python and FastAPI | Rewrite in TypeScript | No shared types with the page. Avoids rewriting working code |
| Server is the only writer | Keep sharing the SQLite file | Logging needs the server running. One set of rules for every client |
| Calculations on the server | Keep them in the browser | A port with parity tests. Agents and the page agree |
| Soft delete | Delete for good | Every read must skip deleted rows, so they all go through one view |
| No password | A token for every browser and agent | Relies on the network being trusted. Nothing to set up |
| Import to a new database | Upgrade the old file in place | A short pause in logging. Clean schema and easy rollback |
| CLI before MCP | MCP first | MCP-only clients waited. The existing agent could switch sooner |
| MCP answers as text only | Structured output too | Clients that want typed output must parse JSON. Agents do not read every answer twice |

## 5. Decision log

| Date | Decision |
|---|---|
| 2027-01-01 | Separate repository, independent of any agent. The skill ships here |
| 2027-01-01 | The API is the core. CLI, page and later MCP sit on top |
| 2027-01-01 | No wearable integration. Callers send weights through the API |
| 2027-01-01 | No password in v1. The network is the boundary, and a password can be added later |
| 2027-01-01 | The repository is public from the start, and holds only code and made-up data |
| 2027-01-01 | No versioned releases for now. Demo data, screenshots and a clear README are part of phase 2 |
| 2027-01-01 | Deleting on the page is immediate, with Undo, instead of asking first. Deletes are soft, so nothing is lost |
| 2027-01-01 | Data is in a Docker volume by default, so that one command works on any computer. A folder is a setting |
| 2027-01-01 | Entry time is optional and defaults to now. Setup requires a default timezone |

## 6. Open questions

None at the moment.

## 7. Review notes

2027-01-01: three independent reviews covered data correctness, security and operations, and the API from each client's side. Accepted findings are folded in above. Not adopted:

- **Requiring a token.** See the decision log.
- **Starting a new default target tomorrow.** People changing a target usually mean today as well.
- **Resetting SQLite's id counter after import.** SQLite already advances it when ids are inserted; tested.
