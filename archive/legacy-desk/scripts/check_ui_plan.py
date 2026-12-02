"""Browser check for the planning flow Requests · Plan · Report.

    python3 scripts/check_ui_plan.py [port]     # prints "ok", exits non-zero on any failure

On the training street (five_house_v1) with two 11 kW chargers at house 4 and house 5 (both fail alone): solve,
check total and saving, change one decision, accept another and undo it, reload and open the same list again,
and check that the plan and its history are restored. Also: the Report step, the stale banner, and no horizontal
overflow at 390 px and 1280 px. Screenshots go to /tmp/ui-plan-*.png.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser import workspace  # noqa: E402

LONG = 240_000
NET = "five_house_v1"
PAIR = b"id,kind,bus,p_kw\nA4,ev,4,11\nA5,ev,5,11\n"
ONE = b"id,kind,bus,p_kw\nA4,ev,4,11\n"


def need(cond, msg):
    if not cond:
        raise SystemExit(f"FAIL: {msg}")


def idle(page):
    page.wait_for_function("!document.body.classList.contains('busy')", timeout=LONG)


def euros(text):
    return [int(x.replace(",", "")) for x in re.findall(r"([\d,]+) €", text)]


def mode(page, v):
    page.click(f'[data-act="mode"][data-v="{v}"]')
    page.wait_for_selector(f'[data-act="mode"][data-v="{v}"][aria-current="page"]')


def open_list(page, data, gone):
    """Upload a request list on the training street; `gone` is a request id of the list it replaces."""
    if page.eval_on_selector("#net", "e => e.value") != NET:
        page.select_option("#net", NET)
        page.wait_for_selector('[data-act="select"][data-v="R1"]', timeout=LONG)
        idle(page)
    page.set_input_files("#file", files=[{"name": "pair.csv", "mimeType": "text/csv", "buffer": data}])
    page.wait_for_selector(f'[data-act="select"][data-v="{gone}"]', state="detached", timeout=LONG)
    page.wait_for_selector('[data-act="select"][data-v="A4"]', timeout=LONG)
    idle(page)


def total(page):
    return euros(page.inner_text("#left .pl-tot .tile"))[0]


def history(page):
    return [li.inner_text() for li in page.query_selector_all(".pl-hist li")]


def overflow(page, step):
    for w in (1280, 390):
        page.set_viewport_size({"width": w, "height": 900 if w > 400 else 844})
        page.wait_for_timeout(250)
        need(page.evaluate("document.documentElement.scrollWidth") <= w, f"horizontal overflow at {w} px in the {step} step")
        page.screenshot(path=f"/tmp/ui-plan-{step}-{w}.png", full_page=True)
    page.set_viewport_size({"width": 1440, "height": 900})


def main(port):
    with workspace(port=port) as (page, errors):
        page.wait_for_selector('[data-act="select"]', timeout=LONG)
        idle(page)
        labels = page.inner_text("#modes")
        need(re.search(r"1\s*Requests.*2\s*Plan.*3\s*Report", labels, re.S), f"nav needs the three numbered steps first: {labels!r}")
        need(page.query_selector('[data-act="mode"][data-v="capacity"].more') is not None, "Capacity map stays as a secondary item")
        open_list(page, PAIR, "R1")

        # Requests step: verdict, reason and fix first, the tabs under "Details"
        right = page.inner_text("#right").lower()   # eyebrow labels are upper-case on screen
        need("recommended fix" in right and "details" in right, "Requests step must lead with the recommended fix and a Details label")
        need(right.index("recommended fix") < right.index("details"), "the fix line comes before the details")

        # Report before a plan: empty state with a way to the Plan step
        mode(page, "report")
        need("There is no plan yet" in page.inner_text("#left"), "Report empty state missing")
        need(page.query_selector('#left [data-act="mode"][data-v="plan"]') is not None, "Report empty state needs a button to the Plan step")

        # Plan: default policy, solve with a busy state
        mode(page, "plan")
        need(page.is_checked('input[name="pl-policy"][value="full_power"]'), "Full power for everyone is the default policy")
        page.click('[data-act="pl-solve"]')
        page.wait_for_selector(".pl-solve[aria-busy='true']")
        need("about a minute" in page.inner_text("#left"), "the solve busy text must say it can take about a minute")
        page.wait_for_selector("#left .pl-cmp", timeout=LONG)
        cmp = page.inner_text("#left .pl-cmp")
        together, one, saving = euros(cmp)
        need(cmp.startswith("Planned together:") and "One by one:" in cmp and "Saving:" in cmp, f"comparison line: {cmp!r}")
        need(saving == one - together and saving > 0, f"saving must be one by one minus together, and positive: {cmp!r}")
        need(total(page) == together, "total tile and comparison line disagree")
        left = page.inner_text("#left")
        need(("Best plan found within the search limit." in left) != ("Cheapest plan built" in left), "exactly one search line")
        page.wait_for_function("document.querySelector('#left').innerText.includes('when cable and transformer prices') || document.querySelector('#left').innerText.includes('The recommendation changes')", timeout=LONG)
        need(len(page.query_selector_all(".pl-row")) == 2, "one row per request")
        need("Serves A4, A5" in page.inner_text("#right"), "the shared measure must name the requests it serves")
        idle(page)

        # change A5 to "reject": the plan is checked again and the total changes
        page.click('[data-act="pl-change"][data-v="A5"]')
        page.check('.pl-edit input[name="pl-dec"][value="reject"]')
        page.click('.pl-edit button[type="submit"]')
        page.wait_for_selector(".pl-hist li", timeout=LONG)
        idle(page)
        after = total(page)
        need(after != together, f"total did not change after a changed decision: {after}")
        h = history(page)
        need(len(h) == 1 and "A5" in h[0] and "→" in h[0] and "Reject the request" in h[0], f"history entry: {h!r}")
        need(f"−{together - after:,} €" in h[0] if after < together else f"+{after - together:,} €" in h[0], f"cost change in history: {h[0]!r}")
        need("rejected" in page.inner_text('.pl-row[data-id="A5"] .tag').lower(), "a request rejected in the plan says Rejected")

        # accept A4, then undo that last action
        page.click('[data-act="pl-accept"][data-v="A4"]')
        need(len(history(page)) == 2, "Accept adds a history entry")
        page.click('[data-act="pl-undo"]')
        need(len(history(page)) == 1, "Undo removes the last entry")
        need("open" in page.inner_text('.pl-row[data-id="A4"] .tag').lower(), "Undo puts A4 back to Open")
        overflow(page, "plan")

        # reload: the same network and request list bring the plan and its history back
        page.reload()
        page.wait_for_selector('[data-act="select"]', timeout=LONG)
        idle(page)
        open_list(page, PAIR, "R1")
        mode(page, "plan")
        page.wait_for_selector("#left .pl-cmp", timeout=10_000)
        need(total(page) == after, "plan total not restored after reload")
        h2 = history(page)
        need(len(h2) == 1 and "A5" in h2[0], f"history not restored after reload: {h2!r}")
        need(page.query_selector(".banner") is None, "a matching list must not be marked stale")

        # Report step: overview table, budget, PDF button
        mode(page, "report")
        need(len(page.query_selector_all(".pl-tbl tbody tr")) == 2, "overview table needs one row per request")
        rep = page.inner_text("#right")
        need("total budget" in page.inner_text("#left").lower(), "Report needs the total budget")
        need(all(x in rep.lower() for x in ("overview", "assumptions", "grid measures")), "Report sections missing")
        probe = page.request.post(page.url.split("#")[0].rstrip("/") + "/api/plan/report/pdf", data={})
        if probe.status in (404, 405):   # not built yet: 405 while the static files answer the POST
            page.click('[data-act="pl-pdf"]')
            page.wait_for_selector('.toast:has-text("The PDF report is not available yet")')
        else:
            with page.expect_download(timeout=LONG) as dl:
                page.click('[data-act="pl-pdf"]')
            need(Path(dl.value.path()).read_bytes()[:4] == b"%PDF", "area report is not a PDF")
        overflow(page, "report")

        # a different request list marks the plan as stale
        open_list(page, ONE, "A5")
        mode(page, "plan")
        need("The requests changed since this plan was made. Solve again." in page.inner_text("#right"), "stale banner missing")
        need(errors == [], f"page errors: {errors}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 8197)
    print("ok")
