"""v1.1.2 delivery and capture integrity: no automatic resend, verified Think.

Every scenario uses fake UI Automation controls and fake input primitives.  No
live window, clipboard or conversation is touched.
"""
from __future__ import annotations

import pytest

from conftest import fast_config
from devoperator import clipboard, uia, vision, winput
from devoperator.adapters import chromium
from devoperator.adapters.base import (OUTCOME_NOT_SENT, OUTCOME_UNCERTAIN,
                                       OUTCOME_VERIFIED_SENT, AppDetection,
                                       SendResult)
from devoperator.adapters.chatgpt import ChatGptAdapter
from devoperator.adapters.freebuff import FreebuffAdapter
from devoperator.adapters.scoping import Node
from devoperator.statemachine import State
from devoperator.storage import SENT_UNCONFIRMED
from devoperator.winput import Rect, WindowInfo

WINDOW = Rect(0, 0, 1200, 900)
CONV = Rect(20, 80, 1190, 620)
COMP = Rect(40, 660, 1100, 790)
EDIT_RECT = Rect(60, 680, 1080, 760)
PAYLOAD = "Report body that is long enough to be a real answer for the test."


# ---------------------------------------------------------------- send fakes
class FakeEditControl:
    def __init__(self, page: "SendPage"):
        self.page = page

    def SetFocus(self):
        self.page.focus_calls += 1
        if self.page.focus_works and self.page.focus_failures == 0:
            self.page.focused = True

    @property
    def HasKeyboardFocus(self):
        if not self.page.focus_works:
            return False
        if self.page.focus_failures > 0:
            self.page.focus_failures -= 1
            return False
        return self.page.focused


class SendPage:
    def __init__(self, *, focus_works=True, focus_readable=True,
                 receipt_after=None):
        self.focus_works = focus_works
        self.focus_readable = focus_readable
        self.receipt_after = receipt_after
        self.focus_failures = 0
        self.focused = False
        self.focus_calls = 0
        self.clicks: list[tuple[int, int]] = []
        self.select_all_calls = 0
        self.paste_calls = 0
        self.stray_pastes = 0
        self.enter_calls = 0
        self.enter_raises = False
        self.receipt_polls = 0
        self.composer_value = ""
        self.clipboard_text = "user clipboard"

    def tree(self):
        root = Node(control_type="PaneControl", rect=WINDOW)
        root.attach(Node(name="Conversation", control_type="GroupControl",
                         rect=CONV, runtime_id="conv"))
        root.attach(Node(name="Page body", control_type="DocumentControl",
                         rect=CONV, runtime_id="doc"))
        composer = root.attach(Node(name="Composer", control_type="GroupControl",
                                    rect=COMP, runtime_id="comp"))
        control = FakeEditControl(self) if self.focus_readable else None
        composer.attach(Node(name=self.composer_value, control_type="EditControl",
                             rect=EDIT_RECT, runtime_id="composer-edit",
                             control=control))
        return root

    def click(self, x, y, settle=0.25):
        self.clicks.append((x, y))
        if EDIT_RECT.contains(x, y) and self.focus_works:
            self.focused = True

    def select_all_and_delete(self, settle=0.2):
        self.select_all_calls += 1
        if not self.focused:
            raise AssertionError("Ctrl+A must only run inside the focused composer")
        self.composer_value = ""

    def paste(self, settle=0.4):
        self.paste_calls += 1
        if self.focused:
            self.composer_value = self.clipboard_text
        else:
            self.stray_pastes += 1

    def press_enter(self, settle=0.4):
        self.enter_calls += 1
        if self.enter_raises:
            raise RuntimeError("input call failed")

    def receipt_present(self, text):
        self.receipt_polls += 1
        if self.receipt_after is None:
            return False
        return self.receipt_polls >= self.receipt_after


class FakeClipboard:
    def __init__(self, page: SendPage):
        self.page = page
        self.restores = 0

    def snapshot(self):
        page = self.page
        saved = page.clipboard_text

        class _Snap:
            def restore(self):
                page.clipboard_text = saved
                return True

        return _Snap()

    def set_text(self, text):
        self.page.clipboard_text = text

    def read_after_copy(self, timeout=3.0, poll=0.1, previous=""):
        text = self.page.clipboard_text
        return text if text != previous else ""


class SendAdapter(chromium.ChromiumAdapter):
    name = "fake"

    def __init__(self, cfg, page: SendPage):
        self.cfg = cfg
        self.page = page
        self.window = WindowInfo(1, "Fake", "Chrome_WidgetWin_1", "Fake.exe", WINDOW)

    def _require(self):
        return True

    def focus(self):
        return True

    def detect(self):
        return AppDetection(found=True, title="Fake", rect=WINDOW, detail="fake")

    def chat_region(self):
        return CONV

    def composer_region(self):
        return COMP

    def composer_point(self):
        return (400, 720)

    def button_rect(self):
        return Rect(1000, 690, 1046, 736)

    def composer_text(self):
        return self.page.composer_value

    def receipt_present(self, text):
        return self.page.receipt_present(text)


def install_send(page: SendPage, monkeypatch):
    fake_clipboard = FakeClipboard(page)
    monkeypatch.setattr(uia, "node_tree", lambda hwnd, ttl=0.4: page.tree())
    monkeypatch.setattr(uia, "invalidate_cache", lambda hwnd=None: None)
    monkeypatch.setattr(winput, "click", page.click)
    monkeypatch.setattr(winput, "select_all_and_delete", page.select_all_and_delete)
    monkeypatch.setattr(winput, "paste", page.paste)
    monkeypatch.setattr(winput, "press_enter", page.press_enter)
    monkeypatch.setattr(winput, "focus_window", lambda hwnd, settle=0.35: True)
    monkeypatch.setattr(vision, "grab", lambda rect: "fake-frame")
    monkeypatch.setattr(vision, "diff_ratio", lambda a, b, tolerance=8: 0.0)
    monkeypatch.setattr(chromium.time, "sleep", lambda *a, **k: None)
    monkeypatch.setattr(clipboard, "snapshot", fake_clipboard.snapshot)
    monkeypatch.setattr(clipboard, "set_text", fake_clipboard.set_text)
    monkeypatch.setattr(clipboard, "read_clipboard_after_copy",
                        fake_clipboard.read_after_copy)
    return fake_clipboard


def make_send_adapter(tmp_path, page: SendPage) -> SendAdapter:
    cfg = fast_config(tmp_path)
    cfg["timeouts"].update({"verify_timeout_s": 0.5,
                            "composer_focus_timeout_s": 0.2,
                            "send_retries": 2})
    return SendAdapter(cfg, page)


# ------------------------------------------------------- pre-Enter boundaries
def test_composer_focus_failure_never_presses_enter(tmp_path, monkeypatch):
    page = SendPage(focus_works=False)
    install_send(page, monkeypatch)
    adapter = make_send_adapter(tmp_path, page)

    result = adapter.send_message(PAYLOAD)

    assert page.enter_calls == 0
    assert page.paste_calls == 0
    assert result.outcome == OUTCOME_NOT_SENT
    assert not result.enter_attempted
    assert "composer" in result.detail


def test_clipboard_write_failure_never_presses_enter(tmp_path, monkeypatch):
    page = SendPage(receipt_after=1)
    install_send(page, monkeypatch)

    def broken_set_text(text):
        raise clipboard.ClipboardError("clipboard busy")

    monkeypatch.setattr(clipboard, "set_text", broken_set_text)
    adapter = make_send_adapter(tmp_path, page)

    result = adapter.send_message(PAYLOAD)

    assert page.enter_calls == 0
    assert result.outcome == OUTCOME_NOT_SENT
    assert "clipboard" in result.detail


def test_select_all_never_runs_without_composer_focus(tmp_path, monkeypatch):
    page = SendPage(focus_works=False)
    install_send(page, monkeypatch)
    adapter = make_send_adapter(tmp_path, page)

    adapter.send_message(PAYLOAD)

    assert page.select_all_calls == 0
    assert page.stray_pastes == 0


@pytest.mark.parametrize("cls", [FreebuffAdapter, ChatGptAdapter])
def test_both_apps_require_a_verified_composer_before_select_all(tmp_path, monkeypatch, cls):
    page = SendPage(focus_works=False)
    install_send(page, monkeypatch)
    cfg = fast_config(tmp_path)
    cfg["timeouts"]["composer_focus_timeout_s"] = 0.1
    adapter = cls(cfg)
    adapter.window = WindowInfo(1, "Fake", "Chrome_WidgetWin_1", "Fake.exe", WINDOW)
    adapter.composer_region = lambda: COMP
    adapter.chat_region = lambda: CONV
    adapter.composer_text = lambda: page.composer_value

    prepared, reason, confirmed = adapter._prepare_composer(PAYLOAD)

    assert prepared is False and confirmed is False
    assert page.select_all_calls == 0
    assert page.enter_calls == 0
    assert "composer" in reason


def test_prepare_retry_happens_before_enter_and_still_sends_once(tmp_path, monkeypatch):
    page = SendPage(receipt_after=1)
    page.focus_failures = 1
    install_send(page, monkeypatch)
    adapter = make_send_adapter(tmp_path, page)

    result = adapter.send_message(PAYLOAD)

    assert result.outcome == OUTCOME_VERIFIED_SENT
    assert page.enter_calls == 1


# ------------------------------------------------------ post-Enter boundaries
def test_successful_enter_and_receipt_press_enter_once(tmp_path, monkeypatch):
    page = SendPage(receipt_after=1)
    install_send(page, monkeypatch)
    adapter = make_send_adapter(tmp_path, page)

    result = adapter.send_message(PAYLOAD)

    assert page.enter_calls == 1
    assert result.ok and result.verified
    assert result.outcome == OUTCOME_VERIFIED_SENT
    assert result.receipt_verified is True
    assert result.composer_confirmed is True


def test_delayed_receipt_presses_enter_once(tmp_path, monkeypatch):
    page = SendPage(receipt_after=3)
    install_send(page, monkeypatch)
    adapter = make_send_adapter(tmp_path, page)

    result = adapter.send_message(PAYLOAD)

    assert page.enter_calls == 1
    assert result.outcome == OUTCOME_VERIFIED_SENT


def test_receipt_never_found_is_uncertain_and_never_resends(tmp_path, monkeypatch):
    page = SendPage(receipt_after=None)
    install_send(page, monkeypatch)
    adapter = make_send_adapter(tmp_path, page)

    first = adapter.send_message(PAYLOAD)

    assert page.enter_calls == 1
    assert first.outcome == OUTCOME_UNCERTAIN
    assert first.enter_attempted is True
    assert not first.ok
    assert "Enter was pressed" in first.detail

    # A second adapter call for the same unresolved payload must not resubmit.
    second = adapter.send_message(PAYLOAD)

    assert page.enter_calls == 1
    assert page.paste_calls == 1
    assert second.outcome == OUTCOME_UNCERTAIN
    assert "unconfirmed" in second.detail


def test_exception_during_enter_is_uncertain(tmp_path, monkeypatch):
    page = SendPage(receipt_after=1)
    page.enter_raises = True
    install_send(page, monkeypatch)
    adapter = make_send_adapter(tmp_path, page)

    result = adapter.send_message(PAYLOAD)

    assert page.enter_calls == 1
    assert result.outcome == OUTCOME_UNCERTAIN
    assert result.enter_attempted is True
    assert "may have been accepted" in result.detail


def test_a_new_payload_is_still_allowed_after_an_uncertain_one(tmp_path, monkeypatch):
    page = SendPage(receipt_after=None)
    install_send(page, monkeypatch)
    adapter = make_send_adapter(tmp_path, page)

    adapter.send_message(PAYLOAD)
    page.receipt_after = 1
    other = adapter.send_message("A different report body for the next attempt.")

    assert page.enter_calls == 2
    assert other.outcome == OUTCOME_VERIFIED_SENT


def test_clearing_the_uncertain_guard_allows_a_human_authorised_resend(tmp_path, monkeypatch):
    page = SendPage(receipt_after=None)
    install_send(page, monkeypatch)
    adapter = make_send_adapter(tmp_path, page)

    adapter.send_message(PAYLOAD)
    adapter.clear_uncertain_sends()
    page.receipt_after = 1

    result = adapter.send_message(PAYLOAD)

    assert page.enter_calls == 2
    assert result.outcome == OUTCOME_VERIFIED_SENT


# --------------------------------------------------------- engine semantics
def _uncertain_adapter(text):
    return SendResult(False, False, "Enter was pressed but no receipt appeared", 0,
                      True, send_attempted=True, enter_attempted=True)

def test_engine_never_reports_not_sent_after_enter(engine):
    engine.chatgpt.send_message = _uncertain_adapter

    engine._deliver(engine.chatgpt, PAYLOAD, direction="freebuff_to_chatgpt",
                    source="freebuff", target="chatgpt",
                    next_state=State.SEND_TO_CHATGPT,
                    verify_state=State.VERIFY_CHATGPT_RECEIPT, capture=None)

    row = engine.storage.last_transfer("freebuff_to_chatgpt")
    status = engine.get_status()
    assert row["status"] == SENT_UNCONFIRMED
    assert "NOT sent" not in status["last_error"]
    assert "uncertain" in status["intervention"].lower()
    assert "uncertain_after_submission" in (row["note"] or "")


def test_engine_does_not_send_the_same_payload_twice_after_an_uncertain_result(engine):
    calls = []

    def uncertain(text):
        calls.append(text)
        return SendResult(False, False, "no receipt", 0, True,
                          send_attempted=True, enter_attempted=True)

    engine.chatgpt.send_message = uncertain
    args = dict(direction="freebuff_to_chatgpt", source="freebuff", target="chatgpt",
                next_state=State.SEND_TO_CHATGPT,
                verify_state=State.VERIFY_CHATGPT_RECEIPT, capture=None)
    engine._deliver(engine.chatgpt, PAYLOAD, **args)
    engine._deliver(engine.chatgpt, PAYLOAD, **args)

    assert calls == [PAYLOAD]


def test_the_durable_row_stays_unresolved_until_a_human_reviews_it(engine):
    engine.chatgpt.send_message = _uncertain_adapter
    engine._deliver(engine.chatgpt, PAYLOAD, direction="freebuff_to_chatgpt",
                    source="freebuff", target="chatgpt",
                    next_state=State.SEND_TO_CHATGPT,
                    verify_state=State.VERIFY_CHATGPT_RECEIPT, capture=None)

    assert engine.storage.has_unresolved_transfers()
    row = engine.storage.unconfirmed_transfers()[0]
    assert row["status"] == SENT_UNCONFIRMED


def test_a_proven_pre_enter_failure_is_still_recorded_as_not_sent(engine):
    engine.chatgpt.send_ok = False
    engine.chatgpt.verified = False
    engine._deliver(engine.chatgpt, PAYLOAD, direction="freebuff_to_chatgpt",
                    source="freebuff", target="chatgpt",
                    next_state=State.SEND_TO_CHATGPT,
                    verify_state=State.VERIFY_CHATGPT_RECEIPT, capture=None)

    row = engine.storage.last_transfer("freebuff_to_chatgpt")
    assert row["status"] == "failed_before_send"
    assert "NOT sent" in engine.get_status()["last_error"]


# ----------------------------------------------------------- Think fakes
class ThinkPage:
    """A Think button whose selected state comes from the accessibility tree."""

    def __init__(self, *, toggle_state=0, readable=True, click_selects=True,
                 menu_open=False, menu_selected=None):
        self.toggle_state = toggle_state
        self.readable = readable
        self.click_selects = click_selects
        self.menu_open = menu_open
        self.menu_selected = menu_selected
        self.clicks = 0
        self.invokes = 0
        self.presses = 0

    def control(self):
        page = self

        class _Toggle:
            @property
            def ToggleState(self):
                return page.toggle_state

        class _Invoke:
            def Invoke(self):
                page.invokes += 1
                page.clicks += 1
                if page.click_selects:
                    page.toggle_state = 1
                else:
                    page.toggle_state = None
                    page.menu_open = True

        class _Control:
            def GetTogglePattern(self):
                return _Toggle()

            def GetInvokePattern(self):
                return _Invoke()

        return _Control() if self.readable else None

    def tree(self):
        root = Node(control_type="PaneControl", rect=WINDOW)
        root.attach(Node(name="Conversation", control_type="GroupControl",
                         rect=CONV, runtime_id="conv"))
        composer = root.attach(Node(name="Composer", control_type="GroupControl",
                                    rect=COMP, runtime_id="comp"))
        composer.attach(Node(name="", control_type="EditControl",
                             rect=EDIT_RECT, runtime_id="composer-edit"))
        composer.attach(Node(name="Think", control_type="ButtonControl",
                             rect=Rect(900, 690, 990, 730), runtime_id="think",
                             control=self.control()))
        if self.menu_open:
            menu = root.attach(Node(name="Think menu", control_type="GroupControl",
                                    rect=Rect(850, 520, 1120, 660), runtime_id="think-menu"))
            menu.attach(Node(name="Extended thinking", control_type="MenuItemControl",
                             rect=Rect(860, 530, 1110, 570), runtime_id="think-mode",
                             control=self._mode_control()))
        return root

    def _mode_control(self):
        page = self

        class _Item:
            def GetSelectionItemPattern(self):
                class P:
                    @property
                    def IsSelected(self):
                        return bool(page.menu_selected)

                return P()

        return _Item()


class ThinkAdapter(ChatGptAdapter):
    def __init__(self, cfg, page: ThinkPage):
        super().__init__(cfg)
        self.page = page
        self.window = WindowInfo(1, "Fake", "Chrome_WidgetWin_1", "Fake.exe", WINDOW)

    def _require(self):
        return True

    def detect(self):
        return AppDetection(found=True, title="Fake", rect=WINDOW, detail="fake",
                            conversation=True)

    def chat_region(self):
        return CONV

    def composer_region(self):
        return COMP

    def think_rect(self):
        return Rect(900, 690, 990, 730)


def install_think(page: ThinkPage, monkeypatch):
    monkeypatch.setattr(uia, "node_tree", lambda hwnd, ttl=0.4: page.tree())
    monkeypatch.setattr(uia, "invalidate_cache", lambda hwnd=None: None)
    monkeypatch.setattr(winput, "click",
                        lambda x, y, settle=0.25: page.click())
    monkeypatch.setattr(winput, "press",
                        lambda *keys, settle=0.25: setattr(page, "presses", page.presses + 1))
    monkeypatch.setattr(chromium.time, "sleep", lambda *a, **k: None)


def make_think_adapter(tmp_path, page):
    cfg = fast_config(tmp_path)
    cfg["timeouts"]["think_verify_timeout_s"] = 0.1
    return ThinkAdapter(cfg, page)


def test_think_already_selected_is_verified_without_a_click(tmp_path, monkeypatch):
    page = ThinkPage(toggle_state=1)
    install_think(page, monkeypatch)
    adapter = make_think_adapter(tmp_path, page)

    assert adapter.activate_think() is True
    assert page.clicks == 0


def test_think_unselected_is_clicked_and_verified(tmp_path, monkeypatch):
    page = ThinkPage(toggle_state=0, click_selects=True)
    install_think(page, monkeypatch)
    adapter = make_think_adapter(tmp_path, page)

    assert adapter.activate_think() is True
    assert page.clicks == 1
    assert page.toggle_state == 1


def test_think_menu_opened_without_a_selected_mode_fails(tmp_path, monkeypatch):
    page = ThinkPage(toggle_state=0, click_selects=False,
                     menu_open=True, menu_selected=False)
    install_think(page, monkeypatch)
    adapter = make_think_adapter(tmp_path, page)

    assert adapter.activate_think() is False
    assert page.presses == 1  # the open menu is closed again


def test_think_menu_with_a_selected_mode_is_verified(tmp_path, monkeypatch):
    page = ThinkPage(toggle_state=0, click_selects=False,
                     menu_open=True, menu_selected=True)
    install_think(page, monkeypatch)
    adapter = make_think_adapter(tmp_path, page)

    assert adapter.activate_think() is True


def test_think_without_a_toggle_state_fails_closed(tmp_path, monkeypatch):
    page = ThinkPage(toggle_state=0, readable=False)
    install_think(page, monkeypatch)
    adapter = make_think_adapter(tmp_path, page)

    assert adapter.activate_think() is False


def test_ambiguous_think_state_fails_closed(tmp_path, monkeypatch):
    page = ThinkPage(toggle_state=2, click_selects=False)  # indeterminate
    install_think(page, monkeypatch)
    adapter = make_think_adapter(tmp_path, page)

    assert adapter.activate_think() is False


def test_think_verification_timeout_fails_closed(tmp_path, monkeypatch):
    page = ThinkPage(toggle_state=0, click_selects=False)
    install_think(page, monkeypatch)
    adapter = make_think_adapter(tmp_path, page)

    assert adapter.activate_think() is False
    assert page.clicks == 1


# ------------------------------------------------------ continuation fakes
class FakeSpecialControl:
    name = "Start a new chat with an automatic summary"

    def __init__(self, page: "ContinuationPage"):
        self.page = page

    def click_control(self):
        self.page.clicks += 1
        self.page.url = "https://chatgpt.com/c/new-conversation"
        self.page.conversation = True


class ContinuationPage:
    def __init__(self, *, url="https://chatgpt.com/c/old", summary=True):
        self.url = url
        self.conversation = True
        self.summary = summary
        self.clicks = 0
        self.composer_ready = True

    def tree(self):
        root = Node(control_type="PaneControl", rect=WINDOW)
        root.attach(Node(name="Conversation", control_type="GroupControl",
                         rect=CONV, runtime_id="conv"))
        if self.summary:
            root.attach(Node(name="Here is a summary of our previous conversation.",
                             control_type="TextControl", rect=Rect(200, 150, 900, 190)))
        composer = root.attach(Node(name="Composer", control_type="GroupControl",
                                    rect=COMP, runtime_id="comp"))
        composer.attach(Node(name="", control_type="EditControl",
                             rect=EDIT_RECT, runtime_id="composer-edit"))
        return root


class ContinuationAdapter(ChatGptAdapter):
    def __init__(self, cfg, page: ContinuationPage):
        super().__init__(cfg)
        self.page = page
        self.window = WindowInfo(1, "Fake", "Chrome_WidgetWin_1", "Fake.exe", WINDOW)

    def _require(self):
        return True

    def current_url(self):
        return self.page.url

    def detect(self):
        return AppDetection(found=True, title="Fake", rect=WINDOW,
                            detail=self.page.url, conversation=self.page.conversation)

    def chat_region(self):
        return CONV

    def composer_region(self):
        return COMP

    def composer_ready(self):
        return self.page.composer_ready

    def _find_control(self, labels):
        return FakeSpecialControl(self.page)


def install_continuation(page, monkeypatch):
    monkeypatch.setattr(uia, "node_tree", lambda hwnd, ttl=0.4: page.tree())
    monkeypatch.setattr(uia, "invalidate_cache", lambda hwnd=None: None)
    monkeypatch.setattr(chromium.time, "sleep", lambda *a, **k: None)


def make_continuation_adapter(tmp_path, page):
    cfg = fast_config(tmp_path)
    cfg["timeouts"]["continuation_wait_s"] = 0.2
    cfg["behavior"]["verify_continuation_context"] = True
    return ContinuationAdapter(cfg, page)


def test_continuation_with_summary_evidence_is_verified(tmp_path, monkeypatch):
    page = ContinuationPage(summary=True)
    install_continuation(page, monkeypatch)
    adapter = make_continuation_adapter(tmp_path, page)

    assert adapter.start_special_continuation() is True
    assert page.clicks == 1
    assert adapter.continuation_was_attempted() is True


def test_continuation_without_summary_evidence_fails(tmp_path, monkeypatch):
    page = ContinuationPage(summary=False)
    install_continuation(page, monkeypatch)
    adapter = make_continuation_adapter(tmp_path, page)

    assert adapter.start_special_continuation() is False
    assert page.clicks == 1


def test_continuation_is_never_clicked_twice(tmp_path, monkeypatch):
    page = ContinuationPage(summary=False)
    install_continuation(page, monkeypatch)
    adapter = make_continuation_adapter(tmp_path, page)

    assert adapter.start_special_continuation() is False
    assert adapter.start_special_continuation() is False
    assert page.clicks == 1


def test_continuation_requires_a_new_conversation_url(tmp_path, monkeypatch):
    page = ContinuationPage(summary=True)
    page.conversation = False
    install_continuation(page, monkeypatch)
    adapter = make_continuation_adapter(tmp_path, page)
    adapter._find_control = lambda labels: _SameUrlControl(page)

    assert adapter.start_special_continuation() is False


class _SameUrlControl(FakeSpecialControl):
    def click_control(self):
        self.page.clicks += 1  # URL does not change


def test_engine_stops_when_the_continuation_context_is_unverified(engine, tmp_path, monkeypatch):
    page = ContinuationPage(summary=False)
    adapter = ContinuationAdapter(fast_config(tmp_path), page)
    adapter.start_special_continuation = lambda: False
    adapter.continuation_was_attempted = lambda: True
    adapter.activate_think = lambda: True
    adapter.is_capacity_blocked = lambda: False
    engine.chatgpt = adapter

    ok = engine._handle_capacity(type("Cap", (), {
        "text": "A long enough Freebuff report body for the capacity path.",
        "message_identity": "m-1", "capture_method": "message_copy_control",
        "char_count": 60})())

    assert ok is False
    assert engine.sm.state is State.HUMAN_INTERVENTION
    assert "continuation" in engine.get_status()["last_error"].lower()


def test_engine_never_sends_after_a_failed_think_verification(engine, tmp_path):
    page = ContinuationPage(summary=True)
    adapter = ContinuationAdapter(fast_config(tmp_path), page)
    adapter.start_special_continuation = lambda: True
    adapter.activate_think = lambda: False
    adapter.is_capacity_blocked = lambda: False
    sent = []
    adapter.send_message = lambda text: sent.append(text) or SendResult(True, True, "x")
    engine.chatgpt = adapter

    ok = engine._handle_capacity(type("Cap", (), {
        "text": "A long enough Freebuff report body for the capacity path.",
        "message_identity": "m-1", "capture_method": "message_copy_control",
        "char_count": 60})())

    assert ok is False
    assert sent == []
    assert engine.sm.state is State.HUMAN_INTERVENTION


def test_outcome_defaults_are_explicit():
    assert SendResult(False, False, "pre-enter").outcome == OUTCOME_NOT_SENT
    assert SendResult(True, True, "sent").outcome == OUTCOME_VERIFIED_SENT
    assert SendResult(False, False, "?", enter_attempted=True).outcome == OUTCOME_UNCERTAIN
    assert SendResult(False, False, "?", enter_attempted=True).uncertain is True
