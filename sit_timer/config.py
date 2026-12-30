"""Настройки: config.toml и exercises.txt.

В репозитории лежат образцы config.example.toml и exercises.example.txt. При первом запуске
они копируются в config.toml и exercises.txt. Это личные файлы пользователя, git их не видит.
Из исходников личные файлы лежат в папке проекта, у SitTimer.exe — в %APPDATA%\\SitTimer."""
from __future__ import annotations

import os
import random
import re
import shutil
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .engine import TimerSettings
from .meeting import DEFAULT_GAMES, MeetingSettings

FROZEN = bool(getattr(sys, "frozen", False))   # запущен собранный SitTimer.exe
if FROZEN:
    BUNDLE = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))   # образцы внутри exe
    ROOT = Path(os.environ.get("APPDATA", Path.home())) / "SitTimer"       # личные файлы
else:
    BUNDLE = ROOT = Path(__file__).resolve().parent.parent

CONFIG_PATH = ROOT / "config.toml"
CONFIG_EXAMPLE = BUNDLE / "config.example.toml"
EXERCISES_PATH = ROOT / "exercises.txt"
EXERCISES_EXAMPLE = BUNDLE / "exercises.example.txt"
LOG_DIR = ROOT / "logs"

DEFAULT_EXERCISES = ["Встань и пройдись 3–5 минут", "Покрути плечами", "Потянись вверх"]


@dataclass
class AppConfig:
    user_name: str
    timer: TimerSettings
    meeting: MeetingSettings
    monitor: str                # '' = основной монитор
    exercises_count: int
    snooze_options: list[int]   # минуты в меню «Отложить»
    click_sound: bool = True    # щелчок при нажатии кнопок
    reminder_sound: bool = True   # мягкий сигнал, пока на напоминание не ответили


def ensure_user_files() -> None:
    """Создаёт личные файлы настроек из образцов, если их ещё нет."""
    ROOT.mkdir(parents=True, exist_ok=True)
    for real, example in ((CONFIG_PATH, CONFIG_EXAMPLE), (EXERCISES_PATH, EXERCISES_EXAMPLE)):
        if not real.exists() and example.exists():
            shutil.copyfile(example, real)


def load(path: Path = CONFIG_PATH) -> AppConfig:
    data = tomllib.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    user = data.get("user", {})
    t = data.get("timer", {})
    r = data.get("reminder", {})
    m = data.get("meeting", {})
    return AppConfig(
        user_name=str(user.get("name", "")).strip(),
        timer=TimerSettings(
            sit_limit=float(t.get("sit_minutes", 30)) * 60,
            break_after=float(t.get("break_minutes", 5)) * 60,
            step_away=float(t.get("step_away_minutes", 1)) * 60,
            snooze=float(t.get("snooze_minutes", 10)) * 60,
            max_snoozes=int(t.get("max_snoozes", 2)),
            meeting_grace=float(t.get("after_meeting_minutes", 5)) * 60,
        ),
        meeting=MeetingSettings(
            meeting_apps=list(m.get("meeting_apps", [])),
            ignore_apps=list(m.get("ignore_apps", [])),
            mic_long_seconds=float(m.get("mic_long_minutes", 3)) * 60,
            window_titles=list(m.get("window_titles", [])),
            processes=list(m.get("processes", [])),
            suppress_fullscreen=bool(m.get("suppress_fullscreen", True)),
            fullscreen_games=list(m.get("fullscreen_games", DEFAULT_GAMES)),
        ),
        monitor=str(r.get("monitor", "")),
        exercises_count=int(r.get("exercises_count", 3)),
        snooze_options=[int(x) for x in t.get("snooze_options", [5, 10, 15, 20])],
        click_sound=bool(r.get("click_sound", True)),
        reminder_sound=bool(r.get("reminder_sound", True)),
    )


def _set_value(text: str, key: str, value: str) -> str:
    """Меняет значение ключа в TOML, сохраняя комментарии и всё остальное."""
    pattern = re.compile(rf"^({re.escape(key)}\s*=\s*)('[^'\n]*'|\"[^\"\n]*\"|[^\s#]+)", re.M)
    if not pattern.search(text):
        raise ValueError(f"В config.toml нет ключа {key}")
    return pattern.sub(lambda mt: mt.group(1) + value, text, count=1)


def _toml_str(value: str) -> str:
    value = value.replace("\n", " ")
    if "'" not in value:
        return f"'{value}'"       # литеральная строка: обратные слэши как есть
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def save_basic(name: str, sit_minutes: int, break_minutes: int, monitor: str,
               path: Path = CONFIG_PATH) -> None:
    """Сохраняет то, что меняется в окне «Настройки»."""
    ensure_user_files()
    text = path.read_text(encoding="utf-8")
    text = _set_value(text, "name", _toml_str(name.strip()))
    text = _set_value(text, "sit_minutes", str(int(sit_minutes)))
    text = _set_value(text, "break_minutes", str(int(break_minutes)))
    text = _set_value(text, "monitor", _toml_str(monitor))
    tomllib.loads(text)  # проверка, что файл остался корректным
    path.write_text(text, encoding="utf-8")


def save_click_sound(on: bool, path: Path = CONFIG_PATH) -> None:
    """Включает или выключает щелчок (переключатель в меню трея)."""
    _save_reminder_flag("click_sound", on, "щелчок при нажатии кнопок в окнах", path)


def save_reminder_sound(on: bool, path: Path = CONFIG_PATH) -> None:
    """Включает или выключает сигнал напоминания (переключатель в меню трея)."""
    _save_reminder_flag("reminder_sound", on, "мягкий сигнал напоминания", path)


def _save_reminder_flag(key: str, on: bool, comment: str, path: Path) -> None:
    ensure_user_files()
    text = path.read_text(encoding="utf-8")
    value = "true" if on else "false"
    try:
        text = _set_value(text, key, value)
    except ValueError:  # старый config.toml без этого ключа: дописываем в раздел [reminder]
        line = f"{key} = {value}   # {comment}"
        text, found = re.subn(r"^\[reminder\][^\n]*", lambda mt: f"{mt.group(0)}\n{line}",
                              text, count=1, flags=re.M)
        if not found:
            text = text.rstrip("\n") + f"\n\n[reminder]\n{line}\n"
    tomllib.loads(text)
    path.write_text(text, encoding="utf-8")


def read_exercises(path: Path = EXERCISES_PATH) -> list[str]:
    items: list[str] = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                items.append(line)
    return items


def save_exercises(items: list[str], path: Path = EXERCISES_PATH) -> None:
    header = "# Одно упражнение на строку, показываются в этом порядке. Строки с # пропускаются.\n"
    path.write_text(header + "".join(f"{i.strip()}\n" for i in items if i.strip()), encoding="utf-8")


def pick_exercises(count: int, path: Path = EXERCISES_PATH) -> list[str]:
    items = read_exercises(path) or DEFAULT_EXERCISES
    if count >= len(items):
        return items
    chosen = set(random.sample(range(len(items)), count))
    return [item for i, item in enumerate(items) if i in chosen]
