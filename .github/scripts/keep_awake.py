"""Open each Streamlit demo in a real browser and wake it if it is asleep.

Usage: python keep_awake.py [URL ...]   (defaults to the three live demos)
Exits with status 1 if any app did not load, so the GitHub run shows as failed.
"""
import sys
import time

from playwright.sync_api import sync_playwright

APPS = [
    "https://shamanthgopal.streamlit.app/",  # GSTIQ
    "https://c2b9vvadt5hlchaddmpuz9.streamlit.app/",  # TDSIQ
    "https://shamanthreviq.streamlit.app/",  # REVIQ
]
WAKE = "[data-testid^='wakeup-button'], button:has-text('get this app back up')"
LOADED = "[data-testid='stAppViewContainer'] [data-testid='stHeading'], [data-testid='stAppViewContainer'] h1"
ERROR = "[data-testid='stException']"
WAIT_SECONDS = 240  # a sleeping app can take a few minutes to start
STAY_SECONDS = 15  # keep the session open so that it counts as a visit


def visible(page, selector):
    """The app sits in an iframe on Streamlit Cloud, so look in every frame."""
    for frame in page.frames:
        try:
            if frame.locator(selector).first.is_visible():
                return True
        except Exception:  # frame was replaced while we looked
            pass
    return False


def visit(browser, url, wait=WAIT_SECONDS, stay=STAY_SECONDS):
    page = browser.new_page()
    woke = False
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=90_000)
        deadline = time.time() + wait
        while time.time() < deadline:
            if not woke and visible(page, WAKE):
                page.locator(WAKE).first.click()
                woke = True
                print(f"  asleep, clicked wake-up: {url}", flush=True)
            elif visible(page, LOADED):
                page.wait_for_timeout(stay * 1000)
                if visible(page, ERROR):
                    return False, "loaded but shows an error"
                return True, "woken up" if woke else "already awake"
            page.wait_for_timeout(2000)
        return False, "did not load in time"
    except Exception as exc:
        return False, f"{type(exc).__name__}: {str(exc).splitlines()[0]}"
    finally:
        page.close()


def main(urls):
    ok_all = True
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for url in urls:
            ok, note = visit(browser, url)
            if not ok:  # one retry for a passing network problem
                print(f"  retrying {url}: {note}", flush=True)
                ok, note = visit(browser, url)
            print(f"{'OK  ' if ok else 'FAIL'} {url} - {note}", flush=True)
            ok_all &= ok
        browser.close()
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or APPS))
