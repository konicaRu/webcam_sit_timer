"""Окна на tkinter в стиле Claude Code: тёмный терминал, Cascadia Mono, оранжевый акцент.

Все окна без системной рамки: скруглённый контур рисуется на холсте, а цвет KEY
делается прозрачным (на Windows 10 нет системных скруглённых углов)."""
from __future__ import annotations

import logging
import math
import os
import struct
import tempfile
import tkinter as tk
import wave
from typing import Callable

from . import winapi

log = logging.getLogger(__name__)

# ---------- токены ----------
KEY = "#010203"        # прозрачный цвет вокруг скругления
BG = "#1F1E1C"         # фон панели
SURFACE = "#2B2A27"    # подсветка при наведении
LINE = "#3E3B37"       # тихая обводка
TEXT = "#ECE9E2"
MUTED = "#8E8981"
DIM = "#5F5B55"
ACCENT = "#D97757"     # оранжевый Claude
GREEN = "#8DBF7E"
AMBER = "#E5B05C"
RED = "#E8736A"
BLUE = "#7AAEDC"

FLASH_MS = 350         # сколько держится подсветка нажатого пункта перед действием
SOUND_ON = True        # щелчок при нажатии; меняется настройкой click_sound
CHIME_ON = True        # мягкий сигнал напоминания; меняется настройкой reminder_sound
CHIME_EVERY_MS = 10_000   # повтор сигнала, пока в окне ничего не нажали

STATE_COLORS = {"sitting": GREEN, "soon": AMBER, "due": RED, "meeting": BLUE, "quiet": MUTED}

MONO = "Cascadia Mono"
MONO_B = "Cascadia Mono SemiBold"
_BOLD_STYLE = False   # у запасного шрифта нет отдельного полужирного начертания


def init_fonts(root: tk.Misc) -> None:
    """Cascadia Mono есть в Windows 11 и с Windows Terminal; иначе берём Consolas."""
    global MONO, MONO_B, _BOLD_STYLE
    import tkinter.font as tkfont
    families = set(tkfont.families(root))
    if "Cascadia Mono" not in families:
        MONO = MONO_B = "Consolas"
        _BOLD_STYLE = True
    elif "Cascadia Mono SemiBold" not in families:
        MONO_B = "Cascadia Mono"
        _BOLD_STYLE = True


def f(size: int, bold: bool = False, *extra: str):
    style = ("bold",) if bold and _BOLD_STYLE else ()
    return (MONO_B if bold else MONO, size, *style, *extra)


def _round_rect(c: tk.Canvas, x1, y1, x2, y2, r, **kw):
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return c.create_polygon(pts, smooth=True, **kw)


class Shell:
    """Безрамочное окно со скруглённой панелью. Содержимое кладётся в self.body."""

    def __init__(self, master, border: str = ACCENT, width: int | None = None,
                 padx: int = 30, pady: int = 24, radius: int = 16):
        self.width, self.padx, self.pady, self.radius, self.border = width, padx, pady, radius, border
        self.win = tk.Toplevel(master)
        self.win.overrideredirect(True)
        self.win.configure(bg=KEY)
        self.win.attributes("-transparentcolor", KEY)
        self.win.attributes("-topmost", True)
        self.canvas = tk.Canvas(self.win, bg=KEY, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.body = tk.Frame(self.canvas, bg=BG)
        self._item = self.canvas.create_window(padx, pady, window=self.body, anchor="nw")
        if width:
            self.canvas.itemconfigure(self._item, width=width - 2 * padx)

    def fit(self) -> tuple[int, int]:
        self.win.update_idletasks()
        w = self.width or self.body.winfo_reqwidth() + 2 * self.padx
        h = self.body.winfo_reqheight() + 2 * self.pady
        self.canvas.config(width=w, height=h)
        self.canvas.delete("shape")
        _round_rect(self.canvas, 1, 1, w - 2, h - 2, self.radius,
                    fill=BG, outline=self.border, width=1, tags="shape")
        self.canvas.tag_lower("shape")
        return w, h

    def place(self, x: int, y: int) -> None:
        w, h = self.fit()
        self.win.geometry(f"{w}x{h}+{x}+{y}")


def _label(parent, text="", size=11, color=TEXT, bold=False, **kw):
    return tk.Label(parent, text=text, font=f(size, bold), bg=BG, fg=color,
                    justify="left", anchor="w", **kw)


def _header(parent, title: str, subtitle: str = "") -> tk.Label | None:
    _label(parent, f"✻ {title}", 17, ACCENT, bold=True).pack(anchor="w")
    if subtitle is None:
        return None
    sub = _label(parent, subtitle, 11, MUTED)
    sub.pack(anchor="w", padx=(30, 0), pady=(2, 0))
    return sub


_click_path: str | None = None
_chime_path: str | None = None


# Системный щелчок Windows: тот же звук, что у Проводника при переходе по папкам.
SYSTEM_CLICK = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Media",
                            "Windows Navigation Start.wav")


def _make_click() -> str:
    """Звук щелчка: системный, а если его нет — короткий синтезированный WAV во временной папке."""
    if os.path.exists(SYSTEM_CLICK):
        return SYSTEM_CLICK
    path = os.path.join(tempfile.gettempdir(), "sit_timer_click.wav")
    if not os.path.exists(path):
        rate, n = 22050, int(22050 * 0.035)
        frames = bytearray()
        for i in range(n):
            t = i / rate
            env = math.exp(-t * 160)
            v = env * (0.55 * math.sin(2 * math.pi * 1650 * t) + 0.25 * math.sin(2 * math.pi * 3300 * t))
            frames += struct.pack("<h", int(max(-1.0, min(1.0, v)) * 32767 * 0.6))
        _write_wav(path, rate, frames)
    return path


def _write_wav(path: str, rate: int, frames: bytes | bytearray) -> None:
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))


def _make_chime() -> str:
    """Мягкий сигнал напоминания (~1,8 с): две тихие ноты с плавным началом и долгим затуханием."""
    path = os.path.join(tempfile.gettempdir(), "sit_timer_chime.wav")
    rate, length = 22050, 1.8
    notes = ((0.0, 523.25), (0.28, 659.25))     # до и ми второй октавы
    frames = bytearray()
    for i in range(int(rate * length)):
        t = i / rate
        v = 0.0
        for start, freq in notes:
            dt = t - start
            if dt > 0:
                env = min(1.0, dt / 0.04) * math.exp(-dt * 3.2)
                v += env * (math.sin(2 * math.pi * freq * dt) + 0.12 * math.sin(4 * math.pi * freq * dt))
        v *= 0.16 * min(1.0, (length - t) / 0.2)    # громкость и плавный конец без щелчка
        frames += struct.pack("<h", int(v * 32767))
    _write_wav(path, rate, frames)
    return path


def _play(path: str) -> None:
    import winsound
    winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)


def play_click() -> None:
    global _click_path
    if not SOUND_ON:
        return
    try:
        if _click_path is None:
            _click_path = _make_click()
        _play(_click_path)
    except Exception:
        log.debug("Щелчок не проигрался", exc_info=True)


def play_chime() -> None:
    global _chime_path
    if not CHIME_ON:
        return
    try:
        if _chime_path is None or not os.path.exists(_chime_path):
            _chime_path = _make_chime()
        _play(_chime_path)
    except Exception:
        log.warning("Сигнал напоминания не проигрался", exc_info=True)


def flash_then(widgets: list[tk.Widget], action: Callable, bg: str = ACCENT, fg: str = BG) -> None:
    """Подсветить нажатое, щёлкнуть, через FLASH_MS вернуть цвета и выполнить действие."""
    saved = [(w, w.cget("bg"), w.cget("fg") if "fg" in w.keys() else None) for w in widgets]
    for w in widgets:
        w.config(bg=bg)
        if "fg" in w.keys():
            w.config(fg=fg)
    play_click()

    def done():
        for w, old_bg, old_fg in saved:
            try:
                w.config(bg=old_bg)
                if old_fg is not None:
                    w.config(fg=old_fg)
            except tk.TclError:
                pass
        action()

    widgets[0].after(FLASH_MS, done)


class OptionList:
    """Меню выбора, как в Claude Code: «❯ 1. Вариант». Указатель следует за мышью."""

    def __init__(self, parent):
        self.frame = tk.Frame(parent, bg=BG)
        self.rows: list[dict] = []
        self.selected = 0
        self.busy = False      # идёт подсветка нажатого пункта: повторные нажатия не принимаем

    def add(self, text: str, command: Callable | None) -> dict:
        row = tk.Frame(self.frame, bg=BG)
        row.pack(anchor="w", fill="x", pady=1)
        ptr = _label(row, "  ", 13, ACCENT, bold=True, width=2)
        ptr.pack(side="left")
        lbl = _label(row, "", 13)
        lbl.pack(side="left")
        entry = {"row": row, "ptr": ptr, "lbl": lbl, "text": text, "command": command,
                 "index": len(self.rows), "enabled": command is not None}
        self.rows.append(entry)
        for w in (row, ptr, lbl):
            w.bind("<Enter>", lambda _e, i=entry["index"]: self.select(i))
            w.bind("<Button-1>", lambda _e, i=entry["index"]: self.activate(i))
        self._paint()
        return entry

    def set(self, index: int, text: str | None = None, command="keep") -> None:
        entry = self.rows[index]
        if text is not None:
            entry["text"] = text
        if command != "keep":
            entry["command"] = command
            entry["enabled"] = command is not None
        self._paint()

    def select(self, index: int) -> None:
        if self.rows[index]["enabled"]:
            self.selected = index
            self._paint()

    def move(self, step: int) -> None:
        enabled = [r["index"] for r in self.rows if r["enabled"]]
        if enabled:
            pos = enabled.index(self.selected) if self.selected in enabled else 0
            self.select(enabled[(pos + step) % len(enabled)])

    def activate(self, index: int | None = None) -> None:
        if self.busy:
            return
        entry = self.rows[self.selected if index is None else index]
        if not (entry["enabled"] and entry["command"]):
            return
        self.busy = True
        self.selected = entry["index"]
        self._paint()

        def run():
            self.busy = False
            entry["command"]()

        flash_then([entry["row"], entry["ptr"], entry["lbl"]], run)

    def _paint(self) -> None:
        if self.busy:
            return
        for r in self.rows:
            on = r["index"] == self.selected and r["enabled"]
            for w in (r["row"], r["ptr"], r["lbl"]):
                w.config(bg=BG)
            r["ptr"].config(text="❯ " if on else "  ", fg=ACCENT)
            r["lbl"].config(text=f"{r['index'] + 1}. {r['text']}",
                            fg=ACCENT if on else (TEXT if r["enabled"] else DIM))
            cursor = "hand2" if r["enabled"] else ""
            for w in (r["row"], r["ptr"], r["lbl"]):
                w.config(cursor=cursor)


def _bar(fraction: float, cells: int = 26) -> str:
    n = max(0, min(cells, round(fraction * cells)))
    return "█" * n + "░" * (cells - n)


def _primary() -> winapi.Monitor | None:
    return next((m for m in winapi.list_monitors() if m.primary), None)


# ---------- вопрос при запуске ----------

def ask_who(root: tk.Tk, user_name: str) -> bool:
    """Окно «Кто за компьютером?». True, если выбрали пункт с именем."""
    answer = {"value": False}
    shell = Shell(root, width=560)
    win, body = shell.win, shell.body

    def choose(value: bool):
        answer["value"] = value
        win.destroy()

    _header(body, "Кто за компьютером?", "Напоминания о перерывах включаются только для тебя.")
    opts = OptionList(body)
    opts.frame.pack(anchor="w", fill="x", pady=(18, 0))
    if user_name:
        opts.add(f"{user_name}, включить контроль", lambda: choose(True))
        opts.add(f"Не {user_name}, закрыть программу", lambda: choose(False))
    else:
        opts.add("Это я, включить контроль", lambda: choose(True))
        opts.add("Не я, закрыть программу", lambda: choose(False))
    _label(body, "↑↓ выбор   Enter подтвердить   Esc закрыть", 9, DIM).pack(anchor="w", pady=(16, 0))

    win.bind("<Up>", lambda _e: opts.move(-1))
    win.bind("<Down>", lambda _e: opts.move(1))
    win.bind("<Return>", lambda _e: opts.activate())
    win.bind("1", lambda _e: choose(True))
    win.bind("2", lambda _e: choose(False))
    win.bind("<Escape>", lambda _e: choose(False))

    w, h = shell.fit()
    mon = _primary()
    if mon:
        x0, y0, w0, h0 = mon.work
        shell.place(x0 + (w0 - w) // 2, y0 + (h0 - h) // 3)
    win.lift()
    win.focus_force()
    root.wait_window(win)
    return answer["value"]


# ---------- напоминание ----------

class ReminderWindow:
    """Окно напоминания. Создаётся один раз и потом только показывается/прячется
    средствами WinAPI с флагом «не активировать», чтобы не забирать фокус.
    Поэтому управление только мышью."""

    WIDTH = 640

    def __init__(self, root: tk.Tk, on_walk: Callable, on_snooze: Callable[[int], None],
                 on_skip: Callable, snooze_options: list[int]):
        self.shell = Shell(root, width=self.WIDTH)
        self.win = self.shell.win
        self.win.attributes("-alpha", 0.0)
        body = self.shell.body

        self.subtitle = _header(body, "Пора пройтись", "")

        _label(body, "Упражнения", 11, MUTED).pack(anchor="w", padx=(30, 0), pady=(18, 4))
        self.todo = tk.Frame(body, bg=BG)
        self.todo.pack(anchor="w", fill="x")

        self.opts = OptionList(body)
        self.opts.frame.pack(anchor="w", fill="x", pady=(20, 0))
        self.opts.add("Иду гулять", on_walk)
        snooze_row = self.opts.add("Отложить ▸", self._toggle_snooze)
        self.opts.add("Пропустить", on_skip)

        # Варианты «Отложить» раскрываются в той же строке.
        self.chips = tk.Frame(snooze_row["row"], bg=BG)
        for minutes in snooze_options:
            chip = tk.Label(self.chips, text=f" {minutes} мин ", font=f(11), bg=SURFACE, fg=TEXT,
                            cursor="hand2", padx=4, pady=2)
            chip.pack(side="left", padx=(10, 0))
            chip.bind("<Enter>", lambda _e, c=chip: c.config(bg=ACCENT, fg=BG))
            chip.bind("<Leave>", lambda _e, c=chip: c.config(bg=SURFACE, fg=TEXT))
            chip.bind("<Button-1>", lambda _e, c=chip, m=minutes: self._snooze_click(c, m, on_snooze))

        self.win.geometry("10x10+0+0")
        self.shell.fit()
        self.win.update()
        self.hwnd = winapi.user32.GetParent(self.win.winfo_id())
        winapi.make_no_activate(self.hwnd)
        winapi.hide_window(self.hwnd)
        self.win.attributes("-alpha", 1.0)
        self.visible = False
        self._chime_job: str | None = None
        # Нажатие в любом месте окна: человек увидел напоминание, сигнал больше не повторяем.
        self.win.bind("<Button-1>", lambda _e: self._stop_chime(), add="+")

    def _chime(self) -> None:
        """Сигнал сейчас и дальше каждые CHIME_EVERY_MS, пока не вызван _stop_chime."""
        self._chime_job = self.win.after(CHIME_EVERY_MS, self._chime)
        play_chime()

    def _stop_chime(self) -> None:
        if self._chime_job is not None:
            self.win.after_cancel(self._chime_job)
            self._chime_job = None

    def _snooze_click(self, chip: tk.Label, minutes: int, on_snooze: Callable[[int], None]) -> None:
        if self.opts.busy:
            return
        self.opts.busy = True

        def run():
            self.opts.busy = False
            chip.config(bg=SURFACE, fg=TEXT)
            on_snooze(minutes)

        flash_then([chip], run, bg=TEXT, fg=BG)

    def _toggle_snooze(self) -> None:
        if self.chips.winfo_ismapped():
            self.chips.pack_forget()
            self.opts.set(1, "Отложить ▸")
        else:
            self.chips.pack(side="left")
            self.opts.set(1, "Отложить на")

    def _fill_todo(self, exercises: list[str]) -> None:
        for child in self.todo.winfo_children():
            child.destroy()
        for i, text in enumerate(exercises):
            row = tk.Frame(self.todo, bg=BG, cursor="hand2")
            row.pack(anchor="w", fill="x", pady=1)
            _label(row, "⎿" if i == 0 else "", 13, DIM, width=2).pack(side="left")
            box = _label(row, "☐", 13)
            box.pack(side="left")
            lbl = _label(row, f" {text}", 13)
            lbl.pack(side="left")
            state = {"done": False}

            def toggle(_e=None, box=box, lbl=lbl, state=state):
                play_click()
                state["done"] = not state["done"]
                if state["done"]:
                    box.config(text="☒", fg=GREEN)
                    lbl.config(fg=DIM, font=f(13, False, "overstrike"))
                else:
                    box.config(text="☐", fg=TEXT)
                    lbl.config(fg=TEXT, font=f(13))

            for w in (row, box, lbl):
                w.bind("<Button-1>", toggle)

    def show(self, monitor: winapi.Monitor, minutes: int, exercises: list[str],
             can_snooze: bool) -> None:
        self.subtitle.config(text=f"Сидишь {minutes} мин без перерыва. Отметь, что сделал.")
        self._fill_todo(exercises)
        self.chips.pack_forget()
        self.opts.set(1, "Отложить ▸" if can_snooze else "Отложить (больше нельзя)",
                      self._toggle_snooze if can_snooze else None)
        self.opts.select(0)

        w, h = self.shell.fit()
        x0, y0, w0, h0 = monitor.work
        x = x0 + (w0 - w) // 2
        y = y0 + (h0 - h) // 2
        before = winapi.foreground_window()
        self.win.geometry(f"{w}x{h}+{x}+{y}")
        self.win.update_idletasks()
        winapi.show_no_activate(self.hwnd, x, y, w, h)
        self.visible = True
        after = winapi.foreground_window()
        if after != before:
            log.warning("Активное окно сменилось при показе напоминания: %s -> %s", before, after)
        log.info("Напоминание показано на %s (%s,%s)", monitor.device, x, y)
        self._stop_chime()
        self._chime()

    def hide(self) -> None:
        self._stop_chime()
        if self.visible:
            winapi.hide_window(self.hwnd)
            self.visible = False
            log.info("Напоминание скрыто")


# ---------- номера мониторов ----------

def identify_monitors(root: tk.Tk, selected_device: str, seconds: int = 6) -> None:
    """На каждом мониторе крупно показывает его номер."""
    for mon in winapi.list_monitors():
        chosen = mon.device.lower() == selected_device.lower()
        shell = Shell(root, border=ACCENT if chosen else LINE, padx=48, pady=28, radius=20)
        tk.Label(shell.body, text=mon.number, font=f(96, True), bg=BG,
                 fg=ACCENT if chosen else TEXT).pack()
        _label(shell.body, f"{mon.width}×{mon.height}", 11, MUTED).pack()
        if chosen:
            _label(shell.body, "✻ напоминание здесь", 11, ACCENT).pack(pady=(6, 0))
        w, h = shell.fit()
        shell.place(mon.x + (mon.width - w) // 2, mon.y + (mon.height - h) // 2)
        shell.win.after(seconds * 1000, shell.win.destroy)


# ---------- окошко по клику на значок ----------

class StatusPopup:
    """Окошко у трея: сколько сижу и сколько осталось."""

    WIDTH = 380
    AUTO_CLOSE_MS = 12000

    def __init__(self, root: tk.Tk, get_info: Callable[[], dict]):
        self.root = root
        self.get_info = get_info
        self.shell: Shell | None = None
        self._jobs: list = []

    def toggle(self) -> None:
        if self.shell is not None:
            self.close()
        else:
            self.open()

    def open(self) -> None:
        shell = self.shell = Shell(self.root, border=LINE, width=self.WIDTH, padx=24, pady=20)
        body = shell.body
        self.title = _label(body, "", 15, TEXT, bold=True)
        self.title.pack(anchor="w")
        self.left = _label(body, "", 11, MUTED)
        self.left.pack(anchor="w", pady=(4, 8))
        self.bar = _label(body, "", 11)
        self.bar.pack(anchor="w")
        self.note = _label(body, "", 10, MUTED, wraplength=self.WIDTH - 48)
        for w in (shell.win, shell.canvas, body, *body.winfo_children(), self.note):
            w.bind("<Button-1>", lambda _e: self.close())
        self._refresh()
        self._jobs.append(shell.win.after(self.AUTO_CLOSE_MS, self.close))

    def _refresh(self) -> None:
        if self.shell is None:
            return
        info = self.get_info()
        color = STATE_COLORS.get(info["state"], TEXT)
        if info.get("paused"):
            self.title.config(text="✻ Контроль выключен")
            self.left.config(text="⎿ Таймер стоит, напоминаний нет")
        else:
            self.title.config(text=f"✻ Сижу {info['sitting']}")
            self.left.config(text=f"⎿ {info['left_text']}")
        pct = int(info["progress"] * 100)
        self.bar.config(text=f"{_bar(info['progress'])} {pct:>3}%", fg=color)
        if info["note"]:
            self.note.config(text=f"· {info['note']}")
            self.note.pack(anchor="w", pady=(8, 0))
        else:
            self.note.pack_forget()
        mon = _primary()
        if mon:
            w, h = self.shell.fit()
            x0, y0, w0, h0 = mon.work
            self.shell.win.geometry(f"{w}x{h}+{x0 + w0 - w - 12}+{y0 + h0 - h - 12}")
        self._jobs.append(self.shell.win.after(1000, self._refresh))

    def close(self) -> None:
        if self.shell is None:
            return
        shell, self.shell = self.shell, None
        for job in self._jobs:
            try:
                shell.win.after_cancel(job)
            except Exception:
                pass
        self._jobs.clear()
        shell.win.destroy()


# ---------- настройки ----------

def _make_draggable(shell: Shell, handle: tk.Widget) -> None:
    start = {}

    def press(e):
        start.update(x=e.x_root - shell.win.winfo_x(), y=e.y_root - shell.win.winfo_y())

    def drag(e):
        shell.win.geometry(f"+{e.x_root - start['x']}+{e.y_root - start['y']}")

    handle.bind("<ButtonPress-1>", press)
    handle.bind("<B1-Motion>", drag)


def _field_style() -> dict:
    return dict(font=f(12), bg=SURFACE, fg=TEXT, insertbackground=ACCENT, relief="flat",
                highlightthickness=1, highlightbackground=LINE, highlightcolor=ACCENT,
                selectbackground=ACCENT, selectforeground=BG)


class SettingsWindow:
    """Окно «Настройки»: имя, время, монитор, упражнения."""

    WIDTH = 660

    def __init__(self, root: tk.Tk, values: dict, on_save: Callable[[dict], str | None],
                 on_close: Callable[[], None]):
        self.on_save, self.on_close = on_save, on_close
        self.shell = Shell(root, width=self.WIDTH)
        win, body = self.shell.win, self.shell.body

        head = _label(body, "✻ Настройки", 17, ACCENT, bold=True, cursor="fleur")
        head.pack(anchor="w")
        _make_draggable(self.shell, head)
        _label(body, "Окно можно перетащить за заголовок.", 10, DIM).pack(anchor="w", padx=(30, 0))

        form = tk.Frame(body, bg=BG)
        form.pack(anchor="w", fill="x", padx=(30, 0), pady=(16, 0))

        def row_label(text, r):
            _label(form, text, 11, MUTED).grid(row=r, column=0, sticky="w", pady=6, padx=(0, 16))

        def cell(r):
            frame = tk.Frame(form, bg=BG)
            frame.grid(row=r, column=1, sticky="w")
            return frame

        row_label("Имя", 0)
        c = cell(0)
        self.name = tk.Entry(c, width=20, **_field_style())
        self.name.insert(0, values["name"])
        self.name.pack(side="left", ipady=4)
        _label(c, "для вопроса при включении", 9, DIM).pack(side="left", padx=(10, 0))

        def spin(r, value, hint):
            c = cell(r)
            sb = tk.Spinbox(c, from_=1, to=240, width=5, buttonbackground=SURFACE,
                            justify="right", **_field_style())
            sb.delete(0, "end")
            sb.insert(0, str(value))
            sb.pack(side="left", ipady=4)
            _label(c, hint, 9, DIM).pack(side="left", padx=(10, 0))
            return sb

        row_label("Напоминать через", 1)
        self.sit = spin(1, values["sit_minutes"], "мин сидения")
        row_label("Перерыв — это", 2)
        self.brk = spin(2, values["break_minutes"], "мин без мыши и клавиатуры")

        _label(body, "Монитор для напоминания", 11, MUTED).pack(anchor="w", padx=(30, 0), pady=(14, 6))
        self.monitor = values["monitor"]
        chips = tk.Frame(body, bg=BG)
        chips.pack(anchor="w", padx=(30, 0))
        self.monitor_chips: list[tuple[str, tk.Label]] = []
        choices = [("", "основной")] + [(m.device, f"{m.number}: {m.width}×{m.height}")
                                        for m in winapi.list_monitors()]
        if self.monitor and all(d.lower() != self.monitor.lower() for d, _ in choices):
            choices.append((self.monitor, f"{self.monitor} (не подключён)"))
        for device, text in choices:
            chip = tk.Label(chips, text=f" {text} ", font=f(10), cursor="hand2", padx=4, pady=3)
            chip.pack(side="left", padx=(0, 8))
            chip.bind("<Button-1>", lambda _e, d=device: self._pick_monitor(d))
            self.monitor_chips.append((device, chip))
        self._pick_monitor(self.monitor)

        _label(body, "Упражнения, по одному на строку", 11, MUTED).pack(anchor="w", padx=(30, 0), pady=(14, 6))
        self.exercises = tk.Text(body, height=6, width=58, wrap="word", padx=8, pady=6, **_field_style())
        self.exercises.insert("1.0", "\n".join(values["exercises"]))
        self.exercises.pack(anchor="w", padx=(30, 0))

        self.error = _label(body, "", 10, RED)
        self.error.pack(anchor="w", padx=(30, 0), pady=(8, 0))

        opts = OptionList(body)
        opts.frame.pack(anchor="w", fill="x", pady=(6, 0))
        opts.add("Сохранить", self._save)
        opts.add("Отмена", self.close)
        _label(body, "Ctrl+Enter сохранить   Esc закрыть", 9, DIM).pack(anchor="w", pady=(10, 0))

        win.bind("<Control-Return>", lambda _e: self._save())
        win.bind("<Escape>", lambda _e: self.close())

        w, h = self.shell.fit()
        mon = _primary()
        if mon:
            x0, y0, w0, h0 = mon.work
            self.shell.place(x0 + (w0 - w) // 2, y0 + (h0 - h) // 3)
        win.lift()
        win.focus_force()
        self.name.focus_set()

    def _pick_monitor(self, device: str) -> None:
        self.monitor = device
        for d, chip in self.monitor_chips:
            on = d.lower() == device.lower()
            chip.config(bg=ACCENT if on else SURFACE, fg=BG if on else TEXT)

    def _save(self) -> None:
        try:
            sit, brk = int(self.sit.get()), int(self.brk.get())
        except ValueError:
            self.error.config(text="Время должно быть целым числом минут.")
            return
        if not (1 <= sit <= 240 and 1 <= brk <= 120):
            self.error.config(text="Напоминание: от 1 до 240 мин, перерыв: от 1 до 120 мин.")
            return
        exercises = [l.strip() for l in self.exercises.get("1.0", "end").splitlines() if l.strip()]
        if not exercises:
            self.error.config(text="Добавь хотя бы одно упражнение.")
            return
        problem = self.on_save({"name": self.name.get().strip(), "sit_minutes": sit,
                                "break_minutes": brk, "monitor": self.monitor,
                                "exercises": exercises})
        if problem:
            self.error.config(text=problem)
            return
        self.close()

    def close(self) -> None:
        if self.shell is not None:
            self.shell.win.destroy()
            self.shell = None
            self.on_close()
