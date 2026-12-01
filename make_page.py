"""Write docs/index.html, the scoreboard page GitHub Pages serves. Run after record.py.

    python3 -I make_page.py

The page carries its own data (the last 14 local days in each city) and draws everything in the
browser, so it needs no server and no other files.
"""
import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from feel import standard_feel, sun_elevation  # noqa: E402
from places import PLACES  # noqa: E402
from record import DB  # noqa: E402

DAYS = 14
SOURCES = ["kairos", "weather.com", "nws"]


def f(c):
    return None if c is None else round(c * 1.8 + 32, 1)


def when(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:00Z").replace(tzinfo=timezone.utc)


def build_place(con, key):
    P = PLACES[key]
    tz = ZoneInfo(P["tz"])
    others = [s for s in P["stations"] if s != P["ref"]]
    truth = {}
    for st, valid, air, rh, wind in con.execute("select station, valid_utc, air_c, rh, wind_ms from readings"):
        truth.setdefault(st, {})[valid] = (air, rh, wind)
    fc = {}
    for src, issued, valid, air, feels in con.execute(
            "select source, issued_utc, valid_utc, air_c, feels_c from fc where place = ?", (key,)):
        fc.setdefault(src, {})[(issued, valid)] = (air, feels)
    out = {"name": P["name"], "ref": P["ref_name"], "stations": [P["stations"][s] for s in others], "days": {}}
    if any(s not in fc for s in SOURCES):
        return out
    common = set.intersection(*(set(fc[s]) for s in SOURCES))
    first_day = (datetime.now(tz) - timedelta(days=DAYS - 1)).strftime("%Y-%m-%d")
    ref = truth.get(P["ref"], {})
    # One row per (hour, hours ahead): [hour 0-23, lead, measured, measured feels-like, dark,
    #   kairos, kairos feel, weather.com, weather.com feel, nws, nws feel, apple, apple feel,
    #   then each other thermometer's reading]. Apple's own numbers start 1 Dec 2026 9 am ET.
    for issued, valid in sorted(common, key=lambda k: (k[1], k[0])):
        lead = round((when(valid) - when(issued)).total_seconds() / 3600)
        local = when(valid).astimezone(tz)
        day = local.strftime("%Y-%m-%d")
        if day < first_day or not 0 <= lead <= 24 or valid not in ref:
            continue
        air, rh, wind = ref[valid]
        felt = None if rh is None or wind is None else f(standard_feel(air, rh, wind))
        row = [local.hour, lead, f(air), felt, 1 if sun_elevation(when(valid), P["lat"], P["lon"]) < 0 else 0]
        for s in SOURCES:
            row += [f(fc[s][(issued, valid)][0]), f(fc[s][(issued, valid)][1])]
        apple = fc.get("apple", {}).get((issued, valid))
        row += [f(apple[0]), f(apple[1])] if apple else [None, None]
        row += [f(truth.get(st, {}).get(valid, (None,))[0]) for st in others]
        out["days"].setdefault(day, []).append(row)
    return out


def main():
    con = sqlite3.connect(DB)
    data = {"places": {k: build_place(con, k) for k in PLACES},
            "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    template = open(os.path.join(HERE, "page_template.html"), encoding="utf-8").read()
    html = template.replace("/*DATA*/null", json.dumps(data, separators=(",", ":")))
    os.makedirs(os.path.join(HERE, "docs"), exist_ok=True)
    with open(os.path.join(HERE, "docs", "index.html"), "w", encoding="utf-8") as out:
        out.write(html)
    print("page:", {k: sum(len(v) for v in p["days"].values()) for k, p in data["places"].items()})


if __name__ == "__main__":
    main()
