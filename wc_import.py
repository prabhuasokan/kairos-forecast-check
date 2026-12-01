"""Save and import one weather.com reading.

    python3 -I wc_import.py [place] <<'END'
    ISSUED 2026-12-01T07
    2026-12-01T07,43,51,10
    2026-12-01T08,44,51,9
    END

place is a key from places.py (default nyc). The first line is the hour the page was read, in
the place's local time. Each line after it is
hour,temperature °F,humidity %,wind mph. The first row may be the page's "Now" row, labelled
with the issued hour. A new file is written to inbox/ each time; nothing is overwritten.
"""
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    lines = [l.strip() for l in sys.stdin.read().splitlines() if l.strip()]
    m = re.fullmatch(r"ISSUED (\d{4}-\d\d-\d\dT\d\d)", lines[0])
    if not m:
        sys.exit("first line must be: ISSUED YYYY-MM-DDTHH")
    issued = datetime.fromisoformat(m.group(1) + ":00")
    hours, seen = [], set()
    for l in lines[1:]:
        m = re.fullmatch(r"(\d{4}-\d\d-\d\dT\d\d),(-?\d+),(\d+),(\d+)", l)
        if not m:
            sys.exit(f"cannot read line: {l}")
        when = datetime.fromisoformat(m.group(1) + ":00")
        air, humidity, wind = int(m.group(2)), int(m.group(3)), int(m.group(4))
        if when in seen or not -30 <= air <= 120 or not 0 <= humidity <= 100 or not 0 <= wind <= 150:
            sys.exit(f"suspicious line: {l}")
        seen.add(when)
        hours.append({"local": when.strftime("%Y-%m-%dT%H:00"), "air_f": air, "humidity": humidity, "wind_mph": wind})
    whens = sorted(seen)
    if len(hours) < 12:
        sys.exit(f"only {len(hours)} hours; expected at least 12")
    if whens[0] < issued or whens[0] > issued + timedelta(hours=2):
        sys.exit("the first hour is not within two hours of the issued hour")
    if any(b - a != timedelta(hours=1) for a, b in zip(whens, whens[1:])):
        sys.exit("hours are not consecutive")

    place = sys.argv[1] if len(sys.argv) > 1 else "nyc"
    base = os.path.join(HERE, "inbox", f"weathercom_{place}_" + issued.strftime("%Y-%m-%d_%H00"))
    path, n = base + ".json", 1
    while os.path.exists(path):
        n += 1
        path = f"{base}_{n}.json"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "x") as f:
        json.dump({"place": place, "source": "weather.com", "issued_local": issued.strftime("%Y-%m-%dT%H:00"), "hours": hours}, f, indent=0)
    print(os.path.basename(path))
    subprocess.run([sys.executable, "-I", os.path.join(HERE, "record.py"), "--import", path], check=True)


if __name__ == "__main__":
    main()
