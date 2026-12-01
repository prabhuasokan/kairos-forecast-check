"""The cities the check runs in. Every forecast is asked for the reference thermometer's spot.

To add a city: give it a short key, its reference station (an official airport or park station
from api.weather.gov), the other thermometers worth comparing, its time zone and weather.com's
hourly page for the reference spot.
"""

PLACES = {
    "nyc": {
        "name": "Manhattan",
        "ref": "KNYC",
        "ref_name": "Central Park",
        "lat": 40.7789, "lon": -73.9692,           # Belvedere Castle, Central Park
        "tz": "America/New_York",
        "weathercom": "https://weather.com/weather/hourbyhour/l/40.78,-73.97",
        # Every Manhattan thermometer the Weather Service publishes. The last two only sometimes
        # report air temperature.
        "stations": {"KNYC": "Central Park", "KJRB": "Downtown heliport", "F4321": "Upper East Side",
                     "G3531": "Hudson Yards", "BATN6": "The Battery"},
    },
    "sd": {
        "name": "San Diego",
        "ref": "KSAN",
        "ref_name": "the airport",
        "lat": 32.7336, "lon": -117.1831,          # San Diego International (Lindbergh Field)
        "tz": "America/Los_Angeles",
        "weathercom": "https://weather.com/weather/hourbyhour/l/32.73,-117.18",
        # Official airport stations from the coast inland, plus Scripps Pier in La Jolla. San
        # Diego's temperature changes a lot between the coast and inland, so these spread wide.
        "stations": {"KSAN": "Airport (Lindbergh Field)", "KNZY": "North Island", "LJAC1": "La Jolla (Scripps Pier)",
                     "KMYF": "Montgomery Field", "KSEE": "Gillespie Field, El Cajon", "KSDM": "Brown Field, Otay Mesa"},
    },
}
