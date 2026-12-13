"""``MTGtool.exe`` (windowed) entry point of the frozen build; also ``python -m mtgtool.gui``."""

import multiprocessing

if __name__ == "__main__":
    # Must be the first statement: without it every spawned worker would open another window.
    multiprocessing.freeze_support()
    from mtgtool.gui.app import main

    raise SystemExit(main())
