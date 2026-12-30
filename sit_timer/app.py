"""Главный модуль: вопрос при запуске, трей, цикл проверки."""
from __future__ import annotations

import argparse
import logging
import os
import queue
import sys
import time
import tkinter as tk
from logging.handlers import RotatingFileHandler

from . import config as cfg
from . import autostart, winapi
from . import ui
from .engine import HIDE, SHOW, Engine
from .meeting import Detection, MeetingDetector
from .ui import ReminderWindow, SettingsWindow, StatusPopup, ask_who, identify_monitors

log = logging.getLogger("sit_timer")

TICK_MS = 3000
# SITTIMER_INSTANCE: отдельная копия для проверки сборки рядом с работающей программой
_INSTANCE = os.environ.get("SITTIMER_INSTANCE", "")
MUTEX_NAME = "Local\\SitTimer_BreakReminder" + _INSTANCE
SETTINGS_EVENT = "Local\\SitTimer_OpenSettings" + _INSTANCE    # второй запуск просит первый открыть настройки


def setup_logging() -> None:
    cfg.LOG_DIR.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(cfg.LOG_DIR / "sit_timer.log", maxBytes=1_000_000,
                                  backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    if sys.stdout is not None:
        root.addHandler(logging.StreamHandler(sys.stdout))


COLORS = {
    "sitting": "#1E9E5A",   # зелёный: времени много
    "soon": "#F08C00",      # оранжевый: осталось 5 минут и меньше
    "due": "#E03131",       # красный: пора вставать
    "meeting": "#1C7ED6",   # синий: встреча или полноэкранный режим
    "quiet": "#868E96",     # серый: перерыв или «не беспокоить»
}

_fonts: dict = {}


def _font(size: int):
    from PIL import ImageFont
    if size not in _fonts:
        for name in ("segoeuib.ttf", "arialbd.ttf"):
            try:
                _fonts[size] = ImageFont.truetype(name, size)
                break
            except OSError:
                continue
        else:
            _fonts[size] = ImageFont.load_default()
    return _fonts[size]


def icon_image(text: str, color: str):
    """Значок трея: цветной квадрат с крупной надписью (минуты до напоминания)."""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, 63, 63), radius=12, fill=color)
    size = 50 if len(text) <= 2 else 34
    d.text((32, 34), text, font=_font(size), fill="white", anchor="mm")
    return img


def fmt_duration(seconds: float) -> str:
    seconds = max(0, int(seconds))
    if seconds < 60:
        return f"{seconds} с"
    hours, minutes = divmod(seconds // 60, 60)
    return f"{hours} ч {minutes} мин" if hours else f"{minutes} мин"


class App:
    def __init__(self, conf: cfg.AppConfig, ask: bool, fast: bool = False):
        self.conf = conf
        self.ask = ask
        self.fast = fast
        self.settings_window: SettingsWindow | None = None
        self.minute = 6 if fast else 60     # в ускоренном режиме «минута» отложить = 6 с
        self.engine = Engine(conf.timer)
        self.detector = MeetingDetector(conf.meeting)
        self.tasks: queue.Queue = queue.Queue()
        self.status_text = "Запуск…"
        self.last_detection = Detection(False, False, [])
        self.icon = None
        self.icon_key = None

        self.root = tk.Tk()
        self.root.withdraw()
        ui.init_fonts(self.root)
        self._apply_sound()
        self.root.report_callback_exception = self._tk_error
        self.reminder = ReminderWindow(self.root, self._on_walk, self._on_snooze, self._on_skip,
                                       conf.snooze_options)
        self.popup = StatusPopup(self.root, self.status_info)

    # ---------- запуск ----------

    def run(self) -> None:
        if self.ask and not ask_who(self.root, self.conf.user_name):
            log.info("Выбрано «не %s», программа закрывается", self.conf.user_name)
            self.root.destroy()
            return
        log.info("Контроль включён")
        self._start_tray()
        self.root.after(200, self._poll_tasks)
        self.root.after(500, self._tick)
        self.root.mainloop()

    def _start_tray(self) -> None:
        import pystray
        item = pystray.MenuItem
        menu = pystray.Menu(
            # default=True: это действие выполняется по левому клику на значок
            item(lambda _i: self.status_text, lambda: self._post(self.popup.toggle), default=True),
            item("Выключить контроль (за компьютером не я)", lambda: self._post(self._pause),
                 visible=lambda _i: not self.engine.paused),
            item("Включить контроль", lambda: self._post(self._resume),
                 visible=lambda _i: self.engine.paused),
            pystray.Menu.SEPARATOR,
            item("Не беспокоить 1 час", lambda: self._post(lambda: self._dnd(3600))),
            item("Не беспокоить 2 часа", lambda: self._post(lambda: self._dnd(7200))),
            item("Снять «Не беспокоить»", lambda: self._post(self._clear_dnd),
                 visible=lambda _i: self.engine.dnd_active(time.monotonic())),
            pystray.Menu.SEPARATOR,
            item("Настройки…", lambda: self._post(self._open_settings)),
            item("Запускать вместе с Windows", lambda: self._post(self._toggle_autostart),
                 checked=lambda _i: self._autostart_on()),
            item("Звук напоминания", lambda: self._post(self._toggle_chime),
                 checked=lambda _i: ui.CHIME_ON),
            item("Звук щелчка", lambda: self._post(self._toggle_sound),
                 checked=lambda _i: ui.SOUND_ON),
            item("Открыть папку настроек", lambda: self._post(lambda: os.startfile(cfg.ROOT))),
            item("Проверить окно напоминания", lambda: self._post(self._test_reminder)),
            item("Показать номера мониторов",
                 lambda: self._post(lambda: identify_monitors(
                     self.root, getattr(self._target_monitor(), "device", "")))),
            pystray.Menu.SEPARATOR,
            item("Закрыть программу", lambda: self._post(self._quit)),
        )
        self.icon = pystray.Icon("sit_timer", icon_image("…", COLORS["sitting"]),
                                 "Напоминалка о перерывах", menu)
        self.icon.run_detached()

    def _post(self, fn) -> None:
        """Вызовы из потока трея передаём в поток tkinter."""
        self.tasks.put(fn)

    def _poll_tasks(self) -> None:
        while True:
            try:
                fn = self.tasks.get_nowait()
            except queue.Empty:
                break
            try:
                fn()
            except Exception:
                log.exception("Ошибка в команде меню")
        if winapi.take_signal():
            log.info("Повторный запуск: открываю настройки")
            try:
                self._open_settings()
            except Exception:
                log.exception("Не удалось открыть настройки")
        self.root.after(200, self._poll_tasks)

    # ---------- цикл ----------

    def _tick(self) -> None:
        try:
            self._tick_inner()
        except Exception:
            log.exception("Ошибка в цикле проверки")
            self.reminder.hide()
            self.engine.reminder_open = False
            self.status_text = "Ошибка, напоминания приостановлены (см. logs)"
        self.root.after(TICK_MS, self._tick)

    def _tick_inner(self) -> None:
        now = time.monotonic()
        if self.engine.paused:
            # Контроль выключен: ничего не проверяем, только прячем окно, если открыто.
            if self.engine.tick(now, 0, False, False) == HIDE:
                self.reminder.hide()
            self._update_tray(now)
            return
        det = self.detector.detect(now)
        if det.reasons != self.last_detection.reasons:
            log.info("Встреча/занятость: %s", "; ".join(det.reasons) or "нет")
        self.last_detection = det

        action = self.engine.tick(now, winapi.idle_seconds(), det.meeting, det.busy)
        if action == SHOW:
            self._show_reminder(now)
        elif action == HIDE:
            self.reminder.hide()
        self._update_tray(now)

    def _show_reminder(self, now: float) -> None:
        # Последняя проверка прямо перед показом.
        det = self.detector.detect()
        if det.blocked:
            log.info("Показ отменён в последний момент: %s", "; ".join(det.reasons))
            self.engine.reminder_open = False
            return
        minutes = int(self.engine.sitting_seconds(now) // 60)
        monitor = self._target_monitor()
        if monitor is None:
            log.warning("Мониторы не найдены, показываю уведомление")
            if self.icon:
                self.icon.notify(f"Ты сидишь уже {minutes} мин. Встань и пройдись.", "Пора пройтись")
            self.engine.skip(now)
            return
        self.reminder.show(monitor, minutes, cfg.pick_exercises(self.conf.exercises_count),
                           self.engine.can_snooze)

    # ---------- состояние для трея и окошка ----------

    def status_info(self) -> dict:
        now = time.monotonic()
        e, det = self.engine, self.last_detection
        sitting = e.sitting_seconds(now)
        limit = e.s.sit_limit
        left = limit - sitting
        progress = min(1.0, sitting / limit) if limit else 1.0

        def clock(t: float) -> str:
            return time.strftime("%H:%M", time.localtime(time.time() + t - now))

        if e.paused:
            return {"sitting": "—", "left_text": "Контроль выключен", "progress": 0.0,
                    "note": "Включи в меню трея, когда сядешь за компьютер",
                    "state": "quiet", "color": COLORS["quiet"], "badge": "II", "paused": True}

        note = ""
        if e.dnd_active(now):
            state, note = "quiet", f"«Не беспокоить» до {clock(e.dnd_until)}"
        elif det.meeting:
            state, note = "meeting", f"Встреча, напоминаний не будет ({det.reasons[0]})"
        elif det.busy:
            state, note = "meeting", f"Не мешаю: {det.reasons[0]}"
        elif e.on_break:
            state, note = "quiet", "Перерыв. Отсчёт начнётся, когда вернёшься"
        elif e.stepped_away:
            state, note = "quiet", "Отошёл: время не идёт"
        elif left <= 0:
            state = "due"
        elif left <= 5 * 60:
            state = "soon"
        else:
            state = "sitting"
        if e.snoozed(now) and not note:
            note = f"Отложено до {clock(e.snooze_until)}"

        if e.on_break:
            left_text = "Перерыв"
        elif left > 0:
            left_text = f"До перерыва: {fmt_duration(left)}"
        else:
            left_text = "Пора пройтись!"

        if e.dnd_active(now):
            badge = "Z"
        elif e.on_break:
            badge = "–"
        elif e.stepped_away:
            badge = "II"
        elif left <= 0:
            badge = "!"
        else:
            badge = str(min(99, -(-int(left) // 60)))   # минуты, округление вверх

        return {"sitting": fmt_duration(sitting), "left_text": left_text, "progress": progress,
                "note": note, "state": state, "color": COLORS[state], "badge": badge}

    def _update_tray(self, now: float) -> None:
        info = self.status_info()
        if info.get("paused"):
            text = "Контроль выключен"
        else:
            text = f"Сижу {info['sitting']}. {info['left_text']}"
        if info["note"]:
            text += f". {info['note']}"
        self.status_text = text[:120]
        if self.icon:
            self.icon.title = self.status_text
            key = (info["badge"], info["state"])
            if key != self.icon_key:
                self.icon.icon = icon_image(info["badge"], info["color"])
                self.icon_key = key
            self.icon.update_menu()

    # ---------- кнопки и меню ----------

    def _on_walk(self) -> None:
        log.info("Нажато «Иду гулять»")
        self.engine.walk(time.monotonic())
        self.reminder.hide()

    def _on_skip(self) -> None:
        log.info("Нажато «Пропустить»")
        self.engine.skip(time.monotonic())
        self.reminder.hide()

    def _on_snooze(self, minutes: int) -> None:
        log.info("Нажато «Отложить на %s мин»", minutes)
        self.engine.snooze(time.monotonic(), minutes * self.minute)
        self.reminder.hide()

    def _pause(self) -> None:
        log.info("Контроль выключен из трея")
        self.engine.pause()
        self.reminder.hide()
        self.engine.reminder_open = False
        self._update_tray(time.monotonic())

    def _resume(self) -> None:
        log.info("Контроль включён из трея")
        self.engine.resume()
        self._update_tray(time.monotonic())

    def _dnd(self, seconds: int) -> None:
        log.info("Не беспокоить на %s мин", seconds // 60)
        self.engine.set_dnd(time.monotonic(), seconds)
        self.reminder.hide()
        self.engine.reminder_open = False

    def _clear_dnd(self) -> None:
        log.info("«Не беспокоить» снято")
        self.engine.clear_dnd()

    def _target_monitor(self) -> winapi.Monitor | None:
        """Выбранный монитор; если его нет (не задан или отключён) — основной."""
        monitors = winapi.list_monitors()
        if self.conf.monitor:
            for m in monitors:
                if m.device.lower() == self.conf.monitor.lower():
                    return m
            log.info("Монитор %s не найден, показываю на основном", self.conf.monitor)
        return next((m for m in monitors if m.primary), monitors[0] if monitors else None)

    def _open_settings(self) -> None:
        if self.settings_window is not None and self.settings_window.shell is not None:
            self.settings_window.focus()
            return
        conf = cfg.load()       # из файла: в режиме --fast у self.conf ускоренное время
        values = {"status": f"Программа работает. {self.status_text}",
                  "name": self.conf.user_name,
                  "sit_minutes": int(conf.timer.sit_limit // 60),
                  "break_minutes": int(conf.timer.break_after // 60),
                  "max_snoozes": conf.timer.max_snoozes,
                  "after_meeting_minutes": int(conf.timer.meeting_grace // 60),
                  "snooze_options": self.conf.snooze_options,
                  "reminder_sound": ui.CHIME_ON, "sound": self.conf.sound,
                  "volume": self.conf.volume, "repeat_seconds": self.conf.repeat_seconds,
                  "click_sound": ui.SOUND_ON,
                  "monitor": self.conf.monitor,
                  "exercises_count": self.conf.exercises_count,
                  "exercises": cfg.read_exercises()}
        self.settings_window = SettingsWindow(self.root, values, self._save_settings,
                                              lambda: setattr(self, "settings_window", None))

    def _save_settings(self, v: dict) -> str | None:
        try:
            cfg.save_settings(v)
            cfg.save_exercises(v["exercises"])
        except Exception as exc:
            log.exception("Не удалось сохранить настройки")
            return f"Не удалось сохранить: {exc}"
        new = cfg.load()
        if self.fast:
            new.timer = self.conf.timer
        self.conf = new
        self.engine.s = new.timer
        self._apply_sound()
        self.reminder.set_snooze_options(new.snooze_options)
        log.info("Настройки сохранены: напоминать через %s мин, перерыв %s мин, монитор %r",
                 v["sit_minutes"], v["break_minutes"], v["monitor"] or "основной")
        self._update_tray(time.monotonic())
        return None

    def _apply_sound(self) -> None:
        ui.SOUND_ON = self.conf.click_sound
        ui.CHIME_ON = self.conf.reminder_sound
        ui.CHIME_SOUND, ui.CHIME_VOLUME = self.conf.sound, self.conf.volume
        ui.CHIME_EVERY_MS = self.conf.repeat_seconds * 1000

    def _autostart_on(self) -> bool:
        try:
            return autostart.is_enabled()
        except Exception:
            return False

    def _toggle_autostart(self) -> None:
        if autostart.is_enabled():
            autostart.disable()
            log.info("Автозапуск выключен")
        else:
            autostart.enable()
            log.info("Автозапуск включён: %s", autostart.command())
        if self.icon:
            self.icon.update_menu()

    def _toggle_sound(self) -> None:
        ui.SOUND_ON = not ui.SOUND_ON
        self.conf.click_sound = ui.SOUND_ON
        try:
            cfg.save_settings({"click_sound": ui.SOUND_ON})
        except Exception:
            log.exception("Не удалось сохранить click_sound")
        log.info("Звук щелчка %s", "включён" if ui.SOUND_ON else "выключен")
        ui.play_click()
        if self.icon:
            self.icon.update_menu()

    def _toggle_chime(self) -> None:
        ui.CHIME_ON = not ui.CHIME_ON
        self.conf.reminder_sound = ui.CHIME_ON
        try:
            cfg.save_settings({"reminder_sound": ui.CHIME_ON})
        except Exception:
            log.exception("Не удалось сохранить reminder_sound")
        log.info("Звук напоминания %s", "включён" if ui.CHIME_ON else "выключен")
        ui.play_chime()
        if self.icon:
            self.icon.update_menu()

    def _test_reminder(self) -> None:
        monitor = self._target_monitor()
        if monitor is None:
            return
        self.engine.reminder_open = True
        self.reminder.show(monitor, int(self.engine.sitting_seconds(time.monotonic()) // 60),
                           cfg.pick_exercises(self.conf.exercises_count), self.engine.can_snooze)

    def _quit(self) -> None:
        log.info("Программа закрыта из трея")
        self.popup.close()
        if self.settings_window is not None:
            self.settings_window.close()
        if self.icon:
            self.icon.stop()
        self.root.destroy()

    def _tk_error(self, *args) -> None:
        log.error("Ошибка tkinter", exc_info=args)


def check() -> None:
    """Диагностика: что программа видит прямо сейчас."""
    cfg.ensure_user_files()
    conf = cfg.load()
    print("Мониторы:")
    for m in winapi.list_monitors():
        target = conf.monitor.lower() if conf.monitor else ("primary" if m.primary else "")
        mark = "  <- напоминание" if target in (m.device.lower(), "primary") else ""
        print(f"  {m.device}  {m.width}x{m.height} at ({m.x},{m.y})"
              f"{' основной' if m.primary else ''}{mark}")
    print(f"Без мыши и клавиатуры: {winapi.idle_seconds():.0f} с")
    print(f"Состояние экрана: {winapi.QUNS_NAMES.get(winapi.notification_state(), '?')}")
    det = MeetingDetector(conf.meeting).detect()
    print(f"Встреча: {'ДА' if det.meeting else 'нет'};  занят: {'ДА' if det.busy else 'нет'}")
    for r in det.reasons:
        print(f"  - {r}")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="sit_timer")
    p.add_argument("--check", action="store_true", help="показать, что видит программа, и выйти")
    p.add_argument("--no-ask", action="store_true", help="не спрашивать при запуске, кто за компьютером")
    p.add_argument("--fast", action="store_true", help="ускоренный режим для проверки (минуты → секунды)")
    args = p.parse_args(argv)

    winapi.set_dpi_aware()
    if args.check:
        check()
        return

    setup_logging()
    if not winapi.acquire_single_instance(MUTEX_NAME):
        log.info("Программа уже запущена, второй экземпляр закрывается")
        winapi.send_signal(SETTINGS_EVENT)
        return
    winapi.create_signal(SETTINGS_EVENT)

    cfg.ensure_user_files()
    conf = cfg.load()
    if args.fast:
        t = conf.timer
        t.sit_limit, t.break_after, t.snooze, t.meeting_grace, t.step_away = 60, 120, 30, 20, 20
    log.info("Старт: сидеть %s мин, перерыв %s мин, монитор %s", conf.timer.sit_limit / 60,
             conf.timer.break_after / 60, conf.monitor)
    App(conf, ask=not args.no_ask, fast=args.fast).run()
