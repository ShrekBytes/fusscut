"""What the backup and restore commands share: opening a copy read-only, and checking it is a sound portal database."""
import sqlite3
from contextlib import closing
from pathlib import Path

from django.core.management.base import CommandError


def open_read_only(path):
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)


def check_backup_file(path):
    """Raise CommandError unless path is a sound Office Portal database."""
    try:
        with closing(open_read_only(path)) as db:
            ok = (db.execute("pragma integrity_check").fetchone()[0] == "ok"
                  and db.execute("select 1 from sqlite_master where name = 'core_user'").fetchone())
    except sqlite3.DatabaseError:
        ok = False
    if not ok:
        raise CommandError(f"{path} is not a sound Office Portal database.")
