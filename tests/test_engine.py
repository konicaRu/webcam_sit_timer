import unittest

from sit_timer.engine import HIDE, SHOW, Engine, TimerSettings

S = TimerSettings(sit_limit=1800, break_after=300, snooze=600, max_snoozes=2, meeting_grace=300)


def run(engine, start, end, idle=0.0, meeting=False, busy=False, step=3):
    """Прогоняет тики и возвращает список (время, действие)."""
    out = []
    t = start
    while t <= end:
        a = engine.tick(t, idle, meeting, busy)
        if a:
            out.append((t, a))
        t += step
    return out


class EngineTest(unittest.TestCase):
    def test_shows_after_limit(self):
        e = Engine(S)
        acts = run(e, 0, 1900)
        self.assertEqual(acts[0][1], SHOW)
        self.assertGreaterEqual(acts[0][0], 1800)
        self.assertEqual(len(acts), 1)

    def test_no_reminder_during_meeting_but_time_counts(self):
        e = Engine(S)
        self.assertEqual(run(e, 0, 4000, idle=1000, meeting=True), [])
        self.assertIsNotNone(e.sit_start)
        # после встречи ждём паузу, потом показываем
        acts = run(e, 4003, 4400)
        self.assertEqual(acts[0][1], SHOW)
        self.assertGreaterEqual(acts[0][0], 4003 + 300)

    def test_meeting_hides_open_reminder(self):
        e = Engine(S)
        run(e, 0, 1800)
        self.assertTrue(e.reminder_open)
        self.assertEqual(e.tick(1803, 0, True, False), HIDE)
        self.assertFalse(e.reminder_open)

    def test_busy_blocks(self):
        e = Engine(S)
        self.assertEqual(run(e, 0, 2500, busy=True), [])

    def test_break_resets(self):
        e = Engine(S)
        run(e, 0, 1500)
        e.tick(1503, 400, False, False)   # 400 с без активности = перерыв
        self.assertIsNone(e.sit_start)
        e.tick(1506, 0, False, False)
        self.assertEqual(e.sitting_seconds(1506), 0)

    def test_break_closes_reminder(self):
        e = Engine(S)
        run(e, 0, 1800)
        self.assertEqual(e.tick(1803, 301, False, False), HIDE)

    def test_snooze_limit(self):
        e = Engine(S)
        run(e, 0, 1800)
        e.snooze(1800)
        self.assertEqual(run(e, 1803, 2397), [])
        self.assertEqual(run(e, 2400, 2403)[0][1], SHOW)
        e.snooze(2403)
        run(e, 2406, 3003)
        self.assertFalse(e.can_snooze)
        e.snooze(3003)          # третий раз не откладывается
        self.assertTrue(e.reminder_open)

    def test_walk_restarts(self):
        e = Engine(S)
        run(e, 0, 1800)
        e.walk(1800)
        self.assertEqual(run(e, 1803, 3597), [])
        self.assertEqual(run(e, 3600, 3603)[0][1], SHOW)

    def test_dnd(self):
        e = Engine(S)
        e.set_dnd(0, 3600)
        self.assertEqual(run(e, 0, 3597), [])
        self.assertEqual(run(e, 3600, 3603)[0][1], SHOW)

    def test_pause_and_resume(self):
        e = Engine(S)
        run(e, 0, 1800)
        self.assertTrue(e.reminder_open)
        e.pause()
        self.assertEqual(e.tick(1803, 0, False, False), HIDE)
        self.assertEqual(run(e, 1806, 9000), [])      # выключено: никаких напоминаний
        self.assertIsNone(e.sit_start)
        e.resume()
        self.assertEqual(run(e, 9003, 10797), [])     # после включения отсчёт с нуля
        self.assertEqual(run(e, 10800, 10806)[0][1], SHOW)

    def test_start_after_long_idle(self):
        e = Engine(S)
        e.tick(0, 10000, False, False)
        self.assertIsNone(e.sit_start)
        e.tick(3, 1, False, False)
        self.assertEqual(e.sit_start, 2)


if __name__ == "__main__":
    unittest.main()
