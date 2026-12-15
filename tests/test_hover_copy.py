"""Hover-scoped Copy correction: realistic fake UIA scenarios.

These tests model the real interaction:
    the newest assistant message has no Copy toolbar until the pointer is over
    its text; hovering reveals that message's own Copy button, while an older
    message keeps a visible Copy control and a code block has "Copy code".

Both application adapters are exercised through the shared Chromium mixin.
"""
from __future__ import annotations

import pytest
from PIL import Image

from conftest import fast_config
from devoperator import clipboard, uia, winput
from devoperator.adapters import scoping
from devoperator.adapters.base import ButtonState
from devoperator.adapters.chatgpt import ChatGptAdapter
from devoperator.adapters.freebuff import FreebuffAdapter
from devoperator.adapters import chromium
from devoperator.adapters.scoping import Message, Node
from devoperator.statemachine import State
from devoperator.winput import Rect, WindowInfo

WINDOW = Rect(0, 0, 1200, 900)
OLD_TEXT = "Older answer that must never be copied."
NEW_TEXT = ("Final report: build passed and every test is green.\n"
            "```python\nprint('hello')\n```")
CODE_TEXT = "print('hello')"
USER_TEXT = "Please write the hover report for me."
TOOL_TEXT = "Tool activity output"


# --------------------------------------------------------------------- fakes
class FakeControl:
    def __init__(self, page: "FakePage", runtime_id: str, text: str):
        self.page = page
        self.runtime_id = runtime_id
        self.text = text

    def GetInvokePattern(self):
        return _FakeInvoke(self)


class _FakeInvoke:
    def __init__(self, control: FakeControl):
        self.control = control

    def Invoke(self):
        c = self.control
        c.page.invocations.append(c.runtime_id)
        c.page.clipboard_text = c.text


class FakeClipboard:
    def __init__(self, page: "FakePage", initial: str = "user clipboard"):
        self.page = page
        self.page.clipboard_text = initial
        self.initial = initial
        self.restores = 0

    def snapshot(self):
        fc = self
        saved = self.page.clipboard_text

        class _Snap:
            def restore(self):
                fc.page.clipboard_text = saved
                fc.restores += 1
                return True

        return _Snap()

    def set_text(self, text: str):
        self.page.clipboard_text = text

    def read_after_copy(self, timeout: float = 3.0, poll: float = 0.1, previous: str = ""):
        text = self.page.clipboard_text
        return text if text != previous else ""


class FakePage:
    """A mutable accessibility tree whose toolbars appear on hover."""

    def __init__(self, *, reveal: bool = True, old_copy: bool = True,
                 user_copy: bool = True, code_copy: bool = True,
                 tool_copy: bool = True, ambiguous: bool = False,
                 new_runtime: str = "msg-new", shift: int = 0,
                 code_result: bool = False, role_markers: bool = True,
                 sticky_new_copy: bool = False, capacity: bool = False,
                 allowance: bool = False, invoke_copy: bool = True,
                 new_text: str = "", new_copy_text: str = ""):
        self.reveal = reveal
        self.old_copy = old_copy
        self.user_copy = user_copy
        self.code_copy = code_copy
        self.tool_copy = tool_copy
        self.ambiguous = ambiguous
        self.new_runtime = new_runtime
        self.shift = shift
        self.code_result = code_result
        self.role_markers = role_markers
        self.sticky_new_copy = sticky_new_copy
        self.capacity = capacity
        self.allowance_markers = allowance
        self.invoke_copy = invoke_copy
        self.new_text = new_text or NEW_TEXT
        self.new_copy_text = new_copy_text or self.new_text
        self.base = {
            "old": Rect(320, 170, 1100, 270),
            "new": Rect(320, 300, 1100, 420),
            "user": Rect(320, 450, 1100, 540),
            "tool": Rect(320, 560, 1100, 610),
        }
        self.cursor = (5, 5)
        self.hovered = None
        self.moves: list[tuple[int, int]] = []
        self.clicks: list[tuple[int, int]] = []
        self.invocations: list[str] = []
        self.clipboard_text = "user clipboard"
        self.scroll_calls = 0
        self.tree_builds = 0
        self.invalidations = 0

    # geometry -----------------------------------------------------------
    def rect(self, key: str) -> Rect:
        r = self.base[key]
        s = self.shift
        return Rect(r.left, r.top + s, r.right, r.bottom + s)

    def body_rect(self, key: str) -> Rect:
        r = self.rect(key)
        return Rect(r.left + 20, r.top + 10, r.right - 20, r.top + 60)

    def code_box_rect(self, key: str = "new") -> Rect:
        r = self.rect(key)
        return Rect(r.left + 40, r.top + 68, r.right - 220, r.top + 110)

    def code_text_rect(self, key: str = "new") -> Rect:
        r = self.rect(key)
        return Rect(r.left + 50, r.top + 72, r.right - 230, r.top + 98)

    def button_rect(self, key: str) -> Rect:
        r = self.rect(key)
        return Rect(r.right - 120, r.bottom - 38, r.right - 30, r.bottom - 8)

    def code_button_rect(self) -> Rect:
        r = self.rect("new")
        return Rect(r.right - 320, r.top + 70, r.right - 250, r.top + 98)

    # pointer / scroll ---------------------------------------------------
    def move(self, x: int, y: int):
        self.moves.append((x, y))
        self.cursor = (x, y)
        self.hovered = None
        for key in ("old", "new", "user", "tool"):
            if self.rect(key).contains(x, y):
                self.hovered = key
                break

    def scroll(self, x: int, y: int, clicks: int, settle: float = 0.2):
        self.scroll_calls += 1
        self.cursor = (x, y)
        self.hovered = None
        self.shift += int(clicks) * 25

    def click(self, x: int, y: int, settle: float = 0.25):
        self.clicks.append((x, y))
        self.cursor = (x, y)
        for runtime, rect, text in self.visible_buttons():
            if rect.contains(x, y):
                self.invocations.append(runtime)
                self.clipboard_text = text
                return

    def invalidate(self):
        self.invalidations += 1

    def visible_buttons(self):
        out = []
        if self.old_copy:
            out.append(("copy-old", self.button_rect("old"), OLD_TEXT))
        if self.user_copy:
            out.append(("copy-user", self.button_rect("user"), USER_TEXT))
        if self.tool_copy:
            out.append(("copy-tool", self.button_rect("tool"), TOOL_TEXT))
        if self.code_copy:
            out.append(("copy-code", self.code_button_rect(), CODE_TEXT))
        if self.sticky_new_copy or (self.reveal and self.hovered == "new"):
            out.append(("copy-new", self.button_rect("new"), NEW_TEXT))
        return out

    # tree ---------------------------------------------------------------
    def _button(self, parent: Node, name: str, runtime: str, rect: Rect, text: str):
        control = FakeControl(self, runtime, text) if self.invoke_copy else None
        node = Node(name=name, control_type="ButtonControl", rect=rect,
                    runtime_id=runtime, control=control)
        parent.attach(node)
        return node

    def _message(self, parent: Node, key: str, *, role: str, runtime: str,
                 name: str, text: str, code: bool = False,
                 copy_controls: int = 0, copy_text: str = "",
                 copy_prefix: str = ""):
        if not self.role_markers:
            name, automation = "Message", ""
        else:
            automation = role
        container = Node(name=name, control_type="GroupControl", rect=self.rect(key),
                         runtime_id=runtime, automation_id=automation)
        parent.attach(container)
        container.attach(Node(name=text, control_type="TextControl",
                              rect=self.body_rect(key)))
        if code:
            box = container.attach(Node(name="Code block", control_type="GroupControl",
                                        rect=self.code_box_rect(key)))
            box.attach(Node(name=CODE_TEXT, control_type="TextControl",
                            rect=self.code_text_rect(key)))
            if self.code_copy:
                self._button(box, "Copy code", "copy-code", self.code_button_rect(),
                             CODE_TEXT)
        prefix = copy_prefix or f"copy-{key}"
        for i in range(copy_controls):
            runtime_id = prefix if i == 0 else f"{prefix}-extra-{i}"
            # Ambiguous buttons are both message-level and visually identical.
            self._button(container, "Copy message", runtime_id,
                         self.button_rect(key), copy_text or text)
        return container

    def tree(self) -> Node:
        self.tree_builds += 1
        root = Node(control_type="PaneControl", rect=WINDOW)
        if self.allowance_markers:
            side = root.attach(Node(control_type="GroupControl",
                                    rect=Rect(10, 100, 270, 500), runtime_id="side"))
            side.attach(Node(name="Daily hours 02:30 of 06:00",
                             control_type="TextControl", rect=Rect(20, 140, 260, 170)))
            side.attach(Node(name="Session remaining 01:10",
                             control_type="TextControl", rect=Rect(20, 180, 260, 210)))
        conv = root.attach(Node(name="Conversation", control_type="GroupControl",
                                rect=Rect(20, 80, 1190, 740), runtime_id="conv"))
        if self.capacity:
            conv.attach(Node(name="Context window full. Start a new chat.",
                             control_type="TextControl", rect=Rect(400, 200, 900, 240)))
        self._message(conv, "old", role="assistant", runtime="msg-old",
                      name="Assistant message", text=OLD_TEXT,
                      copy_controls=1 if self.old_copy else 0,
                      copy_prefix="copy-old")
        new_copies = 0
        if self.sticky_new_copy:
            new_copies = 2 if self.ambiguous else 1
        elif self.reveal and self.hovered == "new":
            new_copies = 2 if self.ambiguous else 1
        self._message(conv, "new", role="assistant", runtime=self.new_runtime,
                      name="Assistant message", text=self.new_text, code=True,
                      copy_controls=new_copies,
                      copy_text=CODE_TEXT if self.code_result else self.new_copy_text,
                      copy_prefix="copy-new")
        self._message(conv, "user", role="user", runtime="msg-user",
                      name="You said", text=USER_TEXT,
                      copy_controls=1 if self.user_copy else 0,
                      copy_prefix="copy-user")
        self._message(conv, "tool", role="tool", runtime="msg-tool",
                      name="Tool activity", text=TOOL_TEXT,
                      copy_controls=1 if self.tool_copy else 0,
                      copy_prefix="copy-tool")
        return root


def install(page: FakePage, monkeypatch):
    fake_clipboard = FakeClipboard(page)
    monkeypatch.setattr(uia, "node_tree", lambda hwnd, ttl=0.4: page.tree())
    monkeypatch.setattr(uia, "invalidate_cache", lambda hwnd=None: page.invalidate())
    monkeypatch.setattr(winput, "move", page.move)
    monkeypatch.setattr(winput, "cursor_pos", lambda: page.cursor)
    monkeypatch.setattr(winput, "scroll", page.scroll)
    monkeypatch.setattr(winput, "click", page.click)
    monkeypatch.setattr(winput, "ctrl", _forbidden)
    monkeypatch.setattr(winput, "select_all_and_delete", _forbidden)
    monkeypatch.setattr(clipboard, "snapshot", fake_clipboard.snapshot)
    monkeypatch.setattr(clipboard, "set_text", fake_clipboard.set_text)
    monkeypatch.setattr(clipboard, "read_clipboard_after_copy",
                        fake_clipboard.read_after_copy)
    monkeypatch.setattr(chromium.time, "sleep", lambda *a, **k: None)
    return fake_clipboard


def _forbidden(*_a, **_k):
    raise AssertionError("page-wide selection must never happen")


def make_adapter(tmp_path, cls):
    cfg = fast_config(tmp_path)
    cfg["behavior"].update({"hover_delay_s": 0.0, "hover_reset_delay_s": 0.0,
                            "scroll_to_bottom_max_steps": 4,
                            "scroll_step_clicks": 6})
    cfg["timeouts"]["hover_toolbar_timeout_s"] = 0.05
    if cls is ChatGptAdapter:
        cfg["timeouts"]["min_chatgpt_chars"] = 20
    adapter = cls(cfg)
    adapter.window = WindowInfo(4242, "Fake", "Chrome_WidgetWin_1", "Fake.exe", WINDOW)
    return adapter


ADAPTERS = pytest.mark.parametrize("cls", [FreebuffAdapter, ChatGptAdapter])


# ------------------------------------------------------- scoping unit checks
def _tree_with_messages(page: FakePage):
    return page.tree()


@ADAPTERS
def test_hover_reveals_and_clicks_only_the_newest_message_copy(tmp_path, monkeypatch, cls):
    page = FakePage()
    fake_clipboard = install(page, monkeypatch)
    adapter = make_adapter(tmp_path, cls)

    before = page.tree()
    assert not any(n.runtime_id == "copy-new" for n in before.walk())

    result = adapter.capture_latest_response("")

    assert result.ok, result.rejection_reason()
    assert result.text == NEW_TEXT
    assert page.invocations == ["copy-new"]
    assert "copy-old" not in page.invocations
    assert "copy-code" not in page.invocations
    assert "copy-user" not in page.invocations
    assert "copy-tool" not in page.invocations
    # the pointer was moved to the newest assistant message text body
    assert page.moves[0] == adapter._neutral_point()
    assert page.body_rect("new").contains(*page.moves[-1])
    assert page.hovered == "new"
    assert page.tree_builds > 2 and page.invalidations >= 1
    assert page.clicks == []  # invoked through the pattern, not a screen click
    # clipboard restored and never left as the probe or the response
    assert fake_clipboard.restores == 1
    assert page.clipboard_text == "user clipboard"
    # no whole-page text method exists at all
    assert not hasattr(adapter, "read_page_text")


@ADAPTERS
def test_missing_toolbar_fails_safely_and_clicks_nothing(tmp_path, monkeypatch, cls):
    page = FakePage(reveal=False)
    fake_clipboard = install(page, monkeypatch)
    adapter = make_adapter(tmp_path, cls)

    result = adapter.capture_latest_response("")

    assert not result.ok
    assert "toolbar did not appear" in result.rejection_reason()
    assert page.invocations == []
    # No copy happened, so the user's clipboard was never touched.
    assert fake_clipboard.restores == 0
    assert page.clipboard_text == "user clipboard"


@ADAPTERS
def test_ambiguous_message_copy_controls_fail_closed(tmp_path, monkeypatch, cls):
    page = FakePage(ambiguous=True)
    install(page, monkeypatch)
    adapter = make_adapter(tmp_path, cls)

    result = adapter.capture_latest_response("")

    assert not result.ok
    assert "ambiguous" in result.rejection_reason()
    assert page.invocations == []


@ADAPTERS
def test_only_a_code_copy_control_is_not_a_capture_source(tmp_path, monkeypatch, cls):
    page = FakePage(reveal=False, code_copy=True, user_copy=False, old_copy=False)
    install(page, monkeypatch)
    adapter = make_adapter(tmp_path, cls)

    result = adapter.capture_latest_response("")

    assert not result.ok
    assert page.invocations == []


@ADAPTERS
def test_code_block_result_is_rejected(tmp_path, monkeypatch, cls):
    page = FakePage(code_result=True)
    install(page, monkeypatch)
    adapter = make_adapter(tmp_path, cls)

    result = adapter.capture_latest_response("")

    assert not result.ok
    assert "code block" in result.rejection_reason()


@ADAPTERS
def test_copy_control_uses_its_verified_rectangle_without_invoke(tmp_path, monkeypatch, cls):
    page = FakePage(invoke_copy=False)
    install(page, monkeypatch)
    adapter = make_adapter(tmp_path, cls)

    result = adapter.capture_latest_response("")

    assert result.ok, result.rejection_reason()
    assert page.invocations == ["copy-new"]
    assert len(page.clicks) == 1
    assert page.button_rect("new").contains(*page.clicks[0])


@ADAPTERS
def test_identical_text_in_a_new_turn_has_a_new_identity(tmp_path, monkeypatch, cls):
    page_a = FakePage()
    install(page_a, monkeypatch)
    first = make_adapter(tmp_path, cls).capture_latest_response("")
    page_b = FakePage(new_runtime="msg-new-2")
    install(page_b, monkeypatch)
    second = make_adapter(tmp_path, cls).capture_latest_response("")

    assert first.ok and second.ok
    assert first.text == second.text
    assert first.message_identity != second.message_identity


@ADAPTERS
def test_offscreen_newest_assistant_is_scrolled_into_view(tmp_path, monkeypatch, cls):
    shift = 310 if cls is FreebuffAdapter else 390
    page = FakePage(shift=shift)
    install(page, monkeypatch)
    adapter = make_adapter(tmp_path, cls)

    result = adapter.capture_latest_response("")

    assert result.ok, result.rejection_reason()
    assert page.scroll_calls >= 1
    assert page.invocations == ["copy-new"]


def test_hover_message_targets_the_exact_body_and_refreshes_the_tree(tmp_path, monkeypatch):
    page = FakePage()
    install(page, monkeypatch)
    adapter = make_adapter(tmp_path, FreebuffAdapter)
    tree = adapter._tree(fresh=True)
    message, _reason = scoping.newest_assistant_message(tree, WINDOW)
    assert message is not None and message.container.runtime_id == "msg-new"
    assert not any(n.runtime_id == "copy-new" for n in tree.walk())

    assert adapter._hover_message(message)

    after = adapter._tree(fresh=True)
    new_copy = [n for n in after.walk() if n.runtime_id == "copy-new"]
    assert len(new_copy) == 1
    assert new_copy[0].parent is not None
    assert new_copy[0].parent.runtime_id == "msg-new"
    assert page.moves[0] == adapter._neutral_point()
    assert page.body_rect("new").contains(*page.moves[-1])
    assert page.clicks == [] and page.invocations == []
    assert page.invalidations >= 1


def test_stale_toolbar_is_dismissed_before_the_hover(tmp_path, monkeypatch):
    page = FakePage(sticky_new_copy=True)
    install(page, monkeypatch)
    adapter = make_adapter(tmp_path, FreebuffAdapter)
    tree = adapter._tree(fresh=True)
    message, _ = scoping.newest_assistant_message(tree, WINDOW)
    # A leftover toolbar is visible before the hover.
    assert any(n.runtime_id == "copy-new" for n in tree.walk())

    adapter._hover_message(message)

    assert page.moves[0] == adapter._neutral_point()
    assert page.hovered == "new"
    result = adapter.capture_latest_response("")
    assert result.ok, result.rejection_reason()
    assert page.invocations == ["copy-new"]


def test_message_resolution_uses_role_and_hierarchy():
    page = FakePage()
    tree = page.tree()
    messages = scoping.collect_messages(tree)
    assert {m.role for m in messages} == {"assistant", "user"}
    assert all(m.container.runtime_id != "msg-tool" for m in messages)
    newest, reason = scoping.newest_assistant_message(tree, WINDOW)
    assert reason == ""
    assert newest is not None
    assert newest.container.runtime_id == "msg-new"


def test_no_role_markers_mean_no_guessed_assistant_message():
    page = FakePage(role_markers=False)
    tree = page.tree()
    newest, reason = scoping.newest_assistant_message(tree, WINDOW)
    assert newest is None
    assert "assistant message" in reason


def test_message_without_a_stable_identity_is_not_used():
    root = Node(control_type="PaneControl", rect=WINDOW)
    container = root.attach(Node(name="Assistant message", control_type="GroupControl",
                                 rect=Rect(100, 100, 900, 400),
                                 automation_id="assistant"))
    container.attach(Node(name="An answer body", control_type="TextControl",
                          rect=Rect(120, 120, 880, 380)))
    newest, _reason = scoping.newest_assistant_message(root, WINDOW)
    assert newest is None


def test_geometric_toolbar_is_tied_to_the_hovered_message_only():
    root = Node(control_type="PaneControl", rect=WINDOW)
    conv = root.attach(Node(control_type="GroupControl", rect=Rect(100, 100, 900, 900)))
    first = conv.attach(Node(name="Assistant message", control_type="GroupControl",
                             rect=Rect(100, 100, 900, 300),
                             runtime_id="m1", automation_id="assistant"))
    first.attach(Node(name="First body", control_type="TextControl",
                      rect=Rect(120, 110, 880, 260)))
    second = conv.attach(Node(name="Assistant message", control_type="GroupControl",
                              rect=Rect(100, 450, 900, 650),
                              runtime_id="m2", automation_id="assistant"))
    second.attach(Node(name="Second body", control_type="TextControl",
                       rect=Rect(120, 460, 880, 620)))
    # Toolbar overlay just below the first message, aligned with its text.
    overlay = Node(name="Copy message", control_type="ButtonControl",
                   rect=Rect(750, 305, 850, 335), runtime_id="copy-overlay")
    conv.attach(overlay)
    message, _ = scoping.newest_assistant_message(
        root, WINDOW, Rect(100, 100, 900, 900))
    # Newest is the second message; it has no Copy control.
    assert message is not None and message.container.runtime_id == "m2"
    node, reason = scoping.message_copy_control_for(
        root, message, Rect(100, 100, 900, 900))
    assert node is None and "no message-level Copy control" in reason

    first_message = Message(container=first, role="assistant",
                            text_rect=Rect(120, 110, 880, 260),
                            identity=scoping.message_identity(first),
                            hover_point=(500, 180))
    node, reason = scoping.message_copy_control_for(
        root, first_message, Rect(100, 100, 900, 900))
    assert reason == ""
    assert node is not None and node.runtime_id == "copy-overlay"


def test_geometric_copy_controls_belonging_to_another_message_are_rejected():
    root = Node(control_type="PaneControl", rect=WINDOW)
    conv = root.attach(Node(control_type="GroupControl", rect=Rect(100, 100, 900, 900)))
    first = conv.attach(Node(name="Assistant message", control_type="GroupControl",
                             rect=Rect(100, 100, 900, 300),
                             runtime_id="m1", automation_id="assistant"))
    first.attach(Node(name="First body", control_type="TextControl",
                      rect=Rect(120, 110, 880, 260)))
    second = conv.attach(Node(name="Assistant message", control_type="GroupControl",
                              rect=Rect(100, 305, 900, 650),
                              runtime_id="m2", automation_id="assistant"))
    second.attach(Node(name="Second body", control_type="TextControl",
                       rect=Rect(120, 320, 880, 620)))
    second.attach(Node(name="Copy message", control_type="ButtonControl",
                       rect=Rect(750, 610, 850, 640), runtime_id="copy-second"))
    first_message = Message(container=first, role="assistant",
                            text_rect=Rect(120, 110, 880, 260),
                            identity=scoping.message_identity(first))
    node, reason = scoping.message_copy_control_for(
        root, first_message, Rect(100, 100, 900, 900))
    assert node is None
    assert "no message-level Copy control" in reason


def test_capacity_detection_reads_uia_nodes_not_the_page(tmp_path, monkeypatch):
    page = FakePage(capacity=True)
    install(page, monkeypatch)
    adapter = make_adapter(tmp_path, FreebuffAdapter)

    assert adapter.is_capacity_blocked() is True
    assert page.clipboard_text == "user clipboard"
    assert page.moves == []


def test_allowance_reads_uia_labels_without_touching_the_clipboard(tmp_path, monkeypatch):
    page = FakePage(allowance=True)
    install(page, monkeypatch)
    adapter = make_adapter(tmp_path, FreebuffAdapter)

    assert adapter.allowance() == ("02:30", "01:10")
    assert page.clipboard_text == "user clipboard"
    assert page.moves == []


def test_engine_stops_for_human_intervention_on_ambiguous_copy(tmp_path, monkeypatch, engine):
    page = FakePage(ambiguous=True)
    install(page, monkeypatch)
    adapter = make_adapter(tmp_path, FreebuffAdapter)
    adapter.detect = lambda: type("D", (), {
        "ok": True, "detail": "fake", "process": "Freebuff.exe",
        "title": "Freebuff", "rect": WINDOW})()
    adapter.button_state = lambda: ButtonState.READY
    adapter.transcript_images = lambda count, gap: [
        Image.new("RGB", (60, 40), (5, 5, 5)) for _ in range(count)]
    adapter.has_message_copy_control = lambda: True
    engine.freebuff = adapter

    engine._run_cycle()

    assert engine.sm.state is State.HUMAN_INTERVENTION
    assert engine.chatgpt.sent == []
    assert "could not be captured" in engine.get_status()["last_error"]


# ------------------------------------- v1.1.2 capture completeness checks
MIXED_TEXT = ("گزارش نهایی: همه تست‌ها موفق بودند. Final report: all tests passed.\n"
              "```python\nprint('ok')\n```")


@ADAPTERS
def test_complete_response_is_accepted_by_the_completeness_check(tmp_path, monkeypatch, cls):
    page = FakePage()
    install(page, monkeypatch)
    adapter = make_adapter(tmp_path, cls)

    result = adapter.capture_latest_response("")

    assert result.ok, result.rejection_reason()
    assert result.completeness == "proven"
    assert result.text == NEW_TEXT


@ADAPTERS
@pytest.mark.parametrize("fragment", [
    NEW_TEXT[:40],                          # first part only
    NEW_TEXT[40:],                          # last part only
    NEW_TEXT.replace("print('hello')", "print('hel"),  # truncated last line
])
def test_a_fragment_of_the_response_is_rejected(tmp_path, monkeypatch, cls, fragment):
    page = FakePage(new_copy_text=fragment)
    install(page, monkeypatch)
    adapter = make_adapter(tmp_path, cls)

    result = adapter.capture_latest_response("")

    assert not result.ok
    assert page.invocations == ["copy-new"]
    reason = result.rejection_reason()
    assert ("copied text" in reason or "completeness" in reason
            or "code block" in reason), reason


def test_completeness_rejects_a_truncated_final_paragraph_directly():
    accessible = ("First paragraph with enough words.\n"
                  "Second paragraph explains the result.\n"
                  "Final paragraph closes the answer.")
    truncated = ("First paragraph with enough words.\n"
                 "Second paragraph explains the result.")
    problem = scoping.capture_completeness_problem(truncated, accessible)
    assert "stops before the end" in problem


def test_completeness_rejects_a_missing_first_half_directly():
    accessible = "alpha beta gamma delta epsilon zeta eta theta"
    assert "does not start at the beginning" in scoping.capture_completeness_problem(
        "epsilon zeta eta theta", accessible)


def test_completeness_rejects_a_truncated_tail_directly():
    accessible = "alpha beta gamma delta epsilon zeta eta theta"
    assert "stops before the end" in scoping.capture_completeness_problem(
        "alpha beta gamma", accessible)


def test_completeness_accepts_markdown_and_a_duplicated_code_body():
    accessible = ("Final report: build passed.\nprint('hello')")
    copied = ("**Final report:** build passed.\n```python\nprint('hello')\n```")
    assert scoping.capture_completeness_problem(copied, accessible) == ""


def test_completeness_fails_closed_without_accessible_text():
    problem = scoping.capture_completeness_problem("some complete looking text", "")
    assert "cannot be proven" in problem


def test_completeness_keeps_persian_and_english_text_exactly():
    copied = "گزارش نهایی: همه تست‌ها موفق بودند. Final report: all tests passed."
    assert scoping.capture_completeness_problem(copied, copied) == ""
    assert copied == "گزارش نهایی: همه تست‌ها موفق بودند. Final report: all tests passed."


@ADAPTERS
def test_mixed_persian_english_response_is_preserved_exactly(tmp_path, monkeypatch, cls):
    page = FakePage(new_text=MIXED_TEXT)
    install(page, monkeypatch)
    adapter = make_adapter(tmp_path, cls)

    result = adapter.capture_latest_response("")

    assert result.ok, result.rejection_reason()
    assert result.text == MIXED_TEXT
    assert result.sha256 == __import__("hashlib").sha256(
        MIXED_TEXT.encode("utf-8")).hexdigest()
    assert result.completeness == "proven"
