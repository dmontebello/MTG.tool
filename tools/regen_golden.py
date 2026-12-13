"""Refresh the reviewed golden when a documented metric changes."""

from __future__ import annotations

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from fixture_data import import_liesa, populate
from mtgtool.config import load_config
from mtgtool.db.connection import open_db
from mtgtool.services.session import Session
from mtgtool.services.stats import deck_report, stats_json

GOLDEN = Path(__file__).resolve().parents[1] / "tests/golden/liesa_v1_stats.json"


def main() -> None:
    with TemporaryDirectory() as directory:
        for name in ("APPDATA", "XDG_CONFIG_HOME", "MTGTOOL_DATA_DIR"):
            os.environ[name] = directory
        cfg = load_config()
        conn = open_db(":memory:")
        try:
            populate(conn, cfg)
            session = Session(cfg, conn)
            import_liesa(session)
            payload = stats_json(deck_report(session, "liesa", 1))
        finally:
            conn.close()
    GOLDEN.parent.mkdir(parents=True, exist_ok=True)
    GOLDEN.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
