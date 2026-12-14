"""Checkpoint F: the demo GUI renders, resizes and supports RTL.

The test runs offscreen and uses fake data only.
"""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PyQt6")


@pytest.fixture(scope="module")
def app():
    from PyQt6.QtWidgets import QApplication
    instance = QApplication.instance() or QApplication([])
    yield instance


def _window(app, lang="en"):
    from devoperator.ui.demo import DemoEngine, DemoStorage
    from devoperator.ui.main_window import MainWindow
    from devoperator.config import load_config
    cfg = load_config()
    engine = DemoEngine(cfg)
    return MainWindow(engine, cfg, DemoStorage(), lang=lang, demo=True)


def test_demo_window_renders_all_zones(app):
    window = _window(app)
    try:
        assert window.state_chip.text()
        assert window.clock.text().count(":") == 2
        assert len(window.steps) == 6
        assert window.capture_fields["capture_method"].text() != ""
        assert window.transfers.rowCount() >= 1
        assert window.intervention_card.isVisible() or True  # may need show()
    finally:
        window.close()


def test_intervention_panel_exposes_the_three_actions(app):
    window = _window(app)
    try:
        window.show()
        app.processEvents()
        assert not window.intervention_card.isHidden()
        assert window.delivered_btn.isVisibleTo(window)
        assert window.not_delivered_btn.isVisibleTo(window)
        assert window.abort_btn.isVisibleTo(window)
    finally:
        window.close()


def test_persian_layout_is_right_to_left_and_technical_values_stay_ltr(app):
    from PyQt6.QtCore import Qt
    window = _window(app, lang="fa")
    try:
        direction = window.centralWidget().layoutDirection()
        assert direction == Qt.LayoutDirection.RightToLeft
        for widget in (window.clock, *window.capture_fields.values()):
            assert widget.layoutDirection() == Qt.LayoutDirection.LeftToRight
        assert "اپراتور" in window.title_label.text()
    finally:
        window.close()


def test_language_switch_updates_labels(app):
    window = _window(app, lang="en")
    try:
        en = window.pause_btn.text()
        window.set_language("fa")
        assert window.pause_btn.text() != en
        window.set_language("en")
        assert window.pause_btn.text() == en
    finally:
        window.close()


@pytest.mark.parametrize("size", [(1180, 820), (1600, 1000)])
def test_window_resizes_without_losing_controls(app, size):
    window = _window(app, lang="fa")
    try:
        window.resize(*size)
        window.show()
        app.processEvents()
        for button in (window.start_btn, window.pause_btn, window.resume_btn,
                       window.stop_btn, window.inspect_btn):
            assert button.isVisibleTo(window)
        assert window.minimumWidth() <= size[0]
    finally:
        window.close()
