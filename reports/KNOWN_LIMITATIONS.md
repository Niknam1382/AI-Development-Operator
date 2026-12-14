# Known Limitations — v1.1

This file replaces the v1.0 text. It states only what is true after the v1.1
corrective work.

---

## 1. No live verification in this version

No real Freebuff→ChatGPT or ChatGPT→Freebuff message was sent while building
v1.1. The first real cycle must be supervised by the user.

The accessibility labels used by the adapters are assumptions taken from the
earlier audit:

- the assistant message exposes a "Copy message" control;
- the composer exposes "Stop generating" / "Send message" buttons;
- the capacity banner may expose a special continuation control;
- a "New chat" control exists in the UIA tree;
- the Think control exposes a toggle or a visible change.

If a label is missing or different, the operator stops in `HUMAN_INTERVENTION`
and sends nothing. That is the intended failure mode. It does mean the operator
may not complete a cycle on a future version of either UI until the labels are
re-checked.

## 2. Special continuation is not proven

The continuation route is a single deliberate click followed by a composer
check. It was tested with a fake adapter only. It has **not** been run against
the real ChatGPT UI, so continuity of context is not proven.

## 3. Delivery guarantee

Exactly-once delivery is not claimed. The guarantee is at-least-once with
explicit uncertainty and a human resolution step. A crash between Enter and the
receipt check leaves the transfer in `sent_unconfirmed`; the operator will not
resend it automatically.

## 4. Receipt verification

A receipt is accepted when the exact text appears in the conversation region and
not only in the composer. If the page renders the text differently (for example
by collapsing whitespace beyond recognition, or in a virtualised list), the
receipt check can fail and the operator will stop safely.

## 5. Clipboard

The clipboard is snapshotted and restored around capture, diagnostics and send.
This needs a working Windows clipboard. If another program holds the clipboard,
the operation fails and the operator stops; it does not continue with an
unknown clipboard.

## 6. UIA performance

The converted accessibility tree is cached for 0.4 s. No profiling was done, so
there is no measured performance claim. Polling cadence is bounded by
`timeouts.poll_interval_s`.

## 7. Schedule and deadline

- A session may start only between `schedule.start_time` (00:00) and
  `schedule.stop_time` (20:30). Starting outside that window is refused with an
  explanation; it never rolls the stop to the next day.
- At 20:00 the operator asks ChatGPT once for a short final report.
- At 20:30 no message is sent, no work starts, and an unfinished report is
  recorded as incomplete.
- The report uses the Freebuff daily allowance only indirectly; the operator does
  not touch Wallet, subscription or model settings.

## 8. Allowance display

Freebuff daily hours and session time are read from the sidebar at most once
every 15 minutes. They are display values. The operator does not stop a session
because of an allowance reading; the wall clock is the only hard stop.

## 9. GUI

- Persian and English are both supported; Persian is the default.
- The layout was checked offscreen at 1180×820 and 1360×900. Real font shaping,
  Vazirmatn installation and high-DPI scaling were not verified on the desktop.
- The message preview is hidden until the user presses Inspect.

## 10. Packaging

There is no EXE. The reliable delivery is `run_operator.bat` and `main.py`. No
automatic startup, scheduled task, service or telemetry is installed.

## 11. Database

Schema version 2 adds capture metadata and resolution fields. The migration is
additive, backs up the database in the same folder first, and preserves all old
rows. Reverting to v1.0 is possible by restoring that backup; the v1.0 code does
not read the new columns.

## 12. Not implemented on purpose

- No Wallet, payments, billing, subscription, auto-renew or model changes.
- No automatic dialog approval or CAPTCHA solving.
- No execution of commands received from any transferred message.
- No hidden or remote control endpoints.
