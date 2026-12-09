"""Точка входа для SitTimer.exe (PyInstaller)."""
import ctypes
import sys
import traceback

try:
    from sit_timer.app import main
    main(sys.argv[1:])
except SystemExit:
    raise
except Exception:
    ctypes.windll.user32.MessageBoxW(None, "Программа упала с ошибкой:\n\n" + traceback.format_exc()[-1500:],
                                     "Напоминалка о перерывах", 0x10)
    raise
