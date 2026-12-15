# AI Development Operator — V1.1.2 Delivery and Capture Integrity Report

Date: 2026-12-15
Scope: targeted correction of P0-1, P0-2, P1-1, P1-2, P1-3.
No GUI redesign. The hover-scoped copy architecture is unchanged.
No real message was sent. No operator cycle was started.

---

## 1. Exact changed files

| File | Change |
|---|---|
| `devoperator/adapters/base.py` | `SendResult` gains `send_attempted`, `enter_attempted`, `receipt_verified`, `outcome`; closed outcome set `NOT_SENT` / `VERIFIED_SENT` / `UNCERTAIN_AFTER_SUBMISSION`; `CaptureResult` gains `completeness` and `accessible_char_count`. |
| `devoperator/adapters/chromium.py` | New pre-Enter preparation (`_composer_edit_node`, `_focus_and_verify`, `_composer_focus`, `_prepare_composer`), one-shot submit boundary in `send_message`, `_receipt_within`, uncertain-payload guard (`_uncertain_sends`, `clear_uncertain_sends`), capture completeness validation. |
| `devoperator/adapters/scoping.py` | `message_primary_text()` and `capture_completeness_problem()`; comparison tokens keep every character and only drop Markdown fence lines. |
| `devoperator/adapters/chatgpt.py` | Think is proven from the accessibility tree (`_node_selected_state`, `_think_control`, `_think_selected_state`, `_think_menu_selected`, `_activate_node`); pixel fallback removed. Continuation verification (`_continuation_context_present`, one-click guard, new-conversation URL check, `continuation_was_attempted`). |
| `devoperator/engine.py` | `_deliver` classifies from `SendResult.outcome` (a result with Enter attempted can never be `failed_before_send`); capacity path refuses a blind New Chat fallback after a clicked continuation; `resolve_transfer` clears the adapter uncertain guard. |
| `devoperator/config.py` | `timeouts.composer_focus_timeout_s`, `timeouts.think_verify_timeout_s`, `behavior.verify_capture_completeness`, `behavior.require_composer_focus`, `behavior.verify_continuation_context`. |
| `config/operator_config.json` | The same five keys. |
| `tests/test_hover_copy.py` | Fake page can expose a different copied fragment; new completeness tests. |
| `tests/test_v1_1_2_integrity.py` | New file: send boundary, engine semantics, Think, continuation, outcome contract. |

No other file changed. `check_environment.py`, the GUI, storage schema, and the state machine are untouched.

---

## 2. Root causes

**P0-1.** `ChromiumAdapter.send_message` had one loop around the whole transfer:
`focus → paste → Enter → wait for receipt`. Every iteration ended with
`continue`, so a receipt timeout re-entered the loop and pressed Enter again
with the same payload. `SendResult.ok=False` was also used for two different
meanings: "nothing was sent" and "sent, but no receipt was found". The engine
then wrote `failed_before_send` for both, which could tell the user "NOT sent"
for a message that was already in the conversation.

**P0-2.** The capture check compared the copied text with the prompt, user
messages and code blocks, then hashed it. A SHA-256 match proves internal
consistency only. A half-copy of a real message also matched, so a truncated
response could be forwarded.

**P1-1.** `activate_think` accepted a pixel difference between two screenshots
as proof. A menu opening, a hover style or a spinner produced the same
difference. Think could be treated as active while it was not.

**P1-2.** `start_special_continuation` accepted "a window exists and a composer
is focusable". Continuity of the summary was never checked, and a repeated call
could click the control again.

**P1-3.** The composer was addressed by a fixed screen point
(`composer_point()`), and `Ctrl+A` ran right after that click. If the click
missed the composer, the selection happened on the page body.

---

## 3. New send outcome semantics

`SendResult.outcome` is authoritative. It is one of three values:

| Outcome | Meaning |
|---|---|
| `not_sent` | Proven that nothing was submitted. Every safe retry failed before Enter. |
| `verified_sent` | Enter was pressed and the receipt was found in the destination conversation. |
| `uncertain_after_submission` | Enter may have been accepted. No receipt was proven. |

`__post_init__` fills the outcome when a caller does not set it:

- `ok and verified` → `verified_sent`;
- `enter_attempted` or `send_attempted` or `ok` → `uncertain_after_submission`;
- otherwise → `not_sent`.

`ok=False` alone is never a statement about delivery. Two convenience
properties exist: `uncertain` and `definitely_not_sent`.

Engine classification in `_deliver`:

- `outcome == not_sent` → row status `failed_before_send`, message "NOT sent";
- any other outcome, or an adapter exception → row status `sent_unconfirmed`,
  message "may not have reached", intervention requires human review.

The transfer note records the outcome, for example
`Enter was pressed but no receipt appeared [uncertain_after_submission]`.

---

## 4. Proof that a receipt timeout cannot trigger a second Enter

`send_message` has two phases and only one loop.

Phase A (reversible, bounded by `timeouts.send_retries`):
window check → composer edit node → focus proof → `Ctrl+A`/Delete inside that
node → clipboard write → paste → composer text confirmation. Every failure here
returns to the top of the loop. Nothing has been submitted.

Phase B (irreversible, no loop): `winput.press_enter` is called exactly once.
After that call the code only waits with `_receipt_within` (a read-only poll of
`receipt_present`) and returns.

- Receipt found → `verified_sent`.
- Receipt not found → `uncertain_after_submission`, with the reason
  "Enter was pressed but the message was not found in the <app> conversation
  within N seconds".
- `press_enter` raised → `uncertain_after_submission` with "Enter may have been
  accepted, then the input call failed".
- `receipt_present` raised → `uncertain_after_submission`.

There is no `continue`, `for` or `while` after the Enter call that can reach
`_prepare_composer` or `press_enter` again.

Second layer: an unresolved payload is remembered by SHA-256 in
`_uncertain_sends()`. A later `send_message()` call with the same text returns
`uncertain_after_submission` and "an earlier submission of this exact message is
unconfirmed" without pasting or pressing Enter. The set is cleared only by
`clear_uncertain_sends()`, which `OperatorEngine.resolve_transfer` calls after a
human resolves the transfer.

Third layer: the existing durable row stays `sent_unconfirmed` and
`_deliver` refuses every later send while any unresolved row exists.

Tests: `test_receipt_never_found_is_uncertain_and_never_resends` asserts one
Enter and one paste for two adapter calls; the engine tests assert one call and
one durable row.

---

## 5. Capture completeness validation

New in `scoping.py`:

- `message_primary_text(container)` returns the message body without text nodes
  that are nested code-block copies (a code block is normally exposed twice).
- `capture_completeness_problem(copied, accessible)` returns `""` only when the
  copy is provably the whole message:
  1. the copied text must not be empty;
  2. the accessible body must not be empty — otherwise the answer is
     "the message body is not exposed in the accessibility tree, so the
     completeness of the copied text cannot be proven" and the capture fails;
  3. tokens are compared, not characters: ```` ``` ```` fence lines are dropped
     and leading/trailing Markdown markers are trimmed **for comparison only**;
  4. the first token must match → otherwise "does not start at the beginning
     of the message";
  5. the last token must match → otherwise "stops before the end of the
     message";
  6. a token walk allows extra accessible tokens only when the copied text
     already contains them (code blocks repeated by UIA, toolbar text).

The captured string is stored byte-for-byte; `sha256` is still computed from
that exact string. Persian and English characters are never normalised.

`capture_latest_response` now sets `completeness="proven"` and
`accessible_char_count` only after this check passes. A rejected capture
returns no text, so the engine cannot send it. The check is in
`_validate_capture_text`, after the prompt, user-message and code-block checks.

Fail-closed rule: when the accessible body cannot be read, the capture is
refused. That is a deliberate trade: a message that UIA cannot describe cannot
be proven complete.

Tests (both adapters):
`test_complete_response_is_accepted_by_the_completeness_check`,
`test_a_fragment_of_the_response_is_rejected` (first part, last part, truncated
last line), `test_completeness_rejects_a_truncated_final_paragraph_directly`,
`test_completeness_rejects_a_missing_first_half_directly`,
`test_completeness_rejects_a_truncated_tail_directly`,
`test_completeness_accepts_markdown_and_a_duplicated_code_body`,
`test_completeness_fails_closed_without_accessible_text`,
`test_completeness_keeps_persian_and_english_text_exactly`,
`test_mixed_persian_english_response_is_preserved_exactly`,
`test_code_block_result_is_rejected` (existing),
`test_identical_text_in_a_new_turn_has_a_new_identity` (existing: identical
text in a new message identity is still allowed).

---

## 6. Think verification

`activate_think` now works in this order:

1. Read the Think control's own state: `ToggleState` (1 = on, 0 = off,
   2 = indeterminate is *not* a selected signal), then
   `SelectionItemPattern.IsSelected`, then
   `LegacyIAccessiblePattern.State & STATE_SYSTEM_SELECTED`, then an explicit
   selected word in the accessible name.
2. If it already reports selected, return True without a click.
3. Activate the control through its Invoke pattern (screen click only as a
   fallback) and refresh the tree.
4. For `timeouts.think_verify_timeout_s`, accept only a positive selected state
   or a positively selected Think mode inside an open Think menu.
5. Otherwise press Escape to close a menu, log "Think could not be verified; no
   pixel change is accepted as proof", and return False.

The engine still refuses to send the preserved Freebuff report when
`activate_think()` is False, and it now also refuses the blind New Chat
fallback (see section 7).

Tests: `test_think_already_selected_is_verified_without_a_click`,
`test_think_unselected_is_clicked_and_verified`,
`test_think_menu_opened_without_a_selected_mode_fails`,
`test_think_menu_with_a_selected_mode_is_verified`,
`test_think_without_a_toggle_state_fails_closed`,
`test_ambiguous_think_state_fails_closed`,
`test_think_verification_timeout_fails_closed`,
`test_think_failure_blocks_the_capacity_send` (existing),
`test_engine_never_sends_after_a_failed_think_verification`.

---

## 7. Continuation verification and its limits

`start_special_continuation` clicks the special control at most once per adapter
instance (`_continuation_clicks`). A second call returns False without a click.

A continuation is accepted only when all of these are true:

1. the URL still matches the configured ChatGPT marker and contains `/c/`;
2. the URL differs from the URL before the click;
3. the composer has a readable edit control;
4. if `behavior.verify_continuation_context` is true, an accessible text node
   contains one of the summary markers ("automatic summary", "here is a
   summary", "continued from", "previous conversation", ...) outside the
   composer.

What can be verified through UI Automation: the conversation URL, the presence
of a composer edit control, and any summary text the page exposes as an
accessible name.

What cannot be verified: whether the summary is *complete*, whether it matches
the original conversation, whether the model actually received it, and any
summary rendered only inside a canvas or an image. The check proves visible
evidence, not semantic continuity.

If continuity is not proven the adapter returns False. The engine then checks
`continuation_was_attempted()`:

- attempted → `_fail_human`, the report stays in the durable row, nothing is
  sent, and no second chat is created;
- not attempted (the control was not found) → the ordinary New Chat fallback
  runs only when `behavior.allow_new_chat_fallback` is true, and it still needs
  a verified Think state before any send.

The copied Freebuff report lives in the transfer row and in
`last_capture_preview`; no path deletes it.

Tests: `test_continuation_with_summary_evidence_is_verified`,
`test_continuation_without_summary_evidence_fails`,
`test_continuation_is_never_clicked_twice`,
`test_continuation_requires_a_new_conversation_url`,
`test_engine_stops_when_the_continuation_context_is_unverified`,
`test_capacity_uses_the_special_continuation_first` (existing),
`test_capacity_falls_back_to_new_chat_when_continuation_fails` (existing).

---

## 8. Composer focus verification

Before any `Ctrl+A`, `_prepare_composer` runs `_composer_focus`:

1. read the tree and take the largest `EditControl`/`DocumentControl` whose
   centre is inside the composer region (not `composer_point()`);
2. require a usable rectangle (at least 40 × 10 px);
3. call the control's own `SetFocus`;
4. read `HasKeyboardFocus` (UIA property 30001 as the fallback).

- True → focus proven. `Ctrl+A`/Delete and the paste follow.
- False → retry until `timeouts.composer_focus_timeout_s`, then fail with
  "the message composer did not take the keyboard focus". No selection runs.
- Unreadable → the composer edit node is still used, but the paste must then
  produce the intended text in the composer (`composer_text()`), otherwise the
  send stops. A pixel difference is accepted only in that proven-focus case and
  only as a weak confirmation of the paste; it never replaces the receipt check.

A screen click is only used to place the caret inside the node's own verified
rectangle, and only after `SetFocus` was tried. A click never counts as proof of
ownership. If the text does not land in the composer, nothing is submitted.

This is shared code, so it applies to Freebuff and ChatGPT.
Tests: `test_composer_focus_failure_never_presses_enter`,
`test_select_all_never_runs_without_composer_focus`,
`test_both_apps_require_a_verified_composer_before_select_all`.

---

## 9. Regression tests and exact results

New file `tests/test_v1_1_2_integrity.py` (30 cases): send preparation,
composer focus, single Enter, delayed receipt, missing receipt, Enter
exception, repeated call, new payload, cleared guard, engine outcome
classification, unresolved row, pre-Enter failure wording, both adapters, Think
(7), continuation (4), engine continuation/Think stops, outcome defaults.

`tests/test_hover_copy.py` gains 12 cases (completeness and mixed-language
preservation) and a `new_copy_text` fixture hook; the file now holds 42 cases.

Final acceptance run, in this order, on 2026-12-15:

| Check | Command | Result |
|---|---|---|
| Full test suite | `python -m pytest tests -q` | **190 passed in 8.11 s** |
| Byte-compile | `python -m compileall -q devoperator check_environment.py main.py` | **exit 0** |
| Ruff (project) | `python -m ruff check . --statistics` | **283 findings**, all pre-existing style classes (UP045 101, BLE001 78, S110 25, I001 19, ...). No project Ruff configuration exists, so the user-level ruleset applies. |
| Ruff (errors only, changed files) | `python -m ruff check <changed files> --select F,E9` | **All checks passed** |
| GUI demo self-test | `OPERATOR_SELFTEST=1 QT_QPA_PLATFORM=offscreen python main.py --demo` | **exit 0** |

The only new Ruff findings introduced by this patch were two unused imports;
both were removed. The remaining findings are the project's existing style
(quoted `Optional[...]` annotations, defensive `except Exception`), not
defects.

Focused runs during the work: `tests/test_v1_1_2_integrity.py` +
`tests/test_hover_copy.py` = 72 passed. The full suite was run once at the end.

Not run, by instruction: no live send, no live hover, no operator cycle, no
autonomous run, no changes to the real `data/operator_state.db`.

---

## 10. Remaining live UI verification requirements

Everything below uses fake UI Automation controls and fake input primitives.
None of it has been proven against the real applications.

1. **Composer accessibility.** Does Freebuff/Chromium expose the composer as an
   `EditControl` (or `DocumentControl`) with `HasKeyboardFocus`? If not, the
   focus proof degrades to "the pasted text must appear in the composer", and
   `composer_text()` must return a readable value.
2. **Receipt timeout.** Confirm `timeouts.verify_timeout_s` (20 s) is long
   enough for the real send round trip, otherwise verified sends will be
   reported as uncertain.
3. **Accessible message body.** Confirm the newest assistant message exposes its
   full text as accessible names. If a paragraph, table or list is missing, the
   completeness check will refuse the capture (fail closed).
4. **Code blocks.** Confirm the body text includes the code, or that
   `message_primary_text` still sees the whole answer.
5. **Think.** Confirm the real Think control exposes `ToggleState` or
   `IsSelected`, and that the menu option names match `THINK_LABELS`.
6. **Continuation summary.** Confirm the summary text is exposed as an
   accessible name. If it is not, the continuation will always be rejected and
   the engine will stop for a human.
7. **Uncertain-payload guard.** Check that the adapter is a long-lived object:
   the in-memory guard only lasts while the adapter instance lives. The durable
   database row is the permanent record.

A supervised read-only check can start with `python check_environment.py`, then
one manual capture on a disposable conversation, then one manual send with a
supervisor watching.

---

## 11. Verdict

**PARTIALLY READY — SPECIFIC SAFETY GAPS REMAIN.**

The P0 defects are corrected in code and covered by regression tests: a receipt
timeout can no longer press Enter a second time, and an uncertain send can no
longer be reported as "NOT SENT". Capture completeness, Think state and
composer focus are now proven from the accessibility tree, with an explicit
fail-closed path.

The gaps are live-UI facts, not logic: the real accessible names for the
composer, the message body, Think and the continuation summary are unverified,
and no live window was hovered, clicked or typed into. This build is not
production ready and not autonomous ready. It is ready for a supervised
real-world test with a human watching, starting from the read-only preflight.
