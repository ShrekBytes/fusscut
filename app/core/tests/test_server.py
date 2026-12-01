"""Running an install: server settings come only from the environment, and backups are safe while the app runs."""
import io
import sqlite3
import tempfile
from pathlib import Path
from unittest import mock

from django.core.exceptions import ImproperlyConfigured
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TransactionTestCase

from core.models import User
from portal import env

KEY = "k" * 60


class ServerSettings(SimpleTestCase):
    def test_production_refuses_to_start_without_a_secret_key(self):
        with self.assertRaisesMessage(ImproperlyConfigured, "PORTAL_SECRET_KEY"):
            env.read({"PORTAL_DEBUG": "0", "PORTAL_ORIGIN": "https://portal.example.com"})

    def test_the_address_people_open_is_enough_to_serve_it(self):
        s = env.read({"PORTAL_DEBUG": "0", "PORTAL_SECRET_KEY": KEY,
                      "PORTAL_ORIGIN": "https://portal.example.com, https://office.example.org:8443"})
        self.assertEqual(s.hosts, ["portal.example.com", "office.example.org"])
        self.assertEqual(s.origins, ["https://portal.example.com", "https://office.example.org:8443"])
        self.assertTrue(s.https)

    def test_an_office_network_install_runs_on_plain_http(self):
        s = env.read({"PORTAL_DEBUG": "0", "PORTAL_SECRET_KEY": KEY, "PORTAL_ORIGIN": "http://192.168.1.10:8000"})
        self.assertEqual(s.hosts, ["192.168.1.10"])
        self.assertFalse(s.https)

    def test_production_refuses_to_start_without_its_address(self):
        for bad in ("", "portal.example.com", "ftp://portal.example.com", "https://"):
            with self.subTest(origin=bad), self.assertRaisesMessage(ImproperlyConfigured, "PORTAL_ORIGIN"):
                env.read({"PORTAL_DEBUG": "0", "PORTAL_SECRET_KEY": KEY, "PORTAL_ORIGIN": bad})

    def test_the_database_file_can_be_moved(self):
        self.assertEqual(env.read({"PORTAL_DB": "/data/portal.sqlite3"}).db, "/data/portal.sqlite3")
        self.assertIsNone(env.read({}).db)

    def test_development_runs_on_this_machine_with_no_settings(self):
        s = env.read({})
        self.assertTrue(s.debug)
        self.assertEqual(s.hosts, ["localhost", "127.0.0.1"])


class Backup(TransactionTestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        User.objects.create_user(email="emp@x.example", password="pw123456", name="Farhan Ali")

    def test_a_backup_is_a_complete_database_file(self):
        call_command("backup", str(self.dir / "portal.sqlite3"))
        with sqlite3.connect(self.dir / "portal.sqlite3") as db:
            self.assertEqual(db.execute("select name from core_user").fetchall(), [("Farhan Ali",)])

    def test_with_no_path_the_backup_goes_to_standard_output(self):
        out = io.TextIOWrapper(io.BytesIO())
        with mock.patch("sys.stdout", out):
            call_command("backup")
        (self.dir / "piped.sqlite3").write_bytes(out.buffer.getvalue())
        with sqlite3.connect(self.dir / "piped.sqlite3") as db:
            self.assertEqual(db.execute("select name from core_user").fetchall(), [("Farhan Ali",)])

    def test_a_copy_that_fails_its_check_is_not_written(self):
        target = self.dir / "bad.sqlite3"
        with mock.patch("core.management.commands.backup.is_sound_backup", return_value=False), \
                self.assertRaisesMessage(CommandError, "nothing was written"):
            call_command("backup", str(target))
        self.assertEqual(list(self.dir.iterdir()), [])


class Restore(TransactionTestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        User.objects.create_user(email="emp@x.example", password="pw123456", name="Farhan Ali")
        self.copy = self.dir / "portal.sqlite3"
        call_command("backup", str(self.copy))

    def test_restoring_brings_back_the_data_as_it_was(self):
        User.objects.all().delete()
        User.objects.create_user(email="new@x.example", password="pw123456", name="Nadia Islam")
        call_command("restore", str(self.copy), "--yes", stdout=io.StringIO())
        self.assertEqual(list(User.objects.values_list("name", flat=True)), ["Farhan Ali"])

    def test_nothing_is_replaced_without_confirmation(self):
        User.objects.create_user(email="new@x.example", password="pw123456", name="Nadia Islam")
        with self.assertRaisesMessage(CommandError, "--yes"):
            call_command("restore", str(self.copy))
        self.assertEqual(User.objects.count(), 2)

    def test_a_file_that_is_not_a_sound_portal_database_is_refused(self):
        junk = self.dir / "junk.sqlite3"
        junk.write_bytes(b"not a database" * 100)
        other = self.dir / "other.sqlite3"
        with sqlite3.connect(other) as db:
            db.execute("create table notes (x)")
        for bad in (junk, other):
            with self.subTest(bad.name), self.assertRaisesMessage(
                    CommandError, f"{bad} is not an Office Portal backup, or it is damaged. Nothing was replaced."):
                call_command("restore", str(bad), "--yes")
        self.assertEqual(list(User.objects.values_list("name", flat=True)), ["Farhan Ali"])

    def test_a_refused_backup_from_standard_input_is_called_that(self):
        stdin = io.TextIOWrapper(io.BytesIO(b"not a database" * 100))
        with mock.patch("sys.stdin", stdin), self.assertRaises(CommandError) as refused:
            call_command("restore", "--yes")
        self.assertEqual(str(refused.exception),
                         "The backup on standard input is not an Office Portal backup, or it is damaged. "
                         "Nothing was replaced.")
        self.assertEqual(User.objects.count(), 1)

    def test_a_mistyped_path_says_there_is_no_such_file(self):
        missing = self.dir / "portal-1999-01-01.sqlite3"
        with self.assertRaisesMessage(CommandError, f"There is no file {missing}. Nothing was replaced."):
            call_command("restore", str(missing), "--yes")
        self.assertEqual(User.objects.count(), 1)
