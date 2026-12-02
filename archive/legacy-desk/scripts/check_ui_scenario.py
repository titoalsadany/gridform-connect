"""Browser check for the 2034 scenario network: a limit that is already broken before any request.

    python scripts/check_ui_scenario.py [port]     # prints "ok", exits non-zero on any failure

On simbench_rural3_2034_v1 with the village sample list: the list shows the banner "already breaks a limit", the
scenario note sits at the top of the left panel and not in the header, NA-2611's verdict panel says the grid already
breaks the limit, the list items say "Grid already overloaded", and no text says "today's grid". The header is one row
(same height as on the today network) at 1280 and 1440 px. On simbench_rural3_v1 the banner is absent.
Screenshot: /tmp/ui-scenario-1280.png.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser import workspace  # noqa: E402

LONG = 240_000
EV = "NA-2611"
OLD, NEW = "today’s grid", "today's grid"


def need(cond, msg):
    if not cond:
        raise SystemExit(f"FAIL: {msg}")


def idle(page):
    page.wait_for_function("!document.body.classList.contains('busy')", timeout=LONG)


def pick_net(page, net):
    page.select_option("#net", net)
    if "2034" in net:
        page.wait_for_selector("#net-note", timeout=LONG)
    page.wait_for_selector(f'[data-act="select"][data-v="{EV}"]', timeout=LONG)
    idle(page)


def header_h(page):
    return page.eval_on_selector("header.top", "e => Math.round(e.getBoundingClientRect().height)")


def main(port):
    with workspace(port=port) as (page, errors):
        heights = {}
        for w in (1280, 1440):
            page.set_viewport_size({"width": w, "height": 900})
            pick_net(page, "simbench_rural3_v1")
            heights[w] = header_h(page)
            need(not page.query_selector("#base-banner"), "the today network shows no baseline banner")
            need(not page.query_selector("#net-note"), "the today network shows no scenario note")
            need(not page.query_selector(".pre-broken"), "the today network has no already-broken line")
        pick_net(page, "simbench_rural3_2034_v1")
        for w in (1280, 1440):
            page.set_viewport_size({"width": w, "height": 900})
            page.wait_for_timeout(400)
            need(header_h(page) == heights[w], f"header height at {w} px: {header_h(page)} vs today network {heights[w]}")
        page.set_viewport_size({"width": 1280, "height": 900})
        need(page.is_visible("#base-banner"), "the list banner is visible on the 2034 network")
        banner = page.inner_text("#base-banner")
        need("already breaks a limit before any request" in banner and "Substation transformer" in banner, f"banner: {banner!r}")
        need(page.eval_on_selector("#net-note", "e => !!e.closest('#left') && !e.closest('header')"), "the scenario note is in the left panel")
        need(page.inner_text("#net-note").startswith("SimBench 2034 scenario: "), "scenario note text")
        need("Grid already overloaded" in page.inner_text("#left"), "list items say Grid already overloaded")
        page.click(f'[data-act="select"][data-v="{EV}"]')
        page.wait_for_selector(".pre-broken", timeout=LONG)
        msg = page.inner_text(".pre-broken")
        need("already breaks" in msg and "This request adds" in msg, f"verdict panel: {msg!r}")
        text = page.inner_text("body")
        need(OLD not in text and NEW not in text, "no text says today's grid")
        page.screenshot(path="/tmp/ui-scenario-1280.png")
        need(errors == [], f"page errors: {errors}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 8231)
    print("ok")
