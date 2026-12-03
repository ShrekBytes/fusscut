"""Colours the server hands to templates must exist in the stylesheet, or tasks and people render colourless."""
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

from core.models import ACCENTS, AVATARS, HUES, Task

CSS = (Path(settings.BASE_DIR) / "static" / "css" / "app.css").read_text()
DEFINED = set(re.findall(r"(--[\w-]+)\s*:", CSS))


class TaskColours(SimpleTestCase):
    def test_every_task_hue_is_a_stylesheet_token(self):
        for hue in HUES:
            with self.subTest(hue=hue):
                colour = Task(hue=hue).colour
                used = re.fullmatch(r"var\((--[\w-]+)\)", colour)
                self.assertIsNotNone(used, colour)
                self.assertIn(used.group(1), DEFINED)


class AccentColours(SimpleTestCase):
    def test_every_accent_a_person_can_pick_is_styled(self):
        for name, _ in ACCENTS:
            with self.subTest(accent=name):
                self.assertIn(f".a-{name}", CSS)
                if name != "indigo":  # the default needs no override
                    self.assertIn(f":root[data-accent={name}]", CSS)


class AvatarColours(SimpleTestCase):
    def test_every_avatar_colour_is_styled(self):
        for name in AVATARS:
            with self.subTest(colour=name):
                self.assertIn(f".av.{name}{{", CSS)
