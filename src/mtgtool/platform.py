"""Native platform helpers: clipboard and the user's Documents folder (docs/11)."""

from __future__ import annotations

import sys
from importlib import import_module
from pathlib import Path

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
DOCUMENTS_FOLDER_ID = "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}"  # FOLDERID_Documents


class ClipboardError(Exception):
    """The clipboard could not be written."""


def to_local_path(path: str | Path) -> Path:
    """A user-supplied path as a :class:`Path` (``~`` expanded)."""
    return Path(path).expanduser()


def copy_to_clipboard(text: str) -> None:
    """Copy text to the system clipboard (Win32 on Windows, ``pyperclip`` elsewhere)."""
    if sys.platform == "win32":
        _copy_windows(text)
    else:
        try:
            pyperclip = import_module("pyperclip")
        except ImportError as exc:
            raise ClipboardError("install pyperclip (`uv add pyperclip`) to use --clip") from exc
        pyperclip.copy(text)


if sys.platform == "win32":

    def _copy_windows(text: str) -> None:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
        kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
        kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
        kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
        user32.OpenClipboard.argtypes = [wintypes.HWND]
        user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
        user32.SetClipboardData.restype = wintypes.HANDLE
        data = (text.replace("\r\n", "\n").replace("\n", "\r\n") + "\0").encode("utf-16-le")
        handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
        if not handle:
            raise ClipboardError("GlobalAlloc failed")
        pointer = kernel32.GlobalLock(handle)
        ctypes.memmove(pointer, data, len(data))
        kernel32.GlobalUnlock(handle)
        if not user32.OpenClipboard(None):
            kernel32.GlobalFree(handle)
            raise ClipboardError("cannot open the clipboard")
        try:
            user32.EmptyClipboard()
            if not user32.SetClipboardData(CF_UNICODETEXT, handle):
                kernel32.GlobalFree(handle)
                raise ClipboardError("SetClipboardData failed")
        finally:
            user32.CloseClipboard()


def documents_dir() -> Path:
    """The user's Documents folder (honours OneDrive redirection on Windows)."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = (
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            )

        guid = GUID()
        ole32 = ctypes.WinDLL("ole32")
        shell32 = ctypes.WinDLL("shell32")
        ole32.CLSIDFromString.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(GUID)]
        shell32.SHGetKnownFolderPath.argtypes = [
            ctypes.POINTER(GUID),
            wintypes.DWORD,
            wintypes.HANDLE,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
        if ole32.CLSIDFromString(DOCUMENTS_FOLDER_ID, ctypes.byref(guid)) == 0:
            raw = ctypes.c_void_p()
            if shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(raw)) == 0:
                try:
                    return Path(ctypes.wstring_at(raw))
                finally:
                    ole32.CoTaskMemFree(raw)
    return Path.home() / "Documents"
