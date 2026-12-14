"""Main window: a three-zone control room for the operator.

LEFT   application identity, generation state and allowance
CENTER the six-step live cycle and the current operation
RIGHT  the message inspector, recent transfers and human intervention

The window never controls the target applications.  It only shows engine state
and sends user actions to the engine.
"""
from __future__ import annotations

from datetime import datetime

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QFont, QFontDatabase
from PyQt6.QtWidgets import (QApplication, QBoxLayout, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                             QFrame, QGridLayout, QHBoxLayout, QHeaderView,
                             QLabel, QLineEdit, QMainWindow, QMessageBox,
                             QPushButton, QSizePolicy, QTableWidget,
                             QTableWidgetItem, QTextEdit, QVBoxLayout, QWidget)

from ..config import save_config
from ..paths import APP_DIR, LOG_DIR, open_in_explorer
from ..statemachine import State
from . import theme
from .i18n import is_rtl, norm_language, t

STEP_PHASES = {
    1: {"WAIT_FREEBUFF"},
    2: {"CAPTURE_FREEBUFF", "VERIFY_FREEBUFF_CAPTURE"},
    3: {"SEND_TO_CHATGPT", "VERIFY_CHATGPT_RECEIPT"},
    4: {"WAIT_CHATGPT"},
    5: {"CAPTURE_CHATGPT", "VERIFY_CHATGPT_CAPTURE"},
    6: {"SEND_TO_FREEBUFF", "VERIFY_FREEBUFF_RECEIPT"},
}
STEP_ORDER = [1, 2, 3, 4, 5, 6]

STATUS_WORDS = ("ready", "generating", "unknown", "not checked", "not found",
                "paused", "waiting")


def _font() -> QFont:
    families = set(QFontDatabase.families())
    for name in ("Vazirmatn", "Segoe UI", "Tahoma"):
        if name in families:
            return QFont(name)
    return QFont()


class SettingsDialog(QDialog):
    def __init__(self, cfg: dict, lang: str, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.lang = lang
        self.setWindowTitle(t(lang, "settings"))
        self.setMinimumWidth(520)
        layout = QVBoxLayout(self)
        self.supervised = QCheckBox(t(lang, "supervised"))
        self.supervised.setChecked(bool(cfg.get("behavior", {}).get("supervised_mode", True)))
        self.anchor = QLineEdit(cfg.get("bootstrap", {}).get("initial_freebuff_prompt", ""))
        self.anchor.setPlaceholderText(t(lang, "settings_note"))
        self.language = QComboBox()
        self.language.addItem("فارسی", "fa")
        self.language.addItem("English", "en")
        self.language.setCurrentIndex(0 if lang == "fa" else 1)
        layout.addWidget(self.supervised)
        layout.addWidget(QLabel(t(lang, "settings_note")))
        layout.addWidget(self.anchor)
        layout.addWidget(QLabel(t(lang, "language")))
        layout.addWidget(self.language)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def values(self) -> tuple[bool, str, str]:
        return (self.supervised.isChecked(), self.anchor.text().strip(),
                self.language.currentData())


class MainWindow(QMainWindow):
    def __init__(self, engine, cfg, storage, lang: str | None = None,
                 demo: bool = False):
        super().__init__()
        self.engine = engine
        self.cfg = cfg
        self.storage = storage
        self.demo = demo
        self.lang = norm_language(lang or cfg.get("behavior", {}).get("language", "fa"))
        self.setWindowTitle(t(self.lang, "app_title"))
        self.setMinimumSize(1180, 820)
        self.resize(1320, 880)
        self._last_preview = ""
        self._build()
        self._apply_language()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh)
        self._timer.start(700)
        self.refresh()

    # ------------------------------------------------------------- construction
    def _card(self, title_key: str) -> tuple[QFrame, QVBoxLayout]:
        frame = QFrame()
        frame.setObjectName("card")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(8)
        title = QLabel(t(self.lang, title_key))
        title.setObjectName("cardtitle")
        title.setProperty("i18n", title_key)
        layout.addWidget(title)
        return frame, layout

    def _field(self, layout, name_key: str) -> QLabel:
        row = QHBoxLayout()
        row.setSpacing(8)
        name = QLabel(t(self.lang, name_key))
        name.setObjectName("fieldname")
        name.setProperty("i18n", name_key)
        value = QLabel(t(self.lang, "none"))
        value.setObjectName("fieldvalue")
        value.setWordWrap(True)
        value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row.addWidget(name, 0)
        row.addWidget(value, 1)
        layout.addLayout(row)
        return value

    def _build(self) -> None:
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)
        root.addWidget(self._build_header())
        body = QHBoxLayout()
        body.setSpacing(10)
        body.addWidget(self._build_left(), 0)
        body.addWidget(self._build_center(), 1)
        body.addWidget(self._build_right(), 0)
        self.body_layout = body
        root.addLayout(body, 1)
        root.addWidget(self._build_bottom())
        self.setCentralWidget(central)

    def _build_header(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("header")
        row = QHBoxLayout(frame)
        row.setContentsMargins(16, 12, 16, 12)
        row.setSpacing(16)
        self.header_layout = row

        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        self.title_label = QLabel(t(self.lang, "app_title"))
        self.title_label.setObjectName("title")
        self.title_label.setProperty("i18n", "app_title")
        self.subtitle_label = QLabel(t(self.lang, "app_subtitle"))
        self.subtitle_label.setObjectName("subtitle")
        self.subtitle_label.setProperty("i18n", "app_subtitle")
        self.subtitle_label.setWordWrap(True)
        title_box.addWidget(self.title_label)
        title_box.addWidget(self.subtitle_label)
        row.addLayout(title_box, 1)

        self.state_chip = QLabel(t(self.lang, "state_ready"))
        self.state_chip.setObjectName("statechip")
        self.state_chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.state_chip.setMinimumWidth(190)
        row.addWidget(self.state_chip)

        clock_box = QVBoxLayout()
        clock_box.setSpacing(0)
        clock_caption = QLabel(t(self.lang, "wall_clock"))
        clock_caption.setObjectName("fieldname")
        clock_caption.setProperty("i18n", "wall_clock")
        self.clock = QLabel("--:--:--")
        self.clock.setObjectName("clock")
        self.clock.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.clock.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        clock_box.addWidget(clock_caption, 0, Qt.AlignmentFlag.AlignRight)
        clock_box.addWidget(self.clock, 0, Qt.AlignmentFlag.AlignRight)
        row.addLayout(clock_box)

        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        self.start_btn = QPushButton(t(self.lang, "start"))
        self.start_btn.setObjectName("primary")
        self.pause_btn = QPushButton(t(self.lang, "pause"))
        self.resume_btn = QPushButton(t(self.lang, "resume"))
        self.stop_btn = QPushButton(t(self.lang, "emergency_stop"))
        self.stop_btn.setObjectName("danger")
        for key, btn in (("start", self.start_btn), ("pause", self.pause_btn),
                         ("resume", self.resume_btn),
                         ("emergency_stop", self.stop_btn)):
            btn.setProperty("i18n", key)
        self.start_btn.clicked.connect(self.on_start)
        self.pause_btn.clicked.connect(self.on_pause)
        self.resume_btn.clicked.connect(self.on_resume)
        self.stop_btn.clicked.connect(self.on_stop)
        for btn in (self.start_btn, self.pause_btn, self.resume_btn, self.stop_btn):
            buttons.addWidget(btn)
        row.addLayout(buttons)
        return frame

    def _build_left(self) -> QWidget:
        column = QWidget()
        column.setFixedWidth(310)
        layout = QVBoxLayout(column)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        card, body = self._card("freebuff")
        self.fb_state = self._field(body, "generation_state")
        self.fb_process = self._field(body, "process")
        layout.addWidget(card)

        card, body = self._card("chatgpt")
        self.gpt_state = self._field(body, "generation_state")
        self.gpt_process = self._field(body, "process")
        layout.addWidget(card)

        self.allowance_card, body = self._card("allowance_daily")
        self.allowance_card.setProperty("i18n", "allowance_daily")
        self.daily = self._field(body, "allowance_daily")
        self.session_left = self._field(body, "allowance_session")
        layout.addWidget(self.allowance_card)

        card, body = self._card("mode")
        self.mode_value = self._field(body, "mode")
        self.session_start = self._field(body, "session_start")
        self.planned_stop = self._field(body, "planned_stop")
        self.checkpoint = self._field(body, "soft_checkpoint")
        self.cycle_value = self._field(body, "cycle")
        self.cycles_done = self._field(body, "cycles_done")
        layout.addWidget(card)
        layout.addStretch(1)
        return column

    def _build_center(self) -> QWidget:
        column = QWidget()
        layout = QVBoxLayout(column)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        card, body = self._card("transfer_progress")
        self.steps: dict[int, tuple[QLabel, QLabel]] = {}
        for index in STEP_ORDER:
            row = QHBoxLayout()
            row.setSpacing(10)
            dot = QLabel("•")
            dot.setFixedWidth(18)
            dot.setAlignment(Qt.AlignmentFlag.AlignCenter)
            dot.setObjectName("step_dot")
            arrow = ""
            if index in (3, 6):
                arrow = "  →	" if index == 3 else "  ←	"
            name = QLabel(f"{index}. {t(self.lang, f'step_{index}')}{arrow}")
            name.setObjectName("fieldvalue")
            name.setProperty("i18n", f"step_{index}")
            status = QLabel(t(self.lang, "waiting"))
            status.setObjectName("fieldname")
            status.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            row.addWidget(dot, 0)
            row.addWidget(name, 1)
            row.addWidget(status, 0)
            body.addLayout(row)
            self.steps[index] = (dot, status)
        body.addStretch(1)
        self.direction_label = QLabel(t(self.lang, "direction_hint"))
        self.direction_label.setObjectName("mono")
        self.direction_label.setProperty("i18n", "direction_hint")
        self.direction_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.direction_label.setStyleSheet(f"color: {theme.ACCENT};")
        body.addWidget(self.direction_label)
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout.addWidget(card, 1)

        card, body = self._card("current_operation")
        self.operation = QLabel(t(self.lang, "none"))
        self.operation.setObjectName("operation")
        self.operation.setWordWrap(True)
        self.operation_since = QLabel(t(self.lang, "none"))
        self.operation_since.setObjectName("mono")
        self.operation_since.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        body.addWidget(self.operation)
        body.addWidget(self.operation_since)
        layout.addWidget(card, 0)

        card, body = self._card("last_error")
        self.last_error = QLabel(t(self.lang, "none"))
        self.last_error.setObjectName("error")
        self.last_error.setWordWrap(True)
        self.last_error.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.addWidget(self.last_error)
        layout.addWidget(card, 0)
        return column

    def _build_right(self) -> QWidget:
        column = QWidget()
        column.setFixedWidth(360)
        layout = QVBoxLayout(column)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        card, body = self._card("capture_inspector")
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(4)
        self.capture_fields: dict[str, QLabel] = {}
        for row, key in enumerate(("capture_source", "capture_method", "capture_time",
                                   "capture_chars", "capture_hash", "capture_identity",
                                   "capture_verified", "capture_partial")):
            name = QLabel(t(self.lang, key))
            name.setObjectName("fieldname")
            name.setProperty("i18n", key)
            value = QLabel(t(self.lang, "none"))
            value.setObjectName("mono")
            value.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            name.setMinimumWidth(108)
            value.setWordWrap(True)
            grid.addWidget(name, row, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(value, row, 1, Qt.AlignmentFlag.AlignTop)
            grid.setRowMinimumHeight(row, 20)
            self.capture_fields[key] = value
        grid.setColumnStretch(0, 0)
        grid.setColumnStretch(1, 1)
        body.addLayout(grid)
        self.preview_note = QLabel(t(self.lang, "no_capture"))
        self.preview_note.setObjectName("fieldname")
        self.preview_note.setWordWrap(True)
        body.addWidget(self.preview_note)
        self.inspect_btn = QPushButton(t(self.lang, "inspect"))
        self.inspect_btn.setProperty("i18n", "inspect")
        self.inspect_btn.setEnabled(False)
        self.inspect_btn.clicked.connect(self.on_inspect)
        body.addWidget(self.inspect_btn)
        layout.addWidget(card)

        card, body = self._card("transfer_history")
        self.transfers = QTableWidget(0, 4)
        self.transfers.setHorizontalHeaderLabels(self._transfer_headers())
        self.transfers.verticalHeader().setVisible(False)
        self.transfers.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.transfers.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.transfers.setMinimumHeight(150)
        header = self.transfers.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        body.addWidget(self.transfers)
        layout.addWidget(card, 1)

        self.intervention_card, body = self._card("intervention")
        self.intervention_text = QLabel(t(self.lang, "none"))
        self.intervention_text.setWordWrap(True)
        self.intervention_text.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        body.addWidget(self.intervention_text)
        self.intervention_hint = QLabel(t(self.lang, "intervention_hint"))
        self.intervention_hint.setObjectName("fieldname")
        self.intervention_hint.setWordWrap(True)
        self.intervention_hint.setProperty("i18n", "intervention_hint")
        body.addWidget(self.intervention_hint)
        self.delivered_btn = QPushButton(t(self.lang, "resolve_delivered"))
        self.delivered_btn.setProperty("i18n", "resolve_delivered")
        self.not_delivered_btn = QPushButton(t(self.lang, "resolve_not_delivered"))
        self.not_delivered_btn.setProperty("i18n", "resolve_not_delivered")
        self.abort_btn = QPushButton(t(self.lang, "abort_session"))
        self.abort_btn.setObjectName("danger")
        self.abort_btn.setProperty("i18n", "abort_session")
        self.delivered_btn.clicked.connect(lambda: self.on_resolve(True))
        self.not_delivered_btn.clicked.connect(lambda: self.on_resolve(False))
        self.abort_btn.clicked.connect(self.on_abort)
        for btn in (self.delivered_btn, self.not_delivered_btn, self.abort_btn):
            body.addWidget(btn)
        self.intervention_card.setVisible(False)
        layout.addWidget(self.intervention_card)
        return column

    def _build_bottom(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("bottom")
        row = QHBoxLayout(frame)
        row.setContentsMargins(14, 10, 14, 10)
        row.setSpacing(12)
        self.bottom_layout = row
        text_box = QVBoxLayout()
        text_box.setSpacing(4)
        events_title = QLabel(t(self.lang, "events"))
        events_title.setObjectName("cardtitle")
        events_title.setProperty("i18n", "events")
        self.events = QLabel(t(self.lang, "none"))
        self.events.setObjectName("mono")
        self.events.setWordWrap(True)
        self.events.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        text_box.addWidget(events_title)
        text_box.addWidget(self.events)
        row.addLayout(text_box, 1)
        self.logs_btn = QPushButton(t(self.lang, "open_logs"))
        self.logs_btn.setProperty("i18n", "open_logs")
        self.folder_btn = QPushButton(t(self.lang, "open_folder"))
        self.folder_btn.setProperty("i18n", "open_folder")
        self.settings_btn = QPushButton(t(self.lang, "settings"))
        self.settings_btn.setProperty("i18n", "settings")
        self.logs_btn.clicked.connect(lambda: open_in_explorer(LOG_DIR))
        self.folder_btn.clicked.connect(lambda: open_in_explorer(APP_DIR))
        self.settings_btn.clicked.connect(self.on_settings)
        for btn in (self.logs_btn, self.folder_btn, self.settings_btn):
            row.addWidget(btn)
        return frame

    # ---------------------------------------------------------------- language
    def _apply_language(self) -> None:
        rtl = is_rtl(self.lang)
        direction = (Qt.LayoutDirection.RightToLeft if rtl
                     else Qt.LayoutDirection.LeftToRight)
        app = QApplication.instance()
        if app is not None:
            app.setLayoutDirection(direction)
        self.setLayoutDirection(direction)
        self.centralWidget().setLayoutDirection(direction)
        mirror = (QBoxLayout.Direction.RightToLeft if rtl
                  else QBoxLayout.Direction.LeftToRight)
        for layout in (self.header_layout, self.body_layout, self.bottom_layout):
            layout.setDirection(mirror)
        self.centralWidget().layout().activate()
        self.setStyleSheet(theme.qss(rtl))
        self.setFont(_font())
        for widget in self.centralWidget().findChildren(QLabel):
            key = widget.property("i18n")
            if key:
                widget.setText(t(self.lang, key))
        for widget in self.centralWidget().findChildren(QPushButton):
            key = widget.property("i18n")
            if key:
                widget.setText(t(self.lang, key))
        # Technical values always stay left-to-right.
        for widget in (self.clock, self.events, self.operation_since,
                       *self.capture_fields.values()):
            widget.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.transfers.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.transfers.setHorizontalHeaderLabels(self._transfer_headers())
        self.setWindowTitle(t(self.lang, "app_title"))

    def _transfer_headers(self) -> list[str]:
        return [t(self.lang, "col_time"), t(self.lang, "col_direction"),
                t(self.lang, "col_chars"), t(self.lang, "col_status")]

    def set_language(self, lang: str) -> None:
        self.lang = norm_language(lang)
        self._apply_language()
        self.refresh()

    # ------------------------------------------------------------------ actions
    def on_start(self) -> None:
        if not self.engine.start():
            QMessageBox.warning(self, t(self.lang, "app_title"),
                                self.engine.get_status().get("last_error")
                                or t(self.lang, "not_found"))
        self.refresh()

    def on_pause(self) -> None:
        self.engine.pause("pause button")
        self.refresh()

    def on_resume(self) -> None:
        self.engine.resume()
        self.refresh()

    def on_stop(self) -> None:
        self.engine.stop(emergency=True)
        self.refresh()

    def on_abort(self) -> None:
        answer = QMessageBox.question(self, t(self.lang, "confirm_title"),
                                      t(self.lang, "confirm_abort_text"),
                                      QMessageBox.StandardButton.Yes
                                      | QMessageBox.StandardButton.No,
                                      QMessageBox.StandardButton.No)
        if answer == QMessageBox.StandardButton.Yes:
            self.engine.stop(emergency=True)
            self.refresh()

    def _current_transfer(self) -> dict | None:
        try:
            rows = self.engine.unresolved_transfers()
        except Exception:
            return None
        return rows[0] if rows else None

    def on_resolve(self, delivered: bool) -> None:
        transfer = self._current_transfer()
        if not transfer:
            return
        question = t(self.lang, "confirm_delivered_text")
        answer = QMessageBox.question(self, t(self.lang, "confirm_title"), question,
                                      QMessageBox.StandardButton.Yes
                                      | QMessageBox.StandardButton.No,
                                      QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        note = "confirmed by the operator after inspecting the destination"
        self.engine.resolve_transfer(transfer["id"], delivered, actor="operator", note=note)
        self.refresh()

    def on_inspect(self) -> None:
        text = getattr(self.engine, "last_capture_preview", "") or ""
        if not text:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(t(self.lang, "capture_inspector"))
        dialog.resize(820, 620)
        layout = QVBoxLayout(dialog)
        view = QTextEdit()
        view.setReadOnly(True)
        view.setPlainText(text)
        view.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        view.setFont(QFont("Consolas", 11))
        layout.addWidget(view)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        buttons.accepted.connect(dialog.accept)
        layout.addWidget(buttons)
        dialog.exec()

    def on_settings(self) -> None:
        dialog = SettingsDialog(self.cfg, self.lang, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        supervised, anchor, lang = dialog.values()
        self.cfg.setdefault("behavior", {})["supervised_mode"] = supervised
        self.cfg.setdefault("behavior", {})["language"] = lang
        self.cfg.setdefault("bootstrap", {})["initial_freebuff_prompt"] = anchor
        save_config(self.cfg)
        self.engine.cfg = self.cfg
        self.set_language(lang)

    # ------------------------------------------------------------------ refresh
    def _word(self, key: str) -> str:
        if key in STATUS_WORDS:
            return t(self.lang, key)
        return key

    def _set_chip(self, label: str, colour: str) -> None:
        self.state_chip.setText(label)
        self.state_chip.setStyleSheet(
            f"background: {colour}22; color: {colour};"
            f" border: 1px solid {colour};")

    def _refresh_steps(self, phase: str, status: dict) -> None:
        active = 0
        for index in STEP_ORDER:
            if phase in STEP_PHASES[index]:
                active = index
                break
        for index in STEP_ORDER:
            dot, word = self.steps[index]
            if active == 0:
                dot.setText("•")
                dot.setStyleSheet(f"color: {theme.MUTED};")
                word.setText(t(self.lang, "waiting"))
            elif index < active:
                dot.setText("✓")
                dot.setStyleSheet(f"color: {theme.OK};")
                word.setText(t(self.lang, "ready"))
            elif index == active:
                if phase in (State.HUMAN_INTERVENTION.value, State.SAFE_STOP.value,
                             State.DEADLINE_REACHED.value):
                    colour = theme.DANGER
                else:
                    colour = theme.INFO
                dot.setText("▶")
                dot.setStyleSheet(f"color: {colour};")
                word.setText(self._step_state(index, status))
            else:
                dot.setText("•")
                dot.setStyleSheet(f"color: {theme.MUTED};")
                word.setText(t(self.lang, "waiting"))

    def _step_state(self, index: int, status: dict) -> str:
        if index in (1,):
            return self._word(status.get("freebuff", "unknown"))
        if index in (3,):
            return self._word(status.get("chatgpt", "unknown"))
        if index in (4,):
            return self._word(status.get("chatgpt", "unknown"))
        if index in (6,):
            return self._word(status.get("freebuff", "unknown"))
        return t(self.lang, "waiting")

    def _refresh_intervention(self, status: dict) -> None:
        transfer = self._current_transfer()
        if transfer:
            lines = [
                f"{transfer.get('source_app')} → {transfer.get('target_app')}",
                f"{transfer.get('created_at')}",
                f"{transfer.get('char_count')} chars | sha {transfer.get('hash_prefix')}",
                f"status: {transfer.get('status')}",
            ]
            self.intervention_text.setText("\n".join(lines))
            self.intervention_text.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            self.delivered_btn.setVisible(True)
            self.not_delivered_btn.setVisible(True)
            self.intervention_card.setVisible(True)
        else:
            message = status.get("intervention") or ""
            self.delivered_btn.setVisible(False)
            self.not_delivered_btn.setVisible(False)
            if message:
                self.intervention_text.setText(message)
                self.intervention_text.setLayoutDirection(
                    Qt.LayoutDirection.RightToLeft if is_rtl(self.lang)
                    else Qt.LayoutDirection.LeftToRight)
                self.intervention_card.setVisible(True)
            else:
                self.intervention_card.setVisible(False)

    def _refresh_transfers(self) -> None:
        try:
            rows = self.storage.recent_transfers(6)
        except Exception:
            rows = []
        self.transfers.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            colour, _glyph = theme.state_style(row["status"])
            values = [str(row["created_at"])[11:19],
                      f"{row['source_app']} → {row['target_app']}",
                      str(len(row["content"] or "")),
                      row["status"]]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignmentFlag.AlignLeft
                                      | Qt.AlignmentFlag.AlignVCenter)
                if column == 3:
                    item.setForeground(Qt.GlobalColor.white)
                self.transfers.setItem(row_index, column, item)
        self.transfers.setToolTip("")
        if not rows:
            self.transfers.setRowCount(0)

    def refresh(self) -> None:
        status = self.engine.get_status()
        phase = status.get("phase", "")
        running = bool(status.get("running"))
        paused = bool(status.get("paused"))

        label, colour = self._phase_style(status)
        self._set_chip(label, colour)

        self.clock.setText(str(status.get("remaining") or "--:--:--"))
        self.fb_state.setText(self._word(status.get("freebuff", "not checked")))
        self.gpt_state.setText(self._word(status.get("chatgpt", "not checked")))
        self.fb_process.setText(status.get("freebuff_process") or t(self.lang, "none"))
        self.gpt_process.setText(status.get("chatgpt_process") or t(self.lang, "none"))
        self.daily.setText(status.get("allowance_daily") or t(self.lang, "none"))
        self.session_left.setText(status.get("allowance_session") or t(self.lang, "none"))
        mode = status.get("mode", "")
        self.mode_value.setText(t(self.lang, "supervised") if mode == "SUPERVISED"
                                else t(self.lang, "autonomous"))
        self.session_start.setText(status.get("session_start") or t(self.lang, "none"))
        self.planned_stop.setText(status.get("planned_stop") or t(self.lang, "none"))
        self.checkpoint.setText(status.get("checkpoint") or self._checkpoint_text())
        self.cycle_value.setText(str(status.get("cycle", "0")))
        self.cycles_done.setText(str(status.get("cycles_done", 0)))

        self._refresh_steps(phase, status)
        operation = status.get("operation") or t(self.lang, "none")
        self.operation.setText(operation)
        since = status.get("operation_since") or ""
        if since and since != "-":
            elapsed = ""
            try:
                started = datetime.strptime(since, "%H:%M:%S")
                now = datetime.now()
                seconds = (now - now.replace(hour=started.hour, minute=started.minute,
                                             second=started.second, microsecond=0)).total_seconds()
                if seconds < 0:
                    seconds += 86400
                elapsed = f"{int(seconds) // 60:02d}:{int(seconds) % 60:02d}"
            except Exception:
                elapsed = ""
            self.operation_since.setText(f"{since}  ({elapsed})")
        else:
            self.operation_since.setText(t(self.lang, "none"))

        self.last_error.setText(status.get("last_error") or t(self.lang, "none"))
        self._refresh_capture(status)
        self._refresh_transfers()
        self._refresh_intervention(status)
        self._refresh_events()

        self.start_btn.setEnabled(not running)
        self.pause_btn.setEnabled(running and not paused)
        self.resume_btn.setEnabled((running and paused) or status.get("unresolved", 0) > 0
                                   or phase == State.HUMAN_INTERVENTION.value)
        self.stop_btn.setEnabled(running or phase not in (
            State.SAFE_STOP.value, State.DEADLINE_REACHED.value))

    def _checkpoint_text(self) -> str:
        soft = self.cfg.get("schedule", {}).get("soft_report_time", "20:00")
        stop = self.cfg.get("schedule", {}).get("stop_time", "20:30")
        return f"{soft} / {stop}"

    def _phase_style(self, status: dict) -> tuple[str, str]:
        phase = status.get("phase", "")
        if status.get("deadline_reached"):
            return t(self.lang, "deadline_reached"), theme.DANGER
        if phase == State.HUMAN_INTERVENTION.value:
            return t(self.lang, "intervention"), theme.DANGER
        if phase in (State.SAFE_STOP.value,):
            return t(self.lang, "paused"), theme.DANGER
        if status.get("unresolved", 0):
            return t(self.lang, "unresolved"), theme.WARN
        if status.get("paused"):
            return t(self.lang, "paused"), theme.PAUSED
        if status.get("freebuff") == "generating" or status.get("chatgpt") == "generating":
            return t(self.lang, "generating"), theme.WARN
        label = status.get("phase_label", "")
        return (label or t(self.lang, "state_ready")), theme.ACCENT

    def _refresh_capture(self, status: dict) -> None:
        mapping = {
            "capture_source": status.get("capture_source"),
            "capture_method": status.get("capture_method"),
            "capture_time": status.get("capture_time"),
            "capture_chars": status.get("capture_chars"),
            "capture_hash": status.get("capture_hash"),
            "capture_identity": status.get("capture_identity"),
            "capture_verified": status.get("capture_verified"),
            "capture_partial": status.get("capture_partial"),
        }
        for key, value in mapping.items():
            widget = self.capture_fields[key]
            widget.setText(str(value) if value not in (None, "", "-") else t(self.lang, "none"))
        preview = getattr(self.engine, "last_capture_preview", "") or ""
        self.inspect_btn.setEnabled(bool(preview))
        if preview:
            self.preview_note.setText(
                f"{len(preview)} chars — {t(self.lang, 'preview_hidden')}")
        else:
            self.preview_note.setText(t(self.lang, "no_capture"))

    def _refresh_events(self) -> None:
        try:
            rows = self.storage.recent_events(4)
        except Exception:
            rows = []
        if not rows:
            self.events.setText(t(self.lang, "none"))
            return
        lines = []
        for row in rows:
            stamp = str(row["ts"])[11:19]
            lines.append(f"{stamp}  {row['level']:<7} {row['message'][:110]}")
        self.events.setText("\n".join(lines))

    # -------------------------------------------------------------------- close
    def closeEvent(self, event) -> None:  # noqa: N802
        if not self.demo and self.engine.get_status().get("running"):
            answer = QMessageBox.question(
                self, t(self.lang, "app_title"),
                t(self.lang, "intervention_hint"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        if not self.demo:
            self.engine.shutdown()
        event.accept()
