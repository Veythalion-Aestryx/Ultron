"""Settings, kept in data/config.json. Every change is validated."""
import copy
import json
import os
from pathlib import Path
import zoneinfo

from .places import DEFAULT_LOCATION

DEFAULTS = {
    "wake_word": "ultron",
    "location": DEFAULT_LOCATION,
    "temperature_unit": "celsius",
    "language": "auto",
    "bilingual_setup": True,            # "en", "zh", ... or "auto"
    "stt_model": "auto",         # auto: base.en for English, multilingual base otherwise
    "eleven_voice": "",
    "voice": "Daniel",
    "voice_zh": "Tingting",
    "speech_rate": 175,
    "mic_sensitivity": 3.0,
    "headphones": False,         # True lets you interrupt by talking
    "followup_seconds": 12,
    "chime_frequency": "chatty",  # quiet, normal, chatty, chaos
    "musings": True,             # spontaneous philosophy in ambient mode
    "memory_enabled": False,
    "music_app": "Music",
    "model": "gpt-6.1-sol",
    "permissions": {"apps": True, "folders": True, "media": True,
                    "web": True, "system": True, "reminders": True,
                    "location": True, "study": True},
    "folders": {"downloads": "~/Downloads", "documents": "~/Documents",
                "desktop": "~/Desktop"},
    "study_apps": [],             # opened when Study Protocol starts
    "study_sites": [],
    "blocked_sites": ["instagram.com", "tiktok.com"],
    "focus_minutes": 25,
    "break_minutes": 5,
}

FILE_ONLY = {"model", "location", "bilingual_setup", "eleven_voice"}
CHOICES = {"temperature_unit": {"celsius", "fahrenheit"},
           "chime_frequency": {"quiet", "normal", "chatty", "chaos"},
           "music_app": {"Music", "Spotify"}}
RANGES = {"speech_rate": (90, 320), "mic_sensitivity": (1.2, 10),
          "followup_seconds": (0, 60),
          "focus_minutes": (1, 180), "break_minutes": (1, 60)}


def validate(key, value):
    """Return a safe value for this setting or raise ValueError."""
    if key not in DEFAULTS:
        raise ValueError(f"Unknown setting: {key}")
    default = DEFAULTS[key]
    if isinstance(default, bool):
        if not isinstance(value, bool):
            raise ValueError(f"{key} must be true or false")
    elif isinstance(default, (int, float)):
        low, high = RANGES[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
            raise ValueError(f"{key} must be between {low} and {high}")
    elif isinstance(default, str):
        if not isinstance(value, str) or len(value) > 200:
            raise ValueError(f"{key} must be text")
        if key in CHOICES and value not in CHOICES[key]:
            raise ValueError(f"{key} must be one of {sorted(CHOICES[key])}")
        if key == "wake_word" and len(value.strip()) < 3:
            raise ValueError("The wake word needs at least 3 letters")
    elif isinstance(default, list):
        if not isinstance(value, list) or len(value) > 50 or not all(isinstance(v, str) for v in value):
            raise ValueError(f"{key} must be a list")
        value = [v.strip()[:200] for v in value if v.strip()]
    elif key == "location":
        try:
            zoneinfo.ZoneInfo(value["timezone"])
            value = {k: value[k] for k in DEFAULT_LOCATION}
        except (KeyError, TypeError, ValueError, zoneinfo.ZoneInfoNotFoundError):
            raise ValueError("location needs a name and a valid time zone")
    elif key == "permissions":
        if not isinstance(value, dict):
            raise ValueError("permissions must be a list of switches")
        value = {name: value.get(name, on) is True for name, on in default.items()}
    elif key == "folders":
        if not isinstance(value, dict):
            raise ValueError("folders must map names to paths")
        clean = {}
        for name, path in value.items():
            full = Path(str(path)).expanduser()
            # An .app "folder" would launch a program, so bundles are refused.
            if not full.is_dir() or any(p.suffix for p in [full, full.resolve()]):
                raise ValueError(f"Not a plain folder: {path}")
            clean[str(name).strip().lower()] = str(path)
        value = clean
    return value


class Config(dict):
    def __init__(self, path):
        super().__init__(copy.deepcopy(DEFAULTS))
        self.path = Path(path)
        self.saved = {}
        if self.path.exists():
            self.saved = json.loads(self.path.read_text(encoding="utf-8"))
            if 'bilingual_setup' not in self.saved:
                if self.saved.get('language','en') == 'en':
                    self.saved.update(language='auto', stt_model='auto')
                self.saved['bilingual_setup'] = True
                self.save()
            for key, value in self.saved.items():
                try:
                    self[key] = validate(key, value)
                except ValueError as error:
                    print(f"Ignoring setting: {error}")
        else:
            self.saved = copy.deepcopy(DEFAULTS)
            self.save()

    def update_from_ui(self, changes):
        blocked = FILE_ONLY & set(changes)
        if blocked:
            raise ValueError(f"Edit data/config.json to change {', '.join(sorted(blocked))}")
        checked = {k: validate(k, v) for k, v in changes.items()}  # all or nothing
        self.update(checked)
        self.saved.update(checked)
        self.save()

    def set_location(self, location):
        """Only the current place is kept; no history."""
        self["location"] = self.saved["location"] = validate("location", location)
        self.save()

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(self.saved, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(temp, self.path)


