"""main.py – a Smart File Organizer indítófájlja.

Indítás:  python main.py
"""

from __future__ import annotations

import logging
import sys

import config
import organizer


def main() -> int:
    """Beállítja a naplózást, majd elindítja a grafikus felületet."""
    try:
        import tkinter as tk  # a gui modul is ezt használja

        import gui
    except ImportError as error:
        print(
            "A grafikus felülethez szükséges tkinter nem érhető el:", error,
            "\nWindowson és macOS-en a hivatalos Python telepítőben benne van.",
            "\nLinuxon: sudo apt install python3-tk",
            file=sys.stderr,
        )
        return 1

    try:
        log_path = organizer.setup_logging()
    except OSError as error:  # a program naplózás nélkül is használható
        log_path = None
        print(f"Figyelmeztetés: a naplófájl nem hozható létre: {error}", file=sys.stderr)

    logger = logging.getLogger("smart_file_organizer")
    logger.info("%s elindult.", config.APP_NAME)
    if log_path is not None:
        print(f"Naplófájl: {log_path}")

    root = tk.Tk()
    gui.OrganizerApp(root)
    root.mainloop()
    logger.info("%s leállt.", config.APP_NAME)
    return 0


if __name__ == "__main__":
    sys.exit(main())
