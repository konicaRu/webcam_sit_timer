# Создаёт ярлыки «Напоминалка о перерывах»: на рабочем столе и в автозапуске Windows.
# Запуск: powershell -ExecutionPolicy Bypass -File tools\install_shortcuts.ps1
# Без автозапуска: добавь ключ -NoAutostart. Удалить автозапуск: удалить ярлык из папки shell:startup.

param([switch]$NoAutostart)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$pythonw = Join-Path $root '.venv\Scripts\pythonw.exe'
$script = Join-Path $root 'run.pyw'
$icon = Join-Path $root 'assets\app.ico'

if (-not (Test-Path $pythonw)) { throw "Нет $pythonw. Сначала создай окружение (см. README.md)." }

# Значок для ярлыков
& (Join-Path $root '.venv\Scripts\python.exe') (Join-Path $root 'tools\make_icon.py')

$shell = New-Object -ComObject WScript.Shell
$name = 'Напоминалка о перерывах.lnk'
$targets = @(
    (Join-Path ([Environment]::GetFolderPath('Desktop')) $name),
    (Join-Path $root $name)
)
if (-not $NoAutostart) { $targets += (Join-Path ([Environment]::GetFolderPath('Startup')) $name) }
foreach ($path in $targets) {
    $lnk = $shell.CreateShortcut($path)
    $lnk.TargetPath = $pythonw
    $lnk.Arguments = "`"$script`""
    $lnk.WorkingDirectory = $root
    $lnk.IconLocation = $icon
    $lnk.Description = 'Напоминалка о перерывах'
    $lnk.Save()
    Write-Output "Ярлык: $path"
}
