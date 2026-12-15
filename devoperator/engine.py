"""Communication engine: the Freebuff <-> ChatGPT cycle with persistence.

The engine only moves text between two applications.  It never executes
commands, never approves dialogs and never changes account settings.

Version 1.1 safety properties:
- a capture is accepted only when the adapter proved a message-scoped copy;
  whole-page text and page tails are never a message source;
- every send goes through one guarded delivery path that writes the durable
  transfer row *before* the UI send;
- no message is sent at or after the hard stop;
- an uncertain transfer blocks all further sends until a human resolves it.
"""
from __future__ import annotations

import logging
import threading
import time
import traceback
from datetime import datetime
from typing import Callable, Optional

from . import vision
from .adapters.base import (OUTCOME_NOT_SENT, ButtonState, CaptureResult,
                            failed_capture, normalize_button_state)
from .adapters.chatgpt import ChatGptAdapter
from .adapters.freebuff import FreebuffAdapter
from .config import get
from .paths import REPORT_DIR
from .statemachine import InvalidTransition, State, StateMachine
from .storage import (SENT_UNCONFIRMED, Storage, sha256_text)
from .textutil import normalize
from .timekeeper import OutsideOperatingWindow, Timekeeper

log = logging.getLogger("engine")
tlog = logging.getLogger("transfer")

IDLE = "idle"
DEADLINE = "deadline"
STOPPED = "stopped"
STATE_UNKNOWN = "state_unknown"
TIMEOUT = "timeout"


class EngineError(RuntimeError):
    pass


class OperatorEngine:
    """Owns the cycle.  All GUI interaction happens through callbacks."""

    def __init__(self, cfg: dict, storage: Storage,
                 on_update: Optional[Callable[[dict], None]] = None):
        self.cfg = cfg
        self.storage = storage
        self.on_update = on_update or (lambda status: None)

        self.freebuff = FreebuffAdapter(cfg)
        self.chatgpt = ChatGptAdapter(cfg)
        self.timekeeper = Timekeeper(
            get(cfg, "schedule.start_time", "00:00"),
            get(cfg, "schedule.stop_time", "20:30"),
            soft_checkpoint=get(cfg, "schedule.soft_report_time", "20:00"))
        self.sm = StateMachine(State.INITIALIZING, listener=self._on_transition)

        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._pause = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._session_id: Optional[str] = None
        self._cycle_id: Optional[str] = None
        self._cycle_number = 0
        self._last_error = ""
        self._last_transfer = ""
        self._allowance = ("", "")
        self._allowance_read_at = 0.0
        self._supervised_wait = False
        self._paused_from: Optional[State] = None
        self._worker_exited = False
        self._storage_released = False

        self.last_capture_preview = ""
        self.last_capture: Optional[CaptureResult] = None
        self._capture_by_app: dict[str, CaptureResult] = {}
        self._soft_report_requested = False
        self._final_report_path = ""

        self.status = {
            "mode": "SUPERVISED" if get(cfg, "behavior.supervised_mode", True) else "AUTONOMOUS",
            "phase": State.INITIALIZING.value,
            "phase_label": "READY",
            "freebuff": "not checked",
            "chatgpt": "not checked",
            "freebuff_process": "",
            "chatgpt_process": "",
            "cycle": "0",
            "last_transfer": "-",
            "last_error": "",
            "session_start": "-",
            "planned_stop": "-",
            "remaining": "-",
            "allowance_daily": "-",
            "allowance_session": "-",
            "cycles_done": 0,
            "running": False,
            "paused": False,
            "intervention": "",
            "capture_source": "-",
            "capture_method": "-",
            "capture_time": "-",
            "capture_chars": "-",
            "capture_hash": "-",
            "capture_identity": "-",
            "capture_verified": "-",
            "capture_partial": "-",
            "unresolved": 0,
            "deadline_reached": False,
            "soft_checkpoint": False,
            "worker_alive": False,
            "final_report": "-",
            "operation": "-",
            "operation_since": "-",
        }

    # ------------------------------------------------------------------ status
    def _on_transition(self, previous: State, target: State) -> None:
        from .statemachine import STATE_LABELS
        with self._lock:
            self.status["phase"] = target.value
            self.status["phase_label"] = STATE_LABELS.get(target, target.value)
        try:
            self.storage.log_event(session_id=self._session_id, state=target.value,
                                   level="INFO", message=f"{previous.value} -> {target.value}")
        except Exception:
            pass
        self._push()

    def _push(self) -> None:
        try:
            self.on_update(self.get_status())
        except Exception:
            pass

    def _set(self, **kwargs) -> None:
        with self._lock:
            self.status.update(kwargs)
        self._push()

    def get_status(self) -> dict:
        with self._lock:
            snapshot = dict(self.status)
            try:
                snapshot["unresolved"] = len(self.storage.unconfirmed_transfers())
            except Exception:
                snapshot["unresolved"] = snapshot.get("unresolved", 0)
            snapshot["worker_alive"] = bool(self._thread and self._thread.is_alive())
            snapshot["deadline_reached"] = self.timekeeper.deadline_reached()
            snapshot["soft_checkpoint"] = self.timekeeper.soft_checkpoint_reached()
        if self.timekeeper.planned_stop:
            snapshot["remaining"] = self.timekeeper.remaining_hms()
        return snapshot

    # --------------------------------------------------------------- lifecycle
    def prepare(self, resume_session: bool = False) -> str:
        """Look at the previous session and report what to do next."""
        self.storage.mark_interrupted()
        last = self.storage.last_session()
        notes = []
        unconfirmed = self.storage.unconfirmed_transfers()
        if last:
            notes.append(f"Previous session started {last['started_at']} "
                         f"ended {last['stopped_at'] or 'without a clean stop'} "
                         f"(status {last['status']}), cycles: {last['cycles_completed']}.")
            self._set(session_start=str(last["started_at"]),
                      planned_stop=str(last["planned_stop"] or "-"))
        if unconfirmed:
            row = unconfirmed[0]
            notes.append(f"Unconfirmed transfer from {row['source_app']} to "
                         f"{row['target_app']} at {row['created_at']} "
                         f"(status {row['status']}). Inspect the target app, then use the "
                         f"recovery actions.")
            self.sm.force(State.HUMAN_INTERVENTION)
            self._set(intervention="An unresolved transfer exists. Confirm delivery in the "
                                   "intervention panel before you resume.")
        else:
            self.sm.force(State.READY)
        self._detect_apps()
        return "\n".join(notes) if notes else "No previous session."

    def _safe_state(self, adapter) -> str:
        try:
            return normalize_button_state(adapter.button_state())
        except Exception:
            return ButtonState.UNKNOWN

    def _detect_apps(self) -> None:
        fb = self.freebuff.detect()
        ch = self.chatgpt.detect()
        self._set(
            freebuff=fb.detail if not fb.ok else self._state_word(self._safe_state(self.freebuff)),
            chatgpt=ch.detail if not ch.ok else self._state_word(self._safe_state(self.chatgpt)),
            freebuff_process=fb.process or "-",
            chatgpt_process=ch.process or "-",
        )
        if not fb.ok or not ch.ok:
            self._set(last_error=f"Freebuff: {fb.detail or 'ok'} | ChatGPT: {ch.detail or 'ok'}")

    @staticmethod
    def _state_word(state: str) -> str:
        return {ButtonState.GENERATING: "generating", ButtonState.READY: "ready"}.get(
            state, "unknown")

    def start(self) -> bool:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return False
            self._stop.clear()
            self._pause.clear()
            self._last_error = ""
            self._supervised_wait = False
            self._soft_report_requested = False
            self._final_report_path = ""
        fb = self.freebuff.detect()
        ch = self.chatgpt.detect()
        if not fb.ok or not ch.ok:
            self._set(last_error="Cannot start: both applications must be visible. "
                                 f"Freebuff: {fb.detail}. ChatGPT: {ch.detail}.")
            self.sm.force(State.HUMAN_INTERVENTION)
            self._set(intervention="Open Freebuff and a ChatGPT conversation, then press Start again.")
            return False
        try:
            self.timekeeper.start_session()
        except OutsideOperatingWindow as exc:
            self._set(last_error=str(exc))
            self.sm.force(State.HUMAN_INTERVENTION)
            self._set(intervention=str(exc))
            log.warning("Start refused: %s", exc)
            return False

        self._session_id = self.storage.start_session(self.timekeeper.planned_stop)
        self._cycle_number = 0
        self._capture_by_app.clear()
        self._worker_exited = False
        self._thread = threading.Thread(target=self._run, name="operator", daemon=True)
        self._thread.start()
        self._set(running=True, paused=False,
                  session_start=self.timekeeper.session_start.strftime("%Y-%m-%d %H:%M:%S"),
                  planned_stop=self.timekeeper.planned_stop.strftime("%Y-%m-%d %H:%M:%S"))
        log.info("Session %s started, planned stop %s", self._session_id, self.timekeeper.planned_stop)
        return True

    def pause(self, reason: str = "paused by user") -> None:
        if self.sm.state not in (State.SAFE_STOP, State.DEADLINE_REACHED, State.PAUSED):
            self._paused_from = self.sm.state
            self.sm.force(State.PAUSED)
        self._pause.set()
        self._supervised_wait = False
        self._set(paused=True)
        log.info("Paused: %s", reason)

    def resume(self) -> bool:
        """Resume only when it is safe.  Returns True when the worker is live."""
        unresolved = self.storage.unconfirmed_transfers()
        if unresolved:
            row = unresolved[0]
            message = (f"A transfer from {row['source_app']} to {row['target_app']} is "
                       f"unresolved. Confirm delivery in the intervention panel first.")
            self._set(last_error=message, intervention=message)
            log.warning("Resume refused: %s", message)
            return False

        alive = bool(self._thread and self._thread.is_alive())
        if not alive:
            return self._restart_worker()

        self._pause.clear()
        self._supervised_wait = False
        target = self._paused_from or State.WAIT_FREEBUFF
        if self.sm.state in (State.PAUSED, State.HUMAN_INTERVENTION):
            if target in (State.SAFE_STOP, State.DEADLINE_REACHED):
                target = State.WAIT_FREEBUFF
            self.sm.force(target)
        self._paused_from = None
        self._set(paused=False, intervention="")
        log.info("Resumed")
        return True

    def _restart_worker(self) -> bool:
        """Restart a dead worker from a validated recovery state."""
        if self.storage.closed:
            message = "The database is closed. Restart the application."
            self._set(last_error=message, intervention=message)
            return False
        if self.timekeeper.planned_stop is None:
            message = "There is no session to resume. Press Start."
            self._set(last_error=message, intervention=message)
            return False
        if self.timekeeper.deadline_reached():
            message = "The operating window has closed. Start a new session tomorrow."
            self._set(last_error=message, intervention=message)
            return False
        self._stop.clear()
        self._pause.clear()
        self.sm.force(State.WAIT_FREEBUFF)
        self._worker_exited = False
        self._thread = threading.Thread(target=self._resume_loop, name="operator",
                                        daemon=True)
        self._thread.start()
        self._set(running=True, paused=False, intervention="",
                  last_error="", worker_alive=True)
        log.info("Worker restarted from a validated state")
        return True

    def _resume_loop(self) -> None:
        try:
            self._loop(resume=True)
        except Exception as exc:  # pragma: no cover - safety net
            log.error("Resumed engine crashed: %s\n%s", exc, traceback.format_exc())
            self._fail_human(f"Engine error: {exc}")
        finally:
            self._worker_exited = True
            self._set(running=False, paused=False, worker_alive=False)

    def stop(self, emergency: bool = False) -> None:
        self._stop.set()
        self._pause.clear()
        if emergency:
            self.sm.force(State.SAFE_STOP)
            self._set(intervention="Emergency stop. No further messages are sent.")
            log.warning("EMERGENCY STOP requested")
        else:
            log.info("Safe stop requested")
        self._set(paused=False)

    def shutdown(self, timeout: float = 12.0) -> bool:
        """Ordered shutdown.  Storage closes only after the worker has stopped.

        Returns True when storage was closed safely.
        """
        self._stop.set()
        self._pause.clear()
        thread = self._thread
        if thread and thread.is_alive():
            thread.join(timeout=timeout)
            if thread.is_alive():
                log.error("Worker did not stop within %s s; storage is kept open", timeout)
                self._set(last_error="The worker did not stop. Storage is kept open. "
                                     "Close the window with the task manager if needed.")
                return False
        try:
            if self._session_id and not self.storage.closed:
                self.storage.end_session(self._session_id, "stopped", self._cycle_number)
        except Exception:
            pass
        if not self.storage.closed:
            self.storage.close()
            self._storage_released = True
        return True

    # ------------------------------------------------------------------ loop
    def _run(self) -> None:
        try:
            self._loop()
        except Exception as exc:  # pragma: no cover - safety net
            log.error("Engine crashed: %s\n%s", exc, traceback.format_exc())
            self._fail_human(f"Engine error: {exc}")
        finally:
            self._worker_exited = True
            self._set(running=False, paused=False, worker_alive=False)
            if self._session_id and not self.storage.closed:
                status = "deadline" if self.sm.state == State.DEADLINE_REACHED else "stopped"
                try:
                    self.storage.end_session(self._session_id, status, self._cycle_number)
                except Exception:
                    pass

    def _cancelled(self) -> bool:
        return self._stop.is_set()

    def _wait_if_paused(self) -> bool:
        """Return False when the loop must end."""
        while self._pause.is_set() and not self._stop.is_set():
            if self.timekeeper.deadline_reached():
                self._deadline_stop()
                return False
            time.sleep(0.5)
        return not self._stop.is_set()

    def _loop(self, resume: bool = False) -> None:
        while not self._stop.is_set():
            if not self._wait_if_paused():
                return
            if self._deadline_stop_if_needed():
                return
            if self.sm.state in (State.SAFE_STOP, State.DEADLINE_REACHED):
                return
            if self.timekeeper.soft_checkpoint_reached():
                self._soft_checkpoint_report()
                if self.sm.state in (State.SAFE_STOP, State.DEADLINE_REACHED):
                    return
                if self.sm.state is State.HUMAN_INTERVENTION:
                    return
            try:
                self._run_cycle()
            except InvalidTransition as exc:
                self._fail_human(f"State machine refused a step: {exc}")
                return
            except Exception as exc:
                log.error("Cycle failed: %s\n%s", exc, traceback.format_exc())
                self._fail_human(f"Cycle failed: {type(exc).__name__}: {exc}")
                return
            max_cycles = int(get(self.cfg, "behavior.max_cycles", 0))
            if max_cycles and self._cycle_number >= max_cycles:
                log.info("Configured cycle limit reached (%s)", max_cycles)
                self.sm.force(State.SAFE_STOP)
                self._set(intervention="Cycle limit reached. Session finished safely.")
                return
        if self.sm.state not in (State.DEADLINE_REACHED,):
            self.sm.force(State.SAFE_STOP)

    def _fail_human(self, message: str) -> None:
        self._last_error = message
        log.error("Human intervention needed: %s", message)
        try:
            self.storage.log_event(session_id=self._session_id, state=self.sm.state.value,
                                   level="ERROR", message=message)
        except Exception:
            pass
        self.sm.force(State.HUMAN_INTERVENTION)
        self._set(last_error=message, intervention=message)

    def _deadline_stop_if_needed(self) -> bool:
        """True means the loop must end now."""
        if self.timekeeper.deadline_reached():
            return self._deadline_stop()
        return False

    def _deadline_stop(self) -> bool:
        """At the hard stop: no new messages, preserve what exists, stop."""
        log.info("Deadline reached. Starting safe shutdown. No new messages will be sent.")
        self.sm.force(State.DEADLINE_REACHED)
        note = "Deadline reached. The session stopped safely. No message was sent at the stop time."
        if self._final_report_path:
            note += f" Final report saved to {self._final_report_path}."
        else:
            note += " The final report is incomplete."
        self._set(intervention=note, paused=False)
        try:
            self.storage.log_event(session_id=self._session_id,
                                   state=State.DEADLINE_REACHED.value, level="WARNING",
                                   message=note)
        except Exception:
            pass
        return True

    def _soft_checkpoint_report(self) -> None:
        """20:00 checkpoint: ask ChatGPT for one concise final report.

        Never forwards that request to Freebuff, and never sends after the hard
        stop.  The report is captured with the normal message-scoped capture and
        saved under reports/.
        """
        if self._soft_report_requested:
            return
        self._soft_report_requested = True
        prompt = get(self.cfg, "schedule.final_report_prompt", "")
        if not prompt or not get(self.cfg, "schedule.request_final_report_at_checkpoint", True):
            return
        if self.timekeeper.deadline_reached():
            return
        if not self.chatgpt.detect().ok:
            log.warning("Soft checkpoint: ChatGPT is not available; final report skipped")
            return
        log.info("Soft reporting checkpoint reached")
        state = self._wait_for_idle(self.chatgpt, "ChatGPT", max_wait=180)
        if state != IDLE:
            log.warning("Soft checkpoint: ChatGPT is not idle (%s); no report requested", state)
            return
        self._deliver(self.chatgpt, prompt, direction="operator_final_report_request",
                      source="operator", target="chatgpt",
                      next_state=State.SEND_TO_CHATGPT,
                      verify_state=State.VERIFY_CHATGPT_RECEIPT,
                      capture=None)
        if self.sm.state in (State.HUMAN_INTERVENTION, State.SAFE_STOP, State.DEADLINE_REACHED):
            return
        remaining = min(900.0, self.timekeeper.remaining_seconds())
        state = self._wait_for_idle(self.chatgpt, "ChatGPT", max_wait=max(30.0, remaining))
        if state != IDLE:
            log.warning("Soft checkpoint: the final report did not finish (%s)", state)
            self._set(final_report="incomplete")
            return
        capture = self._capture(self.chatgpt, prompt, "ChatGPT")
        if not capture.ok:
            log.warning("Soft checkpoint: the final report could not be captured: %s",
                        capture.rejection_reason())
            self._set(final_report="incomplete")
            return
        path = REPORT_DIR / f"final_report_{datetime.now():%Y%m%d_%H%M%S}.md"
        try:
            path.write_text(capture.text, encoding="utf-8")
            self._final_report_path = path.name
            self._set(final_report=path.name)
            tlog.info("Final report saved: %s (%s chars, sha=%s)", path, capture.char_count,
                      capture.sha256[:12])
            self.storage.log_event(session_id=self._session_id, state=State.WAIT_CHATGPT.value,
                                   level="INFO", message=f"Final report saved to {path.name}")
        except Exception as exc:
            log.error("Final report could not be saved: %s", exc)
        self.sm.force(State.WAIT_FREEBUFF)

    # ------------------------------------------------------------- waiting
    def _wait_for_idle(self, adapter, label: str, max_wait: Optional[float] = None) -> str:
        """Wait for positive completion evidence.  Returns an outcome code."""
        cfg = self.cfg
        checks = int(get(cfg, "timeouts.stable_checks", 3))
        gap = float(get(cfg, "timeouts.stable_gap_s", 2.5))
        limit = float(max_wait if max_wait is not None
                      else get(cfg, "timeouts.idle_max_wait_s", 3600))
        unknown_limit = float(get(cfg, "timeouts.unknown_state_limit_s", 90))
        poll = float(get(cfg, "timeouts.poll_interval_s", 1.0))
        start = time.time()
        confirmations = 0
        unknown_since: Optional[float] = None
        self._set(operation=f"Waiting for {label}", operation_since=datetime.now().strftime("%H:%M:%S"))
        while time.time() - start < limit:
            if self._stop.is_set():
                return STOPPED
            if self._pause.is_set():
                if not self._wait_if_paused():
                    return STOPPED
                start = time.time()
                continue
            if self.timekeeper.deadline_reached():
                return DEADLINE
            state = self._safe_state(adapter)
            try:
                images = adapter.transcript_images(checks, gap)
            except Exception:
                images = []
            stable = vision.stable(images) if images else False
            # Only prove the message Copy control once the app is ready and the
            # transcript is stable: the probe hovers the newest message.
            copy_ready = False
            if state == ButtonState.READY and stable:
                try:
                    copy_ready = bool(adapter.has_message_copy_control())
                except Exception:
                    copy_ready = False
            if self._pause.is_set() or self._stop.is_set():
                continue
            self._set(**{label.lower(): self._state_word(state)})
            if state == ButtonState.GENERATING:
                confirmations = 0
                unknown_since = None
            elif state == ButtonState.READY and stable and copy_ready:
                confirmations += 1
                if confirmations >= 2:
                    return IDLE
            else:
                confirmations = 0
                if state == ButtonState.UNKNOWN:
                    if unknown_since is None:
                        unknown_since = time.time()
                    elif time.time() - unknown_since > unknown_limit:
                        message = (f"{label} never reported a known completion state "
                                   f"after {int(unknown_limit)} seconds. Nothing was sent.")
                        self._last_error = message
                        log.warning(message)
                        self._set(last_error=message)
                        return STATE_UNKNOWN
                else:
                    unknown_since = None
            time.sleep(poll)
        self._last_error = f"{label} did not finish within {int(limit)} seconds"
        log.warning(self._last_error)
        self._set(last_error=self._last_error)
        return TIMEOUT

    # ------------------------------------------------------------- capture
    def _accept_capture(self, capture: CaptureResult, anchor: str, label: str) -> str:
        """Return '' when the capture may be sent, else the reason it may not."""
        if not capture.ok:
            return capture.rejection_reason()
        if len(capture.text.strip()) < self._min_chars(label):
            return f"the {label} response is too short to be a whole answer"
        if anchor and normalize(capture.text) == normalize(anchor):
            return f"the {label} capture is our own prompt, not a response"
        previous = self._capture_by_app.get(label)
        if previous is not None:
            if previous.message_identity == capture.message_identity:
                if previous.sha256 == capture.sha256:
                    return "the capture is the message that was already processed"
                return "the capture comes from the message that was already processed"
        return ""

    def _min_chars(self, label: str) -> int:
        key = f"timeouts.min_{label.lower()}_chars"
        default = 40 if label.lower() == "freebuff" else 20
        return int(get(self.cfg, key, default))

    def _capture(self, adapter, anchor: str, label: str) -> CaptureResult:
        """Capture the newest completed assistant message and prove it."""
        attempts = int(get(self.cfg, "timeouts.capture_retries", 3))
        verify_repeat = bool(get(self.cfg, "timeouts.capture_verify_repeat", True))
        last: CaptureResult = failed_capture(label.lower(), "capture was not attempted")
        for attempt in range(attempts):
            if self._stop.is_set():
                return failed_capture(label.lower(), "the session was stopped",
                                      method="")
            try:
                capture = adapter.capture_latest_response(anchor)
            except Exception as exc:
                capture = failed_capture(label.lower(), f"{type(exc).__name__}: {exc}")
            reason = self._accept_capture(capture, anchor, label)
            if reason:
                log.warning("%s capture attempt %s refused: %s", label, attempt + 1, reason)
                last = failed_capture(label.lower(), reason)
                time.sleep(float(get(self.cfg, "timeouts.capture_retry_gap_s", 1.5)))
                continue
            if verify_repeat:
                time.sleep(float(get(self.cfg, "timeouts.capture_stability_gap_s", 1.5)))
                try:
                    again = adapter.capture_latest_response(anchor)
                except Exception as exc:
                    again = failed_capture(label.lower(), str(exc))
                if again.ok and again.message_identity != capture.message_identity:
                    last = failed_capture(
                        label.lower(),
                        "the newest message changed while the capture was verified")
                    log.warning("%s capture changed during verification; retrying", label)
                    continue
                if again.ok and again.sha256 != capture.sha256:
                    log.warning("%s capture text changed during verification; using the later text",
                                label)
                    capture = again
            self.last_capture = capture
            self._capture_by_app[label] = capture
            self.last_capture_preview = capture.text[:4000]
            self._set(capture_source=label, capture_method=capture.capture_method,
                      capture_time=capture.captured_at,
                      capture_chars=str(capture.char_count),
                      capture_hash=capture.sha256[:16],
                      capture_identity=capture.message_identity[:16],
                      capture_verified="yes", capture_partial="no")
            tlog.info("%s capture accepted: %s chars, sha=%s, identity=%s, method=%s",
                      label, capture.char_count, capture.sha256[:12],
                      capture.message_identity[:12], capture.capture_method)
            return capture
        self._last_error = f"Could not capture the {label} response: {last.rejection_reason()}"
        self._set(capture_source=label, capture_chars="-", capture_hash="-",
                  capture_identity="-", capture_verified="no",
                  capture_method=last.capture_method or "-")
        log.error(self._last_error)
        return last

    # ------------------------------------------------------------- cycle
    def _run_cycle(self) -> None:
        self._cycle_number += 1
        anchor_fb = self._last_sent_to_freebuff()
        anchor_gpt = self._last_sent_to_chatgpt()

        if self.sm.state == State.READY:
            self.sm.force(State.WAIT_FREEBUFF)
        if self.sm.state != State.WAIT_FREEBUFF:
            self.sm.force(State.WAIT_FREEBUFF)
        self._set(cycle=str(self._cycle_number))

        self._cycle_id = self.storage.open_cycle(self._session_id, self._cycle_number)
        log.info("Cycle %s started", self._cycle_number)
        self._read_allowance()

        # 1) wait for Freebuff
        self._set(operation="Step 1 of 6: waiting for Freebuff",
                  operation_since=datetime.now().strftime("%H:%M:%S"))
        if not self.freebuff.detect().ok:
            raise EngineError("Freebuff window disappeared")
        outcome = self._wait_for_idle(self.freebuff, "Freebuff")
        if outcome == DEADLINE:
            self._deadline_stop()
            return
        if outcome == STOPPED:
            return
        if outcome != IDLE:
            self._fail_human("Freebuff did not report a safe completion state. "
                             "Nothing was sent.")
            return

        # 2) capture the Freebuff report
        self.sm.transition(State.CAPTURE_FREEBUFF)
        self._set(operation="Step 2 of 6: capturing the Freebuff message",
                  operation_since=datetime.now().strftime("%H:%M:%S"))
        report = self._capture(self.freebuff, anchor_fb, "Freebuff")
        if not report.ok:
            self._fail_human("The Freebuff response could not be captured safely "
                             f"({report.rejection_reason()}). Nothing was sent.")
            return
        self.sm.transition(State.VERIFY_FREEBUFF_CAPTURE)

        # 3) send to ChatGPT (capacity check first)
        if get(self.cfg, "timeouts.capacity_check", True) and self.chatgpt.is_capacity_blocked():
            self.sm.transition(State.HANDLE_CHATGPT_CAPACITY)
            if not self._handle_capacity(report):
                return
        else:
            self._deliver(self.chatgpt, report.text, direction="freebuff_to_chatgpt",
                          source="freebuff", target="chatgpt",
                          next_state=State.SEND_TO_CHATGPT,
                          verify_state=State.VERIFY_CHATGPT_RECEIPT,
                          capture=report)
            if self.sm.state in (State.HUMAN_INTERVENTION, State.SAFE_STOP, State.DEADLINE_REACHED):
                return
        self._set(last_transfer=f"Freebuff -> ChatGPT ({report.char_count} chars, "
                                f"sha {report.sha256[:10]})")
        tlog.info("freebuff->chatgpt %s chars sha=%s", report.char_count, report.sha256)
        if self._supervised_pause("Freebuff report sent to ChatGPT. Check it, then press Resume."):
            return

        # 4) wait for ChatGPT
        self.sm.transition(State.WAIT_CHATGPT)
        self._set(operation="Step 4 of 6: waiting for ChatGPT",
                  operation_since=datetime.now().strftime("%H:%M:%S"))
        outcome = self._wait_for_idle(self.chatgpt, "ChatGPT")
        if outcome == DEADLINE:
            self._deadline_stop()
            return
        if outcome == STOPPED:
            return
        if outcome != IDLE:
            if self.chatgpt.is_capacity_blocked():
                self.sm.transition(State.HANDLE_CHATGPT_CAPACITY)
                if not self._handle_capacity(report):
                    return
            else:
                self._fail_human("ChatGPT did not report a safe completion state. "
                                 "Nothing was sent to Freebuff.")
                return

        # 5) capture ChatGPT instruction
        self.sm.transition(State.CAPTURE_CHATGPT)
        self._set(operation="Step 5 of 6: capturing the ChatGPT message",
                  operation_since=datetime.now().strftime("%H:%M:%S"))
        instruction = self._capture(self.chatgpt, anchor_gpt, "ChatGPT")
        if not instruction.ok:
            self._fail_human("The ChatGPT response could not be captured safely "
                             f"({instruction.rejection_reason()}). Nothing was sent to Freebuff.")
            return
        self.sm.transition(State.VERIFY_CHATGPT_CAPTURE)

        # 6) send to Freebuff
        self._deliver(self.freebuff, instruction.text, direction="chatgpt_to_freebuff",
                      source="chatgpt", target="freebuff",
                      next_state=State.SEND_TO_FREEBUFF,
                      verify_state=State.VERIFY_FREEBUFF_RECEIPT,
                      capture=instruction)
        if self.sm.state in (State.HUMAN_INTERVENTION, State.SAFE_STOP, State.DEADLINE_REACHED):
            return

        self._set(last_transfer=f"ChatGPT -> Freebuff ({instruction.char_count} chars, "
                                f"sha {instruction.sha256[:10]})")
        tlog.info("chatgpt->freebuff %s chars sha=%s", instruction.char_count, instruction.sha256)

        self.storage.close_cycle(self._cycle_id, "done")
        done = self.storage.completed_cycles(self._session_id)
        self._set(cycles_done=done)
        log.info("Cycle %s finished. Completed cycles: %s", self._cycle_number, done)
        if self._supervised_pause(
                "Full cycle finished. Check that Freebuff received the correct instruction, "
                "then press Resume."):
            return
        self.sm.force(State.WAIT_FREEBUFF)

    def _supervised_pause(self, message: str) -> bool:
        """In supervised mode, wait for the user before the next transfer.

        Returns True when the cycle must stop (stop pressed or deadline).
        """
        if not get(self.cfg, "behavior.supervised_mode", True):
            return False
        if self._stop.is_set():
            return True
        log.info("Supervised checkpoint: %s", message)
        self._set(intervention=message)
        self.pause("supervised checkpoint")
        while self._pause.is_set() and not self._stop.is_set():
            if self.timekeeper.deadline_reached():
                self._deadline_stop()
                return True
            time.sleep(0.5)
        return self._stop.is_set()

    # --------------------------------------------------------- guarded delivery
    def _deliver(self, adapter, text: str, *, direction: str,
                 source: str, target: str, next_state: State, verify_state: State,
                 capture: Optional[CaptureResult]) -> None:
        """The one delivery path.  Durable row first, then the UI send."""
        if not text.strip():
            self._fail_human("Refused to send an empty message.")
            return
        if self.timekeeper.deadline_reached():
            self._fail_human("The operating window has closed. No message is sent at or "
                             "after the hard stop.")
            return
        unresolved = self.storage.unconfirmed_transfers()
        if unresolved:
            row = unresolved[0]
            self._fail_human(
                "A previous transfer from "
                f"{row['source_app']} to {row['target_app']} is unresolved "
                f"(status {row['status']}). Confirm delivery in the intervention panel "
                "before any further send.")
            return

        digest = sha256_text(text)
        identity = capture.message_identity if capture else ""
        previous = self.storage.last_transfer(direction)
        if previous and previous["status"] == "verified" and previous["sha256"] == digest:
            same_message = (previous["message_identity"] or "") == identity and bool(identity)
            if same_message:
                self._fail_human(
                    "This exact message was already delivered in this direction. "
                    "It is not sent twice.")
                return
            log.info("Identical text with a new message identity is allowed (%s)", direction)

        transfer_id = self.storage.create_transfer(
            cycle_id=self._cycle_id or "", session_id=self._session_id or "",
            direction=direction, source_app=source, target_app=target,
            content=text,
            capture_method=capture.capture_method if capture else "",
            message_identity=identity)
        if self.sm.can(next_state):
            self.sm.transition(next_state)
        else:
            self.sm.force(next_state)
        self._set(last_transfer=f"prepared {source} -> {target}",
                  operation=f"Sending to {target}",
                  operation_since=datetime.now().strftime("%H:%M:%S"))

        result = None
        try:
            self.storage.set_transfer_status(transfer_id, "sending")
            result = adapter.send_message(text)
        except Exception as exc:
            log.error("Send to %s failed: %s", target, exc)
            result = None

        if result is not None and result.ok and result.verified:
            self.storage.set_transfer_status(transfer_id, "verified",
                                             retries=result.retries,
                                             note=getattr(result, "detail", ""),
                                             verified=True)
            if self.sm.can(verify_state):
                self.sm.transition(verify_state)
            self._set(last_error="")
            tlog.info("transfer verified: %s %s -> %s sha=%s", direction, source, target, digest)
            return

        detail = getattr(result, "detail", "no result") if result else "exception during send"
        outcome = getattr(result, "outcome", "") if result else ""
        # Only a proven pre-Enter outcome may ever be reported as "not sent".
        # An exception, or any result whose Enter was attempted, is uncertain.
        definite_no_send = outcome == OUTCOME_NOT_SENT
        status = "failed_before_send" if definite_no_send else SENT_UNCONFIRMED
        note = detail if not outcome else f"{detail} [{outcome}]"
        self.storage.set_transfer_status(transfer_id, status,
                                         retries=getattr(result, "retries", 0),
                                         note=note)
        self.sm.force(State.HUMAN_INTERVENTION)
        if definite_no_send:
            tlog.error("transfer not sent: %s -> %s : %s", source, target, detail)
            self._set(
                last_error=f"The message was NOT sent to {target} ({detail}).",
                intervention=(
                    f"Transfer from {source} to {target} did not happen ({detail}). "
                    "The payload is preserved. Fix the cause, then press Resume."))
        else:
            tlog.error("transfer unconfirmed: %s -> %s : %s", source, target, detail)
            self._set(
                last_error=f"The message may not have reached {target} ({detail}).",
                intervention=(
                    f"Transfer from {source} to {target} is uncertain ({detail}). "
                    "Look at the destination, then use the intervention panel to confirm "
                    "delivered or not delivered. Nothing is resent automatically."))

    # ------------------------------------------------------------- capacity
    def _handle_capacity(self, report: CaptureResult) -> bool:
        """Continue the ChatGPT conversation, then use the guarded delivery path."""
        log.warning("ChatGPT capacity state detected")
        self.storage.log_event(session_id=self._session_id, state=State.HANDLE_CHATGPT_CAPACITY.value,
                               level="WARNING", message="ChatGPT conversation reached capacity")
        if not get(self.cfg, "behavior.allow_new_chat_fallback", True):
            self._fail_human("The ChatGPT conversation is full. Start a new chat by hand, "
                             "then press Resume. The Freebuff report is preserved.")
            return False

        continued = False
        if get(self.cfg, "behavior.use_special_continuation", True):
            continued = self.chatgpt.start_special_continuation()
            if continued:
                log.info("Special continuation produced a verified new conversation")
        if not continued:
            attempted = bool(getattr(self.chatgpt, "continuation_was_attempted",
                                     lambda: False)())
            if attempted:
                # The control was clicked once.  Do not create a second chat by
                # a blind fallback; keep the report and ask the human.
                self._fail_human(
                    "The special continuation was activated but its context could not "
                    "be verified. The Freebuff report is preserved and nothing was sent. "
                    "Inspect the new ChatGPT chat, then press Resume or use New Chat by hand.")
                return False
            log.warning("Falling back to the ordinary New Chat control")
            if not self.chatgpt.open_new_chat():
                self._fail_human("The ChatGPT conversation is full and no new chat could be "
                                 "opened. The Freebuff report is preserved; nothing was sent twice.")
                return False
        if self.chatgpt.is_capacity_blocked():
            self._fail_human("The new ChatGPT chat still reports a capacity problem. "
                             "Please inspect it.")
            return False
        if get(self.cfg, "behavior.activate_think_in_new_chat", True):
            if not self.chatgpt.activate_think():
                self.chatgpt.expect_new_conversation(False)
                self._fail_human("Think mode could not be verified in the new ChatGPT chat. "
                                 "The report was NOT sent. Enable Think by hand, then press Resume.")
                return False
            log.info("Think mode verified in the new chat")

        self._deliver(self.chatgpt, report.text, direction="freebuff_to_chatgpt_new_chat",
                      source="freebuff", target="chatgpt",
                      next_state=State.SEND_TO_CHATGPT,
                      verify_state=State.VERIFY_CHATGPT_RECEIPT,
                      capture=report)
        if self.sm.state in (State.HUMAN_INTERVENTION, State.SAFE_STOP, State.DEADLINE_REACHED):
            return False
        self.sm.force(State.WAIT_CHATGPT)
        self._set(last_transfer=f"Freebuff -> ChatGPT new chat ({report.char_count} chars)")
        return True

    # ------------------------------------------------------------- anchors
    def _last_sent_to_chatgpt(self) -> str:
        row = self.storage.last_transfer("freebuff_to_chatgpt")
        if row:
            return row["content"]
        seed = get(self.cfg, "bootstrap.initial_freebuff_prompt", "") or ""
        return seed

    def _last_sent_to_freebuff(self) -> str:
        row = self.storage.last_transfer("chatgpt_to_freebuff")
        return row["content"] if row else ""

    # ------------------------------------------------------------- allowance
    def _read_allowance(self) -> None:
        """Low-frequency, read-only allowance read.  Never touches Wallet."""
        interval = float(get(self.cfg, "timeouts.allowance_interval_s", 900))
        now = time.time()
        if now - self._allowance_read_at < interval:
            return
        self._allowance_read_at = now
        try:
            daily, session = self.freebuff.allowance()
        except Exception:
            return
        if not daily and not session:
            return
        old_daily, _old_session = self._allowance
        self._allowance = (daily or "", session or "")
        self._set(allowance_daily=daily or "-", allowance_session=session or "-")
        try:
            self.storage.record_allowance(daily or "", session or "")
        except Exception:
            pass
        if old_daily and daily and old_daily != daily:
            log.warning("Daily allowance changed: %s -> %s", old_daily, daily)

    # ------------------------------------------------------------- recovery API
    def unresolved_transfers(self) -> list[dict]:
        rows = []
        for row in self.storage.unconfirmed_transfers():
            details = self.storage.get_transfer_details(row["id"]) or {}
            rows.append(details)
        return rows

    def resolve_transfer(self, transfer_id: str, delivered: bool, *, actor: str = "operator",
                         note: str = "") -> bool:
        """Human-authorized resolution of an uncertain transfer."""
        if delivered:
            ok = self.storage.resolve_transfer_as_delivered(transfer_id, actor=actor, note=note)
        else:
            ok = self.storage.resolve_transfer_as_not_delivered(transfer_id, actor=actor, note=note)
        if ok:
            for adapter in (self.freebuff, self.chatgpt):
                clear = getattr(adapter, "clear_uncertain_sends", None)
                if callable(clear):
                    try:
                        clear()
                    except Exception:
                        pass
            self._set(intervention="", last_error="",
                      unresolved=len(self.storage.unconfirmed_transfers()))
            if self.sm.state is State.HUMAN_INTERVENTION:
                self.sm.force(State.PAUSED)
                self._pause.set()
                self._set(paused=True)
        return ok

    def captures_for_display(self) -> dict:
        return {app: {"source": cap.source_app, "method": cap.capture_method,
                      "time": cap.captured_at, "chars": cap.char_count,
                      "hash": cap.sha256, "identity": cap.message_identity,
                      "verified": cap.verified, "partial": cap.is_partial}
                for app, cap in self._capture_by_app.items()}
