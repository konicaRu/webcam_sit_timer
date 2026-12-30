# ARCHITECTURE

## Назначение

Программа в трее Windows: считает время сидения за компьютером по активности мыши и клавиатуры и через заданное время показывает окно с упражнениями. Во время встреч (Zoom, Телемост, Teams, звонок в браузере) напоминание не показывается. Камера не используется.

## Структура

| Файл | Роль |
|---|---|
| `run.pyw` | точка входа без консоли; если открыт не тем Python, перезапускает себя через `.venv`; при падении показывает MessageBox |
| `sit_timer/app.py` | `App`: tkinter-цикл в главном потоке, трей `pystray` в отдельном потоке (команды передаются через очередь), тик раз в 3 с, значок с цифрой, команды меню, `--check`/`--fast`/`--no-ask` |
| `sit_timer/engine.py` | `Engine`: чистая логика таймера. Копит время только пока человек за компьютером (простой меньше `step_away` или идёт встреча), отлучку вычитает, после `break_after` сбрасывает. Отложить, «не беспокоить», пауза, пауза после встречи. Возвращает `SHOW`/`HIDE` |
| `sit_timer/meeting.py` | `MeetingDetector`: реестр `CapabilityAccessManager\ConsentStore` (кто держит микрофон/камеру), заголовки окон, процессы, `SHQueryUserNotificationState`. Любая ошибка = встреча |
| `sit_timer/winapi.py` | ctypes: `GetLastInputInfo`, мониторы, окна без активации (`WS_EX_NOACTIVATE` + `SetWindowPos(SWP_NOACTIVATE)`), снимок процессов, мьютекс одного экземпляра |
| `sit_timer/ui.py` | окна в стиле Claude Code: `Shell` (безрамочная панель со скруглением через `-transparentcolor`), `OptionList` (меню `❯ 1.`; нажатие — подсветка, щелчок и действие через `FLASH_MS`=350 мс, повторные нажатия в это время игнорируются), `play_click` (системный `Windows Navigation Start.wav`, запасной — синтезированный WAV), `play_chime` (синтезированный мягкий сигнал; `ReminderWindow` повторяет его каждые `CHIME_EVERY_MS`=10 с до первого нажатия или скрытия окна), вопрос при запуске, напоминание, окошко у трея, номера мониторов, настройки |
| `sit_timer/config.py` | `config.toml`/`exercises.txt`: создание из образцов, чтение, точечное сохранение значений с сохранением комментариев. Из исходников личные файлы в папке проекта; у exe (`sys.frozen`) — в `%APPDATA%\SitTimer`, образцы внутри exe (`sys._MEIPASS`) |
| `sit_timer/autostart.py` | автозапуск: значение `SitTimer` в `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`; ярлык в «Автозагрузке» тоже считается и удаляется при выключении |
| `install.ps1` | поиск Python 3.11+, `.venv`, зависимости, личные файлы, ярлыки |
| `tools/build_exe.ps1`, `tools/SitTimer.spec`, `tools/exe_entry.py` | сборка `dist\SitTimer.exe` PyInstaller'ом: один файл ~10 МБ, без консоли, со значком и образцами настроек. В spec исключено ненужное (AVIF/WebP/CMS в Pillow, SSL, часовые пояса и лишние кодировки Tcl). `decimal` и `urllib` исключать нельзя: их тянут `PngImagePlugin` и `pathlib`. `SITTIMER_CONSOLE=1` — отладочная сборка с консолью |
| `tools/install_shortcuts.ps1` | ярлыки на рабочем столе, в автозапуске (`shell:startup`) и в папке проекта |
| `tools/make_icon.py` | `assets/app.ico` и `assets/app.png` |
| `tools/preview_ui.py` | скриншоты всех окон на нейтральной подложке в `docs/screenshots` |
| `tests/` | unittest: `engine`, `meeting` (с подменой реестра), `config` |

## Поток данных

```text
каждые 3 с:  MeetingDetector.detect() ─┐
             winapi.idle_seconds()  ───┼─> Engine.tick() ─> SHOW / HIDE ─> ReminderWindow
                                       └─> status_info() ─> значок трея, окошко у трея
трей (поток pystray) ─> очередь ─> tkinter-поток: настройки, пауза, «не беспокоить», выход
```

Перед показом напоминания встреча проверяется ещё раз. Окно напоминания создаётся один раз при старте и потом только показывается и прячется через WinAPI, чтобы не забирать фокус.

## Стек

Python 3.11+ (нужен `tomllib`), tkinter, `pystray`, `Pillow`, ctypes и `winreg`; для сборки — PyInstaller (`requirements-dev.txt`). Только Windows 10/11. Шрифт Cascadia Mono, если его нет — Consolas.

## Команды

```powershell
powershell -ExecutionPolicy Bypass -File install.ps1
.\.venv\Scripts\python.exe -m unittest discover -s tests -t .
.\.venv\Scripts\pythonw.exe run.pyw --fast
.\.venv\Scripts\python.exe -m sit_timer --check
.\.venv\Scripts\python.exe tools\preview_ui.py
powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1
```

## Changelog

- **2026-12-30.** Мягкий сигнал напоминания с повтором каждые 10 с, пока в окне ничего не нажато. Пункт трея «Звук напоминания» (`reminder_sound`). Ключи, которых нет в старом `config.toml`, теперь дописываются в раздел `[reminder]`, а не в конец файла, где они не читались.
- **2026-12-24.** Сигнал Windows «полноэкранное приложение» (`QUNS_BUSY`) бывает ложным, например при оверлее NVIDIA. Теперь он блокирует, только если `winapi.fullscreen_process_paths` нашла настоящее полноэкранное окно. Остальным сигналам (D3D, презентация, Store) верим как раньше.
- **2026-12-24.** Полноэкранные игры из `fullscreen_games` больше не блокируют напоминание: `MeetingDetector` сверяет пути exe всех полноэкранных окон (`winapi.fullscreen_process_paths`; активное окно не показатель: игра и работа бывают на разных мониторах). Признаки встречи и режим презентации блокируют и во время игры. Добавлено распознавание сеансов TeamViewer.
- **2026-12-09.** Нажатие в окне напоминания: подсветка строки или кнопки, системный щелчок, действие через 0,35 с. Пункт трея «Звук щелчка» (`click_sound` в `config.toml`, `config.save_click_sound`).
- **2026-12-09.** exe уменьшен с 18,4 до 9,7 МБ: сборка через `tools/SitTimer.spec` с исключениями.
- **2026-12-09.** Таймер считает только время за компьютером: `Engine` накапливает `sitting` по тикам; простой больше `step_away` (1 мин) — пауза с вычетом уже засчитанного простоя, больше `break_after` (5 мин) — сброс; разрыв между тиками больше 30 с (сон ПК) не засчитывается. В трее статус «Отошёл».
- **2026-12-09.** Сборка `SitTimer.exe` (PyInstaller, один файл); у exe настройки в `%APPDATA%\SitTimer`; в трее «Запускать вместе с Windows» и «Открыть папку настроек»; запасной шрифт Consolas.
- **2026-12-09.** Первая публичная версия: таймер по мыши и клавиатуре, определение встреч (микрофон/камера/окна/процессы/полноэкранный режим), окно без фокуса на выбранном мониторе, упражнения-чеклист, «Отложить» 5/10/15/20, трей со значком-цифрой и окошком, пауза контроля, «не беспокоить», окно настроек, стиль Claude Code, установщик и ярлыки, личные настройки вне git.
