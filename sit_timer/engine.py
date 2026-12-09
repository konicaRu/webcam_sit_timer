"""Логика таймера без Windows и окон: её легко проверить тестами."""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class TimerSettings:
    sit_limit: float = 30 * 60       # сколько можно сидеть без перерыва
    break_after: float = 5 * 60      # столько без мыши и клавиатуры = перерыв, отсчёт с нуля
    step_away: float = 60            # столько без мыши и клавиатуры = отошёл, время не идёт
    snooze: float = 10 * 60          # на сколько откладывать
    max_snoozes: int = 2             # сколько раз подряд можно отложить
    meeting_grace: float = 5 * 60    # пауза после конца встречи


SHOW = "show"
HIDE = "hide"
MAX_TICK_GAP = 30.0   # больший разрыв между проверками = сон ПК, это время не считаем


class Engine:
    def __init__(self, settings: TimerSettings):
        self.s = settings
        self.sitting = 0.0          # сколько насидел: только время за компьютером
        self.active = False         # False = перерыв, отсчёт начнётся, когда вернёшься
        self.stepped_away = False   # отошёл ненадолго: таймер на паузе
        self.counted_idle = 0.0     # сколько из текущего простоя уже засчитано как сидение
        self.last_tick: float | None = None
        self.snooze_until = 0.0
        self.snoozes = 0
        self.dnd_until = 0.0
        self.in_meeting = False
        self.last_meeting_end = -math.inf
        self.reminder_open = False
        self.paused = False   # контроль выключен из трея (за компьютером не я)

    # ---------- состояние ----------

    def sitting_seconds(self, now: float | None = None) -> float:
        return self.sitting

    @property
    def on_break(self) -> bool:
        return not self.active

    def dnd_active(self, now: float) -> bool:
        return now < self.dnd_until

    @property
    def can_snooze(self) -> bool:
        return self.snoozes < self.s.max_snoozes

    def _reset(self) -> None:
        self.active = False
        self.sitting = 0.0
        self.stepped_away = False
        self.counted_idle = 0.0
        self.snoozes = 0
        self.snooze_until = 0.0

    # ---------- основной шаг ----------

    def tick(self, now: float, idle: float, meeting: bool, busy: bool) -> str | None:
        """Вызывается каждые несколько секунд. Возвращает SHOW, HIDE или None."""
        dt = 0.0 if self.last_tick is None else min(max(0.0, now - self.last_tick), MAX_TICK_GAP)
        self.last_tick = now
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
        present = meeting or idle < self.s.step_away
        if away:
            if self.active:
                self._reset()
        elif not self.active:
            self.active = True          # вернулся после перерыва: отсчёт с нуля
            self.sitting = 0.0
        elif present:
            # Вернулся после короткой отлучки: засчитываем только время после возвращения.
            self.sitting += min(dt, idle) if self.stepped_away else dt
            self.stepped_away = False
            self.counted_idle = 0.0 if meeting else idle
        elif not self.stepped_away:
            # Отошёл: время без мыши, уже засчитанное как сидение, вычитаем.
            self.sitting = max(0.0, self.sitting - self.counted_idle)
            self.stepped_away = True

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
        self.active = True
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
