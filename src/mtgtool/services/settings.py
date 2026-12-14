"""User settings and secrets (docs/11 §3)."""

from __future__ import annotations

from dataclasses import replace

from mtgtool.config import Config, ConfigError, UserSettings
from mtgtool.prices.profile import label
from mtgtool.secrets import SecretsError, delete_secret, get_secret, set_secret
from mtgtool.services.decklist import GROUP_MODES
from mtgtool.services.errors import ServiceError
from mtgtool.settings import active_profile, load_settings, save_settings

DEFAULT_TOKEN_NAME = "CARDTRADER_TOKEN"


def user_settings(cfg: Config) -> UserSettings:
    try:
        return load_settings(cfg)
    except ConfigError as exc:
        raise ServiceError(str(exc)) from exc


def store_settings(settings: UserSettings) -> None:
    save_settings(settings)


def set_group_by(cfg: Config, mode: str) -> None:
    """Remember how the deck list is grouped (``[ui] group_by`` of ``settings.toml``)."""
    if mode not in GROUP_MODES:
        raise ServiceError(f"unknown grouping {mode!r}: use one of {', '.join(GROUP_MODES)}")
    current = user_settings(cfg)
    store_settings(replace(current, ui=replace(current.ui, group_by=mode)))


def purchase_profile_label(cfg: Config) -> str:
    """``profilo Gioco (it, en · ≥ SP · no foil)`` of the active purchase profile."""
    try:
        return label(active_profile(load_settings(cfg)))
    except ConfigError as exc:
        raise ServiceError(str(exc)) from exc


def store_secret(name: str, value: str) -> None:
    try:
        set_secret(name, value)
    except SecretsError as exc:
        raise ServiceError(str(exc)) from exc


def forget_secret(name: str) -> bool:
    try:
        return delete_secret(name)
    except SecretsError as exc:
        raise ServiceError(str(exc)) from exc


def read_secret(name: str) -> str | None:
    """The secret from the environment or the credential store; ``None`` if not set."""
    try:
        return get_secret(name)
    except SecretsError as exc:
        raise ServiceError(str(exc)) from exc
