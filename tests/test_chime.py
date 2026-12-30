import struct
import tkinter as tk
import unittest
from unittest import mock

from sit_timer import sounds, ui, winapi


class ChimeTest(unittest.TestCase):
    """Сигнал напоминания на настоящем окне; сам звук подменён."""

    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError:
            self.skipTest("нет экрана")
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        for p in (mock.patch.object(ui, "CHIME_EVERY_MS", 100),
                  mock.patch.object(ui, "play_click")):
            p.start()
            self.addCleanup(p.stop)
        patcher = mock.patch.object(ui, "play_chime")
        self.chime = patcher.start()
        self.addCleanup(patcher.stop)
        self.window = ui.ReminderWindow(self.root, mock.Mock(), mock.Mock(), mock.Mock(), [5])
        self.monitor = next(m for m in winapi.list_monitors() if m.primary)

    def wait(self, ms: int) -> None:
        done = tk.BooleanVar(self.root, False)
        self.root.after(ms, lambda: done.set(True))
        self.root.wait_variable(done)

    def show(self) -> None:
        self.window.show(self.monitor, 30, ["Пройдись"], True)
        self.root.update()      # строки упражнений должны успеть отрисоваться

    def test_repeats_until_hidden(self):
        self.show()
        self.assertEqual(self.chime.call_count, 1)
        self.wait(450)
        self.assertGreaterEqual(self.chime.call_count, 3)
        self.window.hide()
        count = self.chime.call_count
        self.wait(300)
        self.assertEqual(self.chime.call_count, count)

    def test_any_press_stops_repeat(self):
        self.show()
        exercise = self.window.todo.winfo_children()[0].winfo_children()[-1]
        exercise.event_generate("<Button-1>")
        self.wait(350)
        self.assertEqual(self.chime.call_count, 1)
        self.window.hide()

    def test_second_show_keeps_one_timer(self):
        self.show()
        self.show()
        self.window.hide()
        self.wait(300)
        self.assertEqual(self.chime.call_count, 2)

    def test_longest_snooze_options_fit(self):
        self.window.set_snooze_options([120, 130, 140, 180])
        self.show()
        self.window._toggle_snooze()
        self.root.update()
        for chip in self.window.chips.winfo_children():
            self.assertGreaterEqual(chip.winfo_width(), chip.winfo_reqwidth())
        self.window.hide()

    def test_zero_interval_plays_once(self):
        with mock.patch.object(ui, "CHIME_EVERY_MS", 0):
            self.show()
            self.wait(300)
        self.assertEqual(self.chime.call_count, 1)
        self.window.hide()


class SettingsWindowTest(unittest.TestCase):
    VALUES = {"name": "Аня", "sit_minutes": 30, "break_minutes": 5, "max_snoozes": 2,
              "after_meeting_minutes": 5, "snooze_options": [5, 10], "reminder_sound": True,
              "sound": "soft", "volume": 50, "repeat_seconds": 10, "click_sound": True,
              "monitor": "", "exercises_count": 3, "exercises": ["Пройдись"]}

    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError:
            self.skipTest("нет экрана")
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.saved = mock.Mock(return_value=None)
        self.window = ui.SettingsWindow(self.root, self.VALUES, self.saved, lambda: None)

    def test_save_unchanged_returns_same_values(self):
        self.window._save()
        self.saved.assert_called_once_with(self.VALUES)

    def test_bad_snooze_opens_its_tab(self):
        self.window._show_tab("sound")
        self.window.snooze.delete(0, "end")
        self.window.snooze.insert(0, "5, много")
        self.window._save()
        self.saved.assert_not_called()
        self.assertEqual(self.window.tabs.value, "time")
        self.assertIn("Отложить", self.window.error.cget("text"))


class SoundsTest(unittest.TestCase):
    def test_volume_scales_every_sound(self):
        for name in sounds.SOUNDS:
            peaks = []
            for volume in (0, 50, 100):
                data = sounds.wav_bytes(name, volume)[44:]
                peaks.append(max(map(abs, struct.unpack(f"<{len(data) // 2}h", data))))
            self.assertEqual(peaks[0], 0, name)
            self.assertAlmostEqual(peaks[1] / 32767, 0.25, delta=0.01, msg=name)
            self.assertGreater(peaks[2], 32000, name)

    def test_parse_minutes(self):
        self.assertEqual(ui.parse_minutes("10, 5 5;15"), [5, 10, 15])
        for bad in ("", "0", "5, x", "1 2 3 4 5", "500"):
            with self.assertRaises(ValueError):
                ui.parse_minutes(bad)


if __name__ == "__main__":
    unittest.main()
