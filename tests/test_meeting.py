import unittest
from unittest import mock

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


if __name__ == "__main__":
    unittest.main()
