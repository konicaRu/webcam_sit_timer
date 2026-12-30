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
        cfg.save_settings({"click_sound": False}, self.path)
        self.assertFalse(cfg.load(self.path).click_sound)
        # старый файл без ключа: ключ дописывается
        old = "\n".join(l for l in self.path.read_text(encoding="utf-8").splitlines()
                        if not l.startswith("click_sound"))
        self.path.write_text(old, encoding="utf-8")
        cfg.save_settings({"click_sound": False}, self.path)
        self.assertFalse(cfg.load(self.path).click_sound)

    def test_reminder_sound_toggle_in_old_config(self):
        for old in ("[reminder]\nmonitor = ''\n\n[meeting]\nprocesses = []\n", "[user]\nname = 'Аня'\n"):
            self.path.write_text(old, encoding="utf-8")
            self.assertTrue(cfg.load(self.path).reminder_sound)
            cfg.save_settings({"reminder_sound": False}, self.path)
            self.assertFalse(cfg.load(self.path).reminder_sound)
            cfg.save_settings({"reminder_sound": True}, self.path)
            self.assertTrue(cfg.load(self.path).reminder_sound)

    def test_save_basic_keeps_comments(self):
        cfg.save_settings({"name": "Аня", "sit_minutes": 45, "break_minutes": 7, "monitor": r"\\.\DISPLAY2"}, self.path)
        c = cfg.load(self.path)
        self.assertEqual(c.user_name, "Аня")
        self.assertEqual(c.timer.sit_limit, 45 * 60)
        self.assertEqual(c.timer.break_after, 7 * 60)
        self.assertEqual(c.monitor, r"\\.\DISPLAY2")
        text = self.path.read_text(encoding="utf-8")
        self.assertIn("# через сколько минут сидения напоминать", text)
        self.assertIn("ignore_apps", text)

    def test_sound_and_snooze_roundtrip(self):
        new = {"sound": "bowl", "volume": 30, "repeat_seconds": 0, "snooze_options": [3, 7],
               "max_snoozes": 4, "after_meeting_minutes": 1, "exercises_count": 2}
        for start in (self.path.read_text(encoding="utf-8"), "[reminder]\nmonitor = ''\n"):
            self.path.write_text(start, encoding="utf-8")
            cfg.save_settings(new, self.path)
            c = cfg.load(self.path)
            self.assertEqual((c.sound, c.volume, c.repeat_seconds, c.snooze_options, c.timer.max_snoozes,
                              c.timer.meeting_grace, c.exercises_count), ("bowl", 30, 0, [3, 7], 4, 60, 2))

    def test_unknown_sound_falls_back(self):
        self.path.write_text("[reminder]\nsound = 'нет такого'\nvolume = 900\n", encoding="utf-8")
        c = cfg.load(self.path)
        self.assertEqual((c.sound, c.volume), ("soft", 100))

    def test_name_with_quote(self):
        cfg.save_settings({"name": "Д'Артаньян", "sit_minutes": 30, "break_minutes": 5, "monitor": ""}, self.path)
        self.assertEqual(cfg.load(self.path).user_name, "Д'Артаньян")

    def test_exercises_roundtrip(self):
        p = self.tmp / "ex.txt"
        cfg.save_exercises(["Раз", "  ", "Два"], p)
        self.assertEqual(cfg.read_exercises(p), ["Раз", "Два"])
        self.assertEqual(cfg.pick_exercises(5, p), ["Раз", "Два"])


if __name__ == "__main__":
    unittest.main()
