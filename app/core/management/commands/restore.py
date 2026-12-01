"""Replace all of the portal's data with a backup made by `manage.py backup`. Stop the portal first.

    manage.py restore /path/portal-2026-12-01.sqlite3 --yes
    manage.py restore --yes < portal-2026-12-01.sqlite3      # no path, or -, reads the backup from standard input

The backup is checked before anything is replaced. A backup from an older version is brought up to date by
the migrations the portal runs when it starts.
"""
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from .backup import check


class Command(BaseCommand):
    help = "Replace all data with a backup (stop the portal first)."

    def add_arguments(self, parser):
        parser.add_argument("path", nargs="?", default="-", help="The backup file (- for standard input)")
        parser.add_argument("--yes", action="store_true", help="Confirm that every current record is replaced")

    def handle(self, *args, path, yes, **opts):
        if not yes:
            raise CommandError("Restoring replaces all current data with the backup. Run again with --yes.")
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(path)
            if path == "-":
                source = Path(tmp) / "portal.sqlite3"
                with open(source, "wb") as f:
                    shutil.copyfileobj(sys.stdin.buffer, f)
            check(source)
            connection.ensure_connection()
            src = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
            try:
                src.backup(connection.connection)
            finally:
                src.close()
        self.stdout.write("Restored. Start the portal again.")
