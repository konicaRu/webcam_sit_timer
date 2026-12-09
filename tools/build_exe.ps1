# Сборка dist\SitTimer.exe (один файл, без консоли).
# Запуск из папки проекта после install.ps1:
#   powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$py = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { throw 'Сначала запусти install.ps1.' }

& $py -m pip install --quiet --disable-pip-version-check -r requirements-dev.txt
if ($LASTEXITCODE -ne 0) { throw 'Не удалось установить PyInstaller.' }

& $py tools\make_icon.py | Out-Null

& $py -m PyInstaller --noconfirm --clean --onefile --windowed `
    --name SitTimer `
    --icon (Join-Path $root 'assets\app.ico') `
    --add-data "$(Join-Path $root 'config.example.toml');." `
    --add-data "$(Join-Path $root 'exercises.example.txt');." `
    --distpath (Join-Path $root 'dist') `
    --workpath (Join-Path $root 'build') `
    --specpath (Join-Path $root 'build') `
    --paths $root `
    (Join-Path $root 'tools\exe_entry.py')
if ($LASTEXITCODE -ne 0) { throw 'Сборка не удалась.' }

$exe = Get-Item (Join-Path $root 'dist\SitTimer.exe')
Write-Output ("Готово: {0} ({1:N1} МБ)" -f $exe.FullName, ($exe.Length / 1MB))
