"""Turn the text of weather.com's Manhattan hourly page into the lines wc_import.py takes, and import them.

    python3 -I wc_text.py page.txt          parse, save to inbox/ and import
    python3 -I wc_text.py page.txt --dry    only print the lines

page.txt is the page's visible text, as Claude in Chrome's get_page_text returns it. No script
runs in the page, so Chrome does not ask for permission each time.
"""
import os
import re
import subprocess
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]
TIME = re.compile(r"^(\d{1,2}) (am|pm)$")
DAY = re.compile(r"^(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday), ([A-Z][a-z]+) (\d{1,2})$")


def hour24(h, ap):
    return h % 12 + (12 if ap.lower() == "pm" else 0)


def parse(text):
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    as_of = next((m for m in (re.match(r"^As of (\d{1,2}):\d\d (AM|PM)", l, re.I) for l in lines) if m), None)
    if not as_of:
        raise SystemExit('no "As of" line on the page')
    now = datetime.now()
    day = issued = None
    rows = {}
    for i, line in enumerate(lines):
        m = DAY.match(line)
        if m:
            month = MONTHS.index(m.group(2)) + 1
            year = now.year + (1 if month == 1 and now.month == 12 else 0)
            day = f"{year}-{month:02d}-{int(m.group(3)):02d}"
            if issued is None:
                issued = f"{day}T{hour24(int(as_of.group(1)), as_of.group(2)):02d}"
            continue
        t = TIME.match(line)
        if day is None or not (line == "Now" or t):
            continue
        seg = []
        for nxt in lines[i + 1:]:
            if len(seg) >= 8 or TIME.match(nxt) or DAY.match(nxt):
                break
            seg.append(nxt)
        temp = next((s for s in seg if re.fullmatch(r"-?\d+°", s)), None)
        wind = next((s for s in seg if re.fullmatch(r"\d+ mph", s)), None)
        if not temp or not wind:
            continue
        hum = next((s for s in seg[seg.index(temp) + 1:] if re.fullmatch(r"\d+%", s)), None)
        if not hum:
            continue
        stamp = issued if line == "Now" else f"{day}T{hour24(int(t.group(1)), t.group(2)):02d}"
        if line == "Now" and stamp in rows:
            continue
        rows[stamp] = f"{stamp},{int(temp[:-1])},{int(hum[:-1])},{int(wind.split()[0])}"
    return f"ISSUED {issued}\n" + "\n".join(list(rows.values())[:27]) + "\n"


def main():
    out = parse(open(sys.argv[1], encoding="utf-8").read())
    if "--dry" in sys.argv:
        print(out, end="")
        return
    subprocess.run([sys.executable, "-I", os.path.join(HERE, "wc_import.py")], input=out, text=True, check=True)


if __name__ == "__main__":
    main()
