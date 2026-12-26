"""The only things Ultron can do to your Mac.

Each skill is a small function registered with @skill. The language model can
ask for these by name; it has no terminal and cannot run anything else.
To add a skill, write another decorated method that returns ok() or fail().
"""
import ast
import datetime
import difflib
import math
import operator
import platform
import re
import shutil
import subprocess
import time
import urllib.parse
import zoneinfo
from pathlib import Path

import requests

from . import places
from .study import StudyProtocol, domain_of

SKILLS = {}

APP_DIRS = ["/Applications", "/Applications/Utilities", "/System/Applications",
            "/System/Applications/Utilities", "/System/Library/CoreServices/Applications",
            str(Path.home() / "Applications")]
APP_ALIASES = {"we chat": "wechat", "微信": "wechat", "chrome": "google chrome", "vs code": "visual studio code",
               "vscode": "visual studio code", "settings": "system settings",
               "system preferences": "system settings", "word": "microsoft word",
               "excel": "microsoft excel", "browser": "safari"}
WEBSITES = {"replit": "https://replit.com", "youtube": "https://www.youtube.com",
            "google": "https://www.google.com", "gmail": "https://mail.google.com",
            "github": "https://github.com", "wikipedia": "https://wikipedia.org",
            "bilibili": "https://www.bilibili.com"}
WEATHER = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "foggy",
           48: "freezing fog", 51: "light drizzle", 53: "drizzle", 55: "heavy drizzle",
           61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain",
           67: "freezing rain", 71: "light snow", 73: "snow", 75: "heavy snow",
           80: "light showers", 81: "showers", 82: "violent showers", 85: "snow showers",
           86: "heavy snow showers", 95: "thunderstorms", 96: "thunderstorms with hail",
           99: "thunderstorms with hail"}


def ok(message):
    return {"ok": True, "message": message}


def fail(message):
    return {"ok": False, "message": message}


def skill(description, group=None, sensitive=False, optional=(), **params):
    """Register a method as a tool. params maps argument name to JSON type."""
    def wrap(func):
        SKILLS[func.__name__] = {
            "func": func, "group": group, "sensitive": sensitive,
            "params": params, "optional": set(optional),
            "schema": {"type": "function", "function": {
                "name": func.__name__, "description": description,
                "parameters": {
                    "type": "object",
                    "properties": {n: {"type": t} for n, t in params.items()},
                    "required": [n for n in params if n not in optional]}}}}
        return func
    return wrap


def simple(text):
    return " ".join(re.sub(r"[^\w']+", " ", str(text).lower()).split())


def installed_apps():
    apps = {simple(p.stem): p.stem for d in APP_DIRS for p in Path(d).glob("*.app")}
    apps.setdefault("finder", "Finder")
    return apps


def exact_app(spoken, apps):
    spoken = re.sub(r"^the | app$", "", simple(spoken))
    spoken = APP_ALIASES.get(spoken, spoken)
    if spoken == "wechat":
        return apps.get("wechat") or apps.get("微信") or apps.get("we chat")
    return apps.get(spoken) if spoken else None


def find_app(spoken, apps):
    match = exact_app(spoken, apps)
    spoken = re.sub(r"^the | app$", "", simple(spoken))
    spoken = APP_ALIASES.get(spoken, spoken)
    if match or not spoken or spoken == "wechat":
        return match
    partial = [k for k in apps if f" {spoken} " in f" {k} "]
    if partial:
        return apps[min(partial, key=len)]
    close = difflib.get_close_matches(spoken, list(apps), n=1, cutoff=0.8)
    return apps[close[0]] if close else None


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv,
        ast.Mod: operator.mod, ast.Pow: operator.pow,
        ast.USub: operator.neg, ast.UAdd: operator.pos}
_FUNCS = {n: getattr(math, n) for n in
          ("sqrt", "log", "log10", "log2", "exp", "sin", "cos", "tan", "asin", "acos",
           "atan", "radians", "degrees", "floor", "ceil")}
_FUNCS.update(abs=abs, round=round, ln=math.log)
_CONSTANTS = {"pi": math.pi, "e": math.e, "R": 8.314462618, "c": 299792458,
              "h": 6.62607015e-34, "NA": 6.02214076e23, "kB": 1.380649e-23}


def safe_eval(expression):
    """Arithmetic only: walks the syntax tree and never calls eval()."""
    if len(expression) > 200:
        raise ValueError("Expression is too long")

    def walk(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return float(node.value)
        if isinstance(node, ast.Name) and node.id in _CONSTANTS:
            return float(_CONSTANTS[node.id])
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](walk(node.left), walk(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](walk(node.operand))
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id in _FUNCS and not node.keywords):
            return _FUNCS[node.func.id](*[walk(a) for a in node.args])
        raise ValueError("Only numbers and maths functions are allowed")

    result = walk(ast.parse(expression.replace("^", "**"), mode="eval").body)
    if isinstance(result, complex) or not math.isfinite(result):
        raise ValueError("The result is not a finite real number")
    return result


# Each unit: (kind, factor to the base unit)
UNITS = {}
for _kind, _table in {
    "length": {"m meter metre": 1, "km kilometer kilometre": 1000, "cm centimeter": .01,
               "mm millimeter": .001, "mile mi": 1609.344, "foot feet ft": .3048,
               "inch inches in": .0254, "yard yd": .9144},
    "mass": {"kg kilogram": 1, "g gram": .001, "mg milligram": 1e-6,
             "lb lbs pound": .45359237, "ounce oz": .028349523125, "tonne": 1000},
    "volume": {"l liter litre": 1, "ml milliliter millilitre": .001,
               "gallon gal": 3.785411784, "cup": .2365882365},
    "time": {"s sec second": 1, "min minute": 60, "h hr hour": 3600, "day": 86400,
             "week": 604800},
    "speed": {"m/s": 1, "km/h kmh kph": 1 / 3.6, "mph": .44704, "knot": .514444},
    "data": {"byte b": 1, "kb kilobyte": 1e3, "mb megabyte": 1e6, "gb gigabyte": 1e9,
             "tb terabyte": 1e12},
    "pressure": {"pa pascal": 1, "kpa": 1000, "bar": 1e5, "atm": 101325,
                 "mmhg torr": 133.322387415, "psi": 6894.757293},
    "energy": {"j joule": 1, "kj": 1000, "cal calorie": 4.184, "kcal": 4184,
               "ev": 1.602176634e-19, "kwh": 3.6e6},
}.items():
    for _names, _factor in _table.items():
        for _name in _names.split():
            UNITS[_name] = (_kind, _factor)
TEMPERATURE = {"c": "c", "celsius": "c", "f": "f", "fahrenheit": "f", "k": "k", "kelvin": "k"}


def convert(value, source, target):
    def unit(name):
        name = name.lower().strip().replace("°", "").replace("degrees ", "")
        if name in TEMPERATURE or name in UNITS:
            return name
        return name.rstrip("s")

    a, b = unit(source), unit(target)
    if a in TEMPERATURE and b in TEMPERATURE:
        kelvin = {"c": value + 273.15, "f": (value - 32) * 5 / 9 + 273.15, "k": value}[TEMPERATURE[a]]
        return {"c": kelvin - 273.15, "f": (kelvin - 273.15) * 9 / 5 + 32, "k": kelvin}[TEMPERATURE[b]]
    if a not in UNITS or b not in UNITS or UNITS[a][0] != UNITS[b][0]:
        raise ValueError(f"I cannot convert {source} to {target}")
    return value * UNITS[a][1] / UNITS[b][1]


def run_command(*args):
    """Run one macOS tool without a shell."""
    try:
        done = subprocess.run(args, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired) as error:
        return False, str(error)
    return done.returncode == 0, (done.stdout or done.stderr).strip()


class ToolBox:
    def __init__(self, config, memory, reminders, run=run_command, apps=installed_apps):
        self.config, self.memory, self.reminders = config, memory, reminders
        self.run, self.apps = run, apps
        self.study = StudyProtocol(config, run)

    def zone(self):
        return self.config["location"]["timezone"]

    def allowed(self, name):
        group = SKILLS[name]["group"]
        if group == "memory":
            return self.config["memory_enabled"]
        return group is None or self.config["permissions"].get(group, False)

    def schemas(self):
        return [s["schema"] for name, s in SKILLS.items() if self.allowed(name)]

    def check(self, name, args):
        """Return (clean arguments, None) or (None, failure)."""
        if name not in SKILLS:
            return None, fail(f"There is no tool called {name}.")
        if not self.allowed(name):
            return None, fail(f"Permission for {SKILLS[name]['group']} is switched off.")
        spec, clean = SKILLS[name], {}
        for key, kind in spec["params"].items():
            value = (args or {}).get(key)
            if value in (None, ""):
                if key in spec["optional"]:
                    continue
                return None, fail(f"I need the {key.replace('_', ' ')} for that.")
            try:
                clean[key] = float(value) if kind == "number" else str(value)[:500]
                if kind == "number" and not math.isfinite(clean[key]):
                    raise ValueError
            except (TypeError, ValueError):
                return None, fail(f"{key} must be a number.")
        return clean, None

    def sensitive(self, name):
        return name in SKILLS and SKILLS[name]["sensitive"]

    def execute(self, name, args, confirmed=False):
        clean, problem = self.check(name, args)
        if problem:
            return problem
        if self.sensitive(name) and not confirmed:
            return fail("That needs your confirmation first.")
        try:
            return SKILLS[name]["func"](self, **clean)
        except requests.RequestException:
            return fail("I cannot reach that online service right now.")
        except Exception as error:  # report it, never pretend it worked
            return fail(f"That failed: {error}")

    def _mac(self, success, *args):
        worked, output = self.run(*args)
        if worked:
            return ok(success)
        return fail(f"macOS refused that action. {output[:150]}".strip())

    def _script(self, success, script):
        return self._mac(success, "osascript", "-e", script)

    def _blocked_by_study(self, site):
        domain = domain_of(site)
        if domain and self.study.blocks("https://" + domain):
            return {"ok": False, "message": f"{domain} is blocked by Study Protocol. Override it?",
                    "confirm": {"name": "unlock_and_open", "args": {"site": domain},
                                "label": f"unlock {domain} for 5 minutes and open it"}}
        return None

    @skill("Open a Mac application by name.", "apps", name="string")
    def open_app(self, name):
        if simple(name) == "google":
            return self.execute("open_website", {"site": "google"})
        blocked = self._blocked_by_study(name)
        if blocked:
            return blocked
        if simple(name) in ('zoom', 'zoom us', 'zoom workplace'):
            return self._mac('Opened Zoom.', 'open', '-b', 'us.zoom.xos')
        app = find_app(name, self.apps())
        if not app and simple(name) in ("we chat", "wechat", "微信"):
            app = "WeChat"
        if app:
            return self._mac(f"Opened {app}.", "open", "-a", app)
        if simple(name) in WEBSITES and self.config["permissions"]["web"]:
            return self.open_website(simple(name))
        return fail(f"I could not find an app called {name}.")

    @skill("Quit a Mac application.", "apps", sensitive=True, name="string")
    def close_app(self, name):
        app = find_app(name, self.apps())
        if not app:
            return fail(f"I could not find an app called {name}.")
        safe = app.replace("\\", "\\\\").replace('"', '\\"')
        return self._script(f"Asked {app} to quit.", f'quit app "{safe}"')

    @skill("Open a website such as replit, youtube, or a domain like python.org.", "web", site="string")
    def open_website(self, site):
        url = WEBSITES.get(simple(site))
        if not url:
            host = re.sub(r"^https?://", "", site.strip().lower()).rstrip("/")
            if not re.fullmatch(r"([a-z0-9-]+\.)+[a-z]{2,}(/[\w\-./]*)?", host):
                return fail(f"I do not know the website {site}.")
            url = "https://" + host
        blocked = self._blocked_by_study(url)
        if blocked:
            return blocked
        return self._mac(f"Opened {url} in your browser.", "open", url)

    @skill("Search the web in the browser. Results are shown to the user; you cannot read them.",
           "web", query="string")
    def web_search(self, query):
        url = "https://www.google.com/search?q=" + urllib.parse.quote_plus(query)
        return self._mac(f"Opened a web search for {query}.", "open", url)

    @skill("Open one of the user's designated folders, e.g. downloads.", "folders", name="string")
    def open_folder(self, name):
        key = re.sub(r"^(my |the )| folder$", "", simple(name))
        path = self.config["folders"].get(key)
        if not path:
            return fail(f"{name} is not on the folder list. Add it in Settings.")
        full = Path(path).expanduser()
        if not full.is_dir() or full.resolve().suffix:
            return fail(f"The {key} folder is missing.")
        return self._mac(f"Opened your {key} folder.", "open", str(full))

    @skill("Control music. action is play, pause, next or previous.", "media", action="string")
    def music(self, action):
        verbs = {"play": "play", "resume": "play", "pause": "pause", "stop": "pause",
                 "next": "next track", "skip": "next track", "previous": "previous track"}
        if action.lower() not in verbs:
            return fail("I can play, pause, skip or go back.")
        app = self.config["music_app"]
        return self._script(f"Sent {action} to {app}.",
                            f'tell application "{app}" to {verbs[action.lower()]}')

    @skill("Change system volume. action is up, down, mute, unmute or set (level 0-100).",
           "media", optional=("level",), action="string", level="number")
    def volume(self, action, level=None):
        current = "output volume of (get volume settings)"
        scripts = {"up": f"set volume output volume (({current}) + 15)",
                   "down": f"set volume output volume (({current}) - 15)",
                   "mute": "set volume with output muted",
                   "unmute": "set volume without output muted"}
        if action == "set" and level is not None:
            level = int(min(100, max(0, level)))
            return self._script(f"Volume set to {level}.", f"set volume output volume {level}")
        if action not in scripts:
            return fail("I can turn volume up, down, mute, unmute, or set a level.")
        return self._script(f"Volume {action} done.", scripts[action])

    @skill("Current weather and forecast. when is today or tomorrow. Omit place for the user's location.",
           optional=("place", "when"), place="string", when="string")
    def get_weather(self, place="", when="today"):
        where = self._where(place)
        if not where:
            return fail(f"I could not find {place}.")
        data = self._forecast(where)
        unit = self.config["temperature_unit"]
        day = 1 if "tomorrow" in when.lower() else 0
        daily = data["daily"]
        text = (f"{'Tomorrow' if day else 'Today'} in {where['name']}: "
                f"{WEATHER.get(daily['weather_code'][day], 'mixed')}, "
                f"{round(daily['temperature_2m_min'][day])} to "
                f"{round(daily['temperature_2m_max'][day])} degrees {unit}, "
                f"{daily['precipitation_probability_max'][day]} percent chance of precipitation.")
        if not day:
            now = data["current"]
            text += (f" Right now {round(now['temperature_2m'])} degrees, "
                     f"{WEATHER.get(now['weather_code'], 'mixed')}.")
        return ok(text)

    def _where(self, place):
        where = places.look_up(place) if place else self.config["location"]
        if where and where["latitude"] is None:
            where = places.geocode(where["name"])
        return where

    def _forecast(self, where):
        reply = requests.get("https://api.open-meteo.com/v1/forecast", timeout=10, params={
            "latitude": where["latitude"], "longitude": where["longitude"],
            "current": "temperature_2m,weather_code",
            "temperature_unit": self.config["temperature_unit"],
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,"
                     "precipitation_probability_max,sunrise,sunset",
            "timezone": where["timezone"], "forecast_days": 2})
        reply.raise_for_status()
        return reply.json()

    @skill("Sunrise and sunset. when is today or tomorrow. Omit place for the user's location.",
           optional=("place", "when"), place="string", when="string")
    def sun_times(self, place="", when="today"):
        where = self._where(place)
        if not where:
            return fail(f"I could not find {place}.")
        daily = self._forecast(where)["daily"]
        day = 1 if "tomorrow" in when.lower() else 0
        return ok(f"In {where['name']}, sunrise is {daily['sunrise'][day][-5:]} and "
                  f"sunset {daily['sunset'][day][-5:]} local time.")

    @skill("Date and time now. Omit place for the user's location.", optional=("place",), place="string")
    def get_time(self, place=""):
        zone = places.zone_for(place) if place else self.zone()
        if not zone:
            return fail(f"I do not know the time zone of {place}.")
        name = place.title() if place else self.config["location"]["name"]
        return ok(f"In {name} it is {places.now_in(zone):%H:%M on %A, %B %d}.")

    @skill("Convert a clock time between places. Omit to_place for the user's location. date is YYYY-MM-DD.",
           optional=("to_place", "date"), time="string", from_place="string", to_place="string", date="string")
    def convert_time(self, time, from_place, to_place="", date=None):
        source = places.zone_for(from_place)
        target = places.zone_for(to_place) if to_place else self.zone()
        if not source or not target:
            return fail("I do not know one of those time zones.")
        start, end = places.convert_clock(time, source, target, date)
        where = to_place.title() if to_place else self.config["location"]["name"]
        return ok(f"{start:%H:%M on %A} in {from_place} is {end:%H:%M on %A} in {where}.")

    @skill("Set where the user is now. Use only when they say they have moved or arrived.",
           "location", sensitive=True, city="string")
    def set_location(self, city):
        found = places.look_up(city)
        if not found:
            return fail(f"I could not find {city}. Your location is unchanged.")
        self.config.set_location(found)
        where = ", ".join(filter(None, [found["name"], found["region"]]))
        return ok(f"Location set to {where}. Time zone {found['timezone']}, "
                  f"local time {places.now_in(found['timezone']):%H:%M}.")

    def mac_zone(self):
        worked, output = self.run("readlink", "/etc/localtime")
        return output.split("zoneinfo/")[-1] if worked and "zoneinfo/" in output else "unknown"

    @skill("Show the Mac's system time zone compared with the user's location.", "system")
    def system_timezone(self):
        return ok(f"Your Mac is set to {self.mac_zone()}. Your Ultron location uses {self.zone()}.")

    @skill("Open Date and Time settings so the user can change the Mac's time zone.",
           "system", sensitive=True)
    def open_timezone_settings(self):
        return self._mac("Opened Date and Time settings. Choose the time zone there.", "open",
                         "x-apple.systempreferences:com.apple.Date-Time-Settings.extension")

    @skill("Start a countdown timer.", "reminders", optional=("label",), minutes="number", label="string")
    def set_timer(self, minutes, label="timer"):
        if not 0 < minutes <= 24 * 60:
            return fail("A timer must be between a moment and 24 hours.")
        self.reminders.add(text=f"Your {label} is done." if label != "timer" else "Your timer is done.",
                           due=time.time() + minutes * 60)
        seconds = round(minutes * 60)
        length = f"{seconds} seconds" if seconds < 60 else f"{round(minutes, 2):g} minutes"
        return ok(f"Timer set for {length}.")

    @skill("Set a reminder at YYYY-MM-DD HH:MM. timezone_place only if the time is in another "
           "place's time, e.g. UK.", "reminders", optional=("timezone_place",),
           text="string", at="string", timezone_place="string")
    def set_reminder(self, text, at, timezone_place=""):
        zone = places.zone_for(timezone_place) if timezone_place else self.zone()
        if not zone:
            return fail(f"I do not know the time zone of {timezone_place}.")
        try:
            due = datetime.datetime.strptime(at.replace("T", " ")[:16], "%Y-%m-%d %H:%M")
        except ValueError:
            return fail("I need the reminder time as a date and time.")
        due = due.replace(tzinfo=zoneinfo.ZoneInfo(zone))
        if due.timestamp() <= time.time():
            return fail("That time has already passed.")
        self.reminders.add(text=f"Reminder: {text}", due=due.timestamp())
        local = due.astimezone(zoneinfo.ZoneInfo(self.zone()))
        return ok(f"Reminder set for {local:%B %d at %H:%M} your time. It fires while Ultron is running.")

    @skill("List pending timers and reminders (times shown in the user's current time zone).", "reminders")
    def list_reminders(self):
        items = sorted(self.reminders.all(), key=lambda i: i["due"])
        if not items:
            return ok("There are no pending timers or reminders.")
        zone = zoneinfo.ZoneInfo(self.zone())
        return ok("; ".join(f"number {i['id']}, {i['text']} at "
                            f"{datetime.datetime.fromtimestamp(i['due'], zone):%b %d %H:%M}" for i in items))

    @skill("Cancel a timer or reminder by its number.", "reminders", number="number")
    def cancel_reminder(self, number):
        return ok("Cancelled.") if self.reminders.delete(int(number)) else fail("No such reminder.")

    @skill("Calculate exactly. Python-style maths: sqrt, log, sin, pi, ** and constants R, c, h, NA, kB.",
           expression="string")
    def calculate(self, expression):
        return ok(f"{expression} = {safe_eval(expression):.10g}")

    @skill("Convert between units.", value="number", from_unit="string", to_unit="string")
    def convert_units(self, value, from_unit, to_unit):
        return ok(f"{value:g} {from_unit} = {convert(value, from_unit, to_unit):.8g} {to_unit}")

    @skill("Battery level, free disk space and macOS version.", "system")
    def system_info(self):
        worked, output = self.run("pmset", "-g", "batt")
        level = re.search(r"(\d+)%", output) if worked else None
        battery = f"Battery {level.group(1)} percent." if level else "Battery level unavailable."
        free = shutil.disk_usage(Path.home()).free / 1e9
        return ok(f"{battery} {free:.0f} GB free disk. macOS {platform.mac_ver()[0] or 'unknown'}.")

    @skill("Save a screenshot to the Desktop.", "system", sensitive=True)
    def take_screenshot(self):
        name = datetime.datetime.now().strftime("Screenshot-%Y%m%d-%H%M%S.png")
        return self._mac("Screenshot saved to your Desktop.",
                         "screencapture", "-x", str(Path.home() / "Desktop" / name))

    @skill("Turn off the display.", "system", sensitive=True)
    def sleep_display(self):
        return self._mac("Display turned off.", "pmset", "displaysleepnow")

    @skill("Remember a fact, only when the user asks you to remember it.", "memory", fact="string")
    def remember(self, fact):
        self.memory.add(text=fact)
        return ok(f"Remembered: {fact}")

    @skill("Forget a memory by its number.", "memory", sensitive=True, number="number")
    def forget(self, number):
        return ok("Forgotten.") if self.memory.delete(int(number)) else fail("No such memory.")

    # ---- Study Protocol -------------------------------------------------
    @skill("Start Study Protocol. block and open are comma-separated websites or app names to add.",
           "study", sensitive=True, optional=("objective", "block", "open"),
           objective="string", block="string", open="string")
    def start_study(self, objective="", block="", open=""):
        split = lambda text: [p.strip() for p in re.split(r",| and ", text) if p.strip()]
        message = self.study.activate(objective, split(block))
        opened, problems = [], []
        for item in [*self.config["study_apps"], *self.config["study_sites"], *split(open)]:
            is_site = "." in item or simple(item) in WEBSITES
            group = "web" if is_site else "apps"
            if not self.config["permissions"][group]:
                problems.append(f"Permission for {group} is off, so I did not open {item}.")
                continue
            result = self.open_website(item) if is_site else self.open_app(item)
            (opened if result["ok"] else problems).append(item if result["ok"] else result["message"])
        if opened:
            message += f" Opened {', '.join(opened)}."
        result = ok(" ".join([message, *problems]))
        count = len(self.study.open_distractions())
        if count:
            result["message"] += (f" {count} distracting tabs were already open. Shall I set them aside? "
                                  "Unsaved text in those tabs could be lost.")
            result["confirm"] = {"name": "park_tabs", "args": {}, "label": "set aside distracting tabs"}
        return result

    @skill("Pause, resume or end Study Protocol. action is pause, resume or stop. "
           "minutes resumes a pause automatically.", "study", optional=("minutes",),
           action="string", minutes="number")
    def study_control(self, action, minutes=0):
        actions = {"pause": lambda: self.study.pause(min(max(minutes, 0), 240)),
                   "resume": self.study.resume, "stop": self.study.deactivate}
        return ok(actions[action]()) if action in actions else fail("Say pause, resume or stop.")

    @skill("Temporarily allow a blocked website. No justification is needed.", "study",
           optional=("minutes",), site="string", minutes="number")
    def unlock_site(self, site, minutes=5):
        return ok(self.study.unlock(site, minutes))

    @skill("Unlock a site for five minutes and open it.", "study", sensitive=True, site="string")
    def unlock_and_open(self, site):
        if not self.allowed("open_website"):
            return fail("Web permission is off.")
        self.study.unlock(site)
        return self.open_website(site)

    @skill("Move distracting tabs that were already open to the notice page.", "study", sensitive=True)
    def park_tabs(self):
        return ok(self.study.park_open_tabs())

    @skill("Reopen tabs that Study Protocol set aside.", "study")
    def restore_tabs(self):
        return ok(self.study.restore_tabs())
