"""HTTP: routes, request checks and protection against other websites."""

import ipaddress
import os
import threading
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, ClassVar, Literal

from fastapi import Depends, FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from starlette.exceptions import HTTPException

from .db import connect, daily_backup, prepare
from .errors import ApiError
from .services import Diary

WEB = Path(os.environ.get("FOOD_DIARY_WEB", Path(__file__).parents[2] / "web"))
TAILNET = ipaddress.ip_network("100.64.0.0/10")

Amount = Annotated[float, Field(ge=0, le=100_000, allow_inf_nan=False)]
Weight = Annotated[float, Field(gt=0, le=2_000, allow_inf_nan=False)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Notes = Annotated[str, Field(max_length=10_000)]
Short = Annotated[str, Field(max_length=60)]


class Body(BaseModel):
    """Unknown fields are refused, so that a misspelled one is an error and not silently lost."""

    model_config = ConfigDict(extra="forbid")

    def given(self) -> dict[str, Any]:
        return self.model_dump(exclude_unset=True)


class Changes(Body):
    """A PATCH. Leaving a field out keeps it; only some fields can be cleared with null."""

    clearable: ClassVar[set[str]] = set()

    @model_validator(mode="after")
    def no_stray_nulls(self) -> "Changes":
        for field in self.model_fields_set:
            if getattr(self, field) is None and field not in self.clearable:
                raise ValueError(f"{field} cannot be null. Leave it out to keep it.")
        return self


class NewEntry(Body):
    name: Name
    calories: Amount
    protein: Amount
    fiber: Amount
    eaten_at: Short | None = None
    diary_date: Short | None = None
    source: Label | None = None
    is_estimate: bool | None = None
    raw_input: Notes | None = None
    request_id: Annotated[str, Field(min_length=1, max_length=200)] | None = None
    allow_duplicate: bool = False


class EntryChanges(Changes):
    clearable: ClassVar[set[str]] = {"diary_date", "raw_input"}
    name: Name | None = None
    calories: Amount | None = None
    protein: Amount | None = None
    fiber: Amount | None = None
    eaten_at: Short | None = None
    diary_date: Short | None = None
    source: Label | None = None
    is_estimate: bool | None = None
    raw_input: Notes | None = None


class TargetChanges(Changes):
    calories: Amount | None = None
    protein: Amount | None = None
    fiber: Amount | None = None


class Status(Body):
    tracked: bool
    note: Notes | None = None


class NewWeight(Body):
    value: Weight
    unit: Literal["lb", "kg"] | None = None
    measured_at: Short | None = None
    source: Label | None = None


class WeightChanges(Changes):
    value: Weight | None = None
    unit: Literal["lb", "kg"] | None = None
    measured_at: Short | None = None


class Goal(Body):
    target_weight: Weight
    target_date: Short
    start_weight: Weight | None = None
    start_date: Short | None = None
    unit: Literal["lb", "kg"] | None = None


class SettingsChanges(Changes):
    clearable: ClassVar[set[str]] = {"goal"}
    timezone: Short | None = None
    weight_unit: Literal["lb", "kg"] | None = None
    target: TargetChanges | None = None
    goal: Goal | None = None


Timezone = Annotated[str | None, Query(description="Where the person is now, such as America/Chicago", max_length=60)]


def host_allowed(host: str, allowed: set[str]) -> bool:
    """Refuse public names, so that a website cannot point its own name at this server and read the diary."""
    name = host.rsplit(":", 1)[0] if not host.endswith("]") else host
    name = name.strip("[]").rstrip(".").lower()
    if name in allowed:
        return True
    try:
        address = ipaddress.ip_address(name)
        return address.is_private or address.is_loopback or (address.version == 4 and address in TAILNET)
    except ValueError:
        # Names without a dot and .local names only exist on the local network.
        return bool(name) and ("." not in name or name.endswith((".localhost", ".local")))


def same_site(request: Request) -> bool:
    """Whether a browser sent this from our own page. Agents and scripts send neither header."""
    origin = request.headers.get("origin")
    if origin is not None:
        return origin.split("://", 1)[-1].lower() == request.headers.get("host", "").lower()
    return request.headers.get("sec-fetch-site", "none") in ("same-origin", "none")


def failure(status: int, code: str, message: str, details: Any = None) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message, "details": details}}, status)


def create_app(diary: Diary, backups: bool = True) -> FastAPI:
    allowed_hosts = {h.strip().lower() for h in os.environ.get("ALLOWED_HOSTS", "").split(",") if h.strip()}

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        prepare(diary.path)
        stop = threading.Event()

        def keep_backups() -> None:
            while True:
                try:
                    daily_backup(diary.path)
                except Exception as error:  # a full disk must not stop meals from being logged
                    print(f"Backup failed: {error}", flush=True)
                if stop.wait(3600):
                    return

        if backups:
            threading.Thread(target=keep_backups, daemon=True).start()
        yield
        stop.set()

    app = FastAPI(title="Food Diary", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url="/api/openapi.json")

    @app.middleware("http")
    async def protect(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        """The one access check. Every route passes through it, so a password would go here too."""
        if not host_allowed(request.headers.get("host", ""), allowed_hosts):
            message = "This address is not allowed. Add its name to ALLOWED_HOSTS."
            response: Response = failure(403, "host_not_allowed", message)
        elif request.method not in ("GET", "HEAD") and not same_site(request):
            response = failure(403, "cross_site", "Changes from other websites are refused.")
        else:
            response = await call_next(request)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api") else "no-cache"
        return response

    @app.exception_handler(ApiError)
    async def api_error(_: Request, error: ApiError) -> JSONResponse:
        return failure(error.status, error.code, error.message, error.details)

    @app.exception_handler(RequestValidationError)
    async def bad_request(_: Request, error: RequestValidationError) -> JSONResponse:
        problems = [f"{'.'.join(str(p) for p in e['loc'][1:]) or 'body'}: {e['msg']}" for e in error.errors()]
        return failure(422, "invalid", "; ".join(problems))

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, error: HTTPException) -> JSONResponse:
        return failure(error.status_code, "http_error", str(error.detail))

    @app.get("/healthz")
    def health() -> dict[str, bool]:
        with connect(diary.path) as db:
            db.execute("SELECT 1 FROM settings LIMIT 1")
        return {"ok": True}

    @app.get("/api/settings")
    def get_settings() -> Any:
        return diary.settings()

    @app.patch("/api/settings")
    def patch_settings(body: SettingsChanges, timezone: Timezone = None) -> Any:
        return diary.update_settings(body.given(), timezone)

    ready = [Depends(diary.require_setup)]

    @app.post("/api/entries", status_code=201, dependencies=ready)
    def log(body: NewEntry, timezone: Timezone = None) -> Any:
        return diary.log(body.given(), timezone)

    @app.patch("/api/entries/{entry_id}", dependencies=ready)
    def edit(entry_id: int, body: EntryChanges, timezone: Timezone = None) -> Any:
        return diary.edit(entry_id, body.given(), timezone)

    @app.delete("/api/entries/{entry_id}", dependencies=ready)
    def delete(entry_id: int, timezone: Timezone = None) -> Any:
        return diary.delete(entry_id, timezone)

    @app.post("/api/entries/{entry_id}/restore", dependencies=ready)
    def restore(entry_id: int, timezone: Timezone = None) -> Any:
        return diary.restore(entry_id, timezone)

    @app.get("/api/foods", dependencies=ready)
    def foods(q: Annotated[str, Query(min_length=1)], limit: Annotated[int, Query(ge=1, le=100)] = 8) -> Any:
        return diary.foods(q.strip(), limit)

    @app.get("/api/days", dependencies=ready)
    def days(end: str = "today", n: Annotated[int, Query(ge=1, le=366)] = 30, timezone: Timezone = None) -> Any:
        return diary.days(end, n, timezone)

    @app.get("/api/days/{day}", dependencies=ready)
    def one_day(day: str, timezone: Timezone = None) -> Any:
        return diary.day(day, timezone)

    @app.put("/api/days/{day}/status", dependencies=ready)
    def status(day: str, body: Status, timezone: Timezone = None) -> Any:
        return diary.set_status(day, body.tracked, body.note, timezone)

    @app.patch("/api/days/{day}/target", dependencies=ready)
    def set_target(day: str, body: TargetChanges, timezone: Timezone = None) -> Any:
        return diary.set_target(day, body.given(), timezone)

    @app.delete("/api/days/{day}/target", dependencies=ready)
    def clear_target(day: str, timezone: Timezone = None) -> Any:
        return diary.clear_target(day, timezone)

    @app.get("/api/trends", dependencies=ready)
    def trends(timezone: Timezone = None) -> Any:
        return diary.trends(timezone)

    @app.get("/api/weights", dependencies=ready)
    def weights(
        since: str | None = None, limit: Annotated[int, Query(ge=1, le=10_000)] = 1000, timezone: Timezone = None
    ) -> Any:
        return diary.weights(since, limit, timezone)

    @app.post("/api/weights", status_code=201, dependencies=ready)
    def log_weight(body: NewWeight, timezone: Timezone = None) -> Any:
        return diary.log_weight(body.given(), timezone)

    @app.patch("/api/weights/{weight_id}", dependencies=ready)
    def edit_weight(weight_id: int, body: WeightChanges, timezone: Timezone = None) -> Any:
        return diary.edit_weight(weight_id, body.given(), timezone)

    @app.delete("/api/weights/{weight_id}", dependencies=ready)
    def delete_weight(weight_id: int) -> Any:
        return diary.delete_weight(weight_id)

    @app.get("/api/export")
    def export() -> Any:
        return diary.export()

    if WEB.is_dir():
        app.mount("/", StaticFiles(directory=WEB, html=True), name="web")
    return app
