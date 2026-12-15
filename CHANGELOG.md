# Changelog

All notable changes to AI Development Operator. Versions follow the application
version in `devoperator/__init__.py`.

---

## [1.1.2] — 2026-12-15

### Added

- `SendResult` now carries `send_attempted`, `enter_attempted`,
  `receipt_verified` and a closed `outcome`: `NOT_SENT`,
  `VERIFIED_SENT`, `UNCERTAIN_AFTER_SUBMISSION`.
- Capture completeness check: the copied text is compared with the accessible
  body of the same message. Half copies, truncated tails and code-block-only
  copies are rejected. The check fails closed when the body is unreadable.
- Positive Think verification from the accessibility tree (toggle state,
  selection item, legacy selected state, selected menu item).
- Composer focus verification before any `Ctrl+A`, for Freebuff and ChatGPT.
- Continuation verification: new conversation URL plus visible summary
  evidence; one click per adapter instance.
- In-memory guard against resubmitting an unresolved payload.
- Regression tests: `tests/test_v1_1_2_integrity.py` (30 cases) and 12 new
  completeness cases in `tests/test_hover_copy.py`.
- `config/operator_config.example.json`, `.gitignore`, Persian and English
  README, changelog, architecture and release documents.

### Fixed

- A receipt timeout no longer presses Enter a second time with the same payload.
- A send after Enter can no longer be reported as "NOT SENT"; the engine maps it
  to `sent_unconfirmed` and asks a human.
- A pixel difference is no longer accepted as proof of Think being active.
- A repeated continuation action can no longer create several chats.

---

## [1.1.1] — 2026-12-14

### Changed

- Capture is hover-scoped: hover the exact newest assistant message, wait for its
  own toolbar, click its own Copy control, then verify the copied text.
- Whole-page capture (`read_page_text`, `Ctrl+A`/`Ctrl+C`) was removed.
- Capacity and allowance are read from UI Automation nodes only.
- Message ownership rules: role markers, stable message identity, geometric
  toolbar ownership, rejection of `Copy code`, `Copy table` and similar.
- Clipboard snapshot, unique probe and restore around every copy.

### Added

- `tests/test_hover_copy.py` with 26 hover/copy cases.
- `winput.cursor_pos()` and message identity checks.

---

## [1.1] — 2026-12-15

### Added

- Hover/copy architecture: `adapters/scoping.py`, `adapters/chromium.py`.
- Persian and English user interface (`ui/i18n.py`, `ui/theme.py`), demo mode
  (`ui/demo.py`).
- Durable transfer records before each send, unresolved-transfer recovery,
  human intervention panel.
- Read-only environment preflight (`check_environment.py`).
- Deadline rule: report at 20:00, no send at or after 20:30.
- Secret redaction in logs; clipboard restore.

### Fixed

- Whole-page capture replaced by message-scoped capture.
- Any "copy" button accepted as the message copy.
- Unknown button state treated as ready.
- Chrome window accepted as Freebuff.
- Bare `chatgpt.com` URL accepted as a conversation.
- Session started at 23:50 planned a 20-hour session.

---

## [1.0] — 2026-12-14

Initial internal version. Whole-page text capture, fixed screen points and a
single copy heuristic. Superseded by 1.1. No public release was made from this
version.
