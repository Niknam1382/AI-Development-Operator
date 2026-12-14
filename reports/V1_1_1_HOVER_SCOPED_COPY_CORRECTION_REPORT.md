# AI Development Operator — v1.1.1 Hover-Scoped Copy Correction Report

Date: 2026-12-14
Scope: correction mission "Message hover and copy precision".
No message was sent to ChatGPT or Freebuff. No live autonomous cycle ran.

The governing rule now implemented is:

> HOVER THE EXACT ASSISTANT MESSAGE → WAIT FOR ITS OWN TOOLBAR →
> CLICK ITS OWN COPY BUTTON → VERIFY THE COPIED MESSAGE.

If any link in that chain is uncertain, the capture fails and the engine stops
in `HUMAN_INTERVENTION`. No whole-page copy, page-tail extraction or unrelated
Copy control can be used.

---

## 1. Files changed

| File | Change |
|------|--------|
| `devoperator/adapters/scoping.py` | Rewritten message scoping: role-aware message containers, `Message`, newest-assistant resolution, message-owned Copy control, geometric toolbar ownership, visibility, transcript/code rejection, tree-only capacity and allowance readers. |
| `devoperator/adapters/chromium.py` | New deliberate hover-then-copy capture. Removed `read_page_text()` (whole-page Ctrl+A/Ctrl+C) completely. Shared tree-only capacity check. |
| `devoperator/adapters/freebuff.py` | Allowance read from UIA text nodes only; page-copy fallback removed; duplicate capacity method removed. |
| `devoperator/adapters/chatgpt.py` | Duplicate page-copy capacity method and unused import removed. |
| `devoperator/adapters/base.py` | `read_page_text()` removed from the adapter contract. |
| `devoperator/uia.py` | `Node.automation_id` filled from `AutomationId`; used for sender-role proof. |
| `devoperator/winput.py` | Added `cursor_pos()` so the adapter can confirm the pointer is still over the hovered message. |
| `devoperator/engine.py` | `_wait_for_idle` now probes the message Copy control only when the state is READY and the transcript is stable (avoids repeated hover while generating). |
| `devoperator/config.py`, `config/operator_config.json` | New keys: `behavior.hover_delay_s` (0.35), `behavior.hover_reset_delay_s` (0.12), `behavior.scroll_to_bottom_max_steps` (12), `behavior.scroll_step_clicks` (6), `timeouts.hover_toolbar_timeout_s` (2.0). |
| `check_environment.py` | Copy-control preflight is tree-only: no pointer move, no click, no clipboard use. |
| `tests/test_capture_safety.py` | Existing fixtures given explicit assistant role markers and identities. |
| `tests/test_hover_copy.py` | New realistic fake-UIA hover scenarios (26 test cases). |
| `reports/V1_1_CORRECTIVE_IMPLEMENTATION_AND_ACCEPTANCE_REPORT.md` | Updated for this correction. |
| `reports/V1_1_1_HOVER_SCOPED_COPY_CORRECTION_REPORT.md` | This report. |

No other file changed. No new dependency was added. The Smart Business Cloud
project was not touched.

## 2. Functions changed

- `scoping.py`: `Node` (+`automation_id`), `Message`, `container_role`,
  `body_text_nodes`, `message_body_text`, `code_block_texts`,
  `collect_messages`, `newest_assistant_message`, `message_visible`,
  `message_copy_control_for`, `smallest_container_with_one_copy`,
  `newest_message_copy`, `resolve_message_scope`, `newest_message_text`,
  `looks_like_page_transcript`, `tree_has_capacity_marker`,
  `allowance_from_tree`, `union_rect`, `_expand`.
- `chromium.py`: `_neutral_point`, `_hover_message`,
  `_scroll_conversation_to_bottom`, `_hover_and_find_copy`,
  `has_message_copy_control`, `_click_copy_control`, `_pointer_over`,
  `_validate_capture_text`, `capture_latest_response`, `is_capacity_blocked`.
  `read_page_text` deleted.
- `freebuff.py`: `allowance`; `is_capacity_blocked` now inherited.
- `engine.py`: `_wait_for_idle` (copy probe gating).
- `winput.py`: `cursor_pos`.
- `uia.py`: `_convert` (AutomationId).

## 3. How the newest assistant message is identified

1. A fresh `uia.node_tree()` is converted to a pure `scoping.Node` tree.
2. A node is a message container only if its control type is a container type
   (`GroupControl`, `PaneControl`, `ListItemControl`, `CustomControl`,
   `DataItemControl`, `RegionControl`).
3. Its **own** accessible name plus `AutomationId` must carry a role marker:
   assistant (`assistant`, `chatgpt said`, `freebuff said`, `model response`,
   `response from`, `answer from`) or user (`you said`, `user message`,
   `from you`, `human message`, `your message`, `user prompt`).
   Markers containing `tool`, `activity`, `thinking`, `working`, `system`,
   `notification`, `typing`, `status`, `code block`, `snippet`, `composer`,
   `editor`, `sidebar`, `toolbar` are classified `other` and never captured.
4. A container must have a non-empty `RuntimeId` (stable identity) and at least
   one non-empty text body node. A nested role marker inside another message is
   ignored.
5. The newest assistant is the assistant message with the largest container
   bottom (tree order breaks exact ties). The lowest text block on the screen is
   never used as a shortcut.

If no container carries an assistant role marker, the result is "no assistant
message was found"; the code does not guess.

## 4. How hover is performed

- The pointer moves first to a neutral point on the window frame, so a toolbar
  left over from an earlier hover cannot be reused.
- The adapter re-reads the tree and re-resolves the newest assistant message.
- The hover point is the centre of the **largest text body node inside that
  message container** — a point on real response text, not a button or the
  message edge.
- The pointer moves to that point with `winput.move` (no click), then waits
  `behavior.hover_delay_s`.
- The UIA cache is invalidated and the tree is rebuilt.

If the message identity changes during this step, the adapter re-resolves the
newest message and hovers that one once; a second change fails closed.

## 5. How the toolbar is detected after hover

The adapter polls a fresh tree until `timeouts.hover_toolbar_timeout_s`:

- the newest assistant message must still have the same identity;
- `message_copy_control_for()` must find a message-level Copy control owned by
  that message.

If the timeout expires, the capture fails with "the message toolbar did not
appear after the hover" and nothing is clicked.

## 6. How the Copy control is tied to the hovered message

Ownership is proven in this order:

1. A **descendant** of the hovered message container with a message-level Copy
   name (`copy message`, `copy response`, `copy answer`, `copy assistant`,
   `copy text`, `copy markdown`, `copy`).
2. Otherwise a **geometrically associated overlay**: its centre is within the
   message container expanded by 8 px horizontally and 48 px below, its centre
   is horizontally inside the message text body, it is not a descendant of any
   other message container, and it does not overlap any other message
   container.

Strict rejections:

- `Copy code`, `Copy table`, `Copy link`, `Copy prompt`, `Copy image`,
  `Copy math`, `Copy block`, `Copy cell`, `Copy snippet`, `Copy file`.
- Any Copy control inside a code block, snippet, math block or table container.
- Two or more message-level Copy controls in the hovered container → ambiguous.
- Two or more geometric candidates → ambiguous.

Before the click the adapter records the message identity, the Copy-control
identity (`RuntimeId` or geometry) and both rectangles, confirms the pointer is
still over the message text, message container or Copy rectangle, rebuilds the
tree and requires the same message identity and the same Copy-control identity.
A click uses the control's Invoke pattern first, then the verified live
rectangle.

## 7. How off-screen messages are handled

`collect_messages()` deliberately keeps messages whose text is outside the
conversation viewport, so the newest assistant can still be found.

If the newest assistant body centre is outside `chat_region()` or the window:

- the adapter scrolls the wheel inside the conversation region only;
- at most `behavior.scroll_to_bottom_max_steps` steps of
  `behavior.scroll_step_clicks`, each followed by a fresh tree and a new
  identification;
- stops as soon as the newest assistant body is visible;
- otherwise the capture fails with "not visible and could not be scrolled into
  view".

## 8. Clipboard integrity

- The user's clipboard is snapshotted before any write.
- A unique probe string is written, so "the Copy control changed the clipboard"
  is provable.
- The clipboard is read only after the Copy activation, and must differ from the
  probe and be non-empty.
- The previous clipboard is restored in a `finally` block when
  `behavior.restore_clipboard` is true.
- `CaptureResult` computes SHA-256 over the exact text; `CaptureResult.ok`
  recomputes and rejects a mismatch.
- Rejected results: page transcript markers or repeated `Copy message` labels,
  our own sent prompt, a user message body from the tree, a code-block-only
  body, too-short text.
- After the copy the tree is rebuilt once more and the newest assistant identity
  must still match. A changed identity fails the capture.

No unattended path calls a whole-page selection. `read_page_text()` no longer
exists. Capacity detection reads UIA text nodes; allowance reads sidebar UIA
labels; `check_environment.py` reads the tree without moving the pointer.

## 9. Tests and results

New file `tests/test_hover_copy.py` uses a mutable fake accessibility tree in
which:

- the newest assistant message has **no** Copy toolbar until hovered;
- hover reveals its message-specific Copy button;
- an older assistant message keeps a visible Copy control;
- the newest response contains a code block with its own `Copy code`;
- a user message with its own Copy button sits **below** the newest assistant;
- a tool-activity container also carries a misleading Copy button;
- the newest assistant can start off-screen and be scrolled into view.

Assertions cover every required point:

1. the intended newest assistant is explicitly hovered;
2. the tree is invalidated and rebuilt after hover;
3. the newly revealed Copy button is selected;
4. the button belongs to the hovered container (`parent.runtime_id == msg-new`);
5. the old message Copy is never selected;
6. `Copy code` is never selected;
7. user and tool messages are never captured;
8. no Ctrl+A/Ctrl+C or page selection occurs (patched to raise; no
   `read_page_text` method exists);
9. missing toolbar → safe failure, nothing clicked, clipboard untouched;
10. ambiguous Copy controls → capture fails and the engine enters
    `HUMAN_INTERVENTION`, nothing sent;
11. the clipboard is restored after a successful copy;
12. identical text in a new turn has a new message identity;
13. off-screen newest message is scrolled into view;
14. both `FreebuffAdapter` and `ChatGptAdapter` run through the shared
    `ChromiumAdapter` implementation;
15. direct tests for `_hover_message`, message-container resolution, toolbar
    refresh, stale-toolbar reset and exact Copy-button ownership (direct child
    and geometric overlay);
16. capacity and allowance are read from UIA nodes without touching the
    clipboard or moving the pointer.

Result:

```
python -m pytest tests -q
144 passed in 4.76s
```

Previous total: 118 passed. Added: 26 test cases.

Focused run:

```
python -m pytest tests/test_hover_copy.py -q
26 passed
```

GUI check was not re-run for this correction; no GUI code changed.

## 10. Remaining assumptions about the real UIA labels

These are **not** proven against the live applications:

1. The real message container exposes an assistant role marker in its
   `Name` or `AutomationId` (`assistant`, `ChatGPT said`, `Freebuff said`,
   `model response`). If it does not, the operator refuses to capture and stops
   for human intervention instead of guessing.
2. Message containers expose a non-empty `RuntimeId` and use one of the
   supported container control types.
3. The message-level Copy control is a descendant of that container, or an
   overlay within 8 px horizontally / 48 px below it.
4. Its accessible name contains "copy" (for example `Copy` or `Copy message`),
   and code-block controls are named `Copy code`.
5. The hover point (largest text body node) reliably triggers the real toolbar
   within `hover_toolbar_timeout_s`.

If any assumption is false, the safe outcome is `HUMAN_INTERVENTION` with a
clear reason; no wrong message is sent.

## 11. Exact live UI verification status

**NOT VERIFIED LIVE.**

No ChatGPT message, no Freebuff message, no prompt, no account setting and no
Wallet action was used. No live window was hovered or clicked during this
correction. All tests above use a fake accessibility tree and a fake clipboard.

The acceptance of the real hover → toolbar → Copy chain remains a supervised
manual check:

- open Freebuff and a ChatGPT conversation;
- run `python main.py --demo` for the interface only;
- with a supervisor present, run the capture path read-only and confirm the
  toolbar appears for the hovered message and that its Copy button is the one
  clicked;
- run `python check_environment.py` to confirm the tree exposes role markers and
  message identities.

Until that check passes, the correct verdict for this component remains
**PARTIALLY READY — LIVE HOVER/COPY BEHAVIOUR UNVERIFIED**.
