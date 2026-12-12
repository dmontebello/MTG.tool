"""WSL-aware helpers: Windows path conversion and clipboard (docs/10 §5)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

WINDOWS_PATH_RE = re.compile(r"^[A-Za-z]:[\\/]")
CLIP_EXE = "/mnt/c/Windows/System32/clip.exe"
CMD_EXE = "/mnt/c/Windows/System32/cmd.exe"
WINDOWS_ROOT = Path("/mnt/c")
UTF16_BOM = "\ufeff"


def in_wsl() -> bool:
    """True when running inside a WSL distribution."""
    return bool(os.environ.get("WSL_DISTRO_NAME"))


def to_local_path(path: str | Path) -> Path:
    """Convert ``C:\\x\\y`` to ``/mnt/c/x/y`` via ``wslpath -u`` when inside WSL."""
    text = str(path)
    if in_wsl() and WINDOWS_PATH_RE.match(text):
        result = subprocess.run(["wslpath", "-u", text], capture_output=True, text=True, check=True)
        return Path(result.stdout.strip())
    return Path(text)


class ClipboardError(Exception):
    """The clipboard could not be written."""


def copy_to_clipboard(text: str) -> None:
    """Copy text to the system clipboard (``clip.exe`` in WSL, ``pyperclip`` elsewhere)."""
    if in_wsl():
        clip = CLIP_EXE if Path(CLIP_EXE).exists() else shutil.which("clip.exe")
        if clip is None:
            raise ClipboardError("clip.exe not found")
        # [VERIFY] encoding: UTF-16LE with BOM so accents survive (docs/OPEN_QUESTIONS.md).
        data = (UTF16_BOM + text).encode("utf-16-le")
        subprocess.run([clip], input=data, check=True)
        return
    try:
        import pyperclip  # type: ignore[import-not-found,unused-ignore]
    except ImportError as exc:
        raise ClipboardError("install pyperclip (`uv add pyperclip`) to use --clip") from exc
    pyperclip.copy(text)


def windows_user() -> str | None:
    """Windows user name seen from WSL (``cmd.exe /c echo %USERNAME%``)."""
    if not in_wsl() or not Path(CMD_EXE).exists():
        return None
    try:
        result = subprocess.run(
            [CMD_EXE, "/c", "echo %USERNAME%"],
            capture_output=True,
            text=True,
            check=True,
            cwd=str(WINDOWS_ROOT),
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    name = result.stdout.strip()
    return name or None


def windows_documents_dir() -> Path | None:
    """``/mnt/c/Users/<user>/Documents`` when running in WSL."""
    user = windows_user()
    return WINDOWS_ROOT / "Users" / user / "Documents" if user else None
