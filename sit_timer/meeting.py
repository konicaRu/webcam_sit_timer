"""Определение встречи. Принцип: если не уверены, считаем, что встреча идёт.

Правила:
- камеру заняла любая программа (кроме исключений) -> встреча сразу;
- микрофон заняла программа для встреч (Zoom, Телемост, Teams...) -> встреча сразу;
- микрофон заняла другая программа (браузер, Telegram...) -> встреча, только если
  микрофон занят без перерыва дольше mic_long_seconds: короткая диктовка не в счёт;
- программы голосового ввода из ignore_apps не учитываются вообще;
- открыто окно с заголовком из списка или запущен процесс из списка -> встреча сразу;
- полноэкранное приложение или презентация -> напоминание ждёт. Исключение: на весь
  экран открыты только игры из fullscreen_games. Сигнал Windows «полноэкранное приложение»
  бывает ложным (оверлеи), поэтому проверяем, что такое окно действительно есть.
  Признаки встречи выше действуют и во время игры.
"""
from __future__ import annotations

import logging
import time
import winreg
from dataclasses import dataclass, field

from . import winapi

log = logging.getLogger(__name__)

CONSENT_STORE = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore"
BUSY_STATES = {2, 3, 4, 7}
FULLSCREEN_APP = 2            # этот сигнал Windows бывает ложным, нужна проверка окон
PRESENTATION = 4              # режим презентации блокирует всегда, даже если открыта игра
DEFAULT_GAMES = ["World of Warcraft", "\\steamapps\\common\\"]


@dataclass
class MeetingSettings:
    meeting_apps: list[str] = field(default_factory=list)
    ignore_apps: list[str] = field(default_factory=list)
    mic_long_seconds: float = 180
    window_titles: list[str] = field(default_factory=list)
    processes: list[str] = field(default_factory=list)
    suppress_fullscreen: bool = True
    fullscreen_games: list[str] = field(default_factory=lambda: list(DEFAULT_GAMES))


@dataclass
class Detection:
    meeting: bool                 # идёт встреча: напоминаний нет, время считается сидением
    busy: bool                    # полноэкранный режим: напоминаний нет
    reasons: list[str]

    @property
    def blocked(self) -> bool:
        return self.meeting or self.busy


def _app_name(key_name: str) -> str:
    """'C:#Program Files#Zoom#bin#Zoom.exe' -> 'Zoom.exe'."""
    return key_name.replace("#", "\\").rsplit("\\", 1)[-1]


def apps_in_use(capability: str) -> list[str]:
    """Ключи приложений (полный путь через # или имя пакета), которые сейчас
    используют микрофон или камеру."""
    in_use: list[str] = []
    try:
        root = winreg.OpenKey(winreg.HKEY_CURRENT_USER, f"{CONSENT_STORE}\\{capability}")
    except FileNotFoundError:
        return in_use

    def check(key, name: str) -> None:
        try:
            start, _ = winreg.QueryValueEx(key, "LastUsedTimeStart")
            stop, _ = winreg.QueryValueEx(key, "LastUsedTimeStop")
        except FileNotFoundError:
            return
        if start and stop == 0:
            in_use.append(name)

    with root:
        for i in range(winreg.QueryInfoKey(root)[0]):
            name = winreg.EnumKey(root, i)
            with winreg.OpenKey(root, name) as sub:
                if name == "NonPackaged":
                    for j in range(winreg.QueryInfoKey(sub)[0]):
                        sub_name = winreg.EnumKey(sub, j)
                        with winreg.OpenKey(sub, sub_name) as app_key:
                            check(app_key, sub_name)
                else:
                    check(sub, name)
    return in_use


def _matches(key: str, patterns: list[str]) -> bool:
    low = key.lower()
    return any(p.lower() in low for p in patterns)


class MeetingDetector:
    def __init__(self, settings: MeetingSettings):
        self.s = settings
        self._mic_since: dict[str, float] = {}   # с какого момента программа держит микрофон

    def _fullscreen_blocks(self, state: int) -> bool:
        """Мешает ли показу то, что сейчас на экране. Активное окно не важно: игра может
        быть на одном мониторе, а работа на другом."""
        if state not in BUSY_STATES:
            return False
        if state == PRESENTATION:
            return True
        paths = winapi.fullscreen_process_paths()
        if not paths:
            return state != FULLSCREEN_APP
        return not all(_matches(p, self.s.fullscreen_games) for p in paths)

    def detect(self, now: float | None = None) -> Detection:
        now = time.monotonic() if now is None else now
        meeting: list[str] = []
        busy: list[str] = []

        try:
            for key in apps_in_use("webcam"):
                if not _matches(key, self.s.ignore_apps):
                    meeting.append(f"камера: {_app_name(key)}")
        except Exception:
            log.exception("Проверка камеры не удалась")
            meeting.append("не удалось проверить камеру")

        try:
            mic = [k for k in apps_in_use("microphone") if not _matches(k, self.s.ignore_apps)]
            self._mic_since = {k: self._mic_since.get(k, now) for k in mic}
            for key in mic:
                name = _app_name(key)
                held = now - self._mic_since[key]
                if _matches(key, self.s.meeting_apps):
                    meeting.append(f"микрофон: {name}")
                elif held >= self.s.mic_long_seconds:
                    meeting.append(f"микрофон {int(held // 60)} мин: {name}")
        except Exception:
            log.exception("Проверка микрофона не удалась")
            meeting.append("не удалось проверить микрофон")

        if self.s.window_titles:
            try:
                for title in winapi.visible_window_titles():
                    if _matches(title, self.s.window_titles):
                        meeting.append(f"окно: {title[:60]}")
            except Exception:
                log.exception("Проверка окон не удалась")
                meeting.append("не удалось проверить окна")

        if self.s.processes:
            try:
                running = winapi.running_process_names()
                for proc in self.s.processes:
                    if proc.lower() in running:
                        meeting.append(f"процесс: {proc}")
            except Exception:
                log.exception("Проверка процессов не удалась")
                meeting.append("не удалось проверить процессы")

        if self.s.suppress_fullscreen:
            try:
                state = winapi.notification_state()
                if self._fullscreen_blocks(state):
                    busy.append(winapi.QUNS_NAMES.get(state, f"состояние {state}"))
            except Exception:
                log.exception("Проверка полноэкранного режима не удалась")
                busy.append("не удалось проверить полноэкранный режим")

        return Detection(meeting=bool(meeting), busy=bool(busy), reasons=meeting + busy)
