"""Errors the services raise for problems the user must be told about."""

from __future__ import annotations

from collections.abc import Sequence


class ServiceError(Exception):
    """A user-facing failure: ``str(exc)`` is the message, ``exit_code`` the CLI exit status."""

    exit_code = 1


class ConfigProblem(ServiceError):
    """The configuration file is missing or invalid."""

    exit_code = 2


class DatabaseMissing(ServiceError):
    """The database does not exist yet (nothing was synced)."""


class DeckNotFound(ServiceError):
    def __init__(self, name: str, known: Sequence[str]) -> None:
        self.name = name
        self.known = tuple(known)
        super().__init__(f"Deck not found: {name} (existing: {', '.join(known) or 'none'})")


class CardNotFound(ServiceError):
    def __init__(self, name: str, suggestions: Sequence[str]) -> None:
        self.name = name
        self.suggestions = tuple(suggestions)
        super().__init__(f"Card not found: {name}")


class UsageProblem(ServiceError):
    """Invalid combination of arguments (printed as is, exit status 2)."""

    exit_code = 2


class UnknownRole(ServiceError):
    def __init__(self, role: str, valid: Sequence[str]) -> None:
        self.role = role
        self.valid = tuple(valid)
        super().__init__(f"Unknown role {role}. Valid: {', '.join(valid)}")


class SyncFailed(ServiceError):
    """A download failed after every retry."""
