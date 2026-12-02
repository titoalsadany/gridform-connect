"""Browser check for requests in a grid project (0.6 phase B2): after Use this fix (tap step), Load the demo requests,
Check all together, open a request (its tabs on the project's repaired grid), decide into the project, reload.
Then: a decided request is sent as existing with the next request's Fixes; a double click saves once, on top of a
version saved elsewhere; changing a decision takes its repair away; a file keeps q_kvar; with 4 repairs the Cost
comparison sends all 4; Remove this repair saves a version without it.
Exits non-zero on the first failure and prints "ok".

    PYTHONPATH=src python scripts/check_ui_project_requests.py
Screenshots: /tmp/ui-project-req-*.png
"""
import json
import re
import secrets
import sys

from browser import workspace

PASSWORD = "correct-horse-battery"
LONG = 300000   # grid health and the request runs of the village under stress


def check(cond, msg):
    if not cond:
        print("FAIL:", msg)
        sys.exit(1)


def idle(page):
    page.wait_for_function("!document.body.classList.contains('busy')", timeout=LONG)


def steps(page):
    return page.locator('#left .pj-steps [data-act="pj-step"]').count()


def last_step(page):
    return page.inner_text('#left .pj-steps [data-act="pj-step"] >> nth=-1')


def saved(page, n):
    page.wait_for_selector(f'#pjbar .pj-save.ok:has-text("Saved · version {n}")', timeout=LONG)


def server_state(page):
    return page.evaluate("async () => (await (await fetch('/api/grid-projects/' + localStorage.getItem('gridform.project'))).json())")


def cost_of(state):
    return sum(r["cost_eur"] or 0 for r in state["repairs"])


def watch_toasts(page):
    page.evaluate("""() => { window.__toasts = []; new MutationObserver((ms) => ms.forEach((m) => m.addedNodes.forEach((n) => window.__toasts.push(n.textContent))))
      .observe(document.getElementById('toasts'), { childList: true }); }""")


def no_overflow(page, width, label):
    page.set_viewport_size({"width": width, "height": 844 if width < 600 else 900})
    page.wait_for_timeout(300)
    sw = page.evaluate("document.documentElement.scrollWidth")
    page.screenshot(path=f"/tmp/ui-project-req-{label}-{width}.png")
    check(sw <= width, f"{label}: no horizontal overflow at {width} px (scrollWidth {sw})")
    page.set_viewport_size({"width": 1440, "height": 900})


def run():
    with workspace(port=8172) as (page, errors):
        posts = []
        page.on("request", lambda r: posts.append((r.url, r.post_data)) if r.method == "POST" and "/api/" in r.url else None)
        idle(page)
        # pass/fail tones follow the server's flags on unrounded values: 0.89996 p.u. arrives as 0.9 but is outside 0.90
        flags = page.evaluate("""async () => { const { outside } = await import('/gf-viz.js');
          const L = { min_voltage_pu: 0.9, max_voltage_pu: 1.1, max_line_loading_percent: 100, max_transformer_loading_percent: 100 };
          const c = { V: [1, 0.9], L: [100, 50], T: 100, out: { V: [1], L: [0], T: [] } };
          return [outside(c, 'V', 1, L), outside(c, 'L', 0, L), outside(c, 'T', 0, L), outside(c, 'V', 0, L), outside({ ...c, out: undefined }, 'V', 1, L)]; }""")
        check(flags == [True, True, False, False, False], f"outside() reads the server's flags, not the rounded values: {flags}")
        user = "preq_" + secrets.token_hex(4)
        page.click('[data-act="acct-signin"]')
        page.click('[data-act="acct-mode"][data-v="new"]')
        page.fill("#a-user", user)
        page.fill("#a-pass", PASSWORD)
        page.click('dialog#dlg button[type="submit"]')
        page.wait_for_selector(".acct-user")
        page.click("#pj-nav")
        page.click('[data-act="pj-new"]')
        page.fill("#pj-name", "Village requests")
        page.check('input[name="net"][value="simbench_rural3_v1"]', force=True)
        page.check('input[name="assumption"][value="stress"]', force=True)
        page.click('form[data-form="pj-new"] button[type="submit"]')
        saved(page, 0)
        page.wait_for_selector('#right [data-act="pj-preview"][data-v="tap_step:-1"]', timeout=LONG)
        idle(page)

        # the map labels near a limit: 4 decimals p.u., the same number as the list (0.8986, never 0.899)
        page.wait_for_timeout(800)
        labels = page.eval_on_selector_all("#scene .labels .lb", "els => els.map(e => e.textContent)")
        volts = [x for x in labels if "Home 24" in x]
        check(volts and "0.8986" in volts[0] and "0.899 " not in volts[0], f"Home 24 map label with 4 decimals: {volts}")

        # the preview banner: opaque, and nothing behind it shows through when the panel scrolls under it
        page.set_viewport_size({"width": 1280, "height": 620})
        page.click('#right [data-act="pj-preview"][data-v="tap_step:-1"]')
        page.wait_for_selector("#right .pj-preview")
        page.evaluate("document.getElementById('right').scrollTop = 160")
        page.wait_for_timeout(300)
        probe = page.evaluate("""() => { const b = document.querySelector('#right .pj-preview'), r = document.getElementById('right');
          const bb = b.getBoundingClientRect(), rb = r.getBoundingClientRect(), bg = getComputedStyle(b).backgroundColor;
          const pts = [[bb.left + 8, bb.top + 4], [bb.left + bb.width / 2, bb.top + bb.height / 2], [bb.right - 8, bb.bottom - 4]];
          return { bg, top: bb.top, rtop: rb.top, inside: pts.every(([x, y]) => b.contains(document.elementFromPoint(x, y))) }; }""")
        page.screenshot(path="/tmp/ui-project-req-banner-1280.png")
        alpha = re.findall(r"[\d.]+", probe["bg"])
        check(len(alpha) == 3 or float(alpha[3]) == 1, f"preview banner background is opaque: {probe['bg']}")
        check(probe["top"] >= probe["rtop"] - 0.5, f"preview banner is not cut off at the top of the panel: {probe}")
        check(probe["inside"], f"no text of the panel shows on top of the banner: {probe}")
        page.set_viewport_size({"width": 390, "height": 844})
        page.evaluate("document.getElementById('right').scrollIntoView(); document.getElementById('right').scrollTop = 200; window.scrollBy(0, 200)")
        page.wait_for_timeout(300)
        probe = page.evaluate("""() => { const b = document.querySelector('#right .pj-preview'), bb = b.getBoundingClientRect();
          const pts = [[bb.left + 8, Math.max(bb.top, 0) + 4], [bb.left + bb.width / 2, bb.top + bb.height / 2]];
          return { top: bb.top, inside: pts.every(([x, y]) => y < 0 || y > innerHeight || b.contains(document.elementFromPoint(x, y))) }; }""")
        page.screenshot(path="/tmp/ui-project-req-banner-390.png")
        check(probe["inside"], f"390 px: no text shows on top of the banner: {probe}")
        page.set_viewport_size({"width": 1440, "height": 900})
        page.click('#right [data-act="pj-use"]')
        saved(page, 1)
        page.wait_for_selector("#right .pj-fits", timeout=LONG)
        idle(page)

        # Add requests: the demo list is one new version with a "requests added" step
        page.click('#left [data-act="pj-requests"]')
        page.wait_for_selector('#right [data-act="pj-add-demo"]')
        no_overflow(page, 390, "add")
        page.click('#right [data-act="pj-add-demo"]')
        saved(page, 2)
        check(steps(page) == 3 and "14 requests added" in last_step(page), f"a third step '14 requests added': {last_step(page)!r}")
        doc = server_state(page)
        check(len(doc["state"]["requests"]) == 14 and doc["state"]["steps"][-1]["kind"] == "requests", "14 requests saved on the server")
        batch_posts = [u for u, _ in posts if "/api/batch?" in u]
        check(batch_posts and "tap_step" in batch_posts[-1], f"the demo requests are checked on the tapped grid: {batch_posts[-1:]}")
        check("assumption=stress" in batch_posts[-1], f"the demo requests are checked under the project's stress test: {batch_posts[-1:]}")
        page.wait_for_selector('#right [data-act="pj-req"][data-v="NA-2611"]:not([disabled])', timeout=LONG)

        # a clash is an error, not a rename
        page.click('#right [data-act="pj-requests"]')
        page.fill("#pj-one-id", "NA-2611")
        page.fill("#pj-one-home", "7")
        page.fill("#pj-one-kw", "11")
        page.click('form[data-form="pj-one"] button[type="submit"]')
        page.wait_for_selector('#pj-add-err:has-text("already in the project")')
        check(server_state(page)["project"]["version"] == 2, "a clashing id saves nothing")
        page.click('#right [data-act="pj-add-cancel"]')

        # Check all together: new problems first, apart from the problems the grid already had
        page.click('#right [data-act="pj-check-all"]')
        page.wait_for_selector("#right .pj-new", timeout=LONG)
        idle(page)
        right = page.text_content("#right")
        check(right.index("New problems") < right.index("Problems the grid already had"), "new problems come first")
        check(page.locator("#right .pj-new .pj-probs li").count() > 0 and "new" in page.text_content("#right .pj-new .tag"), "new problems listed with their status")
        check(page.locator("#right .pj-old .pj-st-new").count() == 0, "no new problem among the old ones")
        check(page.locator("#right [data-pj-verdict].bad").count() == 1, "red verdict: the requests do not fit together")
        check(page.locator('#left .pj-steps [data-act="pj-step"] >> nth=-1').locator(".g.bad").count() == 1, "the step is marked ▲ in the plan")
        page.wait_for_timeout(600)
        labels = page.eval_on_selector_all("#scene .labels .lb", "els => els.map(e => e.textContent)")
        check(any(re.search(r"\d\.\d{4}", x) for x in labels), f"map coloured from the joint check, 4-decimal labels: {labels[:4]}")
        no_overflow(page, 390, "check")
        no_overflow(page, 1280, "check")

        # open NA-2611: the request panel on the tapped grid (alone it fits there; untapped it depends on the load)
        page.click('#right [data-act="pj-req"][data-v="NA-2611"]')
        page.wait_for_selector("#right [data-pj-ctx]")
        ctx = page.inner_text("#right [data-pj-ctx]")
        check("transformer tap 1 step up" in ctx, f"the panel names the project's repairs: {ctx!r}")
        check("load range" not in ctx, f"no note that the panel uses another load range: {ctx!r}")
        check(page.locator('#right .tabs [data-act="tab"]').count() == 5, "the five tabs Why · Fixes · Rules · Day · Evidence")
        verdict = page.inner_text("#right .head .verdict")
        # under the project's stress test (70-100 % load) the tap carries NA-2611 up to 90 %; the panel uses that range too
        lows = page.evaluate("""async () => { const low = async (applied) => { const v = (await (await fetch('/api/batch?filename=a.csv&network=simbench_rural3_v1&assumption=stress' + applied,
          { method: 'POST', body: 'id,kind,bus,p_kw\\nNA-2611,ev,24,22\\n' })).json()).variants['NA-2611'];
          return Math.min(...Object.values(v.cases).map((c) => Math.min(...c.V))); };
          return [await low(''), await low('&applied=' + encodeURIComponent('[{"kind":"tap_step","steps":-1}]'))]; }""")
        check("Fits only up to 90 % household load" in verdict and lows[1] > lows[0] + 0.02,
              f"tapped verdict under the stress test {verdict!r}; lowest voltage untapped/tapped {lows}")
        page.click('#right [data-act="tab"][data-v="fixes"]')
        page.wait_for_selector("#right .tabbody ol.fixes", timeout=LONG)
        fixes = [json.loads(d) for u, d in posts if u.endswith("/api/fixes")]
        check(fixes and fixes[-1].get("assumption") == "stress", f"NA-2611 fixes under the stress test: {fixes[-1:]}")
        no_overflow(page, 390, "request")
        page.click('#right [data-act="pj-req-back"]')
        page.wait_for_selector('#right [data-act="pj-req"][data-v="NA-2613"]')

        # open NA-2613 (25 kW solar at Home 24): on the tapped grid it needs a fix; Fixes and Cost send the tap as applied
        page.click('#right [data-act="pj-req"][data-v="NA-2613"]')
        page.click('#right [data-act="tab"][data-v="fixes"]')
        page.wait_for_selector("#right .tabbody ol.fixes", timeout=LONG)
        fixes = [json.loads(d) for u, d in posts if u.endswith("/api/fixes")]
        check(fixes and fixes[-1]["applied"] == [{"kind": "tap_step", "steps": -1, "to_bus": None}], f"Fixes on the tapped grid: {fixes[-1:]}")
        check(fixes[-1].get("assumption") == "stress", f"Fixes under the project's stress test: {fixes[-1:]}")
        page.screenshot(path="/tmp/ui-project-req-fixes-1440.png")
        page.click('#right [data-act="dc-open"]')
        page.wait_for_selector('#right .dc-form input[name="dc-pick"][value="parallel_cable"]', timeout=LONG)
        cost = [json.loads(d) for u, d in posts if u.endswith("/api/reinforce")]
        check(cost and cost[-1]["applied"][0]["kind"] == "tap_step", f"Cost comparison on the tapped grid: {cost[-1:]}")
        check(cost[-1].get("assumption") == "stress", f"Cost comparison under the project's stress test: {cost[-1:]}")
        page.check('#right .dc-form input[name="dc-pick"][value="parallel_cable"]')
        page.click('#right .dc-form button[type="submit"]')
        saved(page, 3)
        check(steps(page) == 4 and "for NA-2613" in last_step(page), f"a repair step for NA-2613: {last_step(page)!r}")
        doc = server_state(page)["state"]
        check(doc["decisions"].get("NA-2613") == {"key": "as_is", "kw": None}, f"decision saved: {doc['decisions']}")
        check(doc["repairs"][-1]["measure"]["kind"] == "parallel_cable" and doc["repairs"][-1]["reason"] == "requests"
              and doc["repairs"][-1]["cost_eur"] > 0, f"the second cable is a repair for the requests: {doc['repairs']}")
        check(doc["repairs"][-1]["for_request"] == "NA-2613" and doc["repairs"][0]["for_request"] is None,
              f"the cable names the request it serves: {doc['repairs']}")
        with_cable = cost_of(doc)
        na2613 = next(r for r in doc["requests"] if r["id"] == "NA-2613")
        page.wait_for_selector("#right .pj-new", timeout=LONG)   # the check runs again after the decision
        idle(page)

        # a decision without grid work: NA-2611 accepted as is. Its Fixes and Cost are checked with NA-2613 as decided.
        page.click('#right [data-act="pj-req"][data-v="NA-2611"]')
        ctx = page.inner_text("#right [data-pj-ctx]")
        check("checked with the 1 request already decided (NA-2613)" in ctx, f"the panel names the decided request: {ctx!r}")
        page.click('#right [data-act="tab"][data-v="fixes"]')
        page.wait_for_selector("#right .tabbody ol.fixes", timeout=LONG)
        fixes = [json.loads(d) for u, d in posts if u.endswith("/api/fixes")]
        check(fixes[-1]["request"]["bus_id"] == "home_24" and fixes[-1]["existing"] == [
              {"kind": na2613["kind"], "bus_id": na2613["bus_id"], "p_kw": na2613["p_kw"], "q_kvar": 0}],
              f"NA-2611's Fixes are checked with NA-2613 as decided: {fixes[-1]}")
        page.click('#right [data-act="dc-open"]')
        page.check('#right .dc-form input[name="dc-pick"][value="as_is"]')
        page.click('#right .dc-form button[type="submit"]')
        saved(page, 4)
        check(steps(page) == 5 and "NA-2611: accept as is" in last_step(page), f"a decision step: {last_step(page)!r}")
        page.wait_for_selector('#right [data-act="pj-req"][data-v="NA-2611"]:has-text("Accepted as is")', timeout=LONG)

        # reload keeps it
        page.reload()
        saved(page, 4)
        check(steps(page) == 5 and "NA-2611: accept as is" in last_step(page), "the plan is kept after reload")
        page.wait_for_selector('#right [data-act="pj-req"][data-v="NA-2611"]:has-text("Accepted as is")', timeout=LONG)

        # the request list tells the current truth (one-workflow spec, decision 4): a decided request shows its decision and
        # its verdict in the step's joint check; an undecided one its verdict alone at the requested power
        page.wait_for_selector("#right [data-pj-verdict]", timeout=LONG)
        idle(page)
        want = page.evaluate("""async () => { const id = localStorage.getItem('gridform.project'), st = (await (await fetch('/api/grid-projects/' + id)).json()).state;
          const ck = await (await fetch('/api/grid-check', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({
            network_id: st.network_id, assumption: st.assumption, repairs: st.repairs.map((r) => ({ ...r.measure, reason: r.reason })),
            requests: st.requests.map((r) => ({ id: r.id, kind: r.kind, bus_id: r.bus_id, p_kw: r.p_kw, q_kvar: r.q_kvar ?? 0 })), decisions: st.decisions }) })).json();
          const caused = new Set(ck.problems.filter((p) => p.status === 'new' || p.status === 'worse').flatMap((p) => p.caused_by || []));
          return Object.fromEntries(st.requests.map((r) => { const d = st.decisions[r.id];
            return [r.id, { decided: !!d, p: r.p_kw, joint: !d || d.key === 'reject' ? null : caused.has(r.id) ? 'problem' : ck.holds_new ? 'fits' : null }]; })); }""")
        rows = page.eval_on_selector_all('#right [data-act="pj-req"]', """els => els.map((e) => [e.dataset.v, e.querySelector('[data-pj-row]')?.dataset.pjRow,
          e.querySelector('[data-pj-joint]')?.dataset.pjJoint || null, e.querySelector('[data-pj-alone]')?.textContent || null, e.textContent])""")
        for rid, kind, joint, alone, text in rows:
            w = want[rid]
            if w["decided"]:
                check(kind == "decided" and alone is None, f"{rid}: a decided row shows its decision, not the verdict alone: {text!r}")
                check(joint == w["joint"], f"{rid}: joint verdict {joint!r}, the step's grid check says {w['joint']!r}: {text!r}")
            else:
                p = f"{w['p']:g}"
                check(kind == "open" and re.fullmatch(rf"[●◆▲]Alone at {re.escape(p)} kW: (fits|does not fit|depends on the household load)", alone or ""),
                      f"{rid}: an undecided row says 'Alone at {p} kW: …': {alone!r}")
        check("Accepted as is" in next(t for r, _, _, _, t in rows if r == "NA-2611"), "NA-2611's row names its decision")
        print("request rows:", {r: (k, j) for r, k, j, _, _ in rows if want[r]["decided"]})
        # the request panel of a decided request says that its figures are for the requested power alone
        page.click('#right [data-act="pj-req"][data-v="NA-2611"]')
        page.wait_for_selector("#right [data-pj-decided]")
        line = page.inner_text("#right [data-pj-decided]").strip()
        check(line.endswith("Decided: Accepted as is. The figures below are for the requested 22 kW alone."), f"decided line: {line!r}")
        page.click('#right [data-act="pj-req-back"]')
        page.click('#right [data-act="pj-req"][data-v="NA-2612"]')
        page.wait_for_selector("#right [data-pj-ctx]")
        check(page.locator("#right [data-pj-decided]").count() == 0, "an undecided request has no decided line")
        page.click('#right [data-act="pj-req-back"]')
        page.wait_for_selector('#right [data-act="pj-rm"][data-v="NA-2624"]')

        # remove a request with a double click, after a version saved elsewhere: the change is made once, on top of it
        page.evaluate("""async () => { const id = localStorage.getItem('gridform.project'), d = await (await fetch('/api/grid-projects/' + id)).json();
          await fetch('/api/grid-projects/' + id + '/versions', { method: 'POST', headers: { 'content-type': 'application/json' },
            body: JSON.stringify({ base: d.project.version, note: 'Changed in another tab', state: d.state }) }); }""")
        watch_toasts(page)
        page.dblclick('#right [data-act="pj-rm"][data-v="NA-2624"]')
        saved(page, 6)
        page.wait_for_timeout(1500)
        doc = server_state(page)
        check(doc["project"]["version"] == 6 and [v["note"] for v in doc["versions"]][-2:] == ["Changed in another tab", "Request NA-2624 removed"],
              f"one new version on top of the other one: {[v['note'] for v in doc['versions']]}")
        check(len(doc["state"]["requests"]) == 13 and "Request NA-2624 removed" in last_step(page), "removed as a new version")
        toasts = page.evaluate("window.__toasts")
        check(not any("Changed elsewhere" in x for x in toasts), f"no 'Changed elsewhere' toast: {toasts}")

        # change NA-2613's decision to reject: its cable goes with the old decision, and the total cost drops
        page.wait_for_selector('#right [data-act="pj-req"][data-v="NA-2613"]:not([disabled])', timeout=LONG)
        page.click('#right [data-act="pj-req"][data-v="NA-2613"]')
        page.click('#right [data-act="dc-open"]')
        page.check('#right .dc-form input[name="dc-pick"][value="reject"]')
        page.click('#right .dc-form button[type="submit"]')
        saved(page, 7)
        doc = server_state(page)["state"]
        check(doc["decisions"]["NA-2613"] == {"key": "reject", "kw": None}, f"NA-2613 rejected: {doc['decisions']}")
        check(all(r["measure"]["kind"] != "parallel_cable" for r in doc["repairs"]) and cost_of(doc) < with_cable,
              f"the cable is gone with the old decision and the cost drops below {with_cable}: {doc['repairs']}")
        total = f"Total cost of the repairs: {round(cost_of(doc)):,} €"
        check(total in page.inner_text("#left"), f"the plan shows the lower total {total!r}: {page.inner_text('#left')[-200:]!r}")

        # a request list with q_kvar keeps it
        page.click('#right [data-act="pj-requests"]')
        page.set_input_files("[data-pj-csv]", files=[{"name": "q.csv", "mimeType": "text/csv", "buffer": b"id,kind,bus,p_kw,q_kvar\nQ-1,pv,7,5,-2\n"}])
        saved(page, 8)
        q1 = next(r for r in server_state(page)["state"]["requests"] if r["id"] == "Q-1")
        check(q1["q_kvar"] == -2, f"q_kvar from the file is saved: {q1}")
        idle(page)

        # four repairs: the Cost comparison sends all of them as applied; Remove this repair saves a version without it
        page.evaluate("""async () => { const id = localStorage.getItem('gridform.project'), d = await (await fetch('/api/grid-projects/' + id)).json(), st = d.state;
          const more = [{ measure: { kind: 'parallel_cable', to_bus: 'home_24' }, reason: 'requests', cost_eur: 1000 },
                        { measure: { kind: 'parallel_cable', to_bus: 'home_20' }, reason: 'requests', cost_eur: 1000 },
                        { measure: { kind: 'transformer_size', sn_kva: 630 }, reason: 'requests', cost_eur: 1000 }];
          const state = { ...st, repairs: [...st.repairs, ...more], steps: [...st.steps, { n: st.steps.length, kind: 'repair', title: 'Three more repairs', note: '' }] };
          await fetch('/api/grid-projects/' + id + '/versions', { method: 'POST', headers: { 'content-type': 'application/json' },
            body: JSON.stringify({ base: d.project.version, note: 'Three more repairs', state }) }); }""")
        page.reload()
        saved(page, 9)
        page.wait_for_selector('#right [data-act="pj-rm-repair"]', timeout=LONG)
        check(page.locator('#right [data-act="pj-rm-repair"]').count() == 3, "the step offers Remove this repair for its three repairs")
        page.wait_for_selector('#right [data-act="pj-req"][data-v="NA-2611"]:not([disabled])', timeout=LONG)
        idle(page)
        page.click('#right [data-act="pj-req"][data-v="NA-2611"]')
        page.click('#right [data-act="dc-open"]')
        page.wait_for_function("() => !document.querySelector('#right .dc-form .spin')", timeout=LONG)
        cost = [json.loads(d) for u, d in posts if u.endswith("/api/reinforce")]
        check(len(cost[-1]["applied"]) == 4 and cost[-1]["applied"][-1]["kind"] == "transformer_size",
              f"the Cost comparison sends all 4 repairs: {cost[-1]['applied']}")
        page.click('#right [data-act="pj-req-back"]')
        page.click('#right [data-act="pj-rm-repair"] >> nth=-1')
        saved(page, 10)
        doc = server_state(page)["state"]
        check(len(doc["repairs"]) == 3 and all(r["measure"]["kind"] != "transformer_size" for r in doc["repairs"]),
              f"a new version without the transformer: {doc['repairs']}")
        check(errors == [], f"page errors: {errors}")


if __name__ == "__main__":
    run()
    print("ok")
