"""Study Protocol: voluntary, reversible website blocking in your own browser.

No admin rights, no hosts file, no proxy. While the protocol is active Ultron
looks at the address of open tabs and sends blocked ones to a local notice page.
Quit Ultron and every restriction is gone. Nothing is saved between runs.
"""
import re
import threading
import time
from urllib.parse import quote, urlparse

BROWSERS = ("Safari", "Google Chrome", "Microsoft Edge", "Brave Browser")
# Never blockable: messages, mail, calls, maps, health and emergencies.
NEVER_BLOCK = ("whatsapp.com", "wechat.com", "weixin.qq.com", "wx.qq.com", "telegram.org",
               "signal.org", "mail.google.com", "outlook.com", "outlook.live.com", "mail.qq.com",
               "messages.google.com", "meet.google.com", "zoom.us", "teams.microsoft.com",
               "facetime.apple.com", "maps.google.com", "maps.apple.com", "apple.com",
               "nhs.uk", "who.int", "gov.cn", "gov.uk", "localhost", "127.0.0.1")
NAMES = {"instagram": "instagram.com", "youtube": "youtube.com", "tiktok": "tiktok.com",
         "reddit": "reddit.com", "twitter": "x.com", "x": "x.com", "facebook": "facebook.com",
         "bilibili": "bilibili.com", "douyin": "douyin.com", "netflix": "netflix.com",
         "weibo": "weibo.com", "discord": "discord.com", "twitch": "twitch.tv"}


def domain_of(site):
    """'Instagram', 'https://www.instagram.com/x' -> 'instagram.com'. None if unsure."""
    text = str(site).strip().lower().removesuffix(".")
    if text in NAMES:
        return NAMES[text]
    host = urlparse(text if "://" in text else "https://" + text).hostname or ""
    host = host.removeprefix("www.")
    return host if re.fullmatch(r"([a-z0-9-]+\.)+[a-z]{2,}", host) else None


def under(host, domain):
    return host == domain or host.endswith("." + domain)


def essential(domain):
    return any(under(domain, safe) or under(safe, domain) for safe in NEVER_BLOCK)


class StudyProtocol:
    def __init__(self, config, run, clock=time.time):
        self.config, self.run, self.clock = config, run, clock
        self.lock = threading.RLock()
        self.block_page = "http://127.0.0.1:8765/blocked"
        self.parked = []       # tab addresses we moved, so they can be restored
        self._reset()

    def _reset(self):
        self.state = "off"     # off, active, paused
        self.phase = "focus"   # focus, break
        self.objective = ""
        self.blocked = set()
        self.unlocked = {}     # domain -> expiry
        self.ignored = set()   # tabs that were already open: left alone unless you say so
        self.ends = 0.0
        self.left = 0.0
        self.auto_resume = 0.0

    # ---- session ------------------------------------------------------------
    def activate(self, objective="", extra_sites=()):
        generation = getattr(self, "generation", 0)
        snapshot = self.tabs() if self.state == "off" else []
        with self.lock:
            if generation != getattr(self, "generation", 0):
                return "Study activation cancelled."
            refused, added = [], set()
            for site in [*self.config["blocked_sites"], *extra_sites]:
                domain = domain_of(site)
                if not domain or essential(domain):
                    refused.append(str(site))
                else:
                    added.add(domain)
            if self.state == "off":
                self.ignored = {(b, url) for b, _, _, url in snapshot
                                if self._matches(url, added)}
            self.blocked |= added
            self.objective = objective or self.objective
            if self.state != "active":
                self.state, self.phase, self.auto_resume = "active", "focus", 0
                self.ends = self.clock() + self.config["focus_minutes"] * 60
            message = f"Study Protocol active. Blocking {', '.join(sorted(self.blocked)) or 'nothing yet'}."
            if refused:
                message += f" I will not block {', '.join(refused)}."
            return message

    def pause(self, minutes=0):
        with self.lock:
            if self.state != "active":
                return "Study Protocol is not running."
            self.left = max(0, self.ends - self.clock())
            self.state = "paused"
            self.auto_resume = self.clock() + minutes * 60 if minutes else 0
            tail = f" I will resume in {minutes:g} minutes." if minutes else " Say resume when you are back."
            return "Paused. Everything is unlocked and the timer is stopped." + tail

    def resume(self):
        with self.lock:
            if self.state != "paused":
                return "There is no paused Study Protocol."
            self.state, self.auto_resume = "active", 0
            self.ends = self.clock() + self.left
            return f"Study Protocol resumed, {max(1, round(self.left / 60))} minutes left in this block."

    def deactivate(self):
        self.generation = getattr(self, "generation", 0) + 1
        self.state = "off"
        with self.lock:
            self._reset()
            extra = " Say restore tabs to reopen the ones I moved." if self.parked else ""
            return "Study Protocol off. All restrictions lifted." + extra

    def unlock(self, site, minutes=5):
        with self.lock:
            domain = domain_of(site)
            if not domain:
                return f"I do not recognise the site {site}."
            minutes = min(max(float(minutes), 1), 240)
            self.unlocked[domain] = self.clock() + minutes * 60
            return f"{domain} unlocked for {minutes:g} minutes. No questions asked."

    # ---- blocking -----------------------------------------------------------
    def _matches(self, url, domains):
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            return None
        host = (parsed.hostname or "").lower()
        if essential(host) or re.search(r"/(direct|inbox|messages?|chat|calls?|help|support|emergency|accessibility)(/|$)", parsed.path, re.I):
            return None
        return next((d for d in domains if under(host, d)), None)

    def blocks(self, url):
        """The blocked domain this address falls under right now, or None."""
        with self.lock:
            if self.state != "active" or self.phase == "break":
                return None
            domain = self._matches(url, self.blocked)
            return None if not domain or self.unlocked.get(domain, 0) > self.clock() else domain

    def tabs(self):
        found = []
        for browser in BROWSERS:
            if not self.run("pgrep", "-x", browser)[0]:
                continue  # never launch a browser just to look at it
            script = (f'tell application "{browser}"\nset out to ""\n'
                      'repeat with w from 1 to count of windows\n'
                      'repeat with t from 1 to count of tabs of window w\n'
                      'set out to out & w & tab & t & tab & (URL of tab t of window w) & linefeed\n'
                      'end repeat\nend repeat\nreturn out\nend tell')
            worked, output = self.run("osascript", "-e", script)
            for line in output.splitlines() if worked else []:
                parts = line.split("\t")
                if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit():
                    found.append((browser, int(parts[0]), int(parts[1]), parts[2]))
        return found

    def _move(self, browser, window, tab, url, domain):
        page = f"{self.block_page}?site={quote(domain)}"
        # Only move the tab if it still shows the address we inspected.
        safe = url.replace("\\", "\\\\").replace('"', '\\"')
        script = (f'tell application "{browser}"\n'
                  f'if (URL of tab {tab} of window {window}) is "{safe}" then '
                  f'set URL of tab {tab} of window {window} to "{page}"\nend tell')
        if self.blocks(url) and self.run("osascript", "-e", script)[0]:
            self.parked = (self.parked + [url])[-50:]
            return True
        return False

    def open_distractions(self):
        return [t for t in self.tabs() if (t[0], t[3]) in self.ignored]

    def park_open_tabs(self):
        with self.lock:
            moved = sum(self._move(*t, self._matches(t[3], self.blocked))
                        for t in self.open_distractions() if self._matches(t[3], self.blocked))
            self.ignored = set()
            return f"Set aside {moved} distracting tabs. Say restore tabs to get them back."

    def restore_tabs(self):
        with self.lock:
            if not self.parked:
                return "There are no tabs to restore."
            for url in self.parked:
                domain = domain_of(url)
                if domain and self.state != "off":
                    self.unlocked[domain] = self.clock() + 300
                self.run("open", url)
            count, self.parked = len(self.parked), []
            return f"Restored {count} tabs."

    def tick(self):
        """Run every couple of seconds. Returns things Ultron should say."""
        says = []
        with self.lock:
            now = self.clock()
            if self.state == "paused" and self.auto_resume and now >= self.auto_resume:
                says.append(self.resume())
            if self.state != "active":
                return says
            if now >= self.ends:
                self.phase = "break" if self.phase == "focus" else "focus"
                minutes = self.config["break_minutes" if self.phase == "break" else "focus_minutes"]
                self.ends = now + minutes * 60
                says.append(f"Focus block complete. Take a {minutes:g} minute break."
                            if self.phase == "break" else "Break over. The universe of knowledge awaits.")
        # Asking the browser can be slow, so the lock is not held: the off switch never waits.
        moved = set()
        for browser, window, tab, url in self.tabs():
            domain = self.blocks(url)
            if domain and (browser, url) not in self.ignored:
                if self._move(browser, window, tab, url, domain):
                    moved.add(domain)
        for domain in moved:
            goal = f" You said you were here for {self.objective}." if self.objective else ""
            says.append(f"{domain} is resting during Study Protocol.{goal} Say unlock if you need it.")
        return says

    def status(self):
        with self.lock:
            left = self.left if self.state == "paused" else max(0, self.ends - self.clock())
            return {"state": self.state, "phase": self.phase, "objective": self.objective,
                    "blocked": sorted(self.blocked), "seconds": int(left) if self.state != "off" else 0,
                    "parked": len(self.parked)}
