"""Where you are, and time arithmetic with IANA time zones (handles daylight saving)."""
import datetime
import re
import zoneinfo

import requests

DEFAULT_LOCATION = {"name": "Dalian", "region": "Liaoning, China", "timezone": "Asia/Shanghai",
                    "latitude": 38.914, "longitude": 121.6147}

# Places that are not the name of a time zone, so they still work offline.
ALIASES = {"dalian": "Asia/Shanghai", "beijing": "Asia/Shanghai", "china": "Asia/Shanghai",
           "shenzhen": "Asia/Shanghai", "uk": "Europe/London", "britain": "Europe/London",
           "england": "Europe/London", "oxford": "Europe/London", "cambridge": "Europe/London",
           "japan": "Asia/Tokyo", "netherlands": "Europe/Amsterdam", "boston": "America/New_York",
           "san francisco": "America/Los_Angeles", "india": "Asia/Kolkata",
           "germany": "Europe/Berlin", "france": "Europe/Paris", "utc": "UTC", "gmt": "UTC"}


def normalise(place):
    text = re.sub(r"[^a-z/_ +-]", "", str(place).lower()).strip()
    return re.sub(r"\s+time$", "", re.sub(r"^the ", "", text))


def offline_zone(place):
    """Time zone name for a place without using the internet, or None."""
    wanted = normalise(place)
    if wanted in ALIASES:
        return ALIASES[wanted]
    for zone in sorted(zoneinfo.available_timezones()):
        if wanted and wanted.replace(" ", "_") in (zone.lower(), zone.split("/")[-1].lower()):
            return zone
    return None


def geocode(place):
    reply = requests.get("https://geocoding-api.open-meteo.com/v1/search",
                         params={"name": place, "count": 1, "language": "en"}, timeout=8)
    reply.raise_for_status()
    results = reply.json().get("results")
    if not results:
        return None
    found = results[0]
    region = ", ".join(filter(None, [found.get("admin1"), found.get("country")]))
    return {"name": found["name"], "region": region, "timezone": found["timezone"],
            "latitude": found["latitude"], "longitude": found["longitude"]}


def look_up(place):
    """Full location if online; otherwise just the name and time zone."""
    try:
        found = geocode(place)
        if found:
            return found
    except requests.RequestException:
        pass
    zone = offline_zone(place)
    if zone:
        return {"name": str(place).title(), "region": "", "timezone": zone,
                "latitude": None, "longitude": None}
    return None


def zone_for(place):
    zone = offline_zone(place)
    if zone:
        return zone
    found = look_up(place)
    return found["timezone"] if found else None


def now_in(zone):
    return datetime.datetime.now(zoneinfo.ZoneInfo(zone))


def parse_clock(text):
    match = re.fullmatch(r"\s*(\d{1,2})(?::(\d{2}))?\s*([ap])?\.?(?:m\.?)?\s*", str(text).lower())
    if not match:
        raise ValueError("I need a time such as 8 AM or 14:30")
    hour, minute = int(match[1]), int(match[2] or 0)
    if match[3]:
        if not 1 <= hour <= 12:
            raise ValueError("That is not a valid 12-hour time")
        hour = hour % 12 + (12 if match[3] == "p" else 0)
    return datetime.time(hour, minute)


def convert_clock(clock, source_zone, target_zone, date=None):
    source = zoneinfo.ZoneInfo(source_zone)
    day = datetime.date.fromisoformat(date) if date else datetime.datetime.now(source).date()
    start = datetime.datetime.combine(day, parse_clock(clock), source)
    return start, start.astimezone(zoneinfo.ZoneInfo(target_zone))


def greeting(zone):
    hour = now_in(zone).hour
    if 5 <= hour < 12:
        return "Good morning"
    if 12 <= hour < 18:
        return "Good afternoon"
    if 18 <= hour < 23:
        return "Good evening"
    return "Burning the midnight oil"
