# Architecture

Version 1.1.2. This document describes the code that exists in this repository.
It does not describe planned features.

---

## 1. Overview

The operator is a local Windows desktop program. It reads two authenticated
desktop applications through Windows UI Automation (UIA), copies a finished
message from one, and types it into the composer of the other. It never talks to
a remote service.

```
 PyQt6 window (MainWindow)
        |
        v
 OperatorEngine  <------>  Storage (SQLite)
        |                       |
        |                       +-- sessions, cycles, transfers, events, allowance
        |
        +-- Timekeeper (operating window, hard stop, report checkpoint)
        |
        +-- FreebuffAdapter --\
        |                       >-- ChromiumAdapter (shared behaviour)
        +-- ChatGptAdapter   --/
                                   |
                                   +-- uia.py      (converted UIA tree, 0.4 s cache)
                                   +-- winput.py   (pointer, keyboard, focus, Enter)
                                   +-- clipboard.py(snapshot, probe, restore)
                                   +-- vision.py   (screenshot diff, weak signal only)
```

---

## 2. Modules

| Module | Responsibility |
|---|---|
| `main.py` | Launcher. Checks dependencies, sets DPI awareness, starts logging, opens the window. `--demo`, `--lang`. |
| `devoperator/engine.py` | Cycle state machine, deadline handling, capacity path, human intervention, resolve transfer. |
| `devoperator/timekeeper.py` | Daily window (start, soft checkpoint, hard stop). |
| `devoperator/statemachine.py` | Legal state names and transitions. |
| `devoperator/storage.py` | SQLite schema version 2, additive migration with backup, transfer records, events, recovery. |
| `devoperator/adapters/base.py` | `SendResult`, `CaptureResult`, adapter contract. |
| `devoperator/adapters/scoping.py` | Message containers, role markers, newest assistant, copy-control ownership, completeness comparison. |
| `devoperator/adapters/chromium.py` | Shared prepare/submit/receipt flow, hover/copy capture, completeness validation, composer focus. |
| `devoperator/adapters/freebuff.py` | Freebuff detection, allowance from UIA text. |
| `devoperator/adapters/chatgpt.py` | Chrome detection, conversation URL, Think verification, continuation. |
| `devoperator/uia.py` | Converts the UIA tree into lightweight `Node` objects; invalidates a short cache. |
| `devoperator/winput.py` | DPI awareness, pointer move/click, window focus, key presses, `press_enter`. |
| `devoperator/clipboard.py` | Transaction-style clipboard snapshot and restore. |
| `devoperator/vision.py` | Screenshot grab and difference ratio. Never used as proof of Think. |
| `devoperator/logging_setup.py` | Three rotating logs with redaction of tokens, cookies and keys. |
| `devoperator/ui/*` | PyQt6 window, theme, translations, demo data. |

---

## 3. Cycle

1. `READY` — wait for Freebuff to stop generating. The message copy control is
   probed only when the state is ready and the transcript is stable.
2. Capture the newest Freebuff assistant message (hover, toolbar, copy,
   completeness).
3. Write the transfer row before sending.
4. Send to ChatGPT: prepare (window, composer, focus, paste), then exactly one
   Enter, then read-only receipt polling.
5. Wait for ChatGPT to finish; capture its newest assistant message the same way.
6. Send to Freebuff with the same shared path.
7. In supervised mode, stop and wait for Resume.

---

## 4. Send boundary

`ChromiumAdapter.send_message` has two phases:

- **Phase A, reversible.** Window check, composer edit node, focus proof,
  select-and-delete inside that node, clipboard write, paste, composer text
  confirmation. Failures here may retry, because nothing was submitted.
- **Phase B, irreversible.** One `press_enter` call. After it, only a read-only
  receipt poll. No loop can reach `press_enter` again.

Outcomes: `not_sent`, `verified_sent`, `uncertain_after_submission`. An adapter
exception after Enter is treated as uncertain, never as "not sent".

An unresolved payload is also remembered by SHA-256 in memory, so a second call
with the same text returns uncertain without pasting or pressing Enter. The
durable transfer row stays `sent_unconfirmed` until a human resolves it.

---

## 5. Capture

- The newest assistant message is the message container with an assistant role
  marker and the largest bottom coordinate.
- Hover point: centre of the largest text body node inside that container.
- After hover, the tree is rebuilt and the message's own Copy control must be
  found. Descendant ownership is preferred; a geometric overlay is accepted
  within tight bounds. `Copy code`, `Copy table` and similar are rejected.
- Before clicking, message identity and copy-control identity are re-checked.
- The copied text is compared token by token with the accessible body. Markdown
  fence lines are dropped for comparison only. The stored text is unchanged,
  including Persian and English characters.
- If the accessible body is empty or unreadable, the capture is refused.

---

## 6. Persistence and logging

- SQLite at `data/operator_state.db`, schema version 2. A migration backs up the
  file in the same directory first.
- Transfers store direction, source, target, time, content, SHA-256, status,
  verification time, retries and note.
- Logs: `logs/operator.log`, `logs/transfers.log`, `logs/errors.log`. Sensitive
  values are redacted; logs record lengths and hashes, not message bodies.

---

## 7. Trust boundaries

| Boundary | What is trusted | What is verified |
|---|---|---|
| Freebuff window | Process name and title | Detected through UIA; Chrome is never accepted as Freebuff |
| ChatGPT window | Chrome process | Conversation URL must contain `/c/` |
| Message body | The page's rendered text | Role marker, stable identity, copy ownership, completeness |
| Composer | The focused edit control | `SetFocus` and `HasKeyboardFocus` before any selection |
| Delivery | Nothing | Receipt text in the destination conversation |

No boundary is trusted implicitly. When a check cannot be read, the operator
stops in `HUMAN_INTERVENTION` instead of guessing.
