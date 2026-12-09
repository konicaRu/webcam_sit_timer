# Установка «Напоминалки о перерывах»: окружение Python, зависимости, ярлыки.
# Запуск из папки проекта:
#   powershell -ExecutionPolicy Bypass -File install.ps1
# Без автозапуска при включении Windows:
#   powershell -ExecutionPolicy Bypass -File install.ps1 -NoAutostart

param([switch]$NoAutostart)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
Set-Location $root

# 1. Python 3.11 или новее
function Test-Python([string[]]$cmd) {
    # Пробный запуск без остановки скрипта на сообщениях в stderr.
    $saved = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $rest = @($cmd | Select-Object -Skip 1)
        & $cmd[0] @rest -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" *> $null
        return $LASTEXITCODE -eq 0
    } catch {
        return $false
    } finally {
        $ErrorActionPreference = $saved
    }
}

$python = $null
$candidates = @()
if (Get-Command py -ErrorAction SilentlyContinue) { $candidates += ,@('py', '-3.13'); $candidates += ,@('py', '-3.12'); $candidates += ,@('py', '-3.11') }
if (Get-Command python -ErrorAction SilentlyContinue) { $candidates += ,@('python') }
foreach ($c in $candidates) {
    if (Test-Python $c) { $python = $c; break }
}
if (-not $python) {
    throw "Нужен Python 3.11 или новее: https://www.python.org/downloads/ (при установке отметь «Add python.exe to PATH»)."
}
Write-Output "Python: $($python -join ' ')"

# 2. Окружение и зависимости
if (-not (Test-Path '.venv\Scripts\python.exe')) {
    $rest = @($python | Select-Object -Skip 1)
    & $python[0] @rest -m venv .venv
}
& .venv\Scripts\python.exe -m pip install --quiet --disable-pip-version-check -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Не удалось установить зависимости.' }

# 3. Личные файлы настроек из образцов
& .venv\Scripts\python.exe -c "import sys; sys.path.insert(0, '.'); from sit_timer import config; config.ensure_user_files()"

# 4. Ярлыки
if ($NoAutostart) {
    & powershell -NoProfile -ExecutionPolicy Bypass -File tools\install_shortcuts.ps1 -NoAutostart
} else {
    & powershell -NoProfile -ExecutionPolicy Bypass -File tools\install_shortcuts.ps1
}

Write-Output ''
Write-Output 'Готово. Запусти «Напоминалку о перерывах» с рабочего стола.'
