"""The food-diary command, which runs inside the container: serve, back up, import."""

import argparse
import os
from datetime import UTC, datetime
from pathlib import Path

from .db import backup, prepare


def database() -> Path:
    return Path(os.environ.get("FOOD_DIARY_DATA", "data")) / "food-diary.db"


def serve(args: argparse.Namespace) -> None:
    import uvicorn

    from .app import create_app
    from .services import Diary

    # No access log: addresses such as /api/foods?q=... contain what someone ate.
    uvicorn.run(create_app(Diary(database())), host=args.host, port=args.port, access_log=False, log_level="warning")


def import_old(args: argparse.Namespace) -> None:
    from .errors import ApiError
    from .importer import import_legacy
    from .times import zone

    try:
        calories, protein, fiber = (float(part) for part in args.target.split(","))
        result = import_legacy(
            args.file, database(), zone(args.timezone), {"calories": calories, "protein": protein, "fiber": fiber}
        )
    except ValueError:
        raise SystemExit("--target needs three numbers, such as 2000,120,30.") from None
    except ApiError as error:
        raise SystemExit(error.message) from None
    replaced = result.pop("replaced_weigh_ins")
    print("Imported and checked every day against the old diary:")
    for name, count in result.items():
        print(f"  {name.replace('_', ' ')}: {count}")
    for weight in replaced:
        print(f"  left out weigh-in #{weight['id']} ({weight['date']}): a later one has the same source and time")


def make_backup(_: argparse.Namespace) -> None:
    if not database().exists():
        raise SystemExit("There is no diary yet.")
    prepare(database())
    print(backup(database(), f"manual-{datetime.now(UTC):%Y%m%dT%H%M%S}"))


def main() -> None:
    parser = argparse.ArgumentParser(prog="food-diary", description=__doc__)
    commands = parser.add_subparsers(required=True)
    command = commands.add_parser("serve", help="run the server")
    command.add_argument("--host", default="127.0.0.1")
    command.add_argument("--port", type=int, default=8084)
    command.set_defaults(run=serve)
    command = commands.add_parser("backup", help="save a copy of the diary in the backups folder")
    command.set_defaults(run=make_backup)
    command = commands.add_parser("import-legacy", help="import a diary from the older, shared-file app")
    command.add_argument("file", type=Path)
    command.add_argument("--timezone", required=True, help="for old times that do not say, such as America/Chicago")
    command.add_argument("--target", required=True, help="the old default: calories,protein,fiber")
    command.set_defaults(run=import_old)
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
