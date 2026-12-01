"""Score every forecaster against what Manhattan's thermometers actually measured.

    python3 -I score.py                  everything recorded so far
    python3 -I score.py --day 2026-12-01 one New York day only
    python3 -I score.py --json           the same numbers as JSON (for the daily report)

Only hours that every compared forecaster predicted, from the same hour of issue, are counted,
so nobody is scored on an easier set of hours than anybody else.
"""
import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # -I hides the script's folder

from feel import standard_feel, sun_elevation  # noqa: E402
from record import DB, LAT, LON, STATIONS  # noqa: E402

NAMES = {"kairos": "Kairos", "weather.com": "weather.com", "nws": "Weather Service"}
BUCKETS = [("right now", 0, 0), ("1-6 h ahead", 1, 6), ("7-24 h ahead", 7, 24)]
NEW_YORK = ZoneInfo("America/New_York")
F = 1.8  # °C difference to °F difference


def when(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:00Z").replace(tzinfo=timezone.utc)


def load(day):
    con = sqlite3.connect(DB)
    truth = {}
    for station, valid, air, rh, wind in con.execute("select station, valid_utc, air_c, rh, wind_ms from readings"):
        truth.setdefault(station, {})[valid] = (air, rh, wind)
    fc = {}
    for src, issued, valid, air, wind, feels in con.execute(
            "select source, issued_utc, valid_utc, air_c, wind_ms, feels_c from fc"):
        if day and when(valid).astimezone(NEW_YORK).strftime("%Y-%m-%d") != day:
            continue
        fc.setdefault(src, {})[(issued, valid)] = (air, wind, feels)
    return truth, fc


def summarise(diffs, scale):
    if not diffs:
        return None
    return {"miss": sum(abs(x) for x in diffs) / len(diffs) * scale,
            "lean": sum(diffs) / len(diffs) * scale, "n": len(diffs)}


def score(day=None):
    truth, fc = load(day)
    sources = [s for s in ("kairos", "weather.com", "nws") if s in fc]
    out = {"day": day, "sources": [NAMES[s] for s in sources], "tables": [], "wins": {}}
    if len(sources) == 0:
        return out
    common = set.intersection(*(set(fc[s]) for s in sources))
    out["scored"] = len({k for k in common if k[1] in truth.get("KNYC", {})})

    def table(title, note, station, pick, actual, scale, unit, keep=lambda k: True):
        obs = truth.get(station, {})
        rows = {}
        for s in sources:
            cells = []
            for _, lo, hi in BUCKETS:
                diffs = []
                for k in common:
                    lead = round((when(k[1]) - when(k[0])).total_seconds() / 3600)
                    if not (lo <= lead <= hi) or k[1] not in obs or not keep(k):
                        continue
                    t = actual(obs[k[1]])
                    # Count an hour only when every forecaster has a number for it.
                    if t is None or any(pick(fc[x][k]) is None for x in sources):
                        continue
                    diffs.append(pick(fc[s][k]) - t)
                cells.append(summarise(diffs, scale))
            rows[NAMES[s]] = cells
        if any(c for cells in rows.values() for c in cells):
            out["tables"].append({"title": title, "note": note, "unit": unit, "rows": rows})

    def felt(o):
        air, rh, wind = o
        return None if rh is None or wind is None else standard_feel(air, rh, wind)

    dark = lambda k: sun_elevation(when(k[1]), LAT, LON) < 0
    for station, name in STATIONS.items():
        table(f"AIR TEMPERATURE at {name} ({station})", "", station, lambda r: r[0], lambda o: o[0], F, "°F")
    table("FEELS LIKE at Central Park, all hours",
          "Truth is the standard wind-chill / heat-index number from the measured air, wind and humidity. "
          "Kairos adds sun on purpose, so by day it is expected to read warmer than this.",
          "KNYC", lambda r: r[2], felt, F, "°F")
    table("FEELS LIKE at Central Park, dark hours only",
          "With no sun, every forecaster is aiming at the same thing.",
          "KNYC", lambda r: r[2], felt, F, "°F", dark)
    table("WIND at Central Park",
          "The Central Park gauge sits among trees and reads low, so every forecaster looks too windy.",
          "KNYC", lambda r: r[1], lambda o: o[2], 2.23694, " mph")

    # Hour-by-hour at Central Park: the freshest forecast each one had for that hour ("right now").
    hours = []
    for (issued, valid) in sorted(common):
        if issued == valid and valid in truth.get("KNYC", {}):
            row = {"hour": when(valid).astimezone(NEW_YORK).strftime("%a %-I %p"),
                   "measured": truth["KNYC"][valid][0] * F + 32}
            for s in sources:
                row[NAMES[s]] = fc[s][(issued, valid)][0] * F + 32
            hours.append(row)
    out["hours"] = hours
    return out


def show(result):
    if not result["sources"]:
        print("No forecasts recorded yet.")
        return
    print(f"Comparing: {', '.join(result['sources'])}. {result.get('scored', 0)} forecast-hours scored at Central Park"
          + (f" for {result['day']}." if result["day"] else "."))
    print("Each cell: average miss, (average lean: + means too warm / too windy), n = hours counted.")
    for t in result["tables"]:
        print(f"\n{t['title']}")
        if t["note"]:
            print("  " + t["note"])
        print(f"  {'':16}" + "".join(f"{b[0]:>24}" for b in BUCKETS))
        for name, cells in t["rows"].items():
            line = ["-" if c is None else f"{c['miss']:.1f}{t['unit']} ({c['lean']:+.1f}) n={c['n']}" for c in cells]
            print(f"  {name:16}" + "".join(f"{c:>24}" for c in line))
    if result["hours"]:
        print("\nHOUR BY HOUR at Central Park: what each said the temperature was at that hour")
        names = result["sources"]
        print(f"  {'':10}{'measured':>10}" + "".join(f"{n:>17}" for n in names))
        for h in result["hours"]:
            print(f"  {h['hour']:10}{h['measured']:>9.1f}°" + "".join(f"{h[n]:>16.1f}°" for n in names))


def main():
    args = sys.argv[1:]
    day = args[args.index("--day") + 1] if "--day" in args else None
    result = score(day)
    if "--json" in args:
        print(json.dumps(result, indent=1))
    else:
        show(result)


if __name__ == "__main__":
    main()
