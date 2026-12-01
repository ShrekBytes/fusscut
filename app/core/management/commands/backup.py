"""Copy the whole database, safely while the portal is running (SQLite's online backup, never a file copy).

    manage.py backup /path/portal-2026-12-01.sqlite3
    manage.py backup > portal-2026-12-01.sqlite3      # no path, or -, writes the copy to standard output

The copy is checked before it is kept, and a file only appears under its name once it is complete.
"""
import os
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connection


def check(path):
    """Raise CommandError unless path is a sound Office Portal database."""
    try:
        with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as db:
            ok = db.execute("pragma integrity_check").fetchone()[0] == "ok"
            ok = ok and db.execute("select 1 from sqlite_master where name = 'core_user'").fetchone()
    except sqlite3.DatabaseError:
        ok = False
    if not ok:
        raise CommandError(f"{path} is not a sound Office Portal database.")


class Command(BaseCommand):
    help = "Back up the database while the portal runs, to a file or standard output."

    def add_arguments(self, parser):
        parser.add_argument("path", nargs="?", default="-", help="Where to write the copy (- for standard output)")

    def handle(self, *args, path, **opts):
        connection.ensure_connection()
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "portal.sqlite3"
            with sqlite3.connect(copy) as dest:
                connection.connection.backup(dest)
            dest.close()
            check(copy)
            if path == "-":
                with open(copy, "rb") as f:
                    shutil.copyfileobj(f, sys.stdout.buffer)
                sys.stdout.buffer.flush()
                return
            target = Path(path)
            part = target.with_name(target.name + ".part")
            shutil.copyfile(copy, part)
            os.replace(part, target)
