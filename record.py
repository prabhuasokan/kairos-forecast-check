"""Record what Central Park measured and what each forecaster predicted. Run every hour.

    python3 -I record.py                 record observations and every forecast we can reach
    python3 -I record.py --import FILE   add a hand- or browser-collected forecast (see README)

Everything lands in data/weather.db.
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
DB = os.path.join(HERE, "data", "weather.db")
CONFIG = os.path.join(HERE, "config.json")

# The Central Park weather station (Belvedere Castle). Every forecast is asked for this spot.
# Every forecast is asked for the Central Park station (Belvedere Castle).
STATION = "KNYC"
LAT, LON = 40.7789, -73.9692
# Every Manhattan thermometer the Weather Service publishes. The last two are citizen and tide
# stations that only sometimes report air temperature.
STATIONS = {"KNYC": "Central Park", "KJRB": "Downtown heliport", "F4321": "Upper East Side",
            "G3531": "Hudson Yards", "BATN6": "The Battery"}
SIMULATOR = "782ED05A-458D-4E90-A5EA-372F4F182D74"   # iPhone 18 Pro, has the Kairos test build
BUNDLE = "com.prabhuasokan.kairos"
NEW_YORK = ZoneInfo("America/New_York")
AGENT = "forecast-check"
HOURS_AHEAD = 48


def db():
    con = sqlite3.connect(DB)
    con.executescript("""
    create table if not exists readings(
        station text, valid_utc text, taken_utc text, air_c real, rh real,
        wind_ms real, gust_ms real, sky text, primary key(station, valid_utc));
    create table if not exists fc(
        source text, issued_utc text, valid_utc text, air_c real, rh real,
        wind_ms real, gust_ms real, cloud real, feels_c real,
        primary key(source, issued_utc, valid_utc));
    """)
    old = con.execute("select name from sqlite_master where name='obs' and type='table'").fetchone()
    if old:  # the first version kept Central Park only
        con.execute("insert or ignore into readings select 'KNYC', * from obs")
        con.execute("drop table obs")
    con.execute("create view if not exists obs as select valid_utc, taken_utc, air_c, rh, wind_ms, gust_ms, sky "
                "from readings where station='KNYC'")
    return con


def get(url, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": AGENT, **(headers or {})})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.load(r)


def iso(t):
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:00Z")


def top_of_hour(t):
    return t.replace(minute=0, second=0, microsecond=0)


# ---------- what actually happened

def record_observations(con):
    notes = []
    for station in STATIONS:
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


def forecast_nws(now):
    grid = get(f"https://api.weather.gov/points/{LAT},{LON}")["properties"]["forecastGridData"]
    p = get(grid)["properties"]
    s = {k: spans(p[k]["values"]) for k in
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


# ---------- Apple Weather (what Kairos uses)

def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=")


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


def weatherkit_config():
    """From the environment (GitHub secrets). None when the key has not been added yet."""
    key = os.environ.get("WEATHERKIT_KEY", "").strip()
    if not key:
        return None
    path = os.path.join(HERE, "data", ".weatherkit.p8")   # git-ignored, lives only for the run
    with open(path, "w") as f:
        f.write(key + "\n")
    os.chmod(path, 0o600)
    return {"team_id": os.environ["WEATHERKIT_TEAM_ID"], "key_id": os.environ["WEATHERKIT_KEY_ID"],
            "service_id": os.environ.get("WEATHERKIT_SERVICE_ID", BUNDLE), "key_path": path}


def forecast_apple(now, cfg):
    start = iso(now).replace("Z", ":00Z")
    end = iso(now + timedelta(hours=HOURS_AHEAD + 1)).replace("Z", ":00Z")
    url = (f"https://weatherkit.apple.com/api/v1/weather/en/{LAT}/{LON}"
           f"?dataSets=forecastHourly&hourlyStart={start}&hourlyEnd={end}&timezone=America/New_York")
    data = get(url, {"Authorization": "Bearer " + apple_token(cfg)})
    rows = []
    for h in data["forecastHourly"]["hours"]:
        t = datetime.fromisoformat(h["forecastStart"].replace("Z", "+00:00"))
        gust = h.get("windGust")
        rows.append((iso(t), h["temperature"], h["humidity"], h["windSpeed"] / 3.6,
                     None if gust is None else gust / 3.6, h["cloudCover"], h["temperatureApparent"]))
    return rows


def kairos_from_apple(raw):
    """What Kairos shows: Apple Weather's hourly forecast through the app's own feel formula
    (feel.py is a line-for-line port of FeelModel.swift). Air temperature is Apple's, unchanged;
    only feels-like is Kairos's own."""
    rows = []
    for valid, air, rh, wind, gust, cloud, _apple_feel in raw:
        feel = kairos_feel(air, rh, wind, cloud, datetime.strptime(valid, "%Y-%m-%dT%H:00Z").replace(tzinfo=timezone.utc), LAT, LON)
        rows.append((valid, air, rh, wind, gust, cloud, feel))
    return rows


# ---------- Kairos itself, run in the iOS Simulator (the Mac version; not used in the cloud)

def forecast_kairos():
    """Launch the Kairos test build with -dumpForecast and read the hours it prints.
    Boots the simulator if it is off, and switches it off again afterwards."""
    sim = ["/usr/bin/xcrun", "simctl"]
    booted = SIMULATOR in subprocess.run(sim + ["list", "devices", "booted"], capture_output=True, text=True).stdout
    if not booted:
        subprocess.run(sim + ["boot", SIMULATOR], capture_output=True)
        subprocess.run(sim + ["bootstatus", SIMULATOR], capture_output=True, timeout=240)
    try:
        cmd = sim + ["launch", "--console-pty", "--terminate-running-process", SIMULATOR, BUNDLE,
                     "-dumpForecast", f"{LAT},{LON}"]
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=90).stdout
        except subprocess.TimeoutExpired as e:
            out = (e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
    finally:
        subprocess.run(sim + ["terminate", SIMULATOR, BUNDLE], capture_output=True)
        if not booted:
            subprocess.run(sim + ["shutdown", SIMULATOR], capture_output=True)
    rows = []
    for line in out.splitlines():
        if "KAIROSFC ERROR" in line:
            raise RuntimeError(line.split("KAIROSFC ERROR", 1)[1].strip()[:200])
        if "KAIROSFC HOUR" not in line:
            continue
        parts = line.split("KAIROSFC HOUR", 1)[1].split()
        f = {k: float(v) for k, v in (x.split("=") for x in parts[1:])}
        t = datetime.fromisoformat(parts[0].replace("Z", "+00:00"))
        rows.append((iso(t), f["air"], f["humidity"], f["wind"], f["gust"], f["cloud"], f["feel"]))
    if not rows:
        raise RuntimeError("the app printed no forecast")
    return rows


# ---------- forecasts collected another way (weather.com)

def import_file(con, path):
    """A JSON file: {"source": "weather.com", "issued_local": "2026-12-01T07:00" (optional),
    "hours": [{"local": "2026-12-01T08:00", "air_f": 42, "feels_f": 38, "wind_mph": 7,
               "humidity": 55, "cloud": 80}, ...]}   Times are New York time.
    Without "feels_f", feels-like is worked out from that forecast's own air, wind and humidity
    with the standard wind-chill / heat-index formula."""
    d = json.load(open(path))
    local = lambda s: datetime.fromisoformat(s).replace(tzinfo=NEW_YORK)
    issued = top_of_hour(local(d["issued_local"]) if d.get("issued_local") else datetime.now(timezone.utc))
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
    save(con, d["source"], issued, rows)
    return d["source"], len(rows)


def save(con, source, issued, rows):
    con.executemany("insert or replace into fc values(?,?,?,?,?,?,?,?,?)",
                    [(source, iso(issued), *r) for r in rows])


def main():
    con = db()
    if len(sys.argv) == 3 and sys.argv[1] == "--import":
        print("imported %s: %d hours" % import_file(con, sys.argv[2]))
        con.commit()
        return

    now = top_of_hour(datetime.now(timezone.utc))
    stamp = datetime.now(NEW_YORK).strftime("%Y-%m-%d %H:%M")
    notes = []
    steps = [("observations", lambda: record_observations(con)),
             ("nws", lambda: save(con, "nws", now, r := forecast_nws(now)) or len(r))]
    cfg = weatherkit_config()
    if cfg:
        def apple_and_kairos():
            raw = forecast_apple(now, cfg)[:25]
            save(con, "apple", now, raw)            # Apple's own numbers, feels-like included
            save(con, "kairos", now, kairos_from_apple(raw))
            return len(raw)
        steps.append(("apple+kairos", apple_and_kairos))
    else:
        notes.append("kairos: no WeatherKit key yet, skipped")
    for name, step in steps:
        try:
            notes.append(f"{name}: {step()}")
        except Exception as e:  # one source failing must not lose the others
            notes.append(f"{name}: FAILED {type(e).__name__}: {e}")
    con.commit()
    print(stamp, "|", " | ".join(notes))
    if cfg:
        os.remove(cfg["key_path"])


if __name__ == "__main__":
    main()
