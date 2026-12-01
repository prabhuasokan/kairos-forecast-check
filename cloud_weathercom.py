"""Read weather.com's hourly page for each city in a headless Chromium and import its forecast.

    python3 -I cloud_weathercom.py

One page load per city per run, no clicks. The page fills in its numbers with scripts, so a
plain request is not enough; the visible text is read once the "As of" line appears.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from places import PLACES  # noqa: E402
from wc_text import parse  # noqa: E402

from playwright.sync_api import sync_playwright  # noqa: E402


def main():
    failed = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for place, info in PLACES.items():
            try:
                page = browser.new_page(locale="en-US", timezone_id=info["tz"], viewport={"width": 1280, "height": 2000})
                page.goto(info["weathercom"], wait_until="domcontentloaded", timeout=60000)
                page.get_by_text("As of", exact=False).first.wait_for(timeout=45000)
                page.wait_for_timeout(2000)
                text = page.locator("main").inner_text()
                page.close()
                subprocess.run([sys.executable, "-I", os.path.join(HERE, "wc_import.py"), place],
                               input=parse(text), text=True, check=True)
            except BaseException as e:  # one city failing must not stop the other
                print(f"{place}: weather.com FAILED {type(e).__name__}: {str(e)[:200]}")
                failed.append(place)
        browser.close()
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
