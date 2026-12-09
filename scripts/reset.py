"""Delete the local database and uploaded files.

Usage:
    python -m scripts.reset          # asks for confirmation
    python -m scripts.reset --yes    # non-interactive
"""

from __future__ import annotations

import argparse

from app.config import settings


def main() -> None:
    parser = argparse.ArgumentParser(description="Reset the AskDocs local data store.")
    parser.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    args = parser.parse_args()

    if not args.yes:
        answer = input(
            f"This deletes {settings.db_path} and {settings.upload_path}. Continue? [y/N] "
        ).strip().lower()
        if answer not in ("y", "yes"):
            print("Cancelled.")
            return

    for path in (
        settings.db_path,
        settings.db_path.with_name(settings.db_path.name + "-wal"),
        settings.db_path.with_name(settings.db_path.name + "-shm"),
    ):
        path.unlink(missing_ok=True)

    uploads = settings.upload_path
    if uploads.exists():
        for item in sorted(uploads.rglob("*"), reverse=True):
            if item.is_file():
                item.unlink(missing_ok=True)
            elif item.is_dir():
                item.rmdir()
        uploads.rmdir()

    print("Local database and uploads removed. Run `python -m scripts.seed` to rebuild.")


if __name__ == "__main__":
    main()
