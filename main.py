"""AI Development Operator - graphical launcher.

The operator never starts itself.  You press Start.

Usage:
    python main.py            normal operation
    python main.py --demo     GUI demo with fake data (no application is touched)
    python main.py --lang en  force the interface language
"""
from __future__ import annotations

import os
import sys
import traceback


def _arg_value(flag: str) -> str | None:
    if flag in sys.argv:
        index = sys.argv.index(flag)
        if index + 1 < len(sys.argv):
            return sys.argv[index + 1]
    return None


def main() -> int:
    demo = "--demo" in sys.argv
    try:
        import PyQt6  # noqa: F401
        import pyperclip  # noqa: F401
        from PIL import Image  # noqa: F401
        if not demo:
            import uiautomation  # noqa: F401
    except Exception as exc:
        print("Missing dependency:", exc)
        print("Run: python -m pip install -r requirements.txt")
        input("Press Enter to close...")
        return 2

    from devoperator import winput
    winput.set_dpi_awareness()

    from devoperator.logging_setup import setup_logging
    setup_logging()

    import logging
    log = logging.getLogger("main")

    from PyQt6.QtWidgets import QApplication, QMessageBox
    from devoperator.config import load_config
    from devoperator.paths import ensure_dirs
    from devoperator.ui.main_window import MainWindow

    ensure_dirs()
    cfg = load_config()
    app = QApplication(sys.argv)
    app.setApplicationName("AI Development Operator")
    lang = _arg_value("--lang")

    if demo:
        from devoperator.ui.demo import demo_engine
        engine, cfg, storage = demo_engine()
        log.info("GUI demo mode: no target application is touched")
        window = MainWindow(engine, cfg, storage, lang=lang, demo=True)
        window.show()
        if os.environ.get("OPERATOR_SELFTEST"):
            from PyQt6.QtCore import QTimer
            log.info("Demo self-test: the window closes itself in 3 seconds")
            QTimer.singleShot(3000, app.quit)
        return app.exec()

    from devoperator.engine import OperatorEngine
    from devoperator.storage import Storage

    storage = Storage()
    engine = OperatorEngine(cfg, storage)
    window = MainWindow(engine, cfg, storage, lang=lang)
    try:
        note = engine.prepare()
        log.info("Startup: %s", note.replace("\n", " | "))
    except Exception as exc:
        log.exception("prepare failed: %s", exc)
    window.show()
    if os.environ.get("OPERATOR_SELFTEST"):
        from PyQt6.QtCore import QTimer
        log.info("Self-test mode: the window closes itself in 4 seconds")
        QTimer.singleShot(4000, app.quit)
    try:
        return app.exec()
    except Exception:
        log.error("UI crashed:\n%s", traceback.format_exc())
        try:
            QMessageBox.critical(window, "UI error", "The interface stopped. See logs/errors.log.")
        except Exception:
            pass
        return 1
    finally:
        engine.shutdown()


if __name__ == "__main__":
    sys.exit(main())
