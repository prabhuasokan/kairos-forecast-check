"""Read weather.com's Manhattan hourly page in a headless Chromium and import its forecast.

    python3 -I cloud_weathercom.py

One page load per run, no clicks. The page fills in its numbers with scripts, so a plain
request is not enough; the visible text is read once the "As of" line appears.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from wc_text import parse  # noqa: E402

from playwright.sync_api import sync_playwright  # noqa: E402

URL = "https://weather.com/weather/hourbyhour/l/40.78,-73.97"


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(locale="en-US", timezone_id="America/New_York",
                                viewport={"width": 1280, "height": 2000})
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        page.get_by_text("As of", exact=False).first.wait_for(timeout=45000)
        page.wait_for_timeout(2000)
        text = page.locator("main").inner_text()
        browser.close()
    lines = parse(text)
    os.makedirs(os.path.join(HERE, "inbox"), exist_ok=True)
    import subprocess
    subprocess.run([sys.executable, "-I", os.path.join(HERE, "wc_import.py")], input=lines, text=True, check=True)


if __name__ == "__main__":
    main()
