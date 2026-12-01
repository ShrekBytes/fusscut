"""Replace all of the portal's data with a backup made by `manage.py backup`. Stop the portal first.

    manage.py restore /path/portal-2026-12-01.sqlite3 --yes
    manage.py restore --yes < portal-2026-12-01.sqlite3      # no path, or -, reads the backup from standard input

The backup is checked before anything is replaced. A backup from an older version is brought up to date by
the migrations the portal runs when it starts.
"""
import shutil
import sys
import tempfile
from contextlib import closing
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from core.backups import is_sound_backup, open_read_only


class Command(BaseCommand):
    help = "Replace all data with a backup (stop the portal first)."

    def add_arguments(self, parser):
        parser.add_argument("path", nargs="?", default="-", help="The backup file (- for standard input)")
        parser.add_argument("--yes", action="store_true", help="Confirm that every current record is replaced")

    def handle(self, *args, path, yes, **opts):
        if not yes:
            raise CommandError("Restoring replaces all current data with the backup. Run again with --yes.")
        with tempfile.TemporaryDirectory() as tmp:
            source, name = Path(path), path
            if path == "-":
                name = "The backup on standard input"
                source = Path(tmp) / "portal.sqlite3"
                with open(source, "wb") as f:
                    shutil.copyfileobj(sys.stdin.buffer, f)
            elif not source.is_file():
                raise CommandError(f"There is no file {path}. Nothing was replaced.")
            if not is_sound_backup(source):
                raise CommandError(f"{name} is not an Office Portal backup, or it is damaged. Nothing was replaced.")
            connection.ensure_connection()
            with closing(open_read_only(source)) as src:
                src.backup(connection.connection)
        self.stdout.write("Restored. Start the portal again.")
