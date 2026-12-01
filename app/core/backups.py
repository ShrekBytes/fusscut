"""What the backup and restore commands share: opening a copy read-only, and checking it is a sound portal database."""
import sqlite3
from contextlib import closing
from pathlib import Path


def open_read_only(path):
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)


def is_sound_backup(path):
    """Whether path is an undamaged Office Portal database."""
    try:
        with closing(open_read_only(path)) as db:
            return bool(db.execute("pragma integrity_check").fetchone()[0] == "ok"
                        and db.execute("select 1 from sqlite_master where name = 'core_user'").fetchone())
    except sqlite3.DatabaseError:
        return False
