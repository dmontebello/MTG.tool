# PyInstaller spec (docs/11 §7.1): folder mode, two executables in one dist/MTGtool.
# NOTE: NTFS is case-insensitive, so "MTGtool.exe" and "mtgtool.exe" would be the same file; the GUI is MTGtoolGUI.exe.
#   mtgtool.exe  console, the CLI           (src/mtgtool/__main__.py)
#   MTGtoolGUI.exe windowed + icon, the GUI   (src/mtgtool/gui/__main__.py)
# Run from the repository root:  pyinstaller packaging/mtgtool.spec --noconfirm
import tomllib
from pathlib import Path

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo,
    StringFileInfo,
    StringStruct,
    StringTable,
    VarFileInfo,
    VarStruct,
    VSVersionInfo,
)

ROOT = Path(SPECPATH).parent
SRC = ROOT / "src" / "mtgtool"
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
ICON = str(SRC / "gui" / "assets" / "mtgtool.ico")

# Windows file version = project.version padded to four numbers (0.1.0 -> 0.1.0.0).
numbers = [int(x) for x in VERSION.split(".")[:3]]
numbers += [0] * (4 - len(numbers))
VERSION_INFO = VSVersionInfo(
    ffi=FixedFileInfo(filevers=tuple(numbers), prodvers=tuple(numbers), mask=0x3F, flags=0x0,
                      OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
    kids=[
        StringFileInfo([StringTable("040904B0", [
            StringStruct("CompanyName", "MTGtool"),
            StringStruct("FileDescription", "MTGtool - Commander deck analyzer"),
            StringStruct("FileVersion", VERSION),
            StringStruct("InternalName", "MTGtool"),
            StringStruct("ProductName", "MTGtool"),
            StringStruct("ProductVersion", VERSION),
        ])]),
        VarFileInfo([VarStruct("Translation", [0x0409, 1200])]),
    ],
)

# Package data read through importlib.resources / sys._MEIPASS (never a path relative to the cwd).
DATAS = [
    (str(ROOT / "config" / "default.toml"), "config"),
    (str(ROOT / "config" / "drivers.toml"), "config"),
    (str(ROOT / "config" / "playstyles.toml"), "config"),
    (str(ROOT / "config" / "overrides.toml"), "config"),
    (str(ROOT / "config" / "roles_rules.toml"), "config"),
    (str(ROOT / "config" / "game_changers.txt"), "config"),
    (str(ROOT / "config" / "user_exclude.txt"), "config"),
    (str(SRC / "db" / "schema.sql"), "mtgtool/db"),
    (str(SRC / "db" / "migrations" / "*.sql"), "mtgtool/db/migrations"),
    (str(SRC / "gui" / "assets" / "*"), "mtgtool/gui/assets"),
    (str(ROOT / "docs" / "guida-utente.md"), "docs"),
    (str(ROOT / "CHANGELOG.md"), "."),
]
HIDDEN = ["keyring.backends.Windows", "keyring.backends.fail", "pyqtgraph"]
EXCLUDES = ["ortools", "fastapi", "jinja2", "pytest", "tkinter", "mypy"]


def analysis(script: str) -> Analysis:
    return Analysis(
        [str(SRC / script)],
        pathex=[str(ROOT / "src")],
        datas=DATAS,
        hiddenimports=HIDDEN,
        excludes=EXCLUDES,
        noarchive=False,
    )


cli_a = analysis("__main__.py")
gui_a = analysis("gui/__main__.py")
cli_exe = EXE(PYZ(cli_a.pure), cli_a.scripts, [], exclude_binaries=True, name="mtgtool",
              console=True, icon=ICON, version=VERSION_INFO)
gui_exe = EXE(PYZ(gui_a.pure), gui_a.scripts, [], exclude_binaries=True, name="MTGtoolGUI",
              console=False, icon=ICON, version=VERSION_INFO)
coll = COLLECT(
    cli_exe, cli_a.binaries, cli_a.datas,
    gui_exe, gui_a.binaries, gui_a.datas,
    strip=False, upx=False, name="MTGtool",
)
