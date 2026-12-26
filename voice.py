"""Microphone capture, speech-to-text and text-to-speech. Mic audio stays in memory."""
import collections
import queue
import re
import subprocess
import threading
import time

import tempfile
import numpy as np
from .eleven import Eleven

RATE = 16000
BLOCK = 1600  # 0.1 second


class Segmenter:
    """Cuts a stream of audio blocks into phrases separated by pauses."""

    def __init__(self, sensitivity=lambda: 3.0):
        self.sensitivity = sensitivity
        self.floor = 0.004
        self.reset()

    def reset(self):
        self.before = collections.deque(maxlen=4)
        self.phrase, self.quiet = [], 0

    @property
    def active(self):
        return bool(self.phrase)

    def feed(self, block):
        level = float(np.sqrt(np.mean(block ** 2)))
        loud = level > max(self.floor * self.sensitivity(), 0.008)
        if not self.phrase:
            self.before.append(block)
            if loud:
                self.phrase = list(self.before)
            else:
                self.floor = 0.95 * self.floor + 0.05 * level  # follow room noise
            return None
        self.phrase.append(block)
        self.quiet = 0 if loud else self.quiet + 1
        if self.quiet < 9 and len(self.phrase) < 200:
            return None
        phrase, long_enough = np.concatenate(self.phrase), len(self.phrase) - self.quiet >= 3
        if len(self.phrase) >= 200:  # constant noise: raise the floor
            self.floor = max(self.floor, level / 2)
        self.reset()
        return phrase if long_enough else None


class Speaker:
    def __init__(self, config):
        self.config = config
        self.eleven = Eleven()
        self.process = None
        self.speaking = threading.Event()
        self.ended = 0.0
        self.lock = threading.Lock()
        self.generation = 0

    def say(self, text, preview=None):
        """Speak and block until finished or interrupted."""
        chinese = re.search(r"[\u4e00-\u9fff]", text)
        voice = self.config["voice_zh" if chinese else "voice"]
        generation = self.generation
        self.speaking.set()
        try:
            selected = preview or self.config['eleven_voice']
            if selected:
                try:
                    audio = self.eleven.synthesize(text, selected)
                    with tempfile.NamedTemporaryFile(suffix='.mp3') as f:
                        f.write(audio)
                        f.flush()
                        with self.lock:
                            if generation != self.generation:
                                return
                            self.process = subprocess.Popen(['/usr/bin/afplay',f.name])
                        if self.process.wait() == 0:
                            self.eleven.notice = 'Preview complete.' if preview else ''
                            return
                        if generation != self.generation:
                            return
                        raise ValueError('Audio playback failed.')
                except (ValueError,OSError) as error:
                    message = str(error) if isinstance(error,ValueError) else 'Audio playback failed.'
                    self.eleven.notice = message + (' Preview unavailable.' if preview else ' Using Mac voice.')
                    if preview:
                        return
            for command in (["say", "-v", voice, "-r", str(self.config["speech_rate"])], ["say"]):
                with self.lock:
                    if generation != self.generation:
                        return
                    self.process = subprocess.Popen(command, stdin=subprocess.PIPE)
                try:
                    self.process.communicate(text.encode())
                except BrokenPipeError:
                    pass
                if self.process.returncode <= 0:  # finished, or we stopped it
                    return
        except OSError as error:
            print(f"Cannot speak: {error}")
        finally:
            self.process = None
            self.ended = time.time()
            self.speaking.clear()

    def stop(self):
        with self.lock:
            self.generation += 1
            if self.process and self.process.poll() is None:
                self.process.terminate()


class Listener:
    """Owns the microphone. close() really releases it (privacy mode)."""

    def __init__(self, config, speaker, on_phrase):
        self.config, self.speaker, self.on_phrase = config, speaker, on_phrase
        self.blocks = queue.Queue()
        self.stream = None
        self.level = 0.0
        self.segmenter = Segmenter(lambda: config["mic_sensitivity"])
        self.lock = threading.Lock()
        self.epoch = 0  # changes on close, so late audio is thrown away
        threading.Thread(target=self._loop, daemon=True).start()

    @property
    def is_open(self):
        return self.stream is not None

    @property
    def hearing_speech(self):
        return self.segmenter.active

    def open(self):
        import sounddevice as sd
        with self.lock:
            if self.stream:
                return
            stream = sd.InputStream(
                samplerate=RATE, channels=1, dtype="float32", blocksize=BLOCK,
                callback=lambda data, *_: self.blocks.put((self.epoch, data[:, 0].copy())))
            stream.start()
            self.stream = stream

    def close(self):
        with self.lock:
            self.epoch += 1
            if self.stream:
                self.stream.stop()
                self.stream.close()
                self.stream = None
            self.segmenter.reset()
            self.level = 0.0

    def process(self, epoch, block):
        if epoch != self.epoch:
            return
        self.level = float(np.sqrt(np.mean(block ** 2)))
        headphones = self.config["headphones"]
        echo = self.speaker.speaking.is_set() or time.time() - self.speaker.ended < 0.4
        if echo and not headphones:  # do not let Ultron hear itself
            self.segmenter.reset()
            return
        was_active = self.segmenter.active
        phrase = self.segmenter.feed(block)
        if headphones and self.segmenter.active and not was_active \
                and self.speaker.speaking.is_set():
            self.speaker.stop()  # you started talking: Ultron yields
        if phrase is not None:
            self.on_phrase(epoch, phrase)

    def _loop(self):
        while True:
            self.process(*self.blocks.get())


class Transcriber:
    def __init__(self, config):
        from faster_whisper import WhisperModel
        self.config = config
        name = config["stt_model"]
        if name == "auto":
            name = "base.en" if config["language"] == "en" else "base"
        self.english_only = name.endswith(".en")
        print(f"Loading speech model {name} (the first run downloads it)...")
        self.model = WhisperModel(name, device="cpu", compute_type="int8")

    def __call__(self, samples):
        language = self.config["language"]
        if self.english_only:
            language = "en"
        segments, _ = self.model.transcribe(
            samples, language=None if language == "auto" else language, beam_size=5,
            hotwords=self.config["wake_word"].title() + (", Safari, WeChat. 奥创，微信，中文，谷歌，备忘录。" if not self.english_only else ""), condition_on_previous_text=False,
            vad_filter=True)
        return " ".join(s.text for s in segments
                        if s.no_speech_prob < 0.6 and s.avg_logprob > -1.2).strip()
