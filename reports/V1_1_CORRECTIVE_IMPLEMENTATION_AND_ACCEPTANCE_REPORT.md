# AI Development Operator — v1.1 Corrective Implementation and Acceptance Report

Date: 2026-12-15
Scope: corrective implementation after the read-only audit
(`reports/COMPREHENSIVE_TECHNICAL_HANDOFF_FOR_CHATGPT.md`).

This report states what changed, what was tested, and what was **not** verified.
No live Freebuff→ChatGPT or ChatGPT→Freebuff message was sent during this work.

> **Correction (2026-12-14):** the capture path was revised to the deliberate
> hover-scoped procedure required by the follow-up mission. See
> `reports/V1_1_1_HOVER_SCOPED_COPY_CORRECTION_REPORT.md`. The whole-page
> diagnostic `read_page_text()` was **removed**; capacity and allowance are now
> read from UIA nodes only. The test total is now 144.

---

## 1. Defect register and status

Defect IDs follow the audit's severity scheme.
Status values: **CLOSED** (code + regression test), **MITIGATED**, **OPEN**.

| ID | Defect | Severity | Status |
|----|--------|----------|--------|
| D-P0-1 | Whole-page Ctrl+A capture and 4000-char page-tail send | P0 | CLOSED |
| D-P0-2 | Any "copy" button accepted (Copy code, Copy table…) | P0 | CLOSED |
| D-P0-3 | Unknown button state treated as ready/send | P0 | CLOSED |
| D-P0-4 | No proof the capture is the newest turn | P0 | CLOSED |
| D-P1-1 | Chrome window could be taken for Freebuff | P1 | CLOSED |
| D-P1-2 | A bare `chatgpt.com` URL accepted as a conversation | P1 | CLOSED |
| D-P1-3 | `pending/sending/sent_unconfirmed` transfer blocked a direction forever | P1 | CLOSED |
| D-P1-4 | Capacity path sent before creating the transfer record | P1 | CLOSED |
| D-P1-5 | Continuation could be cancelled / double shortcut pressed | P1 | CLOSED |
| D-P1-6 | Final report request sent at/after the 20:30 stop | P1 | CLOSED |
| D-P1-7 | `resume()` cleared intervention while the worker was dead | P1 | CLOSED |
| D-P2-1 | Clipboard never restored; `restore_clipboard` ignored | P2 | CLOSED |
| D-P2-2 | Receipt check could match the composer | P2 | CLOSED |
| D-P2-3 | Start at 23:50 planned a 20 h 40 min session | P2 | CLOSED |
| D-P2-4 | Storage could close while the worker still wrote | P2 | CLOSED |
| D-P2-5 | Full UIA tree walk every second | P2 | MITIGATED |
| D-P3-1 | Unprofessional single-column GUI | P3 | CLOSED |

---

## 2. D-P0-1 — whole-page capture removed

- File: `devoperator/engine.py`, function `_capture`.
- Root cause: `_capture` fell back to `adapter.read_page_text()` plus
  `extract_last_response()`, and to `page[-4000:]` when no anchor existed.
- Correction: `_capture` now calls only `adapter.capture_latest_response()`.
  The page-tail branch and the `partial` result are gone.
- Follow-up correction: `read_page_text()` was **deleted** from the adapter
  contract and from both applications. Capacity detection reads UIA text nodes,
  Freebuff allowance reads sidebar UIA labels, and the environment preflight
  reads the tree without moving the pointer or the clipboard.
- Regression test: `tests/test_capture_safety.py::test_engine_refuses_a_failed_capture`,
  `test_capture_result_rejects_partial_text`, `test_capture_failure_in_the_cycle_sends_nothing`.
- Command: `python -m pytest tests/test_capture_safety.py -q` → pass.

## 3. D-P0-2 — message-scoped copy control

- Files: `devoperator/adapters/scoping.py` (new), `devoperator/adapters/chromium.py`
  (new), `devoperator/adapters/chatgpt.py`, `devoperator/adapters/freebuff.py`,
  `devoperator/uia.py` (`node_tree`).
- Root cause: the old code collected every button whose name contained "copy" and
  clicked the lowest-left one.
- Correction:
  - The accessibility tree is converted to a pure `Node` tree.
  - `is_message_copy_control()` rejects `Copy code/table/link/prompt/image/math`
    and any copy control inside a code or table container.
  - `smallest_container_with_one_copy()` proves the control belongs to exactly
    one message container; that container supplies the message identity.
  - Follow-up correction: the newest **assistant** message is identified by its
    role marker (`Name` / `AutomationId`) and stable `RuntimeId`, never by the
    lowest text block. The adapter moves the pointer to a neutral point, then
    hovers the largest text body node of that exact message, waits for its own
    toolbar, rebuilds the tree, and clicks only the Copy control owned by that
    message (direct child or geometrically bound overlay).
  - If the toolbar does not appear, the message changes, the pointer leaves the
    message, or the ownership is ambiguous, the capture fails and the engine
    enters `HUMAN_INTERVENTION` without sending.
- Regression test: `tests/test_capture_safety.py` (copy code, table, link, prompt,
  off-window controls, container identity, no control → refusal) and
  `tests/test_hover_copy.py` (hover reveals the message toolbar; old user/tool/
  code Copy controls are never selected; off-screen scroll; ambiguity; clipboard
  restore; both adapters).
- Command: `python -m pytest tests/test_capture_safety.py tests/test_hover_copy.py -q`
  → pass.

## 4. D-P0-3 — positive completion detection

- Files: `devoperator/adapters/base.py` (`ButtonState`), `chromium.py`
  (`button_state`), `engine.py` (`_wait_for_idle`).
- Root cause: `button_state()` returned `"send"` when nothing matched.
- Correction: closed set `generating / ready / unknown`. `unknown` is never ready.
  Completion needs four signals: named ready control, stable transcript over N
  checks, a message Copy control on the newest message, and two consecutive
  agreeing rounds. An unknown state that persists beyond
  `timeouts.unknown_state_limit_s` (default 90 s) stops with
  `HUMAN_INTERVENTION`.
- Regression test: `tests/test_completion_states.py` (unknown, generating,
  ready without copy control, contradictory signals, normalisation).
- Command: `python -m pytest tests/test_completion_states.py -q` → pass.

## 5. D-P0-4 — newest turn and freshness

- Files: `devoperator/adapters/base.py` (`CaptureResult`), `engine.py`
  (`_accept_capture`), `devoperator/adapters/scoping.py` (`message_identity`).
- Correction: every capture carries `source_app`, `message_identity`,
  `capture_method`, `source_element_description`, `captured_at`, `sha256`,
  `is_partial`, `verified`. `CaptureResult.ok` requires a verified, complete,
  non-empty capture with an allowed method and a matching hash. The engine also
  rejects a capture whose message identity equals the previous capture for that
  app. Identical text in a *new* container is accepted, because the identity
  differs.
- Regression test: `test_engine_rejects_a_stale_capture_of_the_same_message`,
  `test_engine_allows_identical_text_in_a_new_turn`,
  `test_engine_refuses_our_own_prompt_as_the_answer`.
- Command: `python -m pytest tests/test_capture_safety.py -q` → pass.

## 6. P1 corrections

### D-P1-1 — strict Freebuff identity
`freebuff.py::detect` now requires `window.process == ui.freebuff_process`. The
Chrome-class fallback is removed. A wrong-process window returns `found=False`
with an explicit reason.

### D-P1-2 — explicit ChatGPT conversation state
`chatgpt.py::detect` requires `/c/` in the URL. A new-conversation state is only
accepted after `expect_new_conversation(True)`, and the composer must exist
(`composer_ready`).

### D-P1-3 — transfer journal and recovery
`storage.py` adds `get_unresolved_transfers`, `get_transfer_details`,
`resolve_transfer_as_delivered`, `resolve_transfer_as_not_delivered`. Every
resolution writes an `events` row. Statuses: `prepared`, `sending`,
`sent_unconfirmed`, `verified`, `failed_before_send`,
`abandoned_after_human_review`. The GUI shows an intervention panel with source,
destination, time, characters, hash prefix and status, plus three
human-authorized actions. Nothing is resent automatically.
Tests: `tests/test_transfer_recovery.py`.

### D-P1-4 — capacity uses the guarded path
`engine.py::_handle_capacity` now calls `_deliver`, which writes the durable row
before the UI send. The old direct `send_message` + late row is gone.
Tests: `tests/test_engine_transfers.py::test_capacity_delivery_creates_a_transfer_row`,
`test_capacity_respects_an_unresolved_transfer`.

### D-P1-5 — continuation
`chatgpt.py::start_special_continuation` performs one deliberate click, waits,
and verifies the composer. `open_new_chat` uses the UIA "New chat" control only;
`Ctrl+Shift+O` is no longer pressed. Think activation failure blocks the send.

### D-P1-6 — deadline
`schedule.soft_report_time` = 20:00 asks ChatGPT once for a short final report
through the guarded path and saves it under `reports/`. `_deliver` refuses every
send when `deadline_reached()`. `_deadline_stop` sends nothing and records
"final report is incomplete" when needed.
Tests: `tests/test_deadline_checkpoint.py`.

### D-P1-7 — resume lifecycle
`resume()` refuses while an unresolved transfer exists. A live worker resumes;
a dead worker is restarted from a validated state, but not past the deadline and
not with a closed database.
Tests: `tests/test_transfer_recovery.py`.

## 7. P2 corrections

- Clipboard: `clipboard.snapshot()/restore()`; every capture, diagnostic read and
  send restores the previous clipboard when `behavior.restore_clipboard` is true.
- Receipt: `scoping.receipt_outside_composer` requires the text in the conversation
  region and rejects text that is still in the composer.
- Schedule: `Timekeeper.start_session()` raises `OutsideOperatingWindow` outside
  `00:00–20:30`; the planned stop is always the same day.
- Shutdown: signal → join with timeout → close storage only after termination.
  A worker that will not stop keeps storage open.
- UIA performance: `uia.node_tree()` caches the converted tree for 0.4 s and is
  invalidated before every capture/receipt check. Polling is still bounded by
  `poll_interval_s`. No profiling was done; this is a mitigation, not a proven
  speed-up.

## 8. P3 GUI

See `reports/V1_1_GUI_REDESIGN_NOTES.md`. The window is now a three-zone control
room with a header, a six-step cycle view, a message inspector, a transfer
history, an intervention panel and an event strip. Persian RTL and English are
both supported.

---

## 9. Regression test results

Commands run (all from the project folder):

```
python -m pytest tests -q
```

Final result after the hover-scoped correction: **144 passed** (4.8 s),
including the original 53 tests (adapted only where the public API changed on
purpose) and 26 new hover-copy tests.

Focused runs used during development:

```
python -m pytest tests/test_capture_safety.py -q
python -m pytest tests/test_completion_states.py -q
python -m pytest tests/test_transfer_recovery.py -q
python -m pytest tests/test_deadline_checkpoint.py -q
python -m pytest tests/test_gui_demo.py -q
```

GUI check: `OPERATOR_SELFTEST=1 python main.py --demo` opened the window and
closed it itself (exit code 0). The demo window was rendered offscreen at
1180×820 and 1360×900 in Persian and English; see section 11 for the limit of
that check.

## 10. Database migration

- `storage.py` migrates the database to schema version 2.
- Missing columns are added with `ALTER TABLE`; existing rows are preserved.
- A copy of the database is written to the same folder as the database before a
  migration (`operator_state_backup_<tag>_<stamp>.db`).
- The operational database `data/operator_state.db` was **not** modified during
  this mission: the migration was exercised on a copy. The backup happens on the
  first real launch.
- Reversibility: the added columns are additive; dropping them is possible but
  not automated. Old transfer evidence is never deleted.

## 11. What was NOT verified

- No live Freebuff or ChatGPT UI was read or controlled. The real accessibility
  labels for the assistant role marker, message container identity, "Copy
  message" toolbar, the Stop/Send controls, the continuation control, the New
  Chat control and the Think toggle are **assumed** from the audit and are not
  proven against the current live UI. If a label differs, the operator stops in
  `HUMAN_INTERVENTION` instead of sending, which is the intended safe behaviour.
- The hover → message toolbar → Copy sequence was verified only against a fake
  UIA tree. Live hover behaviour is unverified.
- Special continuation on the real ChatGPT UI was not tested.
- No real message transfer was performed; exactly-once delivery is not claimed.
  The guarantee is at-least-once with explicit uncertainty and human resolution.
- The GUI was rendered offscreen only. The renderer has no fonts in this
  environment, so glyphs appeared as boxes; layout, spacing, RTL mirroring and
  control visibility were checked, but not real text rendering or DPI scaling.
- UIA performance was not profiled.
- No packaged EXE was made. The Python launcher is the delivery.

## 12. P0 closure statement

| P0 defect | Closed? | Evidence |
|-----------|---------|----------|
| Whole-page / page-tail capture | Yes | code path removed; capture tests |
| Any copy button accepted | Yes | scoping tests |
| Unknown state treated as ready | Yes | completion tests |
| Newest-turn identity not proven | Yes | identity/freshness tests |

## 13. Unresolved P1 items

None are open in code. The following P1 behaviours remain **unverified on the
live UI** and must be confirmed during supervised testing:

1. The real ChatGPT "Copy message" accessible name and container relationship.
2. The real Freebuff message toolbar appearing on hover.
3. The real ChatGPT special-continuation control label.
4. The real Think toggle exposing a selected state.
5. Whether ChatGPT still accepts a paste-and-Enter send when the composer is a
   contenteditable region without a UIA value (visual fallback is used).

## 14. Verdict

**PARTIALLY READY — SPECIFIC P1 DEFECTS REMAIN.**

All four P0 defects are closed in code and covered by regression tests. The
hover-scoped capture correction is implemented and covered by 26 new tests. All
P1 corrections are implemented and tested with fakes. The remaining P1 work is
live verification of the accessibility labels and the real hover toolbar, as
listed in section 13, plus the P2 UIA performance item. Do not start an
unsupervised session, and do not claim autonomous operation. The first real
cycle must be supervised by the user.
