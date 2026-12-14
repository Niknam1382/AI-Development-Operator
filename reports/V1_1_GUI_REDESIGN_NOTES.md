# v1.1 GUI Redesign Notes

The old window was a single column with a large banner. The new window is a
three-zone control room built with PyQt6.

## Layout

```
┌──────────────────────────── HEADER ────────────────────────────┐
│ title + subtitle      state chip      clock      Start/Pause/  │
│                                                   Resume/Stop  │
├──────────────┬──────────────────────────┬──────────────────────┤
│ LEFT 310 px  │ CENTER (flexible)        │ RIGHT 360 px         │
│ Freebuff     │ six-step live cycle      │ message inspector    │
│ ChatGPT      │ direction hint           │ recent transfers     │
│ allowance    │ current operation        │ intervention panel   │
│ session info │ last error               │                      │
├──────────────┴──────────────────────────┴──────────────────────┤
│ BOTTOM: recent events + Open logs / Open folder / Settings      │
└────────────────────────────────────────────────────────────────┘
```

### Left zone
Two application cards (process identity and generation state), an allowance
card, and a session card (mode, start, hard stop, checkpoint, cycle count).
Wall-clock time, Freebuff daily hours and Freebuff session time are separate
fields and are never mixed.

### Center zone
The six steps are listed in order. Each step has a glyph and a word:
`✓ ready`, `▶ active`, `• waiting`. Steps 3 and 6 carry the transfer arrows.
Below the steps the current operation and its start time are shown, then the
last error. The step view is driven by the engine state, not by animation.

### Right zone
- Message inspector: source, method, time, characters, SHA-256 prefix, message
  identity, verified and partial flags.
- The full message is **not** shown automatically. A short note reports the
  length and the Inspect button opens a read-only dialog (monospace, LTR).
- Recent transfers: time, direction, characters, status, colour-coded and also
  labelled with the status word.
- Intervention panel: appears when a transfer is unresolved or the engine asks
  for a human. It shows source → target, timestamp, character count, hash prefix
  and status, with **Confirm delivered**, **Confirm NOT delivered** and
  **Abort this session**. Both confirmations require a second Yes/No dialog.

### Header
State chip (text + colour, never colour alone), wall-clock countdown in tabular
monospace, and the four controls. Emergency Stop is always reachable.

## Visual system
- Dark neutral background `#11141b`, elevated panels `#171c26`, border `#2a3344`.
- Accent blue `#6ea8ff`, OK green `#4cc38a`, warning `#e6b450`, danger `#ef6b7b`,
  paused violet `#b48cf2`.
- Typographic hierarchy: 20 px title, 11 px uppercase card titles, 12 px field
  names, 13 px values, 24 px clock. Technical values use a monospace face.
- Minimum size 1180×820; the layout was rendered at 1180×820 and 1360×900.

## Persian and RTL
- `devoperator/ui/i18n.py` holds every user-facing string in `fa` and `en`.
- Persian is the default (`behavior.language`), and can be changed in Settings or
  with `python main.py --lang en`.
- RTL mirrors the header, the three body zones and the bottom strip. Hashes,
  timestamps, transfer rows, the clock and the inspector dialog stay LTR.
- Font order: Vazirmatn → Segoe UI → Tahoma → Noto Sans Arabic.

## Demo / preview mode
`python main.py --demo` builds the window with `devoperator/ui/demo.py`. That
module imports no adapter, lists no window and never touches Freebuff or Chrome.
`OPERATOR_SELFTEST=1` closes the demo after 3 seconds (used by the smoke check).

## What was checked, and how
- `tests/test_gui_demo.py`: renders the demo window offscreen, checks all zones,
  the three intervention buttons, RTL direction, LTR technical values, language
  switching and two window sizes.
- Two offscreen screenshots (Persian 1360×900, English 1180×820) were inspected
  for layout, spacing, mirroring and clipping.

## Limits
The offscreen renderer in this environment has no fonts, so text appeared as
boxes. Real glyph rendering, Persian shaping and high-DPI scaling on the user's
desktop were **not** verified. The user should open `python main.py --demo` and
check the fonts, the Persian text and the 125–200 % scaling.

The GUI cannot prove that the target applications expose the expected
accessibility labels. That is engine-level work, and it stops safely if a label
is missing.
