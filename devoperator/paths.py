"""Filesystem locations for the operator. Everything stays inside the app folder."""
from __future__ import annotations
import os
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
LOG_DIR = APP_DIR / "logs"
DATA_DIR = APP_DIR / "data"
REPORT_DIR = APP_DIR / "reports"
CONFIG_DIR = APP_DIR / "config"
CONFIG_PATH = CONFIG_DIR / "operator_config.json"
DB_PATH = DATA_DIR / "operator_state.db"


def ensure_dirs() -> None:
    for d in (LOG_DIR, DATA_DIR, REPORT_DIR, CONFIG_DIR):
        d.mkdir(parents=True, exist_ok=True)


def open_in_explorer(path: Path) -> None:
    os.startfile(str(path))  # type: ignore[attr-defined]
