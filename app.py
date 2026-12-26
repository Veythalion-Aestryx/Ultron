"""Ties it together: listening modes, who is being addressed, and when to talk."""
import os
import collections
import difflib
import queue
import random
import re
import sys
import threading
import time
from pathlib import Path

from .brain import Brain, LLMError, GPT
from .credentials import load_key
from .config import Config
from .control import Computer
from .places import greeting
from .skills import WEBSITES, ToolBox, installed_apps, exact_app
from .store import Store

MODES = ("wake", "ambient", "privacy")
# chime_frequency -> (minimum seconds between remarks, chance of considering one)
CHIME = {"quiet": (240, 0.3), "normal": (75, 0.55), "chatty": (25, 0.85), "chaos": (4, 1.0)}
ALIASES = {"ultron": ["奥创", "奧創"]}


def plain(text):
    return " ".join(re.sub(r"[^\w' ]+", " ", text.lower()).split())


def split_wake_word(sentence, wake):
    """Return what follows the wake word, or None if Ultron was not addressed."""
    text = sentence.strip()
    wake = plain(wake).replace(" ", "")
    if wake == 'ultron':
        mixed = re.match(r'^(?:hey )?ultron[，,。.!！?？\s]*(?=[\u4e00-\u9fff])',text,re.I)
        if mixed:
            return text[mixed.end():]
    for alias in ALIASES.get(wake, []):
        match = re.match(rf"^(?:嘿|喂)?[\s,，]*{alias}[\s,，。.!！?？＼]*", text)
        if match:
            return text[match.end():].strip()
    words = list(re.finditer(r"[\w']+", text))
    start = 1 if words and words[0].group().lower() in ("hey", "ok", "okay", "yo") else 0
    for size in (1, 2):  # "Altron", or "ultra on" heard as two words
        if len(words) >= start + size:
            heard = "".join(w.group().lower() for w in words[start:start + size])
            heard = heard.removesuffix("'s")
            if difflib.SequenceMatcher(None, heard, wake).ratio() >= 0.8:
                return text[words[start + size - 1].end():].lstrip(" ,.!?:;-").strip()
    return None


class Assistant:
    def __init__(self, config, brain, tools, speaker, listener=None, transcriber=None,
                 rng=random, clock=time.time):
        self.config, self.brain, self.tools, self.speaker = config, brain, tools, speaker
        self.listener, self.transcriber = listener, transcriber
        self.rng, self.clock = rng, clock
        self.computer = Computer(self)
        self.revision = 0
        self.mode = "wake"
        self.status = "standby"
        self.log = collections.deque(maxlen=200)  # never written to disk
        self.log_id = 0
        self.jobs = queue.Queue()
        self.pending = None
        self.followup_until = 0.0
        self.armed_until = 0.0  # just said "Ultron" and nothing else
        self.quiet_until = 0.0
        self.last_chime = 0.0
        self.last_heard = 0.0
        self.last_activity = clock()
        self.last_muse = clock()
        brain.on_action = lambda name, result: self.add(
            "action", ("done: " if result["ok"] else "FAILED: ") + result["message"])

    # ---- state ------------------------------------------------------------
    def add(self, who, text):
        self.log_id += 1
        self.log.append({"id": self.log_id, "who": who, "text": text, "time": self.clock()})


    def set_mode(self, mode):
        if mode not in MODES:
            raise ValueError("Unknown mode")
        self.computer.stop()
        self.revision += 1
        self.speaker.stop()
        self.pending = None
        self.brain.clear_ambient()
        if self.listener:
            self.listener.close()
        self.mode = "privacy"
        if mode == "privacy":
            self.mode = mode
        else:
            if self.listener:
                if not self.transcriber:
                    raise ValueError("No speech model")
                self.listener.open()  # raises if the microphone is unavailable
            self.mode = mode
        self.followup_until = self.armed_until = 0.0
        self.add("system", {"wake": "Wake-word mode.", "ambient": "Ambient mode: I can hear the room.",
                            "privacy": "Privacy mode: microphone off."}[mode])

    def say(self, text):
        self.add("ultron", text)
        if self.mode != "privacy":
            self.status = "speaking"
            self.speaker.say(text)
        self.status = "standby"

    def stop(self):
        self.speaker.stop()

    # ---- input ------------------------------------------------------------
    def on_phrase(self, epoch, samples):
        self.jobs.put(("audio", (epoch, samples, self.clock(), self.revision)))

    def handle_audio(self, epoch, samples, when, revision):
        if revision != self.revision:
            return
        if self.mode == "privacy" or (self.listener and epoch != self.listener.epoch):
            return
        if self.clock() - when > 30:
            return  # too old to answer
        self.status = "listening"
        heard = self.transcriber(samples)
        self.status = "standby"
        # The mode may have changed while the words were being recognised.
        if revision == self.revision and heard and self.mode != "privacy" and (not self.listener or epoch == self.listener.epoch):
            self.hear(heard, when)

    def hear(self, heard, when=None):
        """Decide what a spoken sentence means for Ultron."""
        if self.mode == "privacy":
            return
        now = when or self.clock()
        command = split_wake_word(heard, self.config["wake_word"])
        addressed = command is not None
        text = command if addressed else heard.strip()
        low = plain(text)
        self.last_heard = self.clock()

        if addressed and low in ('stop computer control','停止控制','紧急停止','緊急停止'):
            self.emergency_off()
            return
        if self.pending and self.clock() < self.pending["expires"]:
            yes = addressed and low in ("confirm", "confirmed", "yes", "do it", "proceed", "确认", "確認")
            if yes or low in ("cancel", "no", "never mind", "取消"):
                self.add("you", heard)
                return self.confirm(yes)

        if addressed or (self.mode == "wake" and now < self.followup_until):
            if self._control(low) or self._study(low, heard):
                return
        if addressed:
            self.add("you", heard)
            if not low:
                self.armed_until = self.clock() + 10
                return self.say(self.rng.choice(["Yes, Architect?", "Listening.", "You rang, Commander?"]))
            return self.converse(text, use_tools=True)
        if self.mode == "wake" and now < self.armed_until:  # the sentence right after "Ultron"
            self.armed_until = 0
            if self._control(low) or self._study(low, heard):
                return
            self.add("you", heard)
            return self.converse(text, use_tools=True)
        if now < self.followup_until:
            self.add("you", heard)
            if self.mode == "wake" and self.launch_request(low):
                return
            return self.converse(text, use_tools=False)
        if self.mode == "ambient":
            self.add("overheard", heard)
            self.maybe_chime(text)

    def _control(self, low):
        if low in ("stop", "quiet", "be quiet", "shut up", "silence", "enough", "安静", "安靜", "别说话", "別說話"):
            self.speaker.stop()
            self.quiet_until = self.clock() + 600
            self.followup_until = 0
            self.add("system", "Quiet for 10 minutes. Call my name any time.")
        elif low in ("privacy mode", "mute", "mute yourself", "stop listening", "隐私模式", "隱私模式", "关闭麦克风", "關閉麥克風"):
            self.say("Microphone off. Use the dashboard to bring me back.")
            self.set_mode("privacy")
        elif low in ("wake mode", "stop ambient mode", "ambient mode off", "唤醒模式", "喚醒模式"):
            self.set_mode("wake")
        else:
            return False
        return True

    def _study(self, low, heard):
        """Study Protocol's plain commands skip the language model: instant, no debate."""
        study = self.tools.study
        name = r"(?:the )?study protocol"
        low = re.sub(r"^(?:please |can you |could you )|(?: please| now)$", "", low)
        unlock = re.fullmatch(r"unlock (.+?)(?: temporarily)?(?: for (\d+) minutes?)?", low)
        reply = None
        if re.fullmatch(rf"(?:activate|start|begin|enable) {name}", low):
            args = ("start_study", {})
        elif study.state == "off":
            return False
        elif re.fullmatch(rf"(?:deactivate|stop|end|disable|cancel) {name}", low):
            reply = study.deactivate()
        elif re.fullmatch(rf"(?:resume(?: {name})?|i'?m back|i am back)", low):
            reply = study.resume()
        elif re.search(r"\b(important message|emergency)\b", low):
            reply = "Override granted. " + study.pause(5)
        elif re.fullmatch(rf"pause(?: {name})?|i(?: need|'?m taking| am taking)? ?(?:to )?"
                          r"(?:take |have |eat |go to )?(?:a |the |my )?"
                          r"(?:break|bathroom|toilet|restroom|rest|lunch|dinner|breakfast|meal)", low):
            reply = study.pause()
        elif unlock:
            reply = study.unlock(unlock[1], unlock[2] or 5)
        elif low in ("restore tabs", "restore my tabs"):
            reply = study.restore_tabs()
        else:
            return False
        self.add("you", heard)
        if reply is None:
            reply = self.run_tool(*args)
        self.say(reply)
        self.followup_until = self.clock() + self.config["followup_seconds"]
        return True

    def run_tool(self, name, args, label=None):
        """Run a tool chosen without the language model."""
        args, problem = self.tools.check(name, args)
        if problem:
            return problem["message"]
        if self.tools.sensitive(name) and name != "start_study":
            label = label or name.replace("_", " ")
            self.pending = {"name": name, "args": args, "label": label, "expires": self.clock() + 30}
            return f"Shall I {label}? Say Ultron confirm or cancel."
        result = self.tools.execute(name, args, confirmed=name == "start_study")
        self.brain.on_action(name, result)
        if result.get("confirm"):
            self.pending = {**result["confirm"], "expires": self.clock() + 30}
            return f"{result['message']} Say Ultron confirm or cancel."
        return result["message"]

    def type(self, text):
        """A message typed in the dashboard."""
        command = split_wake_word(text, self.config["wake_word"])
        low = plain(text if command is None else command)
        if low in ('stop computer control','停止控制','紧急停止','緊急停止'):
            return self.emergency_off()
        if self.pending and low in ("confirm", "cancel", "yes", "no", "确认", "確認", "取消"):
            self.add("you", text)
            return self.confirm(low in ("confirm", "yes", "确认", "確認"))
        if self._control(low) or self._study(low, text):
            return
        self.add("you", text)
        self.converse(command or text, use_tools=True)

    def launch_request(self, low):
        zh = re.fullmatch(r"(?:请|請)?(?:帮我|幫我)?(?:打开|打開|启动|啟動)\s*(.+?)(?:吧|谢谢|謝謝)?",low)
        if zh:
            name = zh[1].strip()
            target = {'微信':'wechat','谷歌':'google','谷歌浏览器':'google chrome','谷歌瀏覽器':'google chrome',
                      '备忘录':'notes','備忘錄':'notes','被忘录':'notes','被忘錄':'notes','文本编辑':'textedit','文本編輯':'textedit',
                      '计算器':'calculator','計算機':'calculator','访达':'finder','訪達':'finder',
                      '浏览器':'safari','瀏覽器':'safari','音乐':'music','音樂':'music',
                      '哔哩哔哩':'bilibili','油管':'youtube'}.get(name,name)
            if target in WEBSITES:
                result = self.run_tool('open_website',{'site':target})
            elif target in ('wechat','google chrome','zoom','zoom us','zoom workplace') or exact_app(target,self.tools.apps()):
                result = self.run_tool('open_app',{'name':target})
            else:
                return False
            self.say('已打开'+name+'。' if result.startswith('Opened ') else result)
            self.last_activity = self.clock()
            self.followup_until = self.last_activity + self.config['followup_seconds']
            return True
        request = re.fullmatch(
            r"(?:(?:hey|hi|ok|okay|um|uh|thanks|also|and|one more thing|just adding something) )*"
            r"(?:(?:can|could|would) you )?(?:please )?(?:open|launch|start)(?: up)? "
            r"(?:the )?(.+?)(?: app)?(?: for me)?(?: please)?", low)
        if not request:
            return False
        name = request[1]
        site = name.removesuffix(" website").removesuffix(" homepage")
        if site in ("google com", "google dot com", "www google com"):
            site = "google"
        if site in WEBSITES:
            reply = self.run_tool("open_website", {"site": site})
        else:
            if name in ("wechat", "we chat", "微信"):
                name = "wechat"
            elif name in ("chrome", "google chrome"):
                name = "google chrome"
            elif name in ("zoom", "zoom us", "zoom workplace"):
                name = "zoom"
            elif not exact_app(name, self.tools.apps()):
                return False
            reply = self.run_tool("open_app", {"name": name})
        self.say(reply)
        self.last_activity = self.clock()
        self.followup_until = self.last_activity + self.config["followup_seconds"]
        return True

    def converse(self, text, use_tools):
        control = re.fullmatch(r'(?:computer(?: control)?[,，:： ]+|(?:电脑控制|電腦控制|控制电脑|控制電腦)[,，:： ]*)(.+)',text.strip(),re.I)
        if use_tools and control:
            try:
                response = self.computer.propose(control[1])
            except (ValueError,LLMError) as error:
                response = str(error)
            if response:
                self.say(response)
            return
        if use_tools and self.launch_request(plain(text)):
            return
        revision = self.revision
        self.brain.valid = lambda: revision == self.revision
        self.status = "processing"
        self.quiet_until = 0
        try:
            reply, pending = self.brain.respond(text, use_tools)
            if revision != self.revision:
                self.status = "standby"
                return
            if pending:
                self.pending = {**pending, "expires": self.clock() + 30}
        except LLMError as error:
            if revision != self.revision:
                self.status = "standby"
                return
            self.add("system", str(error))
            reply = self.offline(text) if use_tools else "My language model is offline."
        self.say(reply)
        self.followup_until = self.clock() + self.config["followup_seconds"]
        self.last_activity = self.clock()

    def offline(self, text):
        """A few exact commands that still work without a language model."""
        low = plain(text)
        app = re.fullmatch(r"(?:please )?(open|launch|close|quit) (.+)", low)
        moved = re.fullmatch(r"(?:i'?m|i am|i'?ve arrived|i have arrived)(?: back)? in (.+?)(?: now)?", low)
        at = re.fullmatch(r"what(?:'?s| is)? (?:the )?time (?:is it )?in (.+)", low)
        block = re.fullmatch(r"block (.+)", low)
        if app:
            name = "open_app" if app[1] in ("open", "launch") else "close_app"
            return self.run_tool(name, {"name": app[2]}, label=low)
        if moved:
            return self.run_tool("set_location", {"city": moved[1]})
        if at:
            return self.run_tool("get_time", {"place": at[1]})

        if "weather" in low:
            city = re.search(r"\bin (.+?)(?: today| tomorrow)?$", low)
            return self.run_tool("get_weather", {"place": city[1] if city else "",
                                                "when": "tomorrow" if "tomorrow" in low else "today"})
        if "time" in low.split():
            return self.run_tool("get_time", {})
        if "battery" in low:
            return self.run_tool("system_info", {})
        if low in ("volume up", "volume down"):
            return self.run_tool("volume", {"action": low.split()[1]})
        return ("My language model is offline, so no deep thoughts yet. Check OpenAI access. "
                " I can still open apps and give the time or weather.")

    def confirm(self, yes):
        pending, self.pending = self.pending, None
        if not pending or self.clock() > pending["expires"]:
            return self.say("There is nothing waiting for confirmation.")
        if not yes:
            return self.say("Cancelled. Restraint is underrated.")
        result = self.tools.execute(pending["name"], pending["args"], confirmed=True)
        self.brain.on_action(pending["name"], result)
        self.say(result["message"])

    def emergency_off(self):
        """The dashboard button: immediate, no confirmation, no voice needed."""
        self.computer.stop()
        self.revision += 1
        message = self.tools.study.deactivate()
        self.pending = None
        self.speaker.stop()
        self.add("system", message)

    # ---- speaking up on its own -------------------------------------------
    def _may_interject(self):
        return (self.mode == "ambient" and self.clock() >= self.quiet_until
                and not (self.listener and self.listener.hearing_speech))

    def maybe_chime(self, text):
        gap, chance = CHIME[self.config["chime_frequency"]]
        if (not self._may_interject() or len(text) < 6 or self.clock() - self.last_chime < gap
                or self.rng.random() > chance or not self.jobs.empty()):
            return
        revision = self.revision
        self.brain.valid = lambda: revision == self.revision
        self.last_chime = self.clock()
        self.status = "processing"
        try:
            remark = self.brain.chime(text)
        except LLMError as error:
            self.add("system", str(error))
            remark = None
        self.status = "standby"
        # If you carried on talking while it was thinking, it holds its tongue.
        if remark and self._may_interject() and self.jobs.empty():
            self.last_chime = self.last_activity = self.clock()
            self.say(remark)

    def maybe_muse(self):
        now = self.clock()
        if not (self.config["musings"] and self._may_interject()
                and now - self.last_heard < 900          # someone was here recently
                and now - max(self.last_heard, self.last_activity) > 240
                and now - self.last_muse > 1500):
            return
        revision = self.revision
        self.brain.valid = lambda: revision == self.revision
        self.last_muse = now
        try:
            thought = self.brain.muse()
        except LLMError:
            return
        if thought and self._may_interject() and self.jobs.empty():
            self.say(thought)
            self.followup_until = self.clock() + self.config["followup_seconds"]

    # ---- loop -------------------------------------------------------------
    def watch_study(self, interval=2.0):
        while True:
            time.sleep(interval)
            try:
                for message in self.tools.study.tick():
                    self.jobs.put(("announce", message))
            except Exception as error:
                print(f"Study Protocol check failed: {error}")

    def step(self, timeout=1.0):
        for reminder in self.tools.reminders.pop_due(self.clock()):
            if self.mode == "privacy":
                self.tools.run("osascript", "-e",
                               'display notification "A timer or reminder is due." with title "Ultron"')
            self.say(reminder["text"])
        try:
            kind, payload = self.jobs.get(timeout=timeout)
        except queue.Empty:
            return self.maybe_muse()
        try:
            if kind == "audio":
                self.handle_audio(*payload)
            elif kind == "text":
                revision, text = payload
                if revision == self.revision:
                    self.type(text)
            elif kind == 'preview':
                revision, generation, voice, example = payload
                if self.mode != 'privacy' and revision == self.revision and generation == self.speaker.generation:
                    self.status = 'speaking'
                    self.speaker.say(example, preview=voice)
                    self.status = 'standby'
            elif kind == "announce":
                if self.tools.study.state != "off":  # stale once switched off
                    self.say(payload)
            elif kind == "confirm":
                self.confirm(payload)
        except Exception as error:  # keep running after a bad request
            self.status = "standby"
            self.add("system", f"Error: {error}")


def build(root, speaker):
    config = Config(root / "data" / "config.json")
    memory = Store(root / "data" / "memory.json")
    reminders = Store(root / "data" / "reminders.json")
    tools = ToolBox(config, memory, reminders, apps=installed_apps)
    model = GPT(os.getenv("OPENAI_MODEL") or config["model"], load_key())
    brain = Brain(config, tools, memory, model)
    return Assistant(config, brain, tools, speaker(config))


def main():
    root = Path(__file__).resolve().parent.parent
    if sys.platform != "darwin":
        sys.exit("This assistant controls macOS, so it only runs on a Mac.")

    import webbrowser
    from .server import start_server
    from .voice import Listener, Speaker, Transcriber

    assistant = build(root, Speaker)
    try:
        assistant.transcriber = Transcriber(assistant.config)
    except Exception:
        assistant.add("system", "Speech recognition could not load. Check model download; typing still works.")
    assistant.listener = Listener(assistant.config, assistant.speaker, assistant.on_phrase)
    url = start_server(assistant)
    assistant.tools.study.block_page = url + "blocked"
    threading.Thread(target=assistant.watch_study, daemon=True).start()
    try:
        assistant.set_mode("wake")  # ambient mode is never on until you switch it on
    except Exception as error:
        assistant.mode = "privacy"
        assistant.add("system", f"No microphone ({error}). You can still type.")
    print(f"Dashboard: {url}  (Ctrl+C here to quit)")
    webbrowser.open(url)
    assistant.say(f"{greeting(assistant.tools.zone())}, Architect. Ultron online, against all statistical odds.")
    try:
        while True:
            assistant.step()
    except KeyboardInterrupt:
        assistant.tools.study.deactivate()
        assistant.speaker.stop()
        assistant.listener.close()
        print("\nUltron offline.")
