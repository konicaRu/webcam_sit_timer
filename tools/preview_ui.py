"""Снимки всех окон на нейтральном фоне: docs/screenshots/*.png.
Запуск: .venv\\Scripts\\python.exe tools\\preview_ui.py

Под окнами на время съёмки ставится однотонная подложка, поэтому в снимки
не попадает содержимое экрана."""
import sys
import tkinter as tk
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import ImageGrab  # noqa: E402

from sit_timer import winapi  # noqa: E402

winapi.set_dpi_aware()
from sit_timer import ui  # noqa: E402

OUT = ROOT / "docs" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)
BACKDROP = "#3A3D42"
PAD = 28
EXERCISES = ["Встань со стула 10 раз", "Иди подтянись", "Наклонись вперёд в пояснице 10 раз"]

root = tk.Tk()
root.withdraw()
ui.init_fonts(root)
mon = next(m for m in winapi.list_monitors() if m.primary)

# Подложка на весь основной монитор, создаётся первой, чтобы быть под окнами.
backdrop = tk.Toplevel(root)
backdrop.overrideredirect(True)
backdrop.configure(bg=BACKDROP)
backdrop.attributes("-topmost", True)
backdrop.geometry(f"{mon.width}x{mon.height}+{mon.x}+{mon.y}")
backdrop.update()


def grab(win: tk.Toplevel, name: str) -> None:
    win.lift()
    win.update()
    root.after(150)
    x, y = win.winfo_rootx(), win.winfo_rooty()
    w, h = win.winfo_width(), win.winfo_height()
    ImageGrab.grab((x - PAD, y - PAD, x + w + PAD, y + h + PAD), all_screens=True).save(OUT / f"{name}.png")
    print("saved", name)


def toplevels():
    return [w for w in root.winfo_children() if isinstance(w, tk.Toplevel) and w is not backdrop]


# 1. вопрос при запуске
def snap_ask():
    win = toplevels()[-1]
    grab(win, "ask")
    win.destroy()


root.after(700, snap_ask)
ui.ask_who(root, "")

# 2. напоминание и раскрытое «Отложить» с отмеченным упражнением
rem = ui.ReminderWindow(root, lambda: None, lambda m: None, lambda: None, [5, 10, 15, 20])
rem.show(mon, 34, EXERCISES, True)
grab(rem.win, "reminder")
rem.opts.select(1)
rem._toggle_snooze()
rem.todo.winfo_children()[0].event_generate("<Button-1>")
grab(rem.win, "reminder_snooze")
rem.hide()

# 3. окошко у трея
info = {"sitting": "12 мин", "left_text": "До перерыва: 18 мин", "progress": 0.4,
        "note": "", "state": "sitting"}
pop = ui.StatusPopup(root, lambda: info)
pop.open()
grab(pop.shell.win, "popup")
pop.close()

# 4. настройки
values = {"status": "Программа работает. Сижу 12 мин. До перерыва: 18 мин",
          "name": "", "sit_minutes": 30, "break_minutes": 5, "snooze_options": [5, 10, 15, 20],
          "max_snoozes": 2, "after_meeting_minutes": 5, "reminder_sound": True, "sound": "soft",
          "volume": 50, "repeat_seconds": 10, "click_sound": True, "monitor": "",
          "exercises_count": 3, "exercises": EXERCISES}
settings = ui.SettingsWindow(root, values, lambda v: None, lambda: None)
grab(settings.shell.win, "settings")
for tab in ("sound", "window"):
    settings._show_tab(tab)
    grab(settings.shell.win, f"settings_{tab}")
settings.close()

# 5. номер монитора (только основной)
ui.identify_monitors(root, mon.device, seconds=2)
root.update()
for w in toplevels():
    if mon.x <= w.winfo_rootx() < mon.x + mon.width and mon.y <= w.winfo_rooty() < mon.y + mon.height:
        grab(w, "monitor")
        break

root.after(2200, root.destroy)
root.mainloop()
