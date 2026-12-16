"""User settings file ``settings.toml`` (docs/11 §3): load, merge with defaults, save."""

from __future__ import annotations

import dataclasses
import json
import tomllib
from pathlib import Path
from typing import Any

from mtgtool.config import (
    Config,
    ConfigError,
    PurchaseProfile,
    UserSettings,
    _build,
    _deep_merge,
    settings_file,
)

SECTIONS = ("ui", "sim", "images", "sync")


def load_settings(cfg: Config, path: Path | None = None) -> UserSettings:
    """``settings.toml`` merged over ``[defaults]`` (a missing file gives the defaults).

    Tables merge field by field; the ``[[purchase_profile]]`` list is replaced as a whole.
    """
    file = path or settings_file()
    base: dict[str, Any] = dataclasses.asdict(cfg.defaults)
    if file.is_file():
        try:
            with file.open("rb") as fh:
                user = tomllib.load(fh)
        except tomllib.TOMLDecodeError as exc:
            raise ConfigError(f"invalid TOML in {file}: {exc}") from exc
        base = _deep_merge(base, user)
        for entry in base.get("purchase_profile", ()):  # a file written before S06 has no source
            entry.setdefault("source", "cardtrader")
    settings: UserSettings = _build(UserSettings, base, "settings")
    if settings.active_purchase_profile not in {p.name for p in settings.purchase_profile}:
        raise ConfigError(
            f"active_purchase_profile {settings.active_purchase_profile!r} is not one of the "
            f"profiles: {', '.join(p.name for p in settings.purchase_profile)}"
        )
    return settings


def _value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)  # JSON strings are valid TOML basic strings
    if isinstance(value, list | tuple):
        return "[" + ", ".join(_value(v) for v in value) + "]"
    raise TypeError(f"cannot write {value!r} to TOML")


def dumps(settings: UserSettings) -> str:
    """TOML text of the settings (tables first, then one ``[[purchase_profile]]`` per profile)."""
    lines = [f"active_purchase_profile = {_value(settings.active_purchase_profile)}", ""]
    for section in SECTIONS:
        lines.append(f"[{section}]")
        for key, value in dataclasses.asdict(getattr(settings, section)).items():
            lines.append(f"{key} = {_value(value)}")
        lines.append("")
    for profile in settings.purchase_profile:
        lines.append("[[purchase_profile]]")
        for key, value in dataclasses.asdict(profile).items():
            lines.append(f"{key} = {_value(value)}")
        lines.append("")
    return "\n".join(lines)


def save_settings(settings: UserSettings, path: Path | None = None) -> Path:
    """Write ``settings.toml`` (creating the folder)."""
    file = path or settings_file()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(dumps(settings), encoding="utf-8", newline="\n")
    return file


def active_profile(settings: UserSettings, name: str | None = None) -> PurchaseProfile:
    """The named profile, or the active one."""
    wanted = name or settings.active_purchase_profile
    for profile in settings.purchase_profile:
        if profile.name == wanted:
            return profile
    raise ConfigError(f"unknown purchase profile {wanted!r}")


def with_profile(settings: UserSettings, profile: PurchaseProfile) -> UserSettings:
    """``settings`` with ``profile`` added, or replacing the one of the same name."""
    kept = [p for p in settings.purchase_profile if p.name != profile.name]
    ordered = [profile if p.name == profile.name else p for p in settings.purchase_profile]
    profiles = ordered if len(ordered) == len(kept) + 1 else [*kept, profile]
    return dataclasses.replace(settings, purchase_profile=tuple(profiles))


def without_profile(settings: UserSettings, name: str) -> UserSettings:
    """``settings`` without profile ``name`` (never the active one, never the last)."""
    if name == settings.active_purchase_profile:
        raise ConfigError(f"profile {name!r} is the active one: switch to another first")
    kept = tuple(p for p in settings.purchase_profile if p.name != name)
    if len(kept) == len(settings.purchase_profile):
        raise ConfigError(f"unknown purchase profile {name!r}")
    return dataclasses.replace(settings, purchase_profile=kept)
