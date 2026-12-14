"""Wall-clock schedule handling: operating window, soft checkpoint, hard stop.

Version 1.1 changes the stop rule.  The old code rolled the planned stop to the
next day when Start was pressed after 20:30, which could plan a 20-hour session.
Now a session may only start *inside* the operating window (start_time ..
stop_time), and the planned stop is always the same day's stop_time.
"""
from __future__ import annotations

from datetime import datetime, time as dtime, timedelta
from typing import Callable, Optional


class OutsideOperatingWindow(RuntimeError):
    """Start was pressed before the window opened or after the hard stop."""


def parse_hhmm(value: str) -> dtime:
    hh, mm = value.strip().split(":")
    return dtime(int(hh), int(mm))


class Timekeeper:
    def __init__(self, start: str, stop: str, now_fn: Optional[Callable[[], datetime]] = None,
                 soft_checkpoint: str = "20:00"):
        self.start_time = parse_hhmm(start)
        self.stop_time = parse_hhmm(stop)
        self.soft_time = parse_hhmm(soft_checkpoint)
        self._now = now_fn or datetime.now
        self.session_start: Optional[datetime] = None
        self.planned_stop: Optional[datetime] = None
        self.soft_checkpoint: Optional[datetime] = None

    # ------------------------------------------------------------ window rules
    def window_state(self) -> str:
        """'before_start', 'open' or 'after_stop' for the current moment."""
        now = self._now()
        if now.time() < self.start_time:
            return "before_start"
        if now.time() >= self.stop_time:
            return "after_stop"
        return "open"

    def allowed_to_start(self) -> bool:
        return self.window_state() == "open"

    def window_message(self) -> str:
        state = self.window_state()
        if state == "before_start":
            return (f"The operating window opens at {self.start_time.strftime('%H:%M')}. "
                    f"It is {self._now():%H:%M} now.")
        if state == "after_stop":
            return (f"The operating window closed at {self.stop_time.strftime('%H:%M')}. "
                    f"It is {self._now():%H:%M} now. Do not start a session that would "
                    f"run into the next day.")
        return ""

    def start_session(self) -> datetime:
        if not self.allowed_to_start():
            raise OutsideOperatingWindow(self.window_message())
        self.session_start = self._now()
        self.planned_stop = datetime.combine(self.session_start.date(), self.stop_time)
        self.soft_checkpoint = datetime.combine(self.session_start.date(), self.soft_time)
        if self.soft_checkpoint > self.planned_stop:
            self.soft_checkpoint = self.planned_stop
        return self.session_start

    def restore(self, session_start: datetime, planned_stop: datetime) -> None:
        self.session_start = session_start
        self.planned_stop = planned_stop
        self.soft_checkpoint = datetime.combine(session_start.date(), self.soft_time)

    def now(self) -> datetime:
        return self._now()

    # ------------------------------------------------------------- countdowns
    def remaining_seconds(self) -> float:
        if not self.planned_stop:
            return 0.0
        return max(0.0, (self.planned_stop - self._now()).total_seconds())

    def remaining_hms(self) -> str:
        total = int(self.remaining_seconds())
        h, rem = divmod(total, 3600)
        m, s = divmod(rem, 60)
        return f"{h:02d}:{m:02d}:{s:02d}"

    def deadline_reached(self) -> bool:
        return self.planned_stop is not None and self._now() >= self.planned_stop

    def soft_checkpoint_reached(self) -> bool:
        return self.soft_checkpoint is not None and self._now() >= self.soft_checkpoint

    def before_start(self) -> bool:
        now = self._now()
        return now.time() < self.start_time and (
            self.planned_stop is None or now < self.planned_stop
        )

    def seconds_to_soft_checkpoint(self) -> float:
        if not self.soft_checkpoint:
            return 0.0
        return max(0.0, (self.soft_checkpoint - self._now()).total_seconds())
