# AI Development Operator

**Version 1.1.2** — a desktop communication orchestrator for Windows.

---

## 1. Introduction

AI Development Operator moves text between two desktop applications:

- **ChatGPT** (in Chrome): the technical brain and project manager.
- **Freebuff Desktop**: the coding and execution agent.

The program watches for a finished response, copies that exact message, sends it
to the other application, waits for the reply, and then repeats the cycle. It
exists so that you do not have to copy and paste messages by hand.

It is **not** an autonomous coding agent. It does not execute commands found in
messages. It does not approve dialogs. It does not touch account, subscription
or billing settings. It only moves text and records state.

> **Warning:** this version is ready for supervised validation, but it must not
> be used unattended until it passes a live test against the real Freebuff and
> ChatGPT interfaces.

---

## 2. Implemented capabilities

| Capability | Status |
|---|---|
| Freebuff window detection by process name | Implemented, unit tested |
| Chrome detection and ChatGPT conversation URL check (`/c/`) | Implemented, unit tested |
| Per-message hover and copy | Implemented, not verified live |
| Message identity and capture completeness validation | Implemented, unit tested |
| Clipboard integrity (unique probe and restore) | Implemented, unit tested |
| Safe delivery: Enter once, no automatic resend | Implemented, unit tested |
| Explicit uncertain-send state and human decision | Implemented, unit tested |
| Duplicate-payload protection | Implemented, unit tested |
| Conversation continuation with summary evidence | Implemented, not verified live |
| Positive Think verification from the accessibility tree | Implemented, not verified live |
| Supervised mode (stop after each transfer) | Implemented |
| Emergency stop | Implemented |
| Durable operation journal in SQLite | Implemented |
| Deadline management (report at 20:00, hard stop at 20:30) | Implemented, unit tested |
| Persian right-to-left GUI | Implemented, rendered offscreen only |
| Demo mode with fake data | Implemented |

Anything marked "not verified live" has only been tested with a simulated
accessibility tree.

---

## 3. Architecture

```
PyQt6 GUI
   |
OperatorEngine -------- Storage (SQLite: sessions, transfers, events)
   |        \
Freebuff     ChatGPT          Timekeeper (window and deadline)
Adapter      Adapter
   \         /
   ChromiumAdapter (shared)
   hover, copy, composer focus, send, receipt
     |        |          |          |
   uia.py  winput.py  clipboard  vision
```

Key modules:

- `devoperator/engine.py` — cycle state machine.
- `devoperator/adapters/chromium.py` — shared interaction layer for both apps.
- `devoperator/adapters/scoping.py` — message ownership, copy-control ownership,
  completeness comparison.
- `devoperator/adapters/chatgpt.py` — Think verification and continuation.
- `devoperator/uia.py` — converted Windows UI Automation tree with a short cache.
- `devoperator/winput.py` — pointer, keyboard, focus, `press_enter`.
- `devoperator/clipboard.py` — transactional clipboard snapshot and restore.
- `devoperator/storage.py` — SQLite, schema version 2, safe additive migration.
- `devoperator/timekeeper.py` — daily operating window and hard stop.
- `devoperator/logging_setup.py` — three rotating logs with secret redaction.

---

## 4. Requirements

- Windows 10 or Windows 11, 64-bit.
- Python 3.10 or newer. Tested with **Python 3.12**.
- Freebuff Desktop, open and signed in.
- Google Chrome with an open ChatGPT conversation (URL containing `/c/`).
- Windows UI Automation available.
- A working clipboard.

Linux and macOS are not supported.

---

## 5. Installation

```bash
git clone https://github.com/Niknam1382/AI-Development-Operator.git
cd AI-Development-Operator
python -m venv .venv
```

Activate the environment (Git Bash):

```bash
source .venv/Scripts/activate
```

Install dependencies:

```bash
python -m pip install -r requirements.txt
```

Start:

```bash
run_operator.bat
```

or:

```bash
python main.py
```

The application creates `config/operator_config.json` on first run from its
defaults. A sanitized example is at `config/operator_config.example.json`; copy
it to `config/operator_config.json` if you want to edit it before the first run.

---

## 6. First run

1. Open Freebuff Desktop.
2. Open Chrome and activate the ChatGPT conversation tab.
3. Keep both windows visible.
4. Run the read-only preflight:

   ```bash
   python check_environment.py
   ```

   It reports windows, processes, the conversation URL and the copy control. It
   sends nothing and does not move the pointer.
5. Read the output. If either application is "NOT FOUND", do not start.
6. Look at the interface with fake data:

   ```bash
   python main.py --demo
   ```

7. Start the real interface in supervised mode (the default) and save the initial
   Freebuff prompt in Settings.
8. Press **Start**.
9. Check the first transfer yourself in the destination.
10. Do not enable automatic mode until one full cycle has succeeded under your
    supervision.

---

## 7. Operation

- **Start** — begins a session. Nothing runs before this press.
- **Pause / Resume** — stops or continues the cycle.
- **Emergency Stop** — stops the worker.
- **Supervised mode (default)** — stops after each transfer so you can look at
  the result, then you press Resume.
- **Automatic mode** — continues between cycles. Use only after supervised
  acceptance.
- **Message inspector** — shows captured text, method, time, character count and
  SHA-256. The preview stays hidden until you press Inspect.
- **Transfer history** — recent transfers and their status.
- **Unresolved transfer** — the human intervention panel opens and asks for your
  decision.

The daily window is 00:00 to 20:30. At 20:00 the operator asks ChatGPT once for a
short final report. At and after 20:30 no message is sent.

### Send outcomes

| Outcome | Meaning |
|---|---|
| `NOT SENT` | Proven that nothing was submitted. Every attempt failed before Enter. |
| `VERIFIED SENT` | Enter was pressed and the text was seen in the destination. |
| `UNCERTAIN AFTER SUBMISSION` | Enter may have been accepted, but no receipt was proven. |

An uncertain send is never resent automatically. You decide: confirm delivery,
confirm non-delivery, or end the session.

---

## 8. Message safety

1. Find the newest assistant response.
2. Hover over that exact message.
3. Wait for its own toolbar.
4. Find the Copy control owned by that message.
5. Copy the full text.
6. Validate completeness and identity against the same message.

Hard rules:

- No whole-page `Ctrl+A` / `Ctrl+C` capture.
- No transcript-tail extraction.
- `Copy code`, `Copy table`, `Copy link` and similar controls are rejected.
- A half copy, a truncated tail or a code-block-only copy is rejected.
- If the accessible body cannot be read, the capture fails closed.

Before any `Ctrl+A`, the composer must prove keyboard focus. If focus is not
proven, no selection runs and nothing is sent.

---

## 9. Privacy and security

- The operator uses no remote AI API.
- It does not read browser cookies, credentials or profiles.
- It does not execute commands from messages.
- It works only with visible, signed-in desktop applications.
- Logs redact sensitive values and record lengths and hashes, not message text.
- The local SQLite database may contain message text. Protect the project folder
  and `data/operator_state.db`.
- The clipboard briefly holds message text. It is restored afterwards, but other
  programs can read it in that moment.
- Public releases must not include runtime databases, logs or conversation
  screenshots.

No absolute security claim is made.

---

## 10. Testing

```bash
python -m pytest tests -q
```

Recorded result for 1.1.2: **190 passed**.

```bash
python -m compileall -q devoperator check_environment.py main.py
OPERATOR_SELFTEST=1 QT_QPA_PLATFORM=offscreen python main.py --demo
```

Test types: unit tests, simulated-UI adapter tests, GUI demo rendering, a
read-only real-window preflight, and — not done — a real end-to-end transfer.

**190 simulated tests do not prove that desktop automation works live.**

---

## 11. Known limitations

- Real Freebuff/ChatGPT accessibility labels are environment-dependent and
  unverified.
- Message-level hover/copy has no live acceptance yet.
- No real end-to-end transfer has been verified.
- Special continuation behaviour may vary with the ChatGPT interface.
- Think state must be positively verified; otherwise the operator stops.
- Window layout and DPI can affect UI automation.
- Exactly-once delivery is not claimed. The guarantee is at-least-once with
  explicit uncertainty and a human decision.
- The application is not cleared for unattended operation.
- No EXE is built.

See `reports/KNOWN_LIMITATIONS.md`.

---

## 12. Release status

Version 1.1.2 is ready for supervised validation, but it must not be used
unattended until it passes a live test against the real Freebuff and ChatGPT
interfaces.

- Version: `1.1.2` (tag `v1.1.2`)
- Acceptance report: `reports/V1_1_2_DELIVERY_AND_CAPTURE_INTEGRITY_REPORT.md`
- Release notes: `docs/release/V1.1.2_RELEASE_NOTES_FA.md`
- History: `CHANGELOG.md`

---

## 13. Troubleshooting

| Symptom | Likely cause | Action |
|---|---|---|
| Freebuff not found | App closed or process name differs | Open Freebuff; check `ui.freebuff_process` |
| Chrome not found | Chrome closed | Open Chrome |
| No active ChatGPT conversation | Active tab has no `/c/` URL | Activate the conversation tab |
| Accessibility controls unavailable | UIA not exposed for that window | Resize the window, run the preflight again |
| Hover toolbar never appears | Pointer did not land on message text | Raise `behavior.hover_delay_s` |
| Copy control ambiguous | Several copy controls visible | The operator stops; inspect the message yourself |
| Clipboard error | Another program holds the clipboard | Close clipboard managers |
| Composer focus failure | Window not in the foreground | Activate the window and resume |
| Uncertain send | No receipt within the timeout | Look at the destination and pick one of three options |
| Human intervention required | A safety precondition failed | Check the destination; nothing is resent automatically |
| Dependency install error | Network or Python version | `python -m pip install -r requirements.txt` |
| GUI does not open | Display or PyQt6 problem | Run `python main.py --demo`, read `logs/errors.log` |

---

## 14. License and contribution

This project currently has **no open-source license**. There is no `LICENSE`
file, because choosing a license is the owner's decision and was not made
automatically in this release.

Common options: MIT (simple and permissive), Apache-2.0 (permissive with a
patent clause), GPL-3.0 (copyleft), or no license (all rights reserved). Until a
license is added, assume all rights are reserved and do not redistribute.
External contributions are not accepted yet because contribution terms are not
defined.

---

## Repository layout

```
AI-Development-Operator/
├── README.md            # Persian (default)
├── README_EN.md         # this file
├── CHANGELOG.md
├── requirements.txt
├── run_operator.bat
├── check_environment.py
├── main.py
├── config/operator_config.example.json
├── devoperator/         # adapters, UI, core modules
├── tests/
├── docs/                # architecture, operations, release
└── reports/
```

`data/`, `logs/` and `snapshots/` are not in the public repository. The program
creates them on your machine at runtime.
