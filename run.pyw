# Запуск без окна консоли. Можно открыть двойным кликом:
# если файл открыт не тем Python, он перезапускает себя через .venv проекта.
import ctypes
import subprocess
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
VENV_PYTHONW = VENV / "Scripts" / "pythonw.exe"


def error_box(text: str) -> None:
    ctypes.windll.user32.MessageBoxW(None, text, "Напоминалка о перерывах", 0x10)


if Path(sys.prefix).resolve() != VENV.resolve():
    if not VENV_PYTHONW.exists():
        error_box(f"Не найдено окружение {VENV}.\nУстановка описана в README.md.")
        sys.exit(1)
    subprocess.Popen([str(VENV_PYTHONW), str(Path(__file__).resolve()), *sys.argv[1:]], cwd=ROOT)
    sys.exit(0)

sys.path.insert(0, str(ROOT))
try:
    from sit_timer.app import main
    main(sys.argv[1:])
except SystemExit:
    raise
except Exception:
    error_box("Программа упала с ошибкой:\n\n" + traceback.format_exc()[-1500:])
    raise
