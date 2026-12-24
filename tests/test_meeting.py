import unittest
from unittest import mock

from sit_timer import config as cfg
from sit_timer import meeting
from sit_timer.meeting import MeetingDetector, MeetingSettings

S = MeetingSettings(
    meeting_apps=["Zoom.exe", "YandexTelemost"],
    ignore_apps=["WhisperTyping", "Wispr Flow"],
    mic_long_seconds=180,
    window_titles=[], processes=[], suppress_fullscreen=False,
)
CHROME = r"C:#Program Files#Google#Chrome#Application#chrome.exe"
ZOOM = r"C:#Users#u#AppData#Roaming#Zoom#bin#Zoom.exe"
TELEMOST_QT = r"C:#Program Files#Yandex#YandexTelemost#QtWebEngineProcess.exe"
WHISPER = r"C:#Users#u#AppData#Local#Apps#2.0#whis..tion#WhisperTyping.exe"

WOW = r"C:\Program Files (x86)\World of Warcraft\_retail_\Wow.exe"


def using(mic=(), cam=()):
    return mock.patch.object(meeting, "apps_in_use",
                             side_effect=lambda cap: list(mic if cap == "microphone" else cam))


class MeetingTest(unittest.TestCase):
    def test_dictation_is_ignored(self):
        d = MeetingDetector(S)
        with using(mic=[WHISPER]):
            self.assertFalse(d.detect(0).meeting)
            self.assertFalse(d.detect(10_000).meeting)

    def test_meeting_app_mic_is_immediate(self):
        with using(mic=[ZOOM]):
            self.assertTrue(MeetingDetector(S).detect(0).meeting)
        with using(mic=[TELEMOST_QT]):   # совпадение по пути, не по имени exe
            self.assertTrue(MeetingDetector(S).detect(0).meeting)

    def test_browser_mic_needs_long_hold(self):
        d = MeetingDetector(S)
        with using(mic=[CHROME]):
            self.assertFalse(d.detect(0).meeting)
            self.assertFalse(d.detect(170).meeting)
            self.assertTrue(d.detect(180).meeting)

    def test_browser_mic_release_resets(self):
        d = MeetingDetector(S)
        with using(mic=[CHROME]):
            d.detect(0)
        with using():
            d.detect(100)
        with using(mic=[CHROME]):
            self.assertFalse(d.detect(200).meeting)

    def test_any_camera_is_immediate(self):
        with using(cam=[CHROME]):
            self.assertTrue(MeetingDetector(S).detect(0).meeting)

    def test_error_means_meeting(self):
        with mock.patch.object(meeting, "apps_in_use", side_effect=OSError("boom")):
            self.assertTrue(MeetingDetector(S).detect(0).meeting)

    def fullscreen(self, state, *paths, mic=()):
        s = MeetingSettings(meeting_apps=["Zoom.exe"], suppress_fullscreen=True)
        with using(mic=mic), \
                mock.patch.object(meeting.winapi, "notification_state", return_value=state), \
                mock.patch.object(meeting.winapi, "fullscreen_process_paths", return_value=list(paths)):
            return MeetingDetector(s).detect(0)

    def test_fullscreen_game_does_not_block(self):
        for state in (2, 3):
            self.assertFalse(self.fullscreen(state, WOW).blocked)

    def test_fullscreen_other_app_blocks(self):
        self.assertTrue(self.fullscreen(2, r"C:\Program Files\Zoom\bin\Zoom.exe").busy)
        self.assertTrue(self.fullscreen(2, "").busy)      # путь узнать не удалось
        self.assertTrue(self.fullscreen(2, WOW, CHROME).busy)   # игра и ещё что-то на весь экран

    def test_false_fullscreen_signal_does_not_block(self):
        self.assertFalse(self.fullscreen(2).blocked)      # Windows ошиблась: таких окон нет
        for state in (3, 4, 7):                           # остальным сигналам верим
            self.assertTrue(self.fullscreen(state).busy)
        self.assertTrue(self.fullscreen(2, mic=[ZOOM]).meeting)

    def test_presentation_blocks_even_with_game(self):
        self.assertTrue(self.fullscreen(4, WOW).busy)

    def test_meeting_blocks_during_game(self):
        self.assertTrue(self.fullscreen(3, WOW, mic=[ZOOM]).meeting)

    def test_teamviewer_blocks_during_game(self):
        conf = cfg.load(cfg.CONFIG_EXAMPLE).meeting
        for titles, procs in ((["123 456 789 - TeamViewer"], set()), ([], {"teamviewer_desktop.exe"})):
            with using(), \
                    mock.patch.object(meeting.winapi, "visible_window_titles", return_value=titles), \
                    mock.patch.object(meeting.winapi, "running_process_names", return_value=procs), \
                    mock.patch.object(meeting.winapi, "notification_state", return_value=2), \
                    mock.patch.object(meeting.winapi, "fullscreen_process_paths", return_value=[WOW]):
                self.assertTrue(MeetingDetector(conf).detect(0).meeting)


if __name__ == "__main__":
    unittest.main()
