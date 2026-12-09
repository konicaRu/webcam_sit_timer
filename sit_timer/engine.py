"""Логика таймера без Windows и окон: её легко проверить тестами."""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class TimerSettings:
    sit_limit: float = 30 * 60       # сколько можно сидеть без перерыва
    break_after: float = 5 * 60      # столько без мыши и клавиатуры = перерыв
    snooze: float = 10 * 60          # на сколько откладывать
    max_snoozes: int = 2             # сколько раз подряд можно отложить
    meeting_grace: float = 5 * 60    # пауза после конца встречи


SHOW = "show"
HIDE = "hide"


class Engine:
    def __init__(self, settings: TimerSettings):
        self.s = settings
        self.sit_start: float | None = None
        self.snooze_until = 0.0
        self.snoozes = 0
        self.dnd_until = 0.0
        self.in_meeting = False
        self.last_meeting_end = -math.inf
        self.reminder_open = False
        self.paused = False   # контроль выключен из трея (за компьютером не я)

    # ---------- состояние ----------

    def sitting_seconds(self, now: float) -> float:
        return 0.0 if self.sit_start is None else max(0.0, now - self.sit_start)

    def dnd_active(self, now: float) -> bool:
        return now < self.dnd_until

    @property
    def can_snooze(self) -> bool:
        return self.snoozes < self.s.max_snoozes

    def _reset(self) -> None:
        self.sit_start = None
        self.snoozes = 0
        self.snooze_until = 0.0

    # ---------- основной шаг ----------

    def tick(self, now: float, idle: float, meeting: bool, busy: bool) -> str | None:
        """Вызывается каждые несколько секунд. Возвращает SHOW, HIDE или None."""
        if self.paused:
            self._reset()
            if self.reminder_open:
                self.reminder_open = False
                return HIDE
            return None

        if meeting:
            self.in_meeting = True
        elif self.in_meeting:
            self.in_meeting = False
            self.last_meeting_end = now

        # На встрече можно долго не трогать мышь, но это не перерыв.
        away = not meeting and idle >= self.s.break_after
        if away:
            if self.sit_start is not None:
                self._reset()
        elif self.sit_start is None:
            self.sit_start = now - idle if idle < self.s.break_after else now

        blocked = (meeting or busy or self.dnd_active(now)
                   or now - self.last_meeting_end < self.s.meeting_grace)

        if self.reminder_open:
            if away or blocked:
                self.reminder_open = False
                return HIDE
            return None

        if (not away and not blocked and now >= self.snooze_until
                and self.sitting_seconds(now) >= self.s.sit_limit):
            self.reminder_open = True
            return SHOW
        return None

    # ---------- кнопки ----------

    def walk(self, now: float) -> None:
        """«Иду гулять» и «Пропустить»: отсчёт начинается заново."""
        self._reset()
        self.sit_start = now
        self.reminder_open = False

    skip = walk

    def snoozed(self, now: float) -> bool:
        return now < self.snooze_until

    def snooze(self, now: float, seconds: float | None = None) -> None:
        if not self.can_snooze:
            return
        self.snoozes += 1
        self.snooze_until = now + (self.s.snooze if seconds is None else seconds)
        self.reminder_open = False

    def pause(self) -> None:
        """Выключить контроль: таймер стоит, напоминаний нет."""
        self.paused = True
        self._reset()

    def resume(self) -> None:
        """Включить контроль: отсчёт начинается с нуля при следующей проверке."""
        self.paused = False
        self._reset()

    def set_dnd(self, now: float, seconds: float) -> None:
        self.dnd_until = now + seconds

    def clear_dnd(self) -> None:
        self.dnd_until = 0.0
