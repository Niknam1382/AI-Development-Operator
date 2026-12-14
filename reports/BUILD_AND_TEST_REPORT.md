# Build and Test Report — v1.1

Supersedes the v1.0 report. The v1.0 text claimed a restored clipboard and a
"no new cycle" rule at the stop time; both were untrue and are now implemented
and tested.

## Environment

- Windows 10/11, Python 3.12.0 (paths and shell: Git Bash)
- PyQt6 6.11.0, uiautomation 2.0.29, pyperclip 1.11.0, Pillow 11.3.0,
  pytest 8.4.2
- Project: `C:\Users\nik0228\Desktop\AI-Development-Operator`
- Source baseline: `snapshots/source_baseline_20261215_005851.zip`
  with `snapshots/SOURCE_HASHES_BASELINE.txt`

## Commands

```
python -m pytest tests -q
```

Result: **118 passed in 3.4 s**.

Focused checkpoints used during the work:

| Checkpoint | Command | Result |
|-----------|---------|--------|
| A capture safety | `pytest tests/test_capture_safety.py -q` | pass |
| B completion | `pytest tests/test_completion_states.py -q` | pass |
| C delivery/recovery | `pytest tests/test_transfer_recovery.py -q` | pass |
| C capacity guard | `pytest tests/test_engine_transfers.py -q` | pass |
| E deadline/window/shutdown | `pytest tests/test_deadline_checkpoint.py -q` | pass |
| F GUI demo | `pytest tests/test_gui_demo.py -q` | pass (offscreen) |

The original 53 tests are kept. Five were adapted because the public API changed
on purpose: `_capture` now returns a `CaptureResult` instead of
`(partial, text)`, `_deliver` no longer takes `anchor/partial/note`, and the
schedule now refuses a start after the stop time. Every adapted test asserts a
stronger property than before.

## Smoke checks

| Check | Command | Observed |
|-------|---------|----------|
| GUI demo launch | `OPERATOR_SELFTEST=1 python main.py --demo` | window opened, closed itself, exit 0 |
| Dashboard migration | `Storage(copy_of_db)` | schema 2, 2 events preserved, no data loss |
| Import surface | `python check_environment.py` | not run (needs live windows); imports verified by tests |

## What changed

See `reports/V1_1_CORRECTIVE_IMPLEMENTATION_AND_ACCEPTANCE_REPORT.md` for the
defect-by-defect table. Summary:

- new modules: `adapters/scoping.py`, `adapters/chromium.py`,
  `ui/i18n.py`, `ui/theme.py`, `ui/demo.py`
- rewritten: `engine.py`, `timekeeper.py`, `storage.py`,
  `adapters/base.py`, `adapters/chatgpt.py`, `adapters/freebuff.py`,
  `ui/main_window.py`, `main.py`
- extended: `uia.py` (converted tree + cache), `clipboard.py` (snapshot/restore),
  `config.py` (new defaults)
- docs: this file, `KNOWN_LIMITATIONS.md`, `README_FA.md`, the two v1.1 reports

## Not verified

- No live Freebuff or ChatGPT interaction.
- No real message transfer.
- No real continuation or Think verification.
- GUI rendering was offscreen only, and the renderer had no fonts. Layout, RTL
  and control visibility were checked; glyphs were not.
- No performance measurement.

## Verdict

`PARTIALLY READY — SPECIFIC P1 DEFECTS REMAIN`.

P0: all four closed. P1: implemented and unit-tested; live UI verification is
still required before a supervised end-to-end run.
