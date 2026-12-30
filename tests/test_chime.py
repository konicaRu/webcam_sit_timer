import tkinter as tk
import unittest
from unittest import mock

from sit_timer import ui, winapi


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


if __name__ == "__main__":
    unittest.main()
