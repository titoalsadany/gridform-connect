"""Browser walk for the guided solve in a grid project (Phase 2, acceptance A5; docs/specs/2026-12-01-phase2-guided-solve.md
sections 3 and 4): from a new city project to Finalize using the primary buttons, with no dead end.

New project on the city today network (default load range), the grid check, six EV requests of 11 to 22 kW on homes
29 to 34 (together they overload line_17; tests/test_project_solve.py), the joint check lists the new problem with the
requests that cause it and offers one primary action, Solve these problems; the solving view; the plans in two groups;
Use this plan saves one version and checks again (all requests fit, Finalize is the primary action); Ctrl+Z takes the
whole plan back (the problem and the plans show again) and Use this plan saves it again; one more request, check,
solve if needed, Finalize. An unresolved joint check (forced by answering /api/grid-check with a check that did not
finish) is never green and offers Check again. The home popup lists a request on one line, not one word per line.
At every settled state the right panel has exactly one visible primary button (none while a solve runs).

    PYTHONPATH=src python scripts/check_ui_guided.py
Exits non-zero on the first failure and prints "ok". Screenshots: .scratch/ui-guided-*.png
"""
import json
import re
import secrets
import sys
import time
from pathlib import Path

from browser import workspace

PASSWORD = "correct-horse-battery"
LONG = 300000
SOLVE = 240000
SHOTS = Path(__file__).resolve().parents[1] / ".scratch"
ASKED = [(29, 22), (30, 11), (31, 22), (32, 11), (33, 22), (34, 22)]   # as tests/test_project_solve.py
CSV = "id,kind,bus,p_kw\n" + "".join(f"EV-{home},ev,{home},{kw}\n" for home, kw in ASKED)
START = time.time()


def check(cond, msg):
    if not cond:
        print("FAIL:", msg)
        sys.exit(1)


def idle(page):
    page.wait_for_function("!document.body.classList.contains('busy')", timeout=LONG)


def shot(page, name):
    SHOTS.mkdir(exist_ok=True)
    page.screenshot(path=str(SHOTS / f"ui-guided-{name}.png"))


def version(page):
    text = page.inner_text("#pjbar .pj-save")
    m = re.search(r"version (\d+)", text)
    check(m, f"the header names the saved version: {text!r}")
    return int(m.group(1))


def saved(page, n):
    page.wait_for_selector(f'#pjbar .pj-save.ok:has-text("Saved · version {n}")', timeout=LONG)


def server(page):
    return page.evaluate("async () => (await (await fetch('/api/grid-projects/' + localStorage.getItem('gridform.project'))).json())")


def primaries(page):
    """The visible primary buttons of the right panel, as their texts."""
    return page.eval_on_selector_all("#right .btn.pri", "els => els.filter((e) => e.offsetParent !== null).map((e) => e.textContent.trim())")


def one_primary(page, label, text=None):
    pri = primaries(page)
    check(len(pri) == 1, f"{label}: exactly one primary button in the right panel, found {pri}")
    if text:
        check(text in pri[0], f"{label}: the primary button is {text!r}, found {pri[0]!r}")
    return pri[0]


def verdict(page):
    page.wait_for_selector("#right [data-pj-verdict]", timeout=LONG)
    idle(page)
    page.wait_for_selector("#right [data-pj-verdict]", timeout=LONG)
    el = page.locator("#right [data-pj-verdict]")
    return ("ok" if "ok" in el.get_attribute("class") else "bad" if "bad" in el.get_attribute("class") else "check"), el.inner_text()


def plans(page):
    page.wait_for_selector("#right [data-pj-plans], #right .pj-nofeas, #right .pj-solve-msg", timeout=SOLVE)
    check(page.locator("#right [data-pj-plans]").count() == 1, f"the solve ends with plans: {page.inner_text('#right')[:600]!r}")


def solve_and_use(page, label):
    """Solve these problems → the solving view → plans → Use this plan on the first full-service plan → holds."""
    one_primary(page, f"{label} problems", "Solve these problems")
    page.click('#right [data-act="pj-solve"]')
    page.wait_for_selector("#right [data-pj-solving]", timeout=30000)
    check(primaries(page) == [], f"{label} solving: no primary button while the solve runs: {primaries(page)}")
    check(page.locator('#right [data-act="pj-solve-cancel"]').count() == 1, f"{label} solving: Cancel is offered")
    check("The result belongs to version" in page.inner_text("#right [data-pj-solving]"), f"{label} solving: the result's version is named")
    shot(page, f"{label}-solving")
    plans(page)
    idle(page)
    check(page.locator("#right #pj-grp-full_service").text_content().strip().startswith("Full service · every request at its requested power"), "the full-service group heading")
    check(page.locator("#right #pj-grp-flexible").text_content().strip().startswith("Flexible · less power for some homes"), "the flexible group heading")
    first = page.locator('#right [data-pj-plan^="full_service:"]').first
    check(first.count() == 1, f"{label}: a full-service plan: {page.inner_text('#right [data-pj-plans]')[:500]!r}")
    total = first.locator("[data-pj-plan-total]").inner_text()
    check(re.search(r"\d[\d,]* €", total), f"{label}: the first full-service plan has a total in €: {total!r}")
    check(re.search(r"Tested: \d+ plans, \d+ hold\. Costs are planning assumptions\.", page.inner_text("#right [data-pj-plans]")), f"{label}: the footer names what was tested")
    pri = one_primary(page, f"{label} plans", "Use this plan")
    check(first.locator(".btn.pri").count() == 1, f"{label}: the primary Use this plan is on the cheapest full-service plan ({pri!r})")
    first.locator('[data-act="pj-plan-map"]').click()
    check(first.locator('[data-act="pj-plan-map"]').get_attribute("aria-pressed") == "true", f"{label}: Show on map is pressed")
    page.wait_for_timeout(800)
    shot(page, f"{label}-plans")
    n = version(page)
    first.locator('[data-act="pj-plan-use"]').click()
    saved(page, n + 1)
    tone, text = verdict(page)
    check(tone == "ok" and re.search(r"All \d+ requests fit together", text), f"{label}: the check after the plan holds: {tone} {text!r}")
    one_primary(page, f"{label} after the plan", "Finalize project")
    check(page.locator('#right [data-act="pj-requests"]:has-text("Add more requests")').count() == 1, f"{label}: Add more requests is offered")
    check(page.locator("#right .pj-plan-done").count() == 1, f"{label}: the plan just used is named")
    return n


def run():
    with workspace(port=8181) as (page, errors):
        idle(page)
        page.click('[data-act="acct-signin"]')
        page.click('[data-act="acct-mode"][data-v="new"]')
        page.fill("#a-user", "guided_" + secrets.token_hex(4))
        page.fill("#a-pass", PASSWORD)
        page.click('dialog#dlg button[type="submit"]')
        page.wait_for_selector(".acct-user")
        page.click("#pj-nav")
        page.click('[data-act="pj-new"]')
        page.fill("#pj-name", "City guided solve")
        page.check('input[name="net"][value="simbench_urban6_v1"]', force=True)
        page.check('input[name="assumption"][value="default"]', force=True)
        # S0a: an unresolved grid check (forced by answering /api/grid-health) is amber, never a red count, and offers Check again
        grid_unres = {"network_id": "simbench_urban6_v1", "assumption": "default", "repairs": [], "baseline": {"holds": False},
                      "problems": [{"kind": "calculation_failed", "status": None, "element": None, "value": None, "limit": None, "text": "x", "caused_by": []}],
                      "options": [], "study_hash": "forced-grid-unresolved", "studies": 1, "cases": {}, "unresolved": True,
                      "reason": 'The load flow did not converge in case "high_demand" at 90 % load.'}
        page.route("**/api/grid-health", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(grid_unres)))
        page.click('form[data-form="pj-new"] button[type="submit"]')
        saved(page, 0)
        page.wait_for_selector("#right .pj-unres", timeout=LONG)
        tone, text = verdict(page)
        check(tone == "check" and "Unresolved" in text, f"an unresolved grid check is amber, not green or a red count: {tone} {text!r}")
        check("did not converge" in page.inner_text("#right .pj-unres"), "the grid check reason is shown")
        check(page.locator("#right .ok, #right .verdict.bad").count() == 0, "an unresolved grid step shows no green text and no red verdict")
        one_primary(page, "grid unresolved", "Check again")
        page.unroute("**/api/grid-health")
        page.click('#right [data-act="pj-retry"]')

        # S0 → S2: the grid check; a clean grid offers one action, Add a request
        page.wait_for_selector("#right .verdict.ok", timeout=LONG)
        idle(page)
        check(page.locator("#right .verdict.ok").count() == 1, f"the city grid holds with zero requests: {page.inner_text('#right .verdict')!r}")
        one_primary(page, "grid checked", "Add a request")
        check(page.locator('#pjbar [data-act="pj-finalize"].pri').count() == 0, "the header's Finalize is not a second primary action")

        # six EV requests on homes 29 to 34, as one file
        page.click('#right [data-act="pj-requests"]')
        page.set_input_files("[data-pj-csv]", files=[{"name": "feeder3.csv", "mimeType": "text/csv", "buffer": CSV.encode()}])
        saved(page, 1)
        check(len(server(page)["state"]["requests"]) == 6, "six requests saved")

        # S4: the joint check (it runs by itself; Check again runs it once more) lists the new problem and its causes
        tone, text = verdict(page)
        if page.locator('#right [data-act="pj-check-all"]:not([disabled])').count():
            page.click('#right [data-act="pj-check-all"]')
            tone, text = verdict(page)
        check(tone == "bad" and "new problem" in text, f"the six requests together add a problem: {tone} {text!r}")
        prob = page.locator("#right .pj-new .pj-prob").first
        ptext = prob.inner_text()
        check("Cable 17" in ptext and "Caused together by:" in ptext and "Home 29 (22 kW EV)" in ptext and "Home 30 (11 kW EV)" in ptext,
              f"the problem names the cable and the requests that cause it: {ptext!r}")
        check("(before " in ptext and "limit 100" in ptext, f"the problem shows its value before and its limit: {ptext!r}")
        one_primary(page, "problems", "Solve these problems")
        check(page.locator('#right [data-act="pj-details"]').count() == 1, "Details per request is offered")
        prob.click()
        check(prob.get_attribute("aria-pressed") == "true", "a clicked problem is pressed")
        page.wait_for_timeout(900)
        labels = page.eval_on_selector_all("#scene .labels .lb", "els => els.map((e) => e.textContent)")
        check(sum("kW EV" in x for x in labels) >= 6, f"the homes causing the problem are labelled on the map: {labels}")
        shot(page, "problems")

        # the home popup: a request is one line of text, not one word per line
        label = page.locator('#scene .labels .lb[data-bus="home_29"]')
        if label.count():
            box = label.bounding_box()
            for dy in (18, 30, 44, 8):
                page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] + dy)
                page.wait_for_timeout(400)
                if page.locator("#inspector:not([hidden])").count():
                    break
        check(page.locator("#inspector:not([hidden])").count(), "a click below Home 29's label opens the home popup")
        row = page.eval_on_selector("#inspector .insp-l li", "li => { const s = [...li.children].find((c) => c.textContent.includes('EV-29')); return { text: s.textContent, h: s.getBoundingClientRect().height, w: s.getBoundingClientRect().width }; }")
        check(row["w"] > 120 and row["h"] < 40, f"the request in the home popup is not one word per line: {row}")
        page.screenshot(path=str(SHOTS / "ui-guided-popup.png"))
        page.click('#inspector [data-act="insp-close"]')

        # S7: an unresolved joint check is never green and offers Check again
        unresolved = {"network_id": "simbench_urban6_v1", "assumption": "default", "holds_new": False, "unresolved": True,
                      "reason": "The power flow did not converge in case High load at 90 % household load.",
                      "problems": [{"kind": "calculation_failed", "status": None, "element": None, "value": None, "limit": None, "text": "x", "caused_by": []}],
                      "summary": {"holds": False}, "study_hash": "forced-unresolved", "cases": {}}
        page.route("**/api/grid-check", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(unresolved)))
        page.click('#right [data-act="pj-check-all"]')
        page.wait_for_selector("#right .pj-unres", timeout=LONG)
        tone, text = verdict(page)
        check(tone == "check" and "Unresolved" in text, f"an unresolved check is amber, not green: {tone} {text!r}")
        check("did not converge" in page.inner_text("#right .pj-unres"), "the reason is shown")
        one_primary(page, "unresolved", "Check again")
        shot(page, "unresolved")
        page.unroute("**/api/grid-check")
        page.click('#right [data-act="pj-check-all"]')
        tone, text = verdict(page)
        check(tone == "bad", f"the real check again: {tone} {text!r}")

        # S4 → S5 → S6
        before = server(page)["state"]
        n = solve_and_use(page, "first")
        shot(page, "after-plan")
        after = server(page)
        check(after["state"]["steps"][-1]["kind"] == "plan", f"the plan is one step of kind plan: {after['state']['steps'][-1]}")
        check(len(after["state"]["decisions"]) == 6, f"the plan decides every request: {after['state']['decisions']}")
        step = page.inner_text('#left .pj-steps [data-act="pj-step"] >> nth=-1')
        check("Plan" in step, f"the plan step in the left list is labelled Plan: {step!r}")
        check(page.locator('#left .pj-steps [data-act="pj-step"] >> nth=-1').locator(".g.ok").count() == 1, "the plan step is marked ● in the list")

        # Ctrl+Z: one Undo takes the whole plan back; the problem and the plans show again; Use this plan again
        page.locator("#right .head h2").click()
        page.keyboard.press("Control+z")
        saved(page, n + 2)
        undone = server(page)["state"]
        check({k: undone[k] for k in ("repairs", "decisions", "requests")} == {k: before[k] for k in ("repairs", "decisions", "requests")},
              "Undo restores the state before the plan: no measures, no decisions")
        tone, text = verdict(page)
        check(tone == "bad" and page.locator("#right .pj-new .pj-prob").count() >= 1, f"after Undo the problem shows again: {tone} {text!r}")
        check(page.locator("#right [data-pj-plans]").count() == 1, "after Undo the plans of the same inputs show again")
        one_primary(page, "after undo", "Use this plan")
        shot(page, "after-undo")
        page.locator('#right [data-pj-plan^="full_service:"]').first.locator('[data-act="pj-plan-use"]').click()
        saved(page, n + 3)
        tone, text = verdict(page)
        check(tone == "ok", f"the plan used again holds: {tone} {text!r}")
        one_primary(page, "plan again", "Finalize project")

        # one more request, then check → (holds, or problems → solve) → Finalize
        page.click('#right [data-act="pj-requests"]')
        page.fill("#pj-one-id", "EV-28")
        page.fill("#pj-one-home", "28")
        page.fill("#pj-one-kw", "22")
        page.click('form[data-form="pj-one"] button[type="submit"]')
        saved(page, n + 4)
        tone, text = verdict(page)
        print(f"one more request: {tone} {text}")
        if tone == "bad":
            solve_and_use(page, "second")
        check(verdict(page)[0] == "ok", "the last check holds before Finalize")
        one_primary(page, "before finalize", "Finalize project")
        v = version(page)
        page.click('#right [data-act="pj-finalize"]')
        page.wait_for_selector(f'#pjbar .pj-finalized:has-text("Finalized · version {v + 1}")', timeout=LONG)
        check(server(page)["state"]["finalized"] is True, "finalized on the server")
        page.wait_for_selector("#right [data-pj-total]", timeout=LONG)
        idle(page)
        one_primary(page, "finalized", "Report")
        shot(page, "finalized")
        check(errors == [], f"page errors: {errors}")
    print(f"runtime {time.time() - START:.0f} s")


if __name__ == "__main__":
    run()
    print("ok")
