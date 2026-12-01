"""Write today's forecast-versus-measured pairs as a CSV for the live report page.

    python3 -I export_live.py            today (New York)
    python3 -I export_live.py 2026-12-01

Prints the path of the new file in live/. One row per (hour, hours ahead) that Kairos,
weather.com and the Weather Service all predicted from the same hour and Central Park has measured.
"""
import csv
import os
import sqlite3
import sys
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from feel import standard_feel  # noqa: E402
from record import DB  # noqa: E402

NY = ZoneInfo("America/New_York")
F = lambda c: None if c is None else round(c * 1.8 + 32, 1)
when = lambda s: datetime.strptime(s, "%Y-%m-%dT%H:00Z").replace(tzinfo=timezone.utc)


def main():
    day = sys.argv[1] if len(sys.argv) > 1 else datetime.now(NY).strftime("%Y-%m-%d")
    con = sqlite3.connect(DB)
    truth = {}
    for st, valid, air, rh, wind in con.execute("select station, valid_utc, air_c, rh, wind_ms from readings"):
        truth.setdefault(st, {})[valid] = (air, rh, wind)
    fc = {}
    for src, issued, valid, air, feels in con.execute("select source, issued_utc, valid_utc, air_c, feels_c from fc"):
        fc.setdefault(src, {})[(issued, valid)] = (air, feels)
    srcs = [("kairos", "kairos"), ("weather.com", "weathercom"), ("nws", "nws")]
    if any(s not in fc for s, _ in srcs):
        sys.exit("not every forecaster has data yet")
    common = set.intersection(*(set(fc[s]) for s, _ in srcs))
    rows = []
    for issued, valid in sorted(common, key=lambda k: (k[1], k[0])):
        local = when(valid).astimezone(NY)
        lead = round((when(valid) - when(issued)).total_seconds() / 3600)
        if local.strftime("%Y-%m-%d") != day or valid not in truth.get("KNYC", {}) or not 0 <= lead <= 24:
            continue
        air, rh, wind = truth["KNYC"][valid]
        row = {"day": day, "hour": local.strftime("%Y-%m-%dT%H:00"), "n": local.hour,
               "label": local.strftime("%-I %p").lower(), "lead": lead, "measured": F(air),
               "measured_feel": None if rh is None or wind is None else F(standard_feel(air, rh, wind))}
        for s, col in srcs:
            row[col], row[col + "_feel"] = F(fc[s][(issued, valid)][0]), F(fc[s][(issued, valid)][1])
        for st, col in (("KJRB", "downtown"), ("F4321", "ues"), ("BATN6", "battery")):
            row[col] = F(truth.get(st, {}).get(valid, (None,))[0]) if lead == 0 else None
        rows.append(row)
    if not rows:
        sys.exit("no scored hours yet for " + day)
    path = os.path.join(HERE, "live", "pairs_" + datetime.now(NY).strftime("%Y-%m-%d_%H%M%S") + ".csv")
    with open(path, "x", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(path)
    print(f"{len(rows)} rows, hours {rows[0]['label']} to {rows[-1]['label']}")


if __name__ == "__main__":
    main()
