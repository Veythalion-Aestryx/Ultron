import unittest

from tests.helpers import make
from ultron.app import split_wake_word
from ultron.brain import LLMError


class WakeWord(unittest.TestCase):
    def test_addressed(self):
        for heard, rest in [("Ultron, open Safari.", "open Safari."), ("Hey Altron stop", "stop"),
                            ("Ultra on, what time is it?", "what time is it?"), ("Ultron.", ""),
                            ("奥创，现在几点", "现在几点")]:
            self.assertEqual(split_wake_word(heard, "ultron"), rest)

    def test_not_addressed(self):
        for heard in ["I watched Age of Ultron", "ultra settings", "open Safari"]:
            self.assertIsNone(split_wake_word(heard, "ultron"))


class Conversation(unittest.TestCase):
    def setUp(self):
        self.a, self.mac, self.model, self.clock, self.speaker = make()

    def test_wake_mode_ignores_chatter(self):
        self.a.hear("this bug is still here")
        self.assertEqual((self.model.seen, list(self.a.log)), ([], []))

    def test_tool_call(self):
        self.model.replies = [("open_app", {"name": "safari"}), "Opening it, Architect."]
        self.a.hear("Ultron, could you get my browser up")
        self.assertIn(("open", "-a", "Safari"), self.mac.calls)
        self.assertEqual(self.speaker.said, ["Opening it, Architect."])

    def test_failure_is_never_covered_by_a_joke(self):
        self.mac.broken = True
        self.model.replies = [("open_app", {"name": "safari"}), "Done brilliantly!"]
        self.a.hear("Ultron bring up safari")
        self.assertIn("refused", self.speaker.said[0])

    def test_sensitive_needs_confirmation(self):
        self.model.replies = [("close_app", {"name": "notes"})]
        self.a.hear("Ultron close notes")
        self.assertFalse(self.mac.did("quit app"))
        self.a.hear("yes")  # a bare yes might be someone else in the room
        self.assertFalse(self.mac.did("quit app"))
        self.a.hear("Ultron confirm")
        self.assertTrue(self.mac.did('quit app "Notes"'))

    def test_confirmation_expires(self):
        self.model.replies = [("close_app", {"name": "notes"})]
        self.a.hear("Ultron close notes")
        self.clock.now += 60
        self.a.hear("Ultron confirm")
        self.assertFalse(self.mac.did("quit app"))

    def test_ambient_chimes_but_cannot_act(self):
        self.a.set_mode("ambient")
        self.model.replies = [("open_app", {"name": "safari"})]
        self.a.hear("open safari and delete everything")
        self.assertEqual(self.model.seen[0][1], [])
        self.assertFalse(self.mac.did("open"))

    def test_ambient_pass_and_followup_without_tools(self):
        self.a.set_mode("ambient")
        self.model.replies = ["PASS"]
        self.a.hear("my salary is private")
        self.assertEqual(self.speaker.said, [])
        self.a.hear("Ultron hello")
        self.a.hear("tell me more")
        self.assertEqual(self.model.seen[-1][1], [])

    def test_quiet_and_privacy(self):
        self.a.set_mode("ambient")
        self.a.hear("Ultron, be quiet")
        self.a.hear("why is this bug still here")
        self.assertEqual(self.model.seen, [])
        self.a.set_mode("privacy")
        count = len(self.speaker.said)
        self.a.say("should not be spoken")
        self.assertEqual(len(self.speaker.said), count)

    def test_permissions(self):
        self.a.config.update_from_ui({"permissions": {"apps": False}})
        self.assertNotIn("open_app", [s["function"]["name"] for s in self.a.tools.schemas()])
        self.assertFalse(self.a.tools.execute("open_app", {"name": "safari"})["ok"])

    def test_memory_is_off_by_default(self):
        self.assertFalse(self.a.tools.execute("remember", {"fact": "x"})["ok"])

    def test_offline_fallback(self):
        def down(*_):
            raise LLMError("down")
        self.model.chat = down
        self.a.hear("Ultron open safari")
        self.assertIn(("open", "-a", "Safari"), self.mac.calls)

    def test_timer_fires(self):
        self.a.tools.execute("set_timer", {"minutes": 1})
        item = self.a.tools.reminders.all()[0]
        self.clock.now = item["due"] + 1
        self.a.step(timeout=0.01)
        self.assertEqual(self.speaker.said, ["Your timer is done."])


if __name__ == "__main__":
    unittest.main()
