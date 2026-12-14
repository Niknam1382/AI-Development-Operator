# AI Development Operator — Comprehensive Technical Handoff for Independent Review

Audit type: read-only forensic engineering review
Audit date: 2026-12-14
Auditor: Freebuff (Buff), independent of the build session
Project under audit: `C:\Users\nik0228\Desktop\AI-Development-Operator`
Version: `devoperator.__version__ = "1.0.0"`
Actions taken during the audit: file listing, source reading, `pytest --collect-only`, `grep`, one read-only SQLite `COUNT(*)` query, inspection of one existing GUI screenshot. No message was sent to Freebuff or ChatGPT, no operator run was started, no clipboard transfer between the two applications was made, no code was changed, no file was created except this report.

---

## 1. Executive Summary

The application is a real, complete, working-shaped PyQt6 desktop program. It has 3,449 lines of Python, 17 modules, 6 test files, 53 collected tests, a SQLite store, three log files and two adapters for the two target applications. The architecture is sane: one engine thread, one explicit state machine, one adapter per application, relative window geometry instead of absolute screen coordinates, and a human-intervention state for every uncertain step.

It is **not** yet a trustworthy autonomous operator. The core product promise — "capture only the newest completed assistant response, exactly, and never send anything else" — is **not enforced by the code**. Three independent code paths can send the wrong text or a partial text:

1. When the application's own Copy control does not answer, the engine copies the **whole page** with `Ctrl+A`/`Ctrl+C` and extracts by string anchor (`engine.py:386-427`). On the first cycle, with no anchor, it sends the **last 4000 characters of the page** to ChatGPT and marks it "partial" only in a database note.
2. The ChatGPT adapter's Copy lookup matches **any** button whose name contains "copy", including "Copy code" and "Copy table" inside a message, and then picks the lowest-left one (`chatgpt.py:138-163`). A single code block can be forwarded as if it were the full ChatGPT instruction.
3. ChatGPT completion is inferred from three quiet screenshots, and the button-state function returns `"send"` whenever the stop control is absent (`chatgpt.py:117-136`). A still-rendering answer can be declared finished within seconds, captured, and forwarded to Freebuff.

In addition, the duplicate-send guard is one-way: a single `sending` or `sent_unconfirmed` row blocks that direction **for the rest of the project’s life**, because `resume()` never resolves the row (`engine.py:556-567`, `engine.py:202-212`).

The unit tests are honest but narrow: they use fake adapters that have no `copy_latest_response` method at all, so the **primary capture path is never exercised by any test**, and no test checks that a wrong-but-non-empty capture is rejected.

Verdict: **NOT READY — ARCHITECTURAL OR SAFETY DEFECTS.** The machine is not in danger; the account, the Wallet, the subscription and Smart Business are not touched. The defect class is message integrity and recovery, which is exactly what the product is for.

---

## 2. Verified Project Location and Version

| Item | Value |
| --- | --- |
| Absolute path | `C:\Users\nik0228\Desktop\AI-Development-Operator` |
| Python package | `devoperator` (renamed from `operator` to avoid the stdlib clash) |
| Version string | `1.0.0` (`devoperator/__init__.py:2`) |
| Python | 3.12.0 (`%LOCALAPPDATA%\Programs\Python\Python312\python.exe`) |
| GUI toolkit | PyQt6 6.11.0 |
| Automation | uiautomation 2.0.29, comtypes 1.4.13, pyperclip 1.11.0, pillow 11.3.0 |
| Unused dependency | psutil 7.2.2 is pinned in `requirements.txt` but **never imported** |
| Packaging | none (no `.spec`, no PyInstaller config, no installer) |
| Git | the folder is not a git repository; nothing is committed |

The project is self-contained. All paths are derived from `devoperator/paths.py:8` (`APP_DIR = Path(__file__).resolve().parent.parent`).

---

## 3. Current Product Objective (as implemented)

A visible PyQt6 window that moves text between Freebuff Desktop (executor) and ChatGPT in Chrome (project manager):

`wait Freebuff → copy newest Freebuff answer → paste into ChatGPT → wait → copy newest ChatGPT answer → paste into Freebuff → repeat`

with a wall-clock schedule, a SQLite journal, a duplicate guard, a supervised default, an emergency stop, a manual start only, and no execution of anything that arrives inside the messages. That intent is visible throughout the code; the deficits are in *proof* of capture correctness, not in intent.

---

## 4. Full Source Tree

```
AI-Development-Operator/
├─ main.py                          73   entry point, dependency check, DPI, GUI wiring
├─ run_operator.bat                      launcher (checks python, packages, folders)
├─ check_environment.py             33   read-only detector + allowance printout
├─ requirements.txt                      pinned, includes unused psutil
├─ README_FA.md                          Persian user guide + English summary
├─ config/operator_config.json           live config (mirrors config.DEFAULTS)
├─ data/operator_state.db                SQLite, 49 KB
├─ logs/operator.log, transfers.log, errors.log
├─ reports/BUILD_AND_TEST_REPORT.md      build claims
├─ reports/KNOWN_LIMITATIONS.md          10 documented limits
├─ devoperator/
│  ├─ __init__.py                    2
│  ├─ paths.py                      21   APP_DIR, LOG_DIR, DATA_DIR, REPORT_DIR, CONFIG
│  ├─ config.py                    107   DEFAULTS, load/save, get/set dotted keys
│  ├─ logging_setup.py              69   3 rotating logs + RedactingFilter
│  ├─ storage.py                   228   SQLite: sessions/cycles/transfers/events/allowance
│  ├─ statemachine.py              125   17 states, ALLOWED map, transition/force
│  ├─ timekeeper.py                 56   start/stop, planned stop, deadline
│  ├─ clipboard.py                  57   exact read/write/verify, with_restore
│  ├─ winput.py                    282   Win32 window enum, DPI, click/keys/wheel
│  ├─ uia.py                       130   control tree walk, find/first/click/SetValue
│  ├─ vision.py                     91   grab, diff, stability, send/stop glyph
│  ├─ textutil.py                  164   extraction, capacity, allowance, receipt
│  ├─ engine.py                    684   cycle loop, wait, capture, deliver, capacity
│  ├─ adapters/base.py              70   AppDetection, SendResult, BaseAdapter
│  ├─ adapters/freebuff.py         228   Freebuff Desktop adapter
│  ├─ adapters/chatgpt.py          283   Chrome/ChatGPT adapter
│  └─ ui/main_window.py            257   the whole GUI
└─ tests/
   ├─ test_state_machine.py         69   8 tests
   ├─ test_message_integrity.py     44   9 tests (one parametrized ×5)
   ├─ test_completion_detection.py  57   7 tests
   ├─ test_engine_transfers.py     142   8 tests
   ├─ test_text_extraction.py       88   8 tests
   └─ test_time_and_safety.py       88   10 tests (one parametrized ×4)
```

Test count confirmed by `python -m pytest tests -q --collect-only` → **53 tests collected in 0.61 s**. `data/operator_state.db` contains 0 sessions, 0 cycles, 0 transfers, 0 allowance rows and 2 events — i.e. the database holds no evidence of any interaction, which matches the build report’s statement that no real transfer was made.

---

## 5. Architecture Overview

```
run_operator.bat → python main.py
                    ├─ set_dpi_awareness()          winput.py:24
                    ├─ setup_logging()              logging_setup.py:55
                    ├─ load_config()                config.py:82
                    ├─ Storage()                    storage.py:76   (sqlite3, check_same_thread=False)
                    ├─ OperatorEngine(cfg, storage) engine.py:31
                    ├─ QApplication + MainWindow    ui/main_window.py:41
                    ├─ engine.prepare()             engine.py:120
                    └─ app.exec()  (Qt loop, 500 ms QTimer → window.refresh)
```

Worker model: **one** non-daemon-flagged-but-daemon thread (`engine.py:181`, `daemon=True`) runs `_loop()`. The Qt thread only reads a status dict and calls `pause/resume/stop/start`. A `threading.RLock` guards the status dict (`engine.py:99-110`). `Storage` has its own `RLock` and a `check_same_thread=False` connection, so both threads may write.

UI Automation strategy: lazy. Nothing is prepared at startup; each poll rebuilds a control list by recursive `GetChildren()` (depth 40, cap 4000 elements) through `uia.elements()` and matches by lowercase substring. Chromium only exposes its page tree after an accessibility client asks; the code relies on that first query (`uia.py:1-8` comment, `uia.py:60-84`).

Input strategy: `SetCursorPos` + `mouse_event`, and `uiautomation.SendKeys`. Coordinates are always `window.rect + offset`, with the rect taken from the UIA bounding rectangle when available (`winput.align_window`, `winput.py:139`).

Text strategy: clipboard only. `Ctrl+A`, `Ctrl+C`, `pyperclip.paste()`. Screenshots are used **only** for stability and the send/stop glyph. There is no OCR.

Data flow per cycle (`engine._run_cycle`, `engine.py:435-535`):

```
anchor_fb = last content we sent to Freebuff      (storage.last_transfer("chatgpt_to_freebuff"))
anchor_gpt = last content we sent to ChatGPT      (storage.last_transfer("freebuff_to_chatgpt"))
wait_idle(freebuff) → CAPTURE_FREEBUFF → copy or Ctrl+A/C → extract_last_response(anchor_fb)
capacity check → deliver(chatgpt) → VERIFY_CHATGPT_RECEIPT → supervised pause
wait_idle(chatgpt) → CAPTURE_CHATGPT → copy or Ctrl+A/C → extract_last_response(anchor_gpt)
deliver(freebuff) → VERIFY_FREEBUFF_RECEIPT → close cycle → supervised pause
```

Hidden dependencies and structural risks found:

- The engine imports `vision`, both concrete adapters and `REPORT_DIR` at module load; the adapters are hard-wired, so the tests replace them by attribute assignment (`test_engine_transfers.py:64-66`).
- `restore_clipboard` exists in the config and is **never read anywhere** (`grep` proves it; only `clipboard.with_restore` exists and is used only by a test).
- `head()` (`textutil.py:162`), `Timekeeper.before_start()` (`timekeeper.py:52`) and both `_last_sent_to_*_set()` (`engine.py:661-667`) are dead code.
- `uia.find(hwnd, ["stop"])` is a substring match on the whole tree; it can match unrelated labels.
- Each `button_state()` poll can walk the full Chromium accessibility tree, once per second, every second of a 20-hour session.

---

## 6. Module-by-Module Implementation Inventory

| Module | Responsibility | Public API | Connected to | Requirement implemented | Tests |
| --- | --- | --- | --- | --- | --- |
| `paths.py` | Filesystem roots | `APP_DIR, LOG_DIR, DATA_DIR, REPORT_DIR, CONFIG_PATH, DB_PATH, ensure_dirs, open_in_explorer` | all | containment | indirectly |
| `config.py` | Defaults + JSON merge | `DEFAULTS, load_config, save_config, get, set_value` | main, engine, adapters, GUI | schedule, offsets, timeouts, behavior | via fixtures |
| `logging_setup.py` | 3 rotating logs, secret redaction | `setup_logging, redact, RedactingFilter` | main | privacy | **yes** (`test_time_and_safety.py:63-78`) |
| `storage.py` | SQLite journal | `Storage.*`, `sha256_text`, `now_iso` | engine, GUI, main | persistence, duplicate evidence | yes (engine tests use real DB in tmp) |
| `statemachine.py` | 17 states | `State, STATE_LABELS, ALLOWED, TERMINAL, StateMachine.can/transition/force` | engine | explicit phases | **yes** (8) |
| `timekeeper.py` | Wall clock, planned stop | `parse_hhmm, Timekeeper.start_session/restore/remaining_seconds/remaining_hms/deadline_reached/before_start` | engine | 20:30 deadline | **yes** (6) |
| `clipboard.py` | Exact copy/read with verify | `get_text, set_text, with_restore, ClipboardError` | adapters, engine | exact characters | **yes** (5 real clipboard tests) |
| `winput.py` | Win32 input + window discovery | `set_dpi_awareness, Rect, WindowInfo, list_windows, find_window, align_window, focus_window, click, ctrl, paste, press_enter, select_all_and_delete, scroll, wait_until` | adapters | geometry, focus | **no** |
| `uia.py` | Accessibility helpers | `Element, root, elements, find, first, wait_for, set_edit_text, edit_text, button_names` | adapters | named controls | **no** |
| `vision.py` | Screens, diff, glyph | `grab, region_hash, diff_ratio, stable, classify_button, save_debug` | engine, adapters | completion signal | **yes** (7, synthetic images) |
| `textutil.py` | Pure text logic | `normalize, normalize_with_map, extract_last_response, detect_capacity, parse_freebuff_allowance, message_present, head` | engine | newest-response extraction | **yes** (8) |
| `engine.py` | Cycle orchestrator | `OperatorEngine.prepare/start/pause/resume/stop/shutdown/get_status`, private `_loop/_run_cycle/_wait_for_idle/_capture/_deliver/_handle_capacity/_final_report/_read_allowance` | everything | the whole loop | **partial** (8, fakes only) |
| `adapters/base.py` | Contract | `AppDetection, SendResult, BaseAdapter` | both adapters | — | no |
| `adapters/freebuff.py` | Freebuff control | `detect, button_rect, composer_point, chat_point, chat_region, composer_region, button_state, is_capacity_blocked, read_page_text, allowance, copy_latest_response, transcript_images, send_message` | engine | Freebuff side | **no** |
| `adapters/chatgpt.py` | Chrome/ChatGPT control | same set plus `current_url, think_rect, open_new_chat, activate_think` | engine | ChatGPT side | **no** |
| `ui/main_window.py` | GUI | `MainWindow` | main, engine, storage | supervision | **no** |
| `main.py` | Launcher | `main()` | all | startup | no |
| `check_environment.py` | Diagnostics | `main()` | adapters | pre-flight | no |

---

## 7. Freebuff Adapter Analysis

**Identification** (`freebuff.py:28-43`): `find_window("Freebuff", process="Freebuff.exe")`, largest match wins, then `align_window` replaces the DWM rect with the UIA rect. If no process match, a **second** attempt drops the process filter and matches only `class_name="Chrome_WidgetWin_1"`. That second attempt is the first P1 defect below. Rejected when smaller than 600×400.

**Generation state** (`freebuff.py:86-103`): named control `"stop response" / "stop generating" / "stop"` → `"stop"`; named `EditControl "message freebuff"` → `"send"`; otherwise a screenshot of a 46×46 box at `right-78, bottom-66` classified by white-pixel fill ratio (`vision.classify_button`, `vision.py:58-87`). Good design: the strongest signal is a name, not a pixel.

**Transcript stability** (`freebuff.py:172-181`): 3 grabs of `chat_region` (`left+280, top+60 → right-20, bottom-300`) 2.5 s apart, compared with a per-pixel tolerance of 24 and a 0.002 change ratio (`vision.stable`, `vision.py:50-57`).

**Copy Message** (`freebuff.py:146-170`): collects elements named "copy message" or "copy", keeps those with `rect.top > window.top+60`, chooses `max(bottom, left)`, writes the probe `__operator_probe__`, clicks, waits 0.7 s, reads the clipboard. If nothing changed, the previous clipboard is restored; on success it is **not** restored.

**Composer and send** (`freebuff.py:61-64`, `183-226`): click at `left+700, bottom-128`, `Ctrl+A`, `Delete`, screenshot of composer region, clipboard write, `Ctrl+V`, pixel-diff acceptance at 0.01, `Enter`, then a 20 s receipt loop that copies the page and looks for the first 80 normalized characters of the sent text.

**Allowance** (`freebuff.py:130-144`): UIA button named `Daily hours: 0:38 of 21:00 remaining` parsed by regex; falls back to page text. On the UIA path it returns `(daily, None)`, so `Session remaining` is normally never recorded.

**Long responses, code blocks, tool steps, off-screen newest message**: none of these has a dedicated mechanism. Copy Message returns whatever the app returns (good for long text and code fences *if* the control is found). When it is not found, the fallback returns a plain-text rendering: Markdown fences are lost and Freebuff's own tool-step lines ("Run", "Read", "Ran a command", "Working") become part of the captured "response". This is documented in `KNOWN_LIMITATIONS.md` §2 and it contradicts the product requirement.

**Fragility of the geometry**: all offsets are relative, so moving the window is safe; resizing is partly safe (offsets from right/bottom move with the edge) but the composer click at a fixed `dx_from_left=700` breaks when the window is narrower than ~740 px or when the layout shifts (sidebar collapse). `chat_point` at `top+420` may land on a message, which opens its action row; that is the intended way to make Copy Message appear, but it also changes `rect.top` ordering used by the copy heuristic.

**Can it distinguish the four things it must?** Assistant response: only through the message's own Copy control. User prompt: distinguished only by string anchor. Tool activity: **not** distinguished, it is included. Composer content: skipped by the `top+60` filter only by luck.

---

## 8. Chrome/ChatGPT Adapter Analysis

**Window**: all visible windows whose process is `chrome.exe` and title contains `Google Chrome`.

**Tab**: the adapter reads the **active** tab's omnibox value, `ClassName="OmniboxViewViews"`, `searchDepth=14` (`chatgpt.py:25-38`). It never reads cookies, history or profile files. Consequence: if the ChatGPT tab is not the active tab of a Chrome window, ChatGPT counts as "not found" and Start refuses.

**Conversation check** (`chatgpt.py:40-67`): requires `chatgpt.com` in the URL; sets a detail string when `"/c/"` is missing, **but still selects that window** (`chosen = window; break`, `chatgpt.py:56-60`). So a bare `chatgpt.com` page is accepted as a valid target.

**Generation state** (`chatgpt.py:117-136`): named `"stop streaming"/"stop generating"/"stop"`, then `"send message"/"send prompt"`, then glyph at `right-72, bottom-50`; **default return is `"send"`**, i.e. "not generating", on every unknown.

**Copy** (`chatgpt.py:138-163`): all buttons whose name **contains** `"copy"` (`uia.find(..., ["copy"], exact=False)`), inside the window rect, then `max(bottom, left)`. **This includes "Copy code", "Copy table", "Copy link", "Copy prompt".**

**Composer and send** (`chatgpt.py:83-86`, `197-239`): click at `left+400, bottom-53`, select-all, paste, pixel-diff, `Enter`, 20 s receipt loop by 80-character substring.

**New chat / continuation** (`chatgpt.py:241-269`): first tries the named special control (`"start a new chat"`, `"new chat with"`, `"automatic summary"`, `"continue in a new chat"`) and clicks it; then, **unconditionally**, if the URL is not yet a non-`/c/` chatgpt.com URL, it sends `Ctrl+Shift+O` anyway; then it polls the URL for 15 s. `Ctrl+Shift+O` is ChatGPT's own "new chat" shortcut *only while the page holds focus*; otherwise Chrome opens the Bookmark Manager.

**Think** (`chatgpt.py:271-282`): a blind click at `right-216, bottom-50` inside a 90×40 box, judged by a pixel diff of that same box with tolerance 16. It is a weakest-link check and it cannot tell "Think was switched on" from "a menu opened".

**The earlier Ctrl+A incident**: yes, the behaviour exists in the delivered application. It is not a leftover experiment; it is an intentional fallback wired into the engine (`engine.py:404`). See §9 and §18 (P0-1).

---

## 9. Message Capture and Copy Safety

Capture entry point: `OperatorEngine._capture(adapter, anchor, label)` — `engine.py:386-427`.

```
for attempt in range(capture_retries=3):
    if hasattr(adapter, "copy_latest_response"):
        copied = adapter.copy_latest_response()
        if copied and len(copied.strip()) > 3:
            return False, copied                      # <-- accepted, partial=False
    page = adapter.read_page_text()                   # <-- Ctrl+A / Ctrl+C on the whole page
    text = extract_last_response(page, anchor)
    if text and len(text.strip()) > 3:
        return False, text
    if not anchor and page:                           # <-- first cycle, no anchor
        tail = page[-4000:]
        if len(tail) > 20 and not best:
            best = tail
...
if best:
    return True, best                                 # partial=True, still sent by caller
```

Facts a reviewer must accept:

1. **A global page copy is an active, normal fallback** — the exact practice the requirement forbids. `read_page_text` exists in both adapters (`freebuff.py:113-128`, `chatgpt.py:172-184`) and is called from `_capture`, `is_capacity_blocked` and the send-receipt loop.
2. **On the first cycle without an anchor, 4,000 characters of page tail are sent to ChatGPT.** `_run_cycle` does not test `partial_fb`; it only stores a note (`engine.py:483-487`, `_partial_note` at `429-433`). This is the single most dangerous behaviour in the code, because the page tail of a Freebuff transcript contains tool lines, database paths and the user's own prompt.
3. **Completeness is not verified.** The only checks are `len > 3` (capture) and `len >= 40` (Freebuff) / `len >= 20` (ChatGPT) in `_run_cycle`. Nothing compares the capture with the page, with the previous turn, or with a minimum size relative to the previous response.
4. **Markdown preservation is not checked.** The Copy control path is assumed to preserve it; the Ctrl+A path cannot.
5. **The clipboard is not restored** after a page copy. `read_page_text` neither saves nor restores. `behavior.restore_clipboard: true` is unused. The GUI preview later shows the captured text, but the system clipboard keeps the last copied page.
6. **The copy click can land on the wrong element.** Substring matching plus "lowest-left wins" is not message identity. Neither adapter records which element it clicked, nor its owning message, nor the text length before/after.

Answer to the review question "is this requirement genuinely enforced?": **No. It is described in the docs and violated in three code paths.**

---

## 10. Clipboard and Transfer Integrity

- `clipboard.set_text(text, verify=True)` writes, reads back and compares exactly (`clipboard.py:34-48`). Unicode, CRLF, tabs and 20 KB payloads are tested for real (`test_message_integrity.py:24-43`).
- `sha256_text` is computed twice per transfer: once when the row is created and, in the log line, separately. Both hash the UTF-8 text.
- A transfer row stores the full payload plus `sha256`, status, retries, `verified_at` and a note (`storage.py:37-52`).
- Duplicate guard (`engine.py:563-567`): the **latest** transfer of the same direction must not be `pending`, `sending` or `sent_unconfirmed`.
- `_handle_capacity` (`engine.py:607-648`) calls `chatgpt.send_message(report)` **before** `create_transfer`, i.e. it bypasses the guard and writes the evidence after the irreversible act.
- Receipt proof is `message_present(page, text)` = first 80 normalized characters found in the page (`textutil.py:139-150`). If the paste landed in the composer and `Enter` was lost, a `Ctrl+A` copy of the page can still contain those 80 characters from the composer itself.

Failure windows:

| Window | State | Assessment |
| --- | --- | --- |
| A. Before copy | nothing written | safe |
| B. After copy, before paste | clipboard only | safe; clipboard is overwritten anyway |
| C. After paste, before Enter | `sending` row exists | **partially handled** — a crash leaves `sending`, which blocks the direction forever (see P1-3) |
| D. After Enter, before confirmation | `sent_unconfirmed` | evidence kept; blocks forever; no "I checked it, continue" action |
| E. After confirmation, before DB update | would re-send on retry | **unsafe-ish**: window is sub-millisecond but unguarded |
| F. During ChatGPT generation | no writes | safe, but completion may be misjudged (P0-3) |
| G. During Freebuff generation | no writes | same |
| H. During shutdown | `join(timeout=8)` then `storage.close()` | **partially handled** — the worker may still write to a closed connection after the join times out; exceptions there are caught in `_loop`, but the transfer status may stay `sending` |

`_deliver` produces **at-least-once delivery with a manual stop**, never exactly-once. That is an acceptable industrial compromise *if* the human can resolve it — which today they cannot (P1-3).

---

## 11. State Machine and Recovery

States (17): `INITIALIZING, READY, WAIT_FREEBUFF, CAPTURE_FREEBUFF, VERIFY_FREEBUFF_CAPTURE, SEND_TO_CHATGPT, VERIFY_CHATGPT_RECEIPT, WAIT_CHATGPT, CAPTURE_CHATGPT, VERIFY_CHATGPT_CAPTURE, SEND_TO_FREEBUFF, VERIFY_FREEBUFF_RECEIPT, HANDLE_CHATGPT_CAPACITY, PAUSED, HUMAN_INTERVENTION, SAFE_STOP, DEADLINE_REACHED`.

The `ALLOWED` map (`statemachine.py:55-87`) is coherent: the happy path exists, `SAFE_STOP` and `DEADLINE_REACHED` are terminal apart from a return to `READY`, and every working state can reach `HUMAN_INTERVENTION`. `transition()` raises `InvalidTransition`; `force()` overrides without asking and is used in `prepare`, `resume`, `_deadline_stop`, `pause` and `_run_cycle`.

Integrity gaps:

- `_run_cycle` starts with `if self.sm.state != State.WAIT_FREEBUFF: self.sm.force(State.WAIT_FREEBUFF)` (`engine.py:437-441`). The state machine therefore cannot detect a wrong-phase entry; it is decorative at cycle start.
- `VERIFY_*` states are labels, not gates: nothing after `VERIFY_FREEBUFF_CAPTURE` re-checks a precondition.
- `resume()` (`engine.py:202-212`) restores `_paused_from`; if that was `HUMAN_INTERVENTION` it forces `HUMAN_INTERVENTION` back but clears the intervention text, so the window shows "no problem" while the thread is already dead.
- Stuck states: `WAIT_FREEBUFF/WAIT_CHATGPT` are bounded by `idle_max_wait_s = 3600` (one hour per wait, not per cycle) — a hung app keeps the operator awake for an hour and then enters intervention. `CAPTURE_*` is bounded by 3 retries. `SEND_*` is bounded by 3 attempts and 20 s. `HANDLE_CHATGPT_CAPACITY` is bounded by the 15 s URL poll. `PAUSED` is bounded only by the user or the deadline (the pause loop checks the deadline — good). Only `HUMAN_INTERVENTION` has no exit inside the thread.

**SQLite** (`storage.py:14-52`): `sessions`, `cycles`, `transfers`, `events`, `allowance`; every write uses `with self._conn` (an implicit transaction) plus an `RLock`; indices on `cycle_id` and `session_id`. The DB stores **complete message payloads in clear text**, by design, so a transfer can be proven later. Logs store only length and SHA. `events` and `notes` may carry error detail but not message bodies.

**Recovery on start** (`engine.prepare`, `engine.py:120-142`): marks orphaned `running` sessions as `interrupted`, reads the last session, finds any `pending/sending/sent_unconfirmed` transfer, forces `HUMAN_INTERVENTION` and sets an intervention note. The thread is **not** started automatically. That is correct behaviour.

---

## 12. ChatGPT Continuation and Think Handling

Intended: special continuation → verify usable → continue; fallback: new chat → Think → send the preserved report → verify.

Actual: `_handle_capacity` (`engine.py:607-648`) runs only when `chatgpt.is_capacity_blocked()` is true, i.e. a `Ctrl+A`/`Ctrl+C` of the page matched one of the marker strings (`textutil.py:106-137`, including Persian markers). Then:

1. If `allow_new_chat_fallback` is false → intervention (safe).
2. `chatgpt.open_new_chat()` — named control, else `Ctrl+Shift+O`, then a second unconditional `Ctrl+Shift+O`, then a 15 s URL poll.
3. Re-checks capacity on the new page.
4. `activate_think()` — blind click plus pixel diff; a failure only logs a warning, and the cycle continues **with Think not confirmed**.
5. Sends the report, then creates the transfer row.

Defects: the second `Ctrl+Shift+O` can cancel a real continuation that is still loading; the URL test accepts any non-`/c/` chatgpt.com URL as "the new conversation"; nothing verifies that the continuation actually inherited context, which the requirement explicitly demands ("verify the expected continuation context as far as the visible UI permits"); Think failure does not stop the cycle, although the fallback path in the requirement says Think must be verified; and the capacity send bypasses the duplicate guard.

---

## 13. Time and Allowance Management

- `Timekeeper("00:00","20:30")` (`engine.py:47`); `start_session` sets `session_start = now` and `planned_stop = next 20:30 at or after now` (`timekeeper.py:24-38`), so a start after 20:30 rolls to the next day. Local time only (`datetime.now`), no timezone database, no DST special case (Windows local time handles the shift, but a session that spans the shift will be off by one hour relative to wall-clock expectation).
- The deadline is checked in `_loop`, `_wait_if_paused`, `_wait_for_idle` and `_supervised_pause`; at the deadline `_deadline_stop` forces `DEADLINE_REACHED`, writes the intervention note and **calls `_final_report()`**.
- **The configured start time is never enforced.** `before_start()` exists and is unused. The GUI does not warn when Start is pressed at 23:50: `planned_stop` becomes 20:30 the next day, i.e. a 20 h 40 min session, and the app will happily run it.
- `remaining_hms` is wall-clock to `planned_stop` — correct, and it is labelled "Remaining wall-clock" in the GUI.
- Freebuff allowance is read and displayed; "Session remaining" is practically never filled (see §7). There is **no warning logic**, no low-allowance stop, no comparison between elapsed session and remaining allowance. The GUI just shows two strings.
- Wallet, billing, Auto-renew, subscription and model settings are never opened, clicked or read. `grep` finds no billing URL, no network call and no settings navigation. This requirement is met by omission — the operator simply has no code for it.
- Can a session pass the deadline? The loop stops at the deadline, but `_final_report` then **sends a new prompt after the deadline** and waits up to 900 s for the answer, i.e. up to 15 extra minutes of generation after 20:30. That contradicts `BUILD_AND_TEST_REPORT.md` ("At the stop time: no new cycle") and `KNOWN_LIMITATIONS.md` §7 ("At the stop time the operator sends nothing new"). It also spends allowance after the buffer boundary.

---

## 14. Supervised and Automatic Modes

Implemented exactly as the GUI label says: `behavior.supervised_mode` (default `true`) makes `_supervised_pause()` (`engine.py:537-553`) call `pause()` after each delivery and block until Resume or Stop; the pause loop honours the deadline. Autonomous mode skips those two calls. Start/Pause/Resume/Emergency Stop are wired to `engine.start/pause/resume/stop(emergency=True)` (`main_window.py:186-200`). `stop(emergency=False)` is never reachable from the GUI.

Misleading behaviours:

- **Resume after human intervention does nothing** (§11). The only real recovery is Start again after the worker exits, which the GUI allows because `running` is false.
- Pause during `HANDLE_CHATGPT_CAPACITY` is not observed: `open_new_chat` and the 15 s poll do not look at `_pause`/`_stop`.
- `Emergency Stop` does not interrupt `send_message`; it prevents the next send only. That is honest but not visible in the UI.
- The intended first-run workflow is supported (manual prompt, anchor field, supervised checkpoints, GUI preview) except that the anchor is only used as a *string* and the first-cycle fallback dumps page tail (P0-1).

---

## 15. GUI/UX Assessment

Existing screenshot (`%TEMP%\operator_gui.png`, 1300×1120, inspected read-only) shows the current window.

What it is: dark single-column page, a 24 px bold title, a full-width rounded banner with the phase, `Mode: SUPERVISED` as plain text, a two-column status grid inside a "Status" group box, a `Session note:` label that visually collides with the Status group border, one row of six equal-weight buttons, a Settings box with two checkboxes and one long line edit, and a large empty read-only preview.

Why it reads as unfinished:

1. **Flat hierarchy.** Title, banner, fields and buttons differ only by colour. The phase banner is huge and empty in the middle; the actual work (transfers, apps, clock) is small text on the left.
2. **No spatial model.** Freebuff and ChatGPT — the two physical objects the user must watch — are just two rows in a table. There is no left/right or source/destination structure, so the transfer direction is never visible.
3. **Status grid wastes half the width.** Eleven fields in two columns leave the right column mostly empty strings and the left column overloaded with technical data. `Last error` shares the same weight as `Cycle`.
4. **Typography.** One family (Segoe UI), one size (13 px) for nine different roles; 24 px bold title next to 13 px labels. Values are bold, labels are muted, and the numerics are not tabular, so the clock visually jitters.
5. **Colour.** Tokyo-night palette (#16161e / #1f2335 / #c0caf5 / #7aa2f7) is coherent but low-contrast for secondary text (#9aa5ce on #16161e ≈ 4.6:1 is acceptable, but `#2f3549` borders on #16161e are nearly invisible). Semantic colour is used only for the phase text; errors, warnings and “needs you” states are not colour-coded in the banner.
6. **Controls.** Six equal buttons in one row, including a destructive `Emergency Stop` that is always wide and red even when nothing is running (it is disabled, which helps, but it still dominates). `Start` is not the primary action visually. No keyboard shortcuts, no confirmation on stop, no disabled-state styling for the four buttons.
7. **Preview panel** is a bare `QTextEdit` with no source, timestamp, length, SHA or direction label — exactly the metadata a supervisor needs to judge a capture.
8. **Resize.** `setMinimumSize(1040, 900)` and a forced `grid_box.setMinimumHeight(half*42+60)` make the window taller than many laptop screens at 125 % scaling (1120 px in the screenshot). No scroll area, no splitter.
9. **Persian/RTL.** None. Persian text would render in Segoe UI (works) but the layout is strictly LTR, labels are English only, and `README_FA.md` describes a Persian-speaking user. No `LayoutDirection` handling, no Persian font (Vazirmatn/IRANSans), no mirrored layout.
10. **Accessibility.** No accessible names beyond widget text, no focus order policy, no high-contrast mode, no font scaling, 500 ms status refresh rewrites label text (fine) but buttons change enabled state without any announcement.

A full redesign specification is in §21.

---

## 16. Security and Privacy Assessment

Verified by source inspection:

- **No network code at all.** `grep` for `requests|urllib|http|socket|subprocess|os.system|popen|eval(|exec(` finds only `app.exec()` (Qt) and a comment. No paid API, no telemetry, no auto-update.
- **No cookie, credential or profile access.** Chrome is read through the active tab's omnibox and the accessibility tree only. `current_url` uses the Omnibox value pattern. No `Cookies` file, no `Login Data`, no `Local State`.
- **No account or billing action.** No code path opens Settings, Wallet, Auto-renew or the model selector.
- **No command execution from messages.** Transferred text goes to `clipboard` and `SendKeys("^v")` only. There is no shell, no evaluation, no file writing from payloads.
- **Smart Business untouched.** The project never references it. There is no shared config, database or path.
- **Logs.** `operator.log` (INFO), `errors.log` (ERROR), `transfers.log` (INFO). `RedactingFilter` masks `sk-…`, `Bearer …`, `password/token/api_key/cookie/secret=…`, query tokens and `Authorization:` headers (`logging_setup.py:14-52`). Log lines contain lengths and SHA-256, not message bodies.
- **SQLite.** `data/operator_state.db` stores full message text in clear text (`transfers.content`). `os.chmod(0o600)` is attempted (`storage.py:84-87`); on Windows this only changes the read-only attribute, so the file inherits normal user-profile ACLs — readable by any process of that user, not by other users.
- **Temp files.** `vision.save_debug` can write PNG screenshots (currently never called). Nothing is written outside the app folder except the screenshot that a previous session saved to `%TEMP%`.
- **Clipboard exposure.** Copy capture and page reads leave private text in the shared clipboard; the operator does not clear it. If another process polls the clipboard, it sees the last captured message.
- **Crash dumps.** None configured. `traceback.format_exc()` is logged, with paths, not payloads.
- **Autostart / hidden processes.** None. Nothing is added to Run keys, Startup or Task Scheduler; the engine thread is daemon and dies with the process.
- **Retention.** Nothing is ever pruned: `sessions`, `transfers`, `events` grow without limit, including full payloads. The report folder may also hold `final_report_*.md` with conversation text.

Privacy risks to report plainly: the database is the largest local store of private conversation content, it is unencrypted, never pruned, and the GUI shows 4,000 characters of the last capture on screen (fine for a supervised desktop, not fine for screen sharing).

---

## 17. Test Evidence and Verification Classification

The 53 tests exist (confirmed by collection). I did not run the suite, as instructed; the build report claims 53 passed in 5.5 s, and nothing in the source contradicts that claim. What the tests actually prove is narrow:

| Capability | Class |
| --- | --- |
| State machine transitions, labels, invalid rejection, listener | 1. implemented and unit-tested |
| Exact clipboard round-trip (Persian, code, 20 KB, CRLF, tabs, empty) | 1. implemented and unit-tested (real clipboard) |
| SHA-256 equality with hashlib | 1. implemented and unit-tested |
| Secret redaction | 1. implemented and unit-tested |
| Schedule, planned stop, roll-over, deadline stop | 1. implemented and unit-tested (fake clock) |
| Extract-after-anchor, UI-tail stripping, Persian extraction, capacity markers, allowance parse | 1. implemented and unit-tested (pure text) |
| Square vs triangle glyph, stability, diff tolerance | 1. implemented and unit-tested (synthetic images) |
| Duplicate guard blocks a second send | 2. implemented, mocked adapter |
| Capacity fallback sends into a new chat | 2. implemented, mocked adapter |
| First-cycle tail capture marked partial | 2. implemented, mocked adapter — proves the **unsafe** behaviour is intentional |
| **Copy-control capture (`copy_latest_response`)** | **7. unknown — no test, and the fake adapters have no such method** |
| Window discovery, focus, DPI, geometry | 7. unknown — no test |
| UIA tree walking, button selection, click | 7. unknown — no test |
| Paste + Enter + receipt verification on a real app | 3./7. read-only detection was reported; **no real send** was ever made |
| Real generation-state detection | 3. reported read-only check on Freebuff ("stop" while generating) |
| ChatGPT continuation (special control) | 7. unknown — never observed |
| Think activation | 7. unknown — never observed |
| Off-screen newest message capture | 7. unknown — the build report itself says it was not tested |
| Full end-to-end cycle | 4. never performed |

Preserved evidence for the read-only checks: only `%TEMP%\operator_gui.png`. The page-text probes, screenshots `probe_freebuff.png`, `probe_chrome.png`, `gpt_full.png` and the 39,521-character copy mentioned in the build report are **not** in the project folder, so they cannot be re-examined. `logs/operator.log` now has 7 lines, `transfers.log` 0, `errors.log` 0, and the database has 2 events and no transfers: the delivered folder contains no runtime evidence of any check.

---

## 18. Known Defects

### P0-1 — Whole-page copy is the fallback capture path, and the first cycle sends page tail
- File: `devoperator/engine.py:386-427` (`_capture`), plus `devoperator/adapters/freebuff.py:113-128`, `devoperator/adapters/chatgpt.py:172-184` (`read_page_text`).
- Observed: if `copy_latest_response()` returns empty, `read_page_text()` performs `Ctrl+A`/`Ctrl+C` on the whole page. With no anchor, `best = page[-4000:]` is returned with `partial=True` and `_run_cycle` sends it anyway (`engine.py:483-487`).
- Expected: message-specific capture only; pause when the Copy control is missing.
- Why it matters: a transcript tail containing tool lines, paths and the user's prompt is pasted into ChatGPT as if it were a technical report. This is the exact behaviour the requirement forbids.
- Correction: delete the Ctrl+A path from capture; use named control → DOM-agnostic fallback that is still message-scoped (e.g. hover the last message, press its Copy control; or select only the last message element by UIA `TextControl` subtree and `Ctrl+C`); return "unavailable" and enter `HUMAN_INTERVENTION` when no message-scoped method works. Remove the `page[-4000:]` branch entirely.
- Regression test: adapter with no copy control must produce `(False, "")` and `HUMAN_INTERVENTION`, and `send_message` must never be called.

### P0-2 — ChatGPT "Copy" lookup can return a code block
- File: `devoperator/adapters/chatgpt.py:138-163`; `devoperator/uia.py:87-104` (`find(..., exact=False)`).
- Observed: every button containing "copy" is a candidate; `max(key=(bottom,left))` selects the lowest-left one. Inside the last answer, "Copy code" is normally the lowest and leftmost control.
- Expected: the copy control that belongs to the newest assistant message only.
- Why it matters: a code block can be forwarded to Freebuff as if it were the full instruction, with `partial=False`, and without any size check against the page.
- Correction: prefer `exact` name `"copy message"`; scope candidates to the top-level assistant turn container; require the clicked control's parent to contain the message body; verify the captured length is ≥ 50 % of the visible message length; otherwise fail.
- Regression test: a fake tree with `Copy code` + `Copy message` must select `Copy message`; a tree with only `Copy code` must return `""`.

### P0-3 — Partial generation can be treated as finished
- Files: `devoperator/adapters/chatgpt.py:117-136` (`button_state` defaults to `"send"`), `devoperator/engine.py:344-384` (`_wait_for_idle`).
- Observed: `stable(images)` over 3 frames plus 2 idle rounds returns True while the stop control is unknown; then `_capture` copies whatever is on screen.
- Expected: capture only after a positive completion signal (named stop control disappears *and* the transcript is stable *and* the copy control exists for the last message).
- Why it matters: a half-written instruction goes to Freebuff and work starts on partial orders. This is the failure mode with the highest cost in the whole system.
- Correction: return `"unknown"` rather than `"send"` from `button_state()`; require a named control or glyph confirmation for completion; add a post-capture wait of one poll and re-check that the transcript did not grow; refuse captures shorter than a configurable minimum.
- Regression test: adapter whose stop control is missing but whose transcript changes between rounds must not be reported idle.

### P0-4 — Captured text is not identified as the newest turn
- File: `devoperator/engine.py:386-427`, `129`–`142` (anchor source), `devoperator/textutil.py:73-104`.
- Observed: any non-empty text from any copy control is accepted. There is no comparison with the previous captured text, no length plausibility, no source element identity.
- Expected: the capture must be provably newer than the last one (different SHA, appears after the anchor, or belongs to the last assistant node).
- Correction: keep `last_capture_sha` per direction; reject an identical repeat; log the clicked element's name and rect; require `extract_last_response` to find the anchor when the copy control is used as a cross-check.
- Regression test: two consecutive identical captures must raise human intervention, not send twice.

### P1-1 — Freebuff detection can select the Chrome window
- File: `devoperator/adapters/freebuff.py:28-43`.
- Observed: the second attempt calls `find_window("Freebuff", class_name="Chrome_WidgetWin_1")` **without** the process filter and takes the largest match. Both applications are Chromium; a Chrome window whose tab title contains "Freebuff" qualifies.
- Why it matters: clicks, `Ctrl+A`/`Ctrl+C` and pastes would go to Chrome, and the "verified" receipt would be a Chrome page.
- Correction: require `process == Freebuff.exe`; never fall back to class only; add a title/process cross-check and an allow-list of window titles.
- Regression test: a fake window list containing only Chrome must return `found=False`.

### P1-2 — A non-conversation ChatGPT URL is accepted as the target
- File: `devoperator/adapters/chatgpt.py:52-63`.
- Observed: `detail` says "no conversation is open" but the window is still chosen and `ok` is True.
- Why it matters: after a failed continuation the report is pasted into a fresh `chatgpt.com` page and recorded as a verified transfer to "the" conversation; continuity is silently lost.
- Correction: return `found=False` unless `/c/<id>` is present (or a new chat is explicitly expected and the caller says so).
- Regression test: `chatgpt.com/` must not be `ok`.

### P1-3 — The duplicate guard has no release path
- Files: `devoperator/engine.py:556-567` (`_deliver` guard), `devoperator/engine.py:202-212` (`resume`), `devoperator/storage.py:186-201`.
- Observed: a `pending`, `sending` or `sent_unconfirmed` row blocks every later send of that direction; `resume()` changes state but not the row. The database must be edited by hand to recover.
- Why it matters: one network hiccup, one slow paint, one missed `Enter` ends the entire project permanently for that direction, at 03:00 with nobody watching.
- Correction: add explicit resolution actions — "confirmed delivered" (status `verified`, note "confirmed by human"), "not delivered, resend" (status `abandoned`), each logged with the event journal; expose them as two buttons in the intervention panel.
- Regression test: after resolving as delivered, the next `_deliver` must proceed; after resolving as not delivered, one resend must be allowed and only one.

### P1-4 — Capacity path bypasses the duplicate guard and writes evidence after the act
- File: `devoperator/engine.py:607-648`.
- Correction: create the transfer row first, use the same `_deliver` routine, or a shared `_guarded_send`.
- Regression test: a pre-existing unconfirmed `freebuff_to_chatgpt` transfer must block the capacity send.

### P1-5 — The deadline sends a new prompt
- Files: `devoperator/engine.py:311-342`, docs `BUILD_AND_TEST_REPORT.md` §1, `KNOWN_LIMITATIONS.md` §7.
- Observed: `_final_report` sends a prompt after `DEADLINE_REACHED` and may wait 900 s.
- Why it matters: contradicts the documentation, spends allowance after the buffer, and may leave Freebuff working past the stop.
- Correction: only *capture* what already exists at the deadline; ask for the final report at 20:00 (configurable lead time), never at 20:30.
- Regression test: with a fake clock at 20:31 and the flag on, no `send_message` may occur.

### P1-6 — The clipboard is never restored
- Files: `devoperator/engine.py:404`, `freebuff.py:113-128`, `chatgpt.py:172-184`; config key `behavior.restore_clipboard` unused.
- Correction: wrap every capture/page read in `clipboard.with_restore`, honour the config flag, and clear the clipboard after an emergency stop.
- Regression test: capture with a sentinel clipboard must leave the sentinel intact.

### P1-7 — Resume from human intervention is a no-op that hides the problem
- File: `devoperator/engine.py:202-212`; GUI `main_window.py:196-198`.
- Correction: resume must either re-enter a valid live state with a running worker, or restart the worker from a safe state; never clear `intervention` while the state is `HUMAN_INTERVENTION`.
- Regression test: `resume()` while `HUMAN_INTERVENTION` and a dead thread must not clear the note.

### P2-1 — `open_new_chat` can cancel its own continuation
- File: `devoperator/adapters/chatgpt.py:241-269`; second unconditional `Ctrl+Shift+O`. Also `Ctrl+Shift+O` is Chrome's Bookmark Manager shortcut when the page has no focus.

### P2-2 — Think activation is a blind click with a weak check, and failure does not stop the cycle
- File: `devoperator/adapters/chatgpt.py:271-282`; `engine.py:630-636`.

### P2-3 — `start_time` is decorative
- File: `devoperator/timekeeper.py:52-56`; `engine.start()` ignores it. Starting at 23:50 plans a 20 h 40 min session.

### P2-4 — Allowance is displayed, never used
- File: `engine.py:669-684`; no warning thresholds, no stop, `Session remaining` normally None.

### P2-5 — Receipt verification can pass on composer text
- File: `textutil.py:139-150`; `message_present` looks for 80 characters anywhere in the copied page, including the composer.

### P2-6 — Shutdown order can leave a `sending` row
- File: `engine.py:225-239`; `join(8)` then `close()`.

### P2-7 — Synchronous UIA tree walks every second
- Files: `uia.py:60-84` (up to 4,000 elements per call), called from `button_state`, `find`, `allowance`. Slow and CPU-heavy over a 20-hour session; also a source of timeouts.

### P3 — Dead code and documentation drift
- `head`, `before_start`, `_last_sent_to_*_set`, `_partial_note` parameters, `psutil` in requirements, `TERMINAL` unused.
- Docs say "clipboard restored exactly afterwards" (build report §5) — true only of the ad-hoc probe scripts, not of the application.
- `check_environment.py` is called "read-only" but `freebuff.allowance()` can fall through to `read_page_text()`, which clicks, selects the whole page and overwrites the clipboard.

---

## 19. Unverified Capabilities

1. Any real paste-and-send into Freebuff or ChatGPT.
2. Real message-specific Copy capture (both apps), including the ChatGPT action row.
3. Capture when the newest message is above the viewport.
4. ChatGPT special continuation control on the live page.
5. Think activation and its verification.
6. A complete Freebuff → ChatGPT → Freebuff cycle.
7. Behaviour under a window move or resize during a cycle.
8. Persian payload through the real UI.
9. Recovery after a crash between send and confirmation.
10. Multi-monitor and non-100 % DPI.

---

## 20. Priority-Ranked Defect Matrix

| ID | Sev | File | Function / lines | Observed | Expected | Correction | Regression test |
| --- | --- | --- | --- | --- | --- | --- | --- |
| P0-1 | P0 | `engine.py` | `_capture` 386-427 | Ctrl+A fallback; page tail sent on first cycle | message-scoped capture or pause | remove page copy from capture; delete tail branch | no-copy adapter → intervention, zero sends |
| P0-2 | P0 | `chatgpt.py` | `copy_latest_response` 138-163 | any "copy" button, lowest-left wins | only the newest message's Copy message | exact name + container scoping + length check | "Copy code" never selected |
| P0-3 | P0 | `chatgpt.py`/`engine.py` | `button_state` 117-136, `_wait_for_idle` 344-384 | unknown → "send"; stable pixels → idle | positive completion only | return "unknown"; require named control | still-generating adapter not idle |
| P0-4 | P0 | `engine.py` | `_capture`, `_run_cycle` 386-427, 483-522 | any non-empty text accepted | newest turn proven | last-capture SHA + anchor cross-check | duplicate capture → intervention |
| P1-1 | P1 | `freebuff.py` | `detect` 28-43 | class-only fallback | process must match | remove fallback | Chrome-only list → not found |
| P1-2 | P1 | `chatgpt.py` | `detect` 52-63 | `/c/` missing still ok | conversation required | return not found | `chatgpt.com/` rejected |
| P1-3 | P1 | `engine.py`/`storage.py` | `_deliver` 556-567, `resume` 202-212 | permanent block | resolvable by human | resolution actions + events | resolve → next send allowed |
| P1-4 | P1 | `engine.py` | `_handle_capacity` 607-648 | guard bypassed | same guard | shared guarded send | pre-existing unconfirmed blocks |
| P1-5 | P1 | `engine.py` | `_final_report` 322-342 | sends after 20:30 | no send at deadline | move to soft-stop lead time | no send at 20:31 |
| P1-6 | P1 | `engine.py`/adapters | `read_page_text` | clipboard left changed | restored | `with_restore` | sentinel preserved |
| P1-7 | P1 | `engine.py`/GUI | `resume` 202-212 | note cleared, thread dead | clear recovery | restart worker or keep note | note not cleared |
| P2-1 | P2 | `chatgpt.py` | `open_new_chat` 241-269 | second Ctrl+Shift+O | one action, verified | single path, wait first | continuation not aborted |
| P2-2 | P2 | `chatgpt.py`/`engine.py` | `activate_think` 271-282 | blind click, warn only | verified before send | require confirmation | think failure → intervention |
| P2-3 | P2 | `timekeeper.py`/`engine.py` | `start` 165-191 | start time ignored | enforce window | refuse/warn before 00:00 | 23:50 start warns |
| P2-4 | P2 | `engine.py` | `_read_allowance` 669-684 | display only | warn/stop thresholds | add thresholds | low allowance → warning |
| P2-5 | P2 | `textutil.py` | `message_present` 139-150 | composer counts | transcript only | scope to message area | draft not "verified" |
| P2-6 | P2 | `engine.py` | `shutdown` 225-239 | close after 8 s | ordered stop | stop flag → join → close | no write after close |
| P2-7 | P2 | `uia.py` | `elements` 60-84 | full walk per poll | cached tree | cache by (hwnd, generation) | poll cost bounded |
| P3-1 | P3 | many | dead code, `psutil` | unused | remove | cleanup | — |
| P3-2 | P3 | docs | build report §5, limitations §7 | wrong claims | match source | rewrite | — |

---

## 21. Recommended GUI Redesign Specification

**Design intent.** A control-room instrument, not a form. Three fixed zones, one dominant live object per zone, everything else quiet. No animation beyond a 1 Hz pulsing dot for "generating" and a progress bar; no decorative imagery.

**Window.** Default 1280×820, minimum 1120×720, resizable with a `QSplitter` so nothing is clipped at 125 % scaling. Menu-less; one toolbar row. Remember geometry in config.

**Layout (LTR; mirrored under `fa`).**

```
┌──────────────────────────────────────────────────────────────────────────────┐
│  AI Development Operator            ● RUNNING   ⏱ 04:12:38  [Pause] [STOP]   │  header 56 px
├───────────────┬──────────────────────────────────────────┬───────────────────┤
│ APPS (300 px) │ CYCLE (flex)                             │ INSPECTOR (360 px)│
│               │                                          │                   │
│ ┌───────────┐ │  Freebuff ──────▶ ChatGPT ──────▶ back   │  Capture          │
│ │ Freebuff  │ │   ●────────────────●──────────────●      │  source, time,    │
│ │ ● detected│ │   wait  capture  send   wait  capture    │  chars, sha,      │
│ │ ● idle    │ │                                          │  mode, verdict    │
│ │ 0:34 /21h │ │  Current step: CAPTURE FREEBUFF          │  [full text]      │
│ └───────────┘ │  “Copying the newest response…”          │                   │
│ ┌───────────┐ │  ▓▓▓▓▓▓▓▓▓▓▓▓▓░░░░░  62 %               │  Recent transfers │
│ │ ChatGPT   │ │                                          │  04:11 FB→GPT ok  │
│ │ ● detected│ │  ── Events ───────────────────────────── │  03:58 GPT→FB ok  │
│ │ ● writing │ │  04:12 cycle 7 capture started           │  03:41 FB→GPT err │
│ └───────────┘ │  04:09 cycle 6 verified 8,412 chars      │                   │
│               │                                          │                   │
│ DEADLINE      │                                          │                   │
│ ████████░░ 20:30  buffer 20:00                          │                   │
└───────────────┴──────────────────────────────────────────┴───────────────────┘
```

**Visual system.**
- Surfaces: `#0F1115` app, `#161A21` panel, `#1E2430` raised, border `#2A3240` (1 px, 8 px radius).
- Text: primary `#E7ECF3`, secondary `#97A3B6`, disabled `#5C6675`.
- Accent `#4C8DFF` (primary action, current step), success `#2FB67C` (verified), active `#E0A83C` (generating/waiting), danger `#E5484D` (stop, intervention), info `#56C8D8` (transfer).
- Typography: "Segoe UI Variable" (fallback Segoe UI), Persian: Vazirmatn. Scale: 11 px labels, 13 px body, 15 px values, 20 px section heads, 28 px the two app names. Tabular numerals for clock, chars, SHA.
- Spacing: 8 px grid, 16 px panel padding, 24 px between zones.

**Components to build.**
1. `AppCard`: app name, process/window state lamp, generation lamp, allowance line, and a one-line last-action. Freebuff on the left, ChatGPT on the right, so transfer direction is physical.
2. `CycleStrip`: six nodes (`WAIT FB`, `CAPTURE FB`, `SEND GPT`, `WAIT GPT`, `CAPTURE GPT`, `SEND FB`) joined by arrows; the active node is filled with the accent, done nodes are green, failed nodes red; the current step label sits under it in 20 px.
3. `PhaseBar` replacing the current banner: thin (44 px), coloured left border by severity, phase text + elapsed time in the phase, no full-width empty block.
4. `MetricRow` for cycle number, completed, last transfer, remaining wall clock, allowance; values right-aligned, 15 px tabular.
5. `InspectorPanel`: source app, captured at, character count, SHA-256 prefix, "partial?" verdict, then the text in a monospace-capable read-only editor with a "Copy" button; below it, the last 8 transfers as a table (time, direction, chars, status).
6. `EventFeed`: last 200 events from `storage.recent_events`, colour by level, auto-scroll paused on hover.
7. `InterventionPanel` (replaces the "Session note" label): appears only in `HUMAN_INTERVENTION` or `PAUSED`; shows the reason, the exact step, and up to three actions: `Inspect Freebuff`, `Inspect ChatGPT`, `Mark delivered`, `Resend`, `Abort`. No modal dialogs.
8. `DeadlineBar`: progress from session start to 20:30 with a tick at 20:00 marking the buffer; turns amber below 60 min, red below 15 min.
9. Header: `Start` as the only primary button (accent, 36 px), `Pause/Resume` secondary, `Emergency Stop` outlined danger with a 1.5 s "hold to confirm" or a confirm dialog; disabled and grey when not running. Keyboard: F5 start, F6 pause/resume, Esc emergency (with confirmation).
10. Tray-less; a single status line at the bottom for the last error, clickable to the log.

**States that must be visible at a glance** (mapped to `State`): Freebuff generating (`CAPTURE_FREEBUFF` + lamp), waiting for Freebuff (`WAIT_FREEBUFF`), transferring to ChatGPT (`SEND_TO_CHATGPT`/`VERIFY_CHATGPT_RECEIPT` + arrow lit), ChatGPT generating (`CAPTURE_CHATGPT`), transferring to Freebuff (`SEND_TO_FREEBUFF`), paused (`PAUSED`, violet), intervention (`HUMAN_INTERVENTION`, red banner + panel), deadline (`DEADLINE_REACHED`, red header + frozen clock).

**RTL/Persian.** `QApplication.setLayoutDirection(Qt.RightToLeft)` when the locale is `fa`; mirrored three-zone order; Vazirmatn; all labels in a single `strings.py` with `en`/`fa` dictionaries; numbers and SHAs stay LTR, wrapped in LTR isolates (U+2066…U+2069).

**Accessibility.** Accessible names on lamps ("Freebuff: generating"), focus order header → apps → cycle → inspector, 4.5:1 minimum contrast (already met by the palette), font scale from the OS, no colour-only meaning (each lamp also has a text label).

**What to keep.** The palette family, the visible always-on window, the single phase word, the read-only capture preview, the two `Open…` shortcuts. The redesign is a re-layout and a component split, not a rewrite of the engine.

---

## 22. Proposed Corrective Engineering Sequence

Work in this order; each step ends with a green focused test.

1. **Capture contract first.** Define `CaptureResult(text, method, source_element, partial, sha)` in `adapters/base.py`; make both adapters return it. Remove `read_page_text` from `_capture`. Delete the page-tail branch. (Fixes P0-1, P0-4 foundation.)
2. **Message-scoped copy.** ChatGPT: exact `"copy message"` scoped to the last assistant turn; Freebuff: same, with hover if needed. Add a fallback that selects only the last message subtree via UIA `TextControl` and copies that selection, not the page. (P0-2.)
3. **Positive completion only.** `button_state()` returns `"unknown"` instead of `"send"`; `_wait_for_idle` needs a named control or glyph plus stability plus "copy control present". (P0-3.)
4. **Capture validation.** Reject identical repeat, implausible length, missing anchor when the copy method is used as cross-check; store `method` in the transfer row and show it in the GUI. (P0-4.)
5. **Detection hardening.** Freebuff process-only; ChatGPT `/c/` required; add a small "test detection" button using `check_environment` logic. (P1-1, P1-2.)
6. **Recovery.** Add `storage.resolve_transfer(id, outcome)` and two intervention actions; make `resume()` restart the worker when the thread is dead; unify capacity send through `_deliver`. (P1-3, P1-4, P1-7.)
7. **Deadline.** Move the final report to a `soft_stop_time` (default 20:00); at 20:30 only capture and persist. (P1-5.)
8. **Clipboard discipline.** `with_restore` around every read, honour `restore_clipboard`, clear on emergency stop. (P1-6.)
9. **ChatGPT continuation.** Single action, wait, verify a `/c/` URL and that the composer accepts text; Think verified or stop. (P2-1, P2-2.)
10. **Schedule and allowance.** Enforce `start_time` with a warning; add allowance thresholds from `Session remaining`. (P2-3, P2-4.)
11. **Performance.** Cache the UIA tree per window and invalidate on focus/title change. (P2-7.)
12. **GUI redesign** per §21, after the engine changes are stable.
13. **Real supervised cycle**, then unattended.

Do not reorder 1–4. A prettier window over an unsafe capture path would make the system more dangerous, not less.

---

## 23. Exact File Paths and Functions to Modify

| Purpose | File | Function / line |
| --- | --- | --- |
| Remove page-copy fallback, tail send | `devoperator/engine.py` | `_capture` 386-427; call site `_run_cycle` 474-490 |
| Capture result contract | `devoperator/adapters/base.py` | add `CaptureResult`, extend `BaseAdapter` |
| ChatGPT copy scoping | `devoperator/adapters/chatgpt.py` | `copy_latest_response` 138-163 |
| ChatGPT completion | `devoperator/adapters/chatgpt.py` | `button_state` 117-136 |
| Freebuff detection | `devoperator/adapters/freebuff.py` | `detect` 28-43 |
| Freebuff copy scoping | `devoperator/adapters/freebuff.py` | `copy_latest_response` 146-170 |
| Page read / clipboard restore | `devoperator/adapters/*.py` | `read_page_text` 113-128 / 172-184 |
| Idle proof | `devoperator/engine.py` | `_wait_for_idle` 344-384 |
| Duplicate guard resolution | `devoperator/engine.py`, `devoperator/storage.py` | `_deliver` 556-567; `resume` 202-212; new `resolve_transfer` |
| Capacity guard | `devoperator/engine.py` | `_handle_capacity` 607-648 |
| Deadline report timing | `devoperator/engine.py` | `_deadline_stop` 311-321, `_final_report` 322-342 |
| Continuation | `devoperator/adapters/chatgpt.py` | `open_new_chat` 241-269 |
| Think | `devoperator/adapters/chatgpt.py`, `engine.py` | `activate_think` 271-282; 630-636 |
| Schedule enforcement | `devoperator/engine.py`, `devoperator/timekeeper.py` | `start` 165-191; `before_start` 52-56 |
| Allowance thresholds | `devoperator/engine.py` | `_read_allowance` 669-684 |
| Receipt scope | `devoperator/textutil.py` | `message_present` 139-150 |
| UIA performance | `devoperator/uia.py` | `elements`/`find` 60-104 |
| GUI | `devoperator/ui/main_window.py` | whole file, `_build` 55-181, `_apply_style` 183-205 |

---

## 24. Current Launch Requirements

1. Windows 10/11, one display, 100–125 % scaling.
2. Python 3.12 on `PATH` (3.10+ passes the bat check) with `PyQt6`, `uiautomation`, `pyperclip`, `Pillow` installed; `run_operator.bat` installs from `requirements.txt` if the import check fails, so internet is needed on the first run.
3. Freebuff Desktop open, visible, not minimised, with an active chat, and the window left where it is during the session.
4. Chrome open **with the ChatGPT conversation tab active**, URL containing `chatgpt.com/c/…`; `Ctrl+A` in that page must select the conversation.
5. Accessibility tree available: the first UIA query wakes it; the build session confirmed both apps expose named controls after that.
6. Windows scaling must stay at the value used when the offsets were calibrated, or `config/operator_config.json` offsets must be corrected.
7. Start by hand: `run_operator.bat`, then `check_environment.py` (optional), paste the initial prompt into **Initial Freebuff prompt**, `Save settings`, `Start`.
8. No administrator rights, no services, no scheduled task, no installer.

Hidden dependencies that a new user can hit: `pyperclip` needs a working clipboard (RDP sessions and clipboard managers can break it); `uiautomation` needs `comtypes` initialised, which can take a second on first call; the ChatGPT tab must be the active tab, which the README states only as "keep the conversation visible".

---

## 25. Final Honest Readiness Verdict

**NOT READY — ARCHITECTURAL OR SAFETY DEFECTS.**

The reason is narrow and specific. The application is well structured, safe around the account, the Wallet and the shell, and it fails closed in most uncertain situations. But the one thing it exists to do — move *the newest complete answer*, nothing else, exactly once — can be violated in four independent ways (P0-1 to P0-4), one of which (page-tail send on the first cycle) is guaranteed to happen if the Copy control is not found on the first attempt, and one of which (the "Copy code" button) is likely, because technical answers contain code blocks.

What is genuinely good and should be kept: the module split, the 17-state machine with a documented transition map, the SQLite journal with SHA-256 evidence, the redacting log setup, the relative geometry, the supervised default, the manual start, the refusal to execute transferred text, and the honesty of `KNOWN_LIMITATIONS.md`.

What must change before any real supervised run: steps 1–6 of §22, with regression tests. Estimated scope: about 400–600 lines changed or added across five files, plus one new test module for the adapters. Nothing in the GUI blocks those changes; the redesign in §21 can follow.

Until then, the correct use of the delivered program is: run `check_environment.py`, watch it detect both windows, and **do not press Start on a real conversation** unless the user accepts that the first transfer may contain a transcript tail or a single code block instead of the intended report.
