"""Fakes: no microphone, no Mac, no model, no network."""
import tempfile
from pathlib import Path

from ultron.app import Assistant
from ultron.brain import Brain
from ultron.config import Config
from ultron.skills import ToolBox
from ultron.store import Store


class Clock:
    def __init__(self):
        self.now = 1_800_000_000.0

    def __call__(self):
        return self.now


class Mac:
    """Records commands and pretends Safari has some tabs."""

    def __init__(self):
        self.calls, self.tabs, self.broken = [], [], False

    def __call__(self, *args):
        self.calls.append(args)
        if args[0] == "pgrep":
            return args[-1] == "Safari", ""
        if args[0] == "osascript" and "return out" in args[-1]:
            return True, "\n".join(f"1\t{i}\t{url}" for i, url in enumerate(self.tabs, 1))
        return (False, "not allowed") if self.broken else (True, "")

    def did(self, word):
        return any(word in " ".join(c) for c in self.calls if c[0] != "pgrep")


class Model:
    local, name = True, "fake"

    def __init__(self):
        self.replies, self.seen = [], []

    def available(self):
        return True

    def chat(self, messages, tools):
        self.seen.append((messages, tools))
        reply = self.replies.pop(0) if self.replies else "Indeed."
        if isinstance(reply, tuple):
            return "", [{"name": reply[0], "args": reply[1]}], {"role": "assistant", "content": ""}
        return reply, [], {"role": "assistant", "content": reply}

    @staticmethod
    def tool_message(call, result):
        return {"role": "tool", "content": result["message"]}


class Speaker:
    def __init__(self):
        self.said = []

    def say(self, text):
        self.said.append(text)

    def stop(self):
        pass


class Rng:
    def random(self):
        return 0.0

    def choice(self, items):
        return items[0]


def make():
    root = Path(tempfile.mkdtemp())
    config = Config(root / "config.json")
    mac, model, clock, speaker = Mac(), Model(), Clock(), Speaker()
    tools = ToolBox(config, Store(root / "m.json"), Store(root / "r.json"), run=mac,
                    apps=lambda: {"safari": "Safari", "notes": "Notes"})
    tools.study.clock = clock
    brain = Brain(config, tools, tools.memory, model)
    assistant = Assistant(config, brain, tools, speaker, rng=Rng(), clock=clock)
    return assistant, mac, model, clock, speaker
