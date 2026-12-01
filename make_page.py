"""Write docs/index.html, the scoreboard page GitHub Pages serves. Run after record.py.

    python3 -I make_page.py

The page carries its own data (the last 14 New York days) and draws everything in the browser,
so it needs no server and no other files.
"""
import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from feel import standard_feel  # noqa: E402
from record import DB, LAT, LON  # noqa: E402
from feel import sun_elevation  # noqa: E402

NY = ZoneInfo("America/New_York")
DAYS = 14
SOURCES = ["kairos", "weather.com", "nws"]
STATIONS = ["KJRB", "F4321", "BATN6"]


def f(c):
    return None if c is None else round(c * 1.8 + 32, 1)


def when(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:00Z").replace(tzinfo=timezone.utc)


def build():
    con = sqlite3.connect(DB)
    truth = {}
    for st, valid, air, rh, wind in con.execute("select station, valid_utc, air_c, rh, wind_ms from readings"):
        truth.setdefault(st, {})[valid] = (air, rh, wind)
    fc = {}
    for src, issued, valid, air, feels in con.execute("select source, issued_utc, valid_utc, air_c, feels_c from fc"):
        fc.setdefault(src, {})[(issued, valid)] = (air, feels)
    if any(s not in fc for s in SOURCES):
        return {"days": {}, "updated": None}
    common = set.intersection(*(set(fc[s]) for s in SOURCES))
    first_day = (datetime.now(NY) - timedelta(days=DAYS - 1)).strftime("%Y-%m-%d")
    days = {}
    # One row per (hour, hours ahead): [hour 0-23, lead, measured, measured feels-like, dark,
    #   kairos, kairos feel, weather.com, weather.com feel, nws, nws feel, downtown, ues, battery,
    #   apple, apple feel]   (Apple's own numbers exist from 1 Dec 2026 9 am; null before)
    for issued, valid in sorted(common, key=lambda k: (k[1], k[0])):
        lead = round((when(valid) - when(issued)).total_seconds() / 3600)
        local = when(valid).astimezone(NY)
        day = local.strftime("%Y-%m-%d")
        if day < first_day or not 0 <= lead <= 24 or valid not in truth.get("KNYC", {}):
            continue
        air, rh, wind = truth["KNYC"][valid]
        felt = None if rh is None or wind is None else f(standard_feel(air, rh, wind))
        row = [local.hour, lead, f(air), felt, 1 if sun_elevation(when(valid), LAT, LON) < 0 else 0]
        for s in SOURCES:
            row += [f(fc[s][(issued, valid)][0]), f(fc[s][(issued, valid)][1])]
        row += [f(truth.get(st, {}).get(valid, (None,))[0]) for st in STATIONS]
        apple = fc.get("apple", {}).get((issued, valid))
        row += [f(apple[0]), f(apple[1])] if apple else [None, None]
        days.setdefault(day, []).append(row)
    return {"days": days, "updated": datetime.now(NY).strftime("%-d %b, %-I:%M %p").replace("AM", "am").replace("PM", "pm")}


def main():
    data = build()
    template = open(os.path.join(HERE, "page_template.html"), encoding="utf-8").read()
    html = template.replace("/*DATA*/null", json.dumps(data, separators=(",", ":")))
    os.makedirs(os.path.join(HERE, "docs"), exist_ok=True)
    with open(os.path.join(HERE, "docs", "index.html"), "w", encoding="utf-8") as out:
        out.write(html)
    print("page:", sum(len(v) for v in data["days"].values()), "rows,", len(data["days"]), "days")


if __name__ == "__main__":
    main()
