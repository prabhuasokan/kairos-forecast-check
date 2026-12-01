"""Move the data between the working database and the text files kept in the repository.

    python3 -I sync.py load    data/**/*.csv  ->  data/weather.db   (start of a run)
    python3 -I sync.py dump    data/weather.db  ->  data/**/*.csv   (end of a run)

The database is rebuilt each run and never committed. The CSV files are: one per month of
thermometer readings (data/readings/2026-12.csv) and one per day of forecasts, by the day they
were issued in UTC (data/forecasts/2026-12-01.csv). Rows are sorted and numbers rounded, so each
hourly commit only adds lines.
"""
import csv
import glob
import os
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from record import DB, db  # noqa: E402

TABLES = {
    "readings": (["station", "valid_utc", "taken_utc", "air_c", "rh", "wind_ms", "gust_ms", "sky"],
                 lambda r: r["valid_utc"][:7], ("valid_utc", "station")),
    "forecasts": (["place", "source", "issued_utc", "valid_utc", "air_c", "rh", "wind_ms", "gust_ms", "cloud", "feels_c"],
                  lambda r: r["issued_utc"][:10], ("issued_utc", "place", "source", "valid_utc")),
}
SQL_NAME = {"readings": "readings", "forecasts": "fc"}


def number(v):
    if v is None or v == "":
        return ""
    if isinstance(v, float):
        return f"{v:.3f}".rstrip("0").rstrip(".")
    return str(v)


def load():
    if os.path.exists(DB):
        os.remove(DB)
    con = db()
    for name, (cols, _, _) in TABLES.items():
        for path in sorted(glob.glob(os.path.join(HERE, "data", name, "*.csv"))):
            with open(path, newline="") as f:
                # Files from before San Diego was added have no place column: they are all Manhattan.
                rows = [[(row.get(c) or ("nyc" if c == "place" else None)) for c in cols] for row in csv.DictReader(f)]
            con.executemany(f"insert or replace into {SQL_NAME[name]} ({','.join(cols)}) values ({','.join('?' * len(cols))})", rows)
    con.commit()
    print("loaded", {n: con.execute(f"select count(*) from {SQL_NAME[n]}").fetchone()[0] for n in TABLES})


def dump():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    for name, (cols, part, order) in TABLES.items():
        groups = {}
        for row in con.execute(f"select {','.join(cols)} from {SQL_NAME[name]} order by {','.join(order)}"):
            groups.setdefault(part(row), []).append(row)
        folder = os.path.join(HERE, "data", name)
        os.makedirs(folder, exist_ok=True)
        for key, rows in groups.items():
            with open(os.path.join(folder, key + ".csv"), "w", newline="") as f:
                w = csv.writer(f, lineterminator="\n")
                w.writerow(cols)
                w.writerows([[number(r[c]) for c in cols] for r in rows])
    print("dumped")


if __name__ == "__main__":
    {"load": load, "dump": dump}[sys.argv[1]]()
