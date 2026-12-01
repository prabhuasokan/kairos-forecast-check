# Kairos forecast check

Is Kairos closer to what the thermometers measure than weather.com? Running in Manhattan and San Diego (see `places.py`). A GitHub Actions job
records both, plus the National Weather Service forecast and the thermometers, once an hour,
and keeps score. It runs on GitHub's machines, so no computer has to be on.

- **Live page:** `docs/index.html`, rebuilt every run by `make_page.py` from `page_template.html` and served by GitHub Pages.
- **Scoreboard:** [`TODAY.txt`](TODAY.txt) for today (New York), [`SCORE.txt`](SCORE.txt) for everything.
- **Data:** `data/readings/` (thermometers, one file a month) and `data/forecasts/` (one file a
  day). Temperatures in °C, wind in m/s, humidity and cloud 0–1, times UTC.

## Sources

- **Truth:** every Manhattan thermometer the National Weather Service publishes: Central Park
  (KNYC), Downtown heliport (KJRB), Upper East Side (F4321), Hudson Yards (G3531), The Battery (BATN6).
- **Kairos:** Apple Weather's hourly forecast (the same data the app uses), through the app's own
  feel formula (`feel.py`, a port of `FeelModel.swift`). Needs the three `WEATHERKIT_*` secrets.
- **Apple Weather (raw):** the same Apple forecast with Apple's own feels-like, as the iPhone
  Weather app shows it, recorded from the same call as Kairos (from 1 Dec 2026, 9 am).
- **weather.com:** its Manhattan hourly page, read once an hour in a headless browser. One
  forecast for all of Manhattan. Feels-like is worked out from its own temperature, wind and
  humidity with the standard formula.
- **Weather Service:** its own hourly forecast for the Central Park spot.

Every forecast is for the Central Park station's spot (40.7789, -73.9692).

## Secrets (Settings → Secrets and variables → Actions)

| Name | What |
|---|---|
| `WEATHERKIT_KEY` | The whole contents of the `AuthKey_XXXX.p8` file, including the BEGIN/END lines |
| `WEATHERKIT_KEY_ID` | The key's 10-character Key ID |
| `WEATHERKIT_TEAM_ID` | The Apple Developer Team ID |

Until they are set, Kairos is skipped and the rest still runs.

## Reading the scoreboard fairly

- Only hours that every forecaster predicted, issued in the same hour, are counted.
- "Right now" is each one's number for the hour it was read in.
- Kairos adds the sun's warmth to feels-like on purpose; the dark-hours table is like for like.
- The Central Park wind gauge is sheltered by trees and reads low.
- GitHub can start scheduled jobs late or skip one when it is busy.
- One season at one place proves little. Give it a few weeks before quoting it.

The first two days (30 Nov – 1 Dec 2026) were recorded on a Mac, where Kairos was read from the
app itself running in the iOS Simulator.
