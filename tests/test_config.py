import tempfile
import unittest
from pathlib import Path

from sit_timer import config as cfg


class ConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.path = self.tmp / "config.toml"
        self.path.write_text(cfg.CONFIG_EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")

    def test_example_defaults(self):
        c = cfg.load(self.path)
        self.assertEqual(c.user_name, "")
        self.assertEqual(c.monitor, "")
        self.assertEqual(c.timer.sit_limit, 30 * 60)

    def test_click_sound_toggle(self):
        self.assertTrue(cfg.load(self.path).click_sound)
        cfg.save_click_sound(False, self.path)
        self.assertFalse(cfg.load(self.path).click_sound)
        # старый файл без ключа: ключ дописывается
        old = "\n".join(l for l in self.path.read_text(encoding="utf-8").splitlines()
                        if not l.startswith("click_sound"))
        self.path.write_text(old, encoding="utf-8")
        cfg.save_click_sound(False, self.path)
        self.assertFalse(cfg.load(self.path).click_sound)

    def test_reminder_sound_toggle_in_old_config(self):
        for old in ("[reminder]\nmonitor = ''\n\n[meeting]\nprocesses = []\n", "[user]\nname = 'Аня'\n"):
            self.path.write_text(old, encoding="utf-8")
            self.assertTrue(cfg.load(self.path).reminder_sound)
            cfg.save_reminder_sound(False, self.path)
            self.assertFalse(cfg.load(self.path).reminder_sound)
            cfg.save_reminder_sound(True, self.path)
            self.assertTrue(cfg.load(self.path).reminder_sound)

    def test_save_basic_keeps_comments(self):
        cfg.save_basic("Аня", 45, 7, r"\\.\DISPLAY2", self.path)
        c = cfg.load(self.path)
        self.assertEqual(c.user_name, "Аня")
        self.assertEqual(c.timer.sit_limit, 45 * 60)
        self.assertEqual(c.timer.break_after, 7 * 60)
        self.assertEqual(c.monitor, r"\\.\DISPLAY2")
        text = self.path.read_text(encoding="utf-8")
        self.assertIn("# через сколько минут сидения напоминать", text)
        self.assertIn("ignore_apps", text)

    def test_name_with_quote(self):
        cfg.save_basic("Д'Артаньян", 30, 5, "", self.path)
        self.assertEqual(cfg.load(self.path).user_name, "Д'Артаньян")

    def test_exercises_roundtrip(self):
        p = self.tmp / "ex.txt"
        cfg.save_exercises(["Раз", "  ", "Два"], p)
        self.assertEqual(cfg.read_exercises(p), ["Раз", "Два"])
        self.assertEqual(cfg.pick_exercises(5, p), ["Раз", "Два"])


if __name__ == "__main__":
    unittest.main()
