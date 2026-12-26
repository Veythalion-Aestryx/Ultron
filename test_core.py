import http.client
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from tests.helpers import make
from ultron.config import Config
from ultron.server import start_server
from ultron.skills import convert, find_app, safe_eval
from ultron.voice import Segmenter


class Maths(unittest.TestCase):
    def test_calculator(self):
        self.assertEqual(safe_eval("2^10 + sqrt(16)"), 1028)
        for bad in ["__import__('os')", "().__class__", "9**9**9", "'a'*9"]:
            with self.assertRaises(Exception, msg=bad):
                safe_eval(bad)

    def test_units(self):
        self.assertAlmostEqual(convert(100, "celsius", "F"), 212)
        self.assertAlmostEqual(convert(1, "atm", "kPa"), 101.325)
        self.assertAlmostEqual(convert(5, "miles", "km"), 8.04672)
        with self.assertRaises(ValueError):
            convert(1, "kg", "m")

    def test_app_matching(self):
        apps = {"google chrome": "Google Chrome", "safari": "Safari"}
        self.assertEqual(find_app("chrome", apps), "Google Chrome")
        self.assertIsNone(find_app("photoshop", apps))


class Settings(unittest.TestCase):
    def test_validation(self):
        config = Config(Path(tempfile.mkdtemp()) / "c.json")
        for bad in [{"ollama_url": "http://evil.example"}, {"cloud_enabled": True},
                    {"speech_rate": 9999}, {"folders": {"x": "/nope"}}, {"wake_word": ""}]:
            with self.assertRaises(ValueError, msg=bad):
                config.update_from_ui(bad)


class Audio(unittest.TestCase):
    def test_segmenter(self):
        seg = Segmenter()
        quiet, loud = np.zeros(1600, "float32"), np.full(1600, 0.1, "float32")
        blocks = [quiet] * 5 + [loud] * 8 + [quiet] * 12
        phrases = [p for p in map(seg.feed, blocks) if p is not None]
        self.assertEqual(len(phrases), 1)


class Dashboard(unittest.TestCase):
    def request(self, method, path, headers=None, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request(method, path, body, headers or {})
        reply = conn.getresponse()
        return reply.status, reply.read().decode()

    def test_token_and_host_are_required(self):
        assistant = make()[0]
        self.port = int(start_server(assistant, range(18765, 18790)).split(":")[2].strip("/"))
        status, page = self.request("GET", "/")
        token = page.split('const token = "')[1].split('"')[0]
        auth = {"X-Ultron-Token": token}
        self.assertEqual(self.request("GET", "/api/state")[0], 403)
        self.assertEqual(self.request("GET", "/", {"Host": "evil.example"})[0], 403)
        self.assertEqual(self.request("GET", "/api/state", {**auth, "Host": "evil.example"})[0], 403)
        self.assertEqual(json.loads(self.request("GET", "/api/state", auth)[1])["mode"], "wake")
        assistant.tools.study.activate()
        self.assertEqual(self.request("POST", "/api/study/off", auth, "{}")[0], 200)
        self.assertEqual(assistant.tools.study.state, "off")
        self.assertNotIn("<script>", self.request("GET", "/blocked?site=<script>")[1])


if __name__ == "__main__":
    unittest.main()
