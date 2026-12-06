"""Copy the whole database, safely while the portal is running (SQLite's online backup, never a file copy).

    manage.py backup /path/fusscut-2026-12-01.sqlite3
    manage.py backup > fusscut-2026-12-01.sqlite3      # no path, or -, writes the copy to standard output

The copy is checked before it is kept, and a file only appears under its name once it is complete.
"""
import os
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from core.backups import is_sound_backup


class Command(BaseCommand):
    help = "Back up the database while the portal runs, to a file or standard output."

    def add_arguments(self, parser):
        parser.add_argument("path", nargs="?", default="-", help="Where to write the copy (- for standard output)")

    def handle(self, *args, path, **opts):
        connection.ensure_connection()
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "fusscut.sqlite3"
            with closing(sqlite3.connect(copy)) as dest:
                connection.connection.backup(dest)
            if not is_sound_backup(copy):
                raise CommandError("The copy failed its check, so nothing was written. Try again; if it fails "
                                   "again, the database itself may be damaged.")
            if path == "-":
                with open(copy, "rb") as f:
                    shutil.copyfileobj(f, sys.stdout.buffer)
                sys.stdout.buffer.flush()
                return
            target = Path(path)
            part = target.with_name(target.name + ".part")
            shutil.copyfile(copy, part)
            os.replace(part, target)
