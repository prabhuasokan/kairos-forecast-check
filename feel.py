"""The Kairos feel number and the standard (National Weather Service) feels-like, in one place.

`kairos_feel` is a line-for-line port of Feel/Feel/FeelModel.swift and SolarPosition.swift.
If the app's formula changes, change it here too.
"""
import math
from datetime import datetime

BODY_ABSORPTION = 0.10


def sun_elevation(when: datetime, lat: float, lon: float) -> float:
    rad = math.pi / 180
    n = when.timestamp() / 86400 + 2440587.5 - 2451545.0
    mean_long = math.fmod(280.460 + 0.9856474 * n, 360)
    anomaly = (357.528 + 0.9856003 * n) * rad
    ecl = (mean_long + 1.915 * math.sin(anomaly) + 0.020 * math.sin(2 * anomaly)) * rad
    obl = (23.439 - 0.0000004 * n) * rad
    dec = math.asin(math.sin(obl) * math.sin(ecl))
    ra = math.atan2(math.cos(obl) * math.sin(ecl), math.cos(ecl))
    gmst = math.fmod(18.697374558 + 24.06570982441908 * n, 24)
    if gmst < 0:
        gmst += 24
    ha = (gmst * 15 + lon) * rad - ra
    s = math.sin(lat * rad) * math.sin(dec) + math.cos(lat * rad) * math.cos(dec) * math.cos(ha)
    return math.asin(max(-1, min(1, s))) / rad


def irradiance(elevation: float, cloud: float) -> float:
    if elevation <= 0:
        return 0.0
    s = math.sin(elevation * math.pi / 180)
    clear = 1098 * s * math.exp(-0.057 / s)
    return clear * (1 - 0.75 * max(0, min(1, cloud)) ** 3.4)


def kairos_feel(air_c, rh, wind_ms, cloud, when, lat, lon):
    """What Kairos would show, in °C. rh and cloud are 0...1."""
    ws = min(max(wind_ms, 0), 20)
    e = rh * 6.105 * math.exp(17.27 * air_c / (237.7 + air_c))
    humidity = 0.348 * e - 4.25
    if air_c < 20:
        humidity = max(0, humidity)

    v = ws * 3.6
    chill = 0.0
    if v > 4.8:
        p = v ** 0.16
        chill = (13.12 + 0.6215 * air_c - 11.37 * p + 0.3965 * air_c * p) - air_c
    coldness = min(1, max(0, (15 - air_c) / 10))
    wind = -0.70 * ws * (1 - coldness) + min(chill, 0) * coldness

    q = BODY_ABSORPTION * irradiance(sun_elevation(when, lat, lon), cloud)
    sun = 0.70 * q / (ws + 10)
    return air_c + sun + wind + humidity


def standard_feel(air_c, rh, wind_ms):
    """National Weather Service feels-like in °C: wind chill in the cold, heat index in the
    heat, the air temperature in between. No sun term. rh is 0...1."""
    t = air_c * 9 / 5 + 32
    v = wind_ms * 2.23694
    if t <= 50 and v > 3:
        p = v ** 0.16
        f = 35.74 + 0.6215 * t - 35.75 * p + 0.4275 * t * p
    elif t >= 80:
        r = rh * 100
        f = (-42.379 + 2.04901523 * t + 10.14333127 * r - 0.22475541 * t * r
             - 6.83783e-3 * t * t - 5.481717e-2 * r * r + 1.22874e-3 * t * t * r
             + 8.5282e-4 * t * r * r - 1.99e-6 * t * t * r * r)
    else:
        f = t
    return (f - 32) * 5 / 9
