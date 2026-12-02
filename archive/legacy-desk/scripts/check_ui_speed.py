"""Browser check for waiting instead of refusing: no 409 while calculations queue, and how long the first list takes.

    python scripts/check_ui_speed.py [port]     # prints the timings and "ok", exits non-zero on any failure

Replays a busy session: the village list starts checking, the user switches to the 2034 city before it finishes,
switches back, opens a request and its Rules and Day tabs. The server must answer every calculation without 409
(calculations wait for their turn), the Rules cards and the day chart must load, and the page must show no error.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser import workspace  # noqa: E402

LONG = 240_000
EV = "NA-2611"


def need(cond, msg):
    if not cond:
        raise SystemExit(f"FAIL: {msg}")


def idle(page):
    page.wait_for_function("!document.body.classList.contains('busy')", timeout=LONG)


def main(port):
    with workspace(port=port) as (page, errors):
        refused = []
        page.on("response", lambda r: refused.append(r.url) if r.status == 409 else None)
        start = time.time()
        page.wait_for_selector(f'[data-act="select"][data-v="{EV}"]', timeout=LONG)
        idle(page)
        first = time.time() - start

        # switch away while the city list is calculating on the server, then come back and ask for more
        with page.expect_request(lambda r: "batch/sample?network=simbench_urban6_2034_v1" in r.url, timeout=LONG):
            page.select_option("#net", "simbench_urban6_2034_v1")
        page.wait_for_timeout(300)
        page.select_option("#net", "simbench_rural3_v1")
        start = time.time()
        page.wait_for_selector(f'[data-act="select"][data-v="{EV}"]', timeout=LONG)
        idle(page)
        back = time.time() - start

        page.click(f'[data-act="select"][data-v="{EV}"]')
        page.click('[data-act="tab"][data-v="rules"]')
        page.wait_for_function("document.querySelectorAll('.ck').length === 3 && !document.querySelector('.ck .loading')", timeout=LONG)
        need(not page.query_selector(".ck [data-act='ck-retry']"), "a Rules card shows an error")
        page.click('[data-act="tab"][data-v="day"]')
        page.wait_for_selector("#left, .day svg, svg.chart", timeout=LONG)
        page.wait_for_function("!document.querySelector('[data-act=\"retryday\"]') && !document.querySelector('.loading')", timeout=LONG)

        print(f"first list {first:.1f} s, back to the village {back:.1f} s, 409 answers {len(refused)}")
        need(refused == [], f"the server refused {len(refused)} calls: {refused[:5]}")
        need(errors == [], f"page errors: {errors}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 8241)
    print("ok")
