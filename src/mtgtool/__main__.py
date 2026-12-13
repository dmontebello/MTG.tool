"""``mtgtool.exe`` (console) entry point of the frozen build; also ``python -m mtgtool``."""

import multiprocessing

if __name__ == "__main__":
    # Must be the first statement: a spawned worker of the frozen exe re-enters here.
    multiprocessing.freeze_support()
    from mtgtool.cli import app

    app()
