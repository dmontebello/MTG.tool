"""Run CPU-bound desktop services outside the interpreter that owns the Qt event loop.

The calling worker retains the database writer lock until the child has exited. Only plain
arguments, progress and result data cross the private, one-way pipe.
"""

from __future__ import annotations

import multiprocessing as mp
from collections.abc import Callable
from multiprocessing.connection import Connection
from pathlib import Path
from typing import Any

from mtgtool.config import Config
from mtgtool.services import decks, editor, live, optimize, stats
from mtgtool.services.errors import ServiceError
from mtgtool.services.progress import CancelToken, EventFlag, ProgressFn
from mtgtool.services.session import Session, open_session


def _child(
    pipe: Connection, operation: str, db: Path, cfg: Config, args: tuple[Any, ...], event: EventFlag
) -> None:
    cancel = CancelToken(event)

    def progress(stage: str, done: int, total: int, message: str) -> None:
        cancel.check()
        pipe.send(("progress", (stage, done, total, message)))

    def update(value: Any) -> None:
        pipe.send(("sample", value))

    try:
        session = open_session(db, create=False, cfg=cfg)
        try:
            result: Any
            if operation == "goldfish":
                name, version, games, seed = args
                result = live.run(session, name, version, games, seed, progress, cancel, update)
            elif operation == "marginal":
                report = stats.marginal_report(session, *args, progress=progress)
                result = {m.oracle_id: m.delta_base for m in report.values}
            elif operation == "edit":
                name, version, cards = args
                plan = decks.EditPlan(decks.load_deck(session, name, version), new_cards=cards)
                result = editor.simulate_edit(session, plan, progress, cancel, update)
            elif operation == "optimize":
                name, budget, options = args
                result = optimize.optimize(
                    session, name, budget, progress=progress, cancel=cancel, **options
                ).result
            else:
                raise ValueError(f"Unknown operation {operation}")
        finally:
            session.close()
        pipe.send(("result", result))
    except Exception as exc:
        pipe.send(("error", str(exc)))
    finally:
        pipe.close()


def run(
    s: Session,
    operation: str,
    args: tuple[Any, ...],
    progress: ProgressFn,
    cancel: CancelToken,
    update: Callable[[Any], None] | None = None,
) -> Any:
    cancel.check()
    db = Path(s.conn.execute("PRAGMA database_list").fetchone()["file"])
    context = mp.get_context("spawn")
    reader, writer = context.Pipe(duplex=False)
    event = context.Event()
    process = context.Process(target=_child, args=(writer, operation, db, s.cfg, args, event))
    try:
        process.start()
        writer.close()
        while True:
            cancel.check()
            if reader.poll(0.025):
                kind, value = reader.recv()
                if kind == "progress":
                    progress(*value)
                elif kind == "sample" and update:
                    update(value)
                elif kind == "error":
                    raise ServiceError(value)
                elif kind == "result":
                    process.join()
                    return value
            elif not process.is_alive():
                raise ServiceError(f"Processo di calcolo terminato ({process.exitcode})")
    finally:
        if process.pid is not None:
            event.set()
            process.join(timeout=0.25)
            if process.is_alive():
                process.terminate()
            process.join()
        reader.close()
        writer.close()
        process.close()
