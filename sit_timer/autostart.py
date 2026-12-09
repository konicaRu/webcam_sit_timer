"""Автозапуск вместе с Windows: значение в HKCU\\...\\Run.

Старый способ (ярлык в папке «Автозагрузка» от tools/install_shortcuts.ps1) тоже
распознаётся, а при выключении удаляется."""
from __future__ import annotations

import os
import sys
import winreg
from pathlib import Path

from . import config as cfg

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "SitTimer"
SHORTCUT_NAME = "Напоминалка о перерывах.lnk"


def _startup_shortcut() -> Path:
    appdata = Path(os.environ.get("APPDATA", Path.home()))
    return appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / SHORTCUT_NAME


def command() -> str:
    if cfg.FROZEN:
        return f'"{sys.executable}"'
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    return f'"{pythonw}" "{cfg.ROOT / "run.pyw"}"'


def _run_value() -> str | None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, VALUE_NAME)
            return str(value)
    except FileNotFoundError:
        return None


def is_enabled() -> bool:
    return _run_value() is not None or _startup_shortcut().exists()


def enable() -> None:
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, command())


def disable() -> None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, VALUE_NAME)
    except FileNotFoundError:
        pass
    shortcut = _startup_shortcut()
    if shortcut.exists():
        shortcut.unlink()
