"""Colours the server hands to templates must exist in the stylesheet, or tasks and people render colourless."""
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

from core.models import ACCENTS, AVATARS, HUES, PALETTES, SKINS, Item, Task
from core.templatetags.portal import atbreak, hm

CSS = (Path(settings.BASE_DIR) / "static" / "css" / "app.css").read_text()
SKIN_CSS = (Path(settings.BASE_DIR) / "static" / "css" / "skins.css").read_text()
DEFINED = set(re.findall(r"(--[\w-]+)\s*:", CSS))


class TaskColours(SimpleTestCase):
    def test_every_task_hue_is_a_stylesheet_token(self):
        for hue in HUES:
            with self.subTest(hue=hue):
                colour = Task(hue=hue).colour
                used = re.fullmatch(r"var\((--[\w-]+)\)", colour)
                self.assertIsNotNone(used, colour)
                self.assertIn(used.group(1), DEFINED)


class ItemColours(SimpleTestCase):
    def test_every_item_colour_is_a_stylesheet_token(self):
        for pk in range(1, len(HUES) + 1):
            with self.subTest(pk=pk):
                used = re.fullmatch(r"var\((--[\w-]+)\)", Item(pk=pk).colour)
                self.assertIn(used.group(1), DEFINED)


class AccentColours(SimpleTestCase):
    def test_every_accent_a_person_can_pick_is_styled(self):
        for name, _ in ACCENTS:
            with self.subTest(accent=name):
                self.assertIn(f".a-{name}", CSS)
                if name != "indigo":  # the default needs no override
                    self.assertIn(f":root[data-accent={name}]", CSS)


class Skins(SimpleTestCase):
    def test_every_skin_a_person_can_pick_is_styled(self):
        for name, _ in SKINS:
            with self.subTest(skin=name):
                if name != "standard":  # app.css alone
                    self.assertIn(f"[data-skin={name}]{{", SKIN_CSS)
                    self.assertIn(f".skp.{name}{{", SKIN_CSS)

    def test_every_palette_a_person_can_pick_is_styled(self):
        for name, _ in PALETTES:
            with self.subTest(palette=name):
                self.assertIn(f":root[data-palette={name}],.pal-{name}{{", SKIN_CSS)

    def test_skins_use_only_tokens_that_exist(self):
        known = DEFINED | set(re.findall(r"(--[\w-]+)\s*:", SKIN_CSS)) | {"--tc", "--d", "--k"}
        self.assertEqual(set(re.findall(r"var\((--[\w-]+)", SKIN_CSS)) - known, set())


class AvatarColours(SimpleTestCase):
    def test_every_avatar_colour_is_styled(self):
        for name in AVATARS:
            with self.subTest(colour=name):
                self.assertIn(f".av.{name}{{", CSS)


class NarrowText(SimpleTestCase):
    def test_a_duration_without_units(self):
        self.assertEqual([hm(m) for m in (0, 5, 30, 415, 600)], ["0", "0:05", "0:30", "6:55", "10:00"])

    def test_an_email_breaks_before_its_at_and_stays_escaped(self):
        self.assertEqual(atbreak("sadia@company.example"), "sadia<wbr>@company.example")
        self.assertEqual(atbreak("<b>@x.example"), "&lt;b&gt;<wbr>@x.example")
