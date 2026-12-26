import datetime
import unittest
from unittest import mock

import requests

from tests.helpers import make
from ultron import places
from ultron.study import domain_of, essential

OFFLINE = mock.patch("requests.get", side_effect=requests.ConnectionError)


class Study(unittest.TestCase):
    def setUp(self):
        self.a, self.mac, self.model, self.clock, self.speaker = make()
        self.study = self.a.tools.study

    def test_domains(self):
        self.assertEqual(domain_of("Instagram"), "instagram.com")
        self.assertEqual(domain_of("https://www.reddit.com/r/x"), "reddit.com")
        self.assertIsNone(domain_of('bad" site'))
        for safe in ["whatsapp.com", "mail.google.com", "google.com", "apple.com"]:
            self.assertTrue(essential(safe), safe)

    def test_blocks_new_tabs_only_and_restores(self):
        self.mac.tabs = ["https://instagram.com/draft"]
        result = self.a.tools.execute("start_study", {"objective": "chemistry"}, confirmed=True)
        self.assertEqual(result["confirm"]["name"], "park_tabs")
        self.study.tick()
        self.assertFalse(self.mac.did("set URL"))  # already open: left alone
        self.mac.tabs.append("https://www.instagram.com/reels")
        self.assertIn("chemistry", self.study.tick()[0])
        self.assertTrue(self.mac.did("set URL of tab 2"))
        self.study.deactivate()
        self.study.restore_tabs()
        self.assertIn(("open", "https://www.instagram.com/reels"), self.mac.calls)

    def test_lookalike_and_essential_sites_are_not_blocked(self):
        self.study.activate(extra_sites=["mail.google.com"])
        self.assertIsNone(self.study.blocks("https://notinstagram.com"))
        self.assertIsNone(self.study.blocks("https://mail.google.com"))

    def test_voice_commands_need_no_model(self):
        for heard, state in [("Ultron, activate Study Protocol.", "active"),
                             ("Ultron, I need the bathroom", "paused"), ("I'm back", "active"),
                             ("Ultron, I need a break", "paused"), ("Ultron, resume study protocol", "active"),
                             ("Ultron, deactivate study protocol", "off")]:
            self.a.hear(heard)
            self.assertEqual(self.study.state, state, heard)
        self.assertEqual(self.model.seen, [])

    def test_override_and_important_message(self):
        self.study.activate()
        self.a.hear("Ultron, open instagram.com")  # model decides
        self.model.replies = [("open_website", {"site": "instagram.com"})]
        self.a.hear("Ultron, open instagram")
        self.assertFalse(self.mac.did("https://instagram.com"))
        self.a.hear("Ultron confirm")
        self.assertTrue(self.mac.did("https://instagram.com"))
        self.a.hear("Ultron, I need to check an important message")
        self.assertEqual(self.study.state, "paused")
        self.clock.now += 301
        self.study.tick()
        self.assertEqual(self.study.state, "active")

    def test_unlock_expires(self):
        self.study.activate()
        self.a.hear("Ultron unlock Instagram temporarily")
        self.assertIsNone(self.study.blocks("https://instagram.com"))
        self.clock.now += 301
        self.assertEqual(self.study.blocks("https://instagram.com"), "instagram.com")

    def test_breaks_and_emergency_off(self):
        self.study.activate()
        self.clock.now += 25 * 60 + 1
        self.assertIn("break", self.study.tick()[0])
        self.assertIsNone(self.study.blocks("https://instagram.com"))
        self.a.emergency_off()
        self.assertEqual(self.study.state, "off")


class Travel(unittest.TestCase):
    def setUp(self):
        self.a = make()[0]

    def test_default_is_dalian(self):
        self.assertEqual(self.a.config["location"]["name"], "Dalian")
        self.assertEqual(self.a.tools.zone(), "Asia/Shanghai")

    def test_daylight_saving(self):
        for date, hour in [("2027-01-15", 16), ("2027-07-15", 15)]:
            _, local = places.convert_clock("8 AM", "Europe/London", "Asia/Shanghai", date)
            self.assertEqual(local.hour, hour)

    def test_move_offline_keeps_reminder_instant(self):
        later = datetime.date.today() + datetime.timedelta(days=30)
        self.a.tools.execute("set_reminder", {"text": "lesson", "at": f"{later} 08:00",
                                              "timezone_place": "UK"})
        due = self.a.tools.reminders.all()[0]["due"]
        with OFFLINE:
            self.assertTrue(self.a.tools.execute("set_location", {"city": "Amsterdam"}, confirmed=True)["ok"])
        self.assertEqual(self.a.tools.zone(), "Europe/Amsterdam")
        self.assertEqual(self.a.tools.reminders.all()[0]["due"], due)

    def test_unknown_place_changes_nothing(self):
        with OFFLINE:
            self.assertFalse(self.a.tools.execute("set_location", {"city": "Xyzzy"}, confirmed=True)["ok"])
        self.assertEqual(self.a.config["location"]["name"], "Dalian")


if __name__ == "__main__":
    unittest.main()
