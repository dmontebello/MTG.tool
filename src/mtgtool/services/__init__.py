"""Use-case layer (docs/11 §4): the only API the CLI and the GUI call.

Every function takes a :class:`~mtgtool.services.session.Session` (configuration + database),
returns plain data and raises :class:`~mtgtool.services.errors.ServiceError` for user-facing
problems. Long operations accept a ``ProgressFn`` and a ``CancelToken``. Nothing here prints.
"""
