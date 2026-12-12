"""Secrets in the OS credential store (docs/11 §3): Windows Credential Manager via ``keyring``.

The CardTrader token lives under service ``MTGtool``, username ``cardtrader``. It is never written
to a file; a legacy ``secrets.env`` is imported once and deleted.
"""

from __future__ import annotations

import os
from pathlib import Path

import keyring
from keyring.errors import KeyringError, PasswordDeleteError

SERVICE = "MTGtool"
USERNAMES = {"CARDTRADER_TOKEN": "cardtrader"}
LEGACY_APP_DIR = "mtgtool"
LEGACY_FILE_NAME = "secrets.env"


class SecretsError(Exception):
    """The credential store is unavailable or refused the operation."""


def username_for(name: str) -> str:
    """Keyring username of a secret name (``CARDTRADER_TOKEN`` → ``cardtrader``)."""
    return USERNAMES.get(name, name.lower())


def legacy_file() -> Path:
    """Legacy file-based store of earlier versions: ``~/.config/mtgtool/secrets.env``."""
    base = os.environ.get("XDG_CONFIG_HOME")
    return (Path(base) if base else Path.home() / ".config") / LEGACY_APP_DIR / LEGACY_FILE_NAME


def _parse(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key, _, value = stripped.partition("=")
            values[key.strip()] = value.strip()
    return values


def migrate_legacy_file(path: Path | None = None) -> list[str]:
    """Import the secrets of an old ``secrets.env`` into the keyring and delete the file.

    Returns the names imported (never their values). The file is deleted only after every secret
    has been stored.
    """
    file = path or legacy_file()
    if not file.is_file():
        return []
    values = _parse(file.read_text(encoding="utf-8"))
    for name, value in values.items():
        if value:
            set_secret(name, value)
    file.unlink()
    return sorted(values)


def get_secret(name: str, *, migrate: bool = True) -> str | None:
    """Environment variable (an explicit override), else the keyring; ``None`` if not set."""
    env = os.environ.get(name)
    if env:
        return env
    if migrate:
        migrate_legacy_file()
    try:
        return keyring.get_password(SERVICE, username_for(name))
    except KeyringError as exc:
        raise SecretsError(f"credential store unavailable: {exc}") from exc


def set_secret(name: str, value: str) -> None:
    try:
        keyring.set_password(SERVICE, username_for(name), value)
    except KeyringError as exc:
        raise SecretsError(f"cannot store the secret: {exc}") from exc


def delete_secret(name: str) -> bool:
    """Remove a secret; ``False`` if it was not stored."""
    try:
        keyring.delete_password(SERVICE, username_for(name))
    except PasswordDeleteError:
        return False
    except KeyringError as exc:
        raise SecretsError(f"cannot remove the secret: {exc}") from exc
    return True
