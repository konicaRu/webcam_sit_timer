# PyInstaller: сборка dist\SitTimer.exe. Запуск через tools\build_exe.ps1.
# Из сборки убрано то, что программе не нужно (AVIF/WebP в Pillow, SSL, часовые пояса
# и лишние кодировки Tcl и т.п.): exe получается вдвое меньше.
import os

ROOT = os.path.abspath(os.path.join(SPECPATH, '..'))

EXCLUDE_MODULES = [
    'ssl', '_ssl', '_hashlib', 'hashlib', 'email', 'http', 'xml', 'xmlrpc',
    'unittest', 'pydoc', 'pydoc_data', 'doctest', 'asyncio', 'multiprocessing', 'concurrent',
    'sqlite3', 'lib2to3', 'distutils', 'setuptools', 'pkg_resources',
    'lzma', '_lzma', 'bz2', '_bz2', 'pyexpat', 'unicodedata', 'numpy',
    'PIL._avif', 'PIL.AvifImagePlugin', 'PIL._webp', 'PIL.WebPImagePlugin',
    'PIL._imagingcms', 'PIL.ImageCms', 'PIL.ImageQt', 'PIL.ImageTk', 'PIL.ImageShow',
]

DROP_BINARIES = ('_avif', '_webp', '_imagingcms', 'libcrypto', 'libssl', '_ssl', '_hashlib',
                 '_lzma', '_bz2', 'pyexpat', '_elementtree', 'unicodedata')

KEEP_TCL_ENCODINGS = {'ascii.enc', 'cp1251.enc', 'cp1252.enc', 'cp866.enc', 'iso8859-1.enc',
                      'iso8859-5.enc', 'koi8-r.enc', 'utf-8.enc', 'unicode.enc'}


def keep_data(dest: str) -> bool:
    d = dest.replace('/', '\\').lower()
    if d.startswith(('_tcl_data\\tzdata', '_tcl_data\\msgs', '_tk_data\\msgs', '_tk_data\\images',
                     '_tk_data\\demos', 'tcl8\\')):
        return False
    if d.startswith('_tcl_data\\encoding\\') and d.rsplit('\\', 1)[-1] not in KEEP_TCL_ENCODINGS:
        return False
    return True


a = Analysis(
    [os.path.join(ROOT, 'tools', 'exe_entry.py')],
    pathex=[ROOT],
    datas=[(os.path.join(ROOT, 'config.example.toml'), '.'),
           (os.path.join(ROOT, 'exercises.example.txt'), '.')],
    excludes=EXCLUDE_MODULES,
    # значок трея pystray сохраняет через Pillow в ICO; плагины Pillow грузятся динамически
    hiddenimports=['PIL.IcoImagePlugin', 'PIL.PngImagePlugin', 'PIL.BmpImagePlugin'],
    noarchive=False,
)
a.binaries = [b for b in a.binaries if not any(x in b[0].lower() for x in DROP_BINARIES)]
a.datas = [d for d in a.datas if keep_data(d[0])]

pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name='SitTimer',
    icon=os.path.join(ROOT, 'assets', 'app.ico'),
    console=bool(os.environ.get('SITTIMER_CONSOLE')),
    upx=False,
    runtime_tmpdir=None,
)
