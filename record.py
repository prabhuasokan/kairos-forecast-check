"""Record what the thermometers measured and what each forecaster predicted, in every city in
places.py. Run every hour.

    python3 -I record.py                 thermometers, Weather Service, Apple Weather and Kairos
    python3 -I record.py --import FILE   add a weather.com forecast saved by wc_import.py

Everything lands in data/weather.db (rebuilt from the CSV files by sync.py each run).
"""
import base64
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # -I hides the script's folder
from feel import kairos_feel, standard_feel  # noqa: E402
from places import PLACES  # noqa: E402

DB = os.path.join(HERE, "data", "weather.db")
BUNDLE = "com.prabhuasokan.kairos"
AGENT = "forecast-check"
HOURS_AHEAD = 48
FC_COLUMNS = "place, source, issued_utc, valid_utc, air_c, rh, wind_ms, gust_ms, cloud, feels_c"


def db():
    con = sqlite3.connect(DB)
    con.executescript("""
    create table if not exists readings(
        station text, valid_utc text, taken_utc text, air_c real, rh real,
        wind_ms real, gust_ms real, sky text, primary key(station, valid_utc));
    create table if not exists fc(
        place text, source text, issued_utc text, valid_utc text, air_c real, rh real,
        wind_ms real, gust_ms real, cloud real, feels_c real,
        primary key(place, source, issued_utc, valid_utc));
    """)
    return con


def get(url, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": AGENT, **(headers or {})})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.load(r)


def iso(t):
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:00Z")


def top_of_hour(t):
    return t.replace(minute=0, second=0, microsecond=0)


def save(con, place, source, issued, rows):
    con.executemany(f"insert or replace into fc ({FC_COLUMNS}) values(?,?,?,?,?,?,?,?,?,?)",
                    [(place, source, iso(issued), *r) for r in rows])


# ---------- what actually happened

def record_observations(con, place):
    notes = []
    for station in PLACES[place]["stations"]:
        try:
            notes.append(f"{station} {record_station(con, station)}")
        except Exception as e:
            notes.append(f"{station} failed ({type(e).__name__})")
    return ", ".join(notes)


def record_station(con, station):
    data = get(f"https://api.weather.gov/stations/{station}/observations?limit=150")
    best = {}
    for f in data["features"]:
        p = f["properties"]
        air = (p.get("temperature") or {}).get("value")
        if air is None:
            continue
        taken = datetime.fromisoformat(p["timestamp"])
        hour = top_of_hour(taken + timedelta(minutes=30))
        off = abs((taken - hour).total_seconds())
        if off > 20 * 60 or (hour in best and best[hour][0] <= off):
            continue
        val = lambda k: (p.get(k) or {}).get("value")
        kmh = lambda x: None if x is None else x / 3.6
        rh = val("relativeHumidity")
        best[hour] = (off, (station, iso(hour), p["timestamp"], air, None if rh is None else rh / 100,
                            kmh(val("windSpeed")), kmh(val("windGust")), p.get("textDescription")))
    con.executemany("insert or replace into readings values(?,?,?,?,?,?,?,?)", [v[1] for v in best.values()])
    return len(best)


# ---------- National Weather Service forecast

def spans(values):
    """Expand '2026-12-01T10:00:00+00:00/PT3H' style entries into one value per hour."""
    out = {}
    for v in values:
        start, dur = v["validTime"].split("/")
        m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?)?", dur)
        hours = int(m.group(1) or 0) * 24 + int(m.group(2) or 0)
        t = datetime.fromisoformat(start)
        for i in range(max(hours, 1)):
            out[iso(t + timedelta(hours=i))] = v["value"]
    return out


def forecast_nws(place, now):
    p = PLACES[place]
    grid = get(f"https://api.weather.gov/points/{p['lat']},{p['lon']}")["properties"]["forecastGridData"]
    g = get(grid)["properties"]
    s = {k: spans(g[k]["values"]) for k in
         ("temperature", "relativeHumidity", "windSpeed", "windGust", "skyCover", "apparentTemperature")}
    rows = []
    for i in range(0, HOURS_AHEAD + 1):
        k = iso(now + timedelta(hours=i))
        if s["temperature"].get(k) is None:
            continue
        div = lambda name, d: None if s[name].get(k) is None else s[name][k] / d
        rows.append((k, s["temperature"][k], div("relativeHumidity", 100), div("windSpeed", 3.6),
                     div("windGust", 3.6), div("skyCover", 100), s["apparentTemperature"].get(k)))
    return rows


# ---------- Apple Weather, and Kairos on top of it

def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=")


def weatherkit_config():
    """From the environment (GitHub secrets). None when the key has not been added."""
    key = os.environ.get("WEATHERKIT_KEY", "").strip()
    if not key:
        return None
    path = os.path.join(HERE, "data", ".weatherkit.p8")   # git-ignored, lives only for the run
    with open(path, "w") as f:
        f.write(key + "\n")
    os.chmod(path, 0o600)
    return {"team_id": os.environ["WEATHERKIT_TEAM_ID"], "key_id": os.environ["WEATHERKIT_KEY_ID"],
            "service_id": os.environ.get("WEATHERKIT_SERVICE_ID", BUNDLE), "key_path": path}


def apple_token(cfg):
    head = {"alg": "ES256", "kid": cfg["key_id"], "id": f'{cfg["team_id"]}.{cfg["service_id"]}'}
    now = int(time.time())
    body = {"iss": cfg["team_id"], "iat": now, "exp": now + 600, "sub": cfg["service_id"]}
    signing = b64(json.dumps(head).encode()) + b"." + b64(json.dumps(body).encode())
    der = subprocess.run(["openssl", "dgst", "-sha256", "-sign", cfg["key_path"]],
                         input=signing, capture_output=True, check=True).stdout
    # openssl gives a DER pair of integers; the token wants the two 32-byte numbers side by side.
    i = 4 if der[1] < 0x80 else 5
    rl = der[i - 1]
    r = der[i:i + rl]
    sl = der[i + rl + 1]
    s = der[i + rl + 2:i + rl + 2 + sl]
    raw = int.from_bytes(r, "big").to_bytes(32, "big") + int.from_bytes(s, "big").to_bytes(32, "big")
    return (signing + b"." + b64(raw)).decode()


def forecast_apple(place, now, cfg):
    p = PLACES[place]
    start = iso(now).replace("Z", ":00Z")
    end = iso(now + timedelta(hours=HOURS_AHEAD + 1)).replace("Z", ":00Z")
    url = (f"https://weatherkit.apple.com/api/v1/weather/en/{p['lat']}/{p['lon']}"
           f"?dataSets=forecastHourly&hourlyStart={start}&hourlyEnd={end}&timezone={p['tz']}")
    data = get(url, {"Authorization": "Bearer " + apple_token(cfg)})
    rows = []
    for h in data["forecastHourly"]["hours"]:
        t = datetime.fromisoformat(h["forecastStart"].replace("Z", "+00:00"))
        gust = h.get("windGust")
        rows.append((iso(t), h["temperature"], h["humidity"], h["windSpeed"] / 3.6,
                     None if gust is None else gust / 3.6, h["cloudCover"], h["temperatureApparent"]))
    return rows


def kairos_from_apple(place, raw):
    """What Kairos shows: Apple Weather's hourly forecast through the app's own feel formula
    (feel.py is a line-for-line port of FeelModel.swift). Air temperature is Apple's, unchanged;
    only feels-like is Kairos's own."""
    p = PLACES[place]
    rows = []
    for valid, air, rh, wind, gust, cloud, _apple_feel in raw:
        when = datetime.strptime(valid, "%Y-%m-%dT%H:00Z").replace(tzinfo=timezone.utc)
        rows.append((valid, air, rh, wind, gust, cloud, kairos_feel(air, rh, wind, cloud, when, p["lat"], p["lon"])))
    return rows


# ---------- weather.com, read by cloud_weathercom.py and saved by wc_import.py

def import_file(con, path):
    """A JSON file: {"place": "nyc", "source": "weather.com", "issued_local": "2026-12-01T07:00",
    "hours": [{"local": "2026-12-01T08:00", "air_f": 42, "wind_mph": 7, "humidity": 55}, ...]}.
    Times are the place's local time. Feels-like is worked out from that forecast's own air,
    wind and humidity with the standard wind-chill / heat-index formula."""
    d = json.load(open(path))
    place = d.get("place", "nyc")
    tz = ZoneInfo(PLACES[place]["tz"])
    local = lambda s: datetime.fromisoformat(s).replace(tzinfo=tz)
    issued = top_of_hour(local(d["issued_local"]))
    c = lambda f: None if f is None else (f - 32) * 5 / 9
    rows = []
    for h in d["hours"]:
        mph = h.get("wind_mph")
        pct = lambda k: None if h.get(k) is None else h[k] / 100
        air, rh, wind = c(h["air_f"]), pct("humidity"), None if mph is None else mph * 0.44704
        feels = c(h.get("feels_f"))
        if feels is None and None not in (rh, wind):
            feels = standard_feel(air, rh, wind)
        rows.append((iso(local(h["local"])), air, rh, wind, None, pct("cloud"), feels))
    save(con, place, d["source"], issued, rows)
    return place, d["source"], len(rows)


def main():
    con = db()
    if len(sys.argv) == 3 and sys.argv[1] == "--import":
        print("imported %s %s: %d hours" % import_file(con, sys.argv[2]))
        con.commit()
        return

    now = top_of_hour(datetime.now(timezone.utc))
    cfg = weatherkit_config()
    for place in PLACES:
        notes = []
        steps = [("observations", lambda: record_observations(con, place)),
                 ("nws", lambda: save(con, place, "nws", now, r := forecast_nws(place, now)) or len(r))]
        if cfg:
            def apple_and_kairos():
                raw = forecast_apple(place, now, cfg)[:25]
                save(con, place, "apple", now, raw)            # Apple's own numbers, feels-like included
                save(con, place, "kairos", now, kairos_from_apple(place, raw))
                return len(raw)
            steps.append(("apple+kairos", apple_and_kairos))
        else:
            notes.append("kairos: no WeatherKit key, skipped")
        for name, step in steps:
            try:
                notes.append(f"{name}: {step()}")
            except Exception as e:  # one source failing must not lose the others
                notes.append(f"{name}: FAILED {type(e).__name__}: {e}")
        con.commit()
        stamp = datetime.now(ZoneInfo(PLACES[place]["tz"])).strftime("%Y-%m-%d %H:%M")
        print(f"{place} {stamp} | " + " | ".join(notes))
    if cfg:
        os.remove(cfg["key_path"])


if __name__ == "__main__":
    main()
