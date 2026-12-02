"""Browser check for the request form, sign-in and saved projects. Exits non-zero on the first failure.

    python3 scripts/check_ui_account.py
"""
import secrets
import sys

from browser import workspace

PASSWORD = "correct-horse-battery"


def check(cond, msg):
    if not cond:
        print("FAIL:", msg)
        sys.exit(1)


def idle(page):
    page.wait_for_function("!document.body.classList.contains('busy')", timeout=120000)


def rows(page):
    return page.locator('#left .req[data-act="select"]').count()


def ids(page):
    return page.eval_on_selector_all('#left .req[data-act="select"]', "els => els.map(e => e.dataset.v)")


def toast(page, text):
    page.wait_for_selector(f'.toast:has-text("{text}")', timeout=120000)


def to_training_street(page):
    page.select_option("#net", "five_house_v1")
    page.wait_for_function("document.querySelectorAll('#left .req[data-act=\"select\"]').length === 8", timeout=120000)
    idle(page)


def add_request(page, power, bus, single=False):
    page.click('#left [data-act="form-new"]')
    page.wait_for_selector("dialog#dlg[open] #f-p")
    page.fill("#f-p", str(power))
    page.select_option("#f-bus", bus)
    if single:
        page.check('input[name="phases"][value="1"]', force=True)
    page.click('dialog#dlg button[type="submit"]')
    toast(page, "added and checked")
    idle(page)


def menu(page, act):
    page.click('[data-act="acct-menu"]')
    page.click(f'#acct-menu [data-act="{act}"]')


def accounts_run():
    with workspace(port=8161) as (page, errors):
        idle(page)
        to_training_street(page)
        check(page.is_visible('#account [data-act="acct-signin"]'), "Sign in button visible when signed out")
        n0 = rows(page)

        # form: empty power gives an inline error and focus on the field
        page.click('#left [data-act="form-new"]')
        page.wait_for_selector("dialog#dlg[open] #f-p")
        check(page.input_value("#f-ref") == "R9", f"next reference follows the list pattern, got {page.input_value('#f-ref')}")
        page.click('dialog#dlg button[type="submit"]')
        check("power" in page.inner_text("#f-p-e").lower(), "inline error for empty power")
        check(page.evaluate("document.activeElement.id") == "f-p", "focus moves to the first invalid field")
        page.fill("#f-p", "11")
        page.check('input[name="phases"][value="1"]', force=True)
        check(page.is_visible("#f-phase-hint"), "single-phase hint above 4.6 kW")
        page.screenshot(path="/tmp/ui-account-form-desktop.png")
        page.keyboard.press("Escape")
        page.wait_for_function("!document.getElementById('dlg').open")
        check(page.evaluate("document.activeElement.dataset.act") == "form-new", "focus returns to the New request button")

        # add an 11 kW charger at a chosen home
        add_request(page, 11, "house_3")
        check(rows(page) == n0 + 1, f"list grows by one ({rows(page)} vs {n0})")
        check(page.get_attribute('#left [aria-selected="true"]', "data-v") == "R9", "new request selected")
        check(page.is_visible("#right .verdict"), "verdict shown for the new request")
        page.screenshot(path="/tmp/ui-account-added.png")

        # remove it with the inline confirm
        page.click('#left [data-act="form-remove"]')
        page.click('#left [data-act="form-remove-yes"]')
        toast(page, "removed")
        idle(page)
        check(rows(page) == n0, "list shrinks after Remove")

        # create an account
        user = "check_" + secrets.token_hex(4)
        page.click('[data-act="acct-signin"]')
        page.click('[data-act="acct-mode"][data-v="new"]')
        check(page.get_attribute("#a-pass", "autocomplete") == "new-password", "new-password autocomplete when creating")
        page.fill("#a-user", user)
        page.fill("#a-pass", PASSWORD)
        page.click('dialog#dlg button[type="submit"]')
        page.wait_for_selector(".acct-user")
        check(page.inner_text(".acct-user") == user, "username in the header")

        # add a request, save as "Test A"
        add_request(page, 7, "house_2", single=True)
        check("single-phase" in page.inner_text('#left [aria-selected="true"]'), "metaLine shows the phases in the row")
        menu(page, "acct-save")
        page.wait_for_selector("dialog#dlg[open] #p-name")
        page.fill("#p-name", "Test A")
        page.click('dialog#dlg button[type="submit"]')
        toast(page, "Saved as")
        check(page.inner_text(".acct-pname") == "Test A", "project name in the header")
        page.click('[data-act="acct-menu"]')
        page.screenshot(path="/tmp/ui-account-menu-desktop.png")
        page.click('#acct-menu [data-act="acct-projects"]')
        page.wait_for_selector(".proj")
        text = page.inner_text(".proj")
        check("Test A" in text and "9 requests" in text, f"project listed with its request count: {text!r}")
        page.click('[data-act="acct-close"]')

        # reload: still signed in; open the project
        page.reload()
        page.wait_for_selector("#left li", timeout=60000)
        page.wait_for_selector(".acct-user")
        check(page.inner_text(".acct-user") == user, "still signed in after reload")
        idle(page)
        menu(page, "acct-projects")
        page.wait_for_selector('[data-act="acct-open"]')
        page.screenshot(path="/tmp/ui-account-projects-desktop.png")
        page.click('[data-act="acct-open"]')
        toast(page, "Opened")
        idle(page)
        check(page.input_value("#net") == "five_house_v1", "network restored")
        check(len(ids(page)) == 9 and "R9" in ids(page), f"list restored including the added request: {ids(page)}")
        check(page.locator(".acct-dirty").count() == 0, "no unsaved dot right after opening")

        # a mode change marks the project unsaved; Save project (PUT) clears it
        page.click('[data-act="cmode"][data-v="queue"]')
        toast(page, "requests checked")
        idle(page)
        check(page.locator(".acct-dirty").count() == 1, "unsaved dot after a mode change")
        menu(page, "acct-save")
        toast(page, "Saved “Test A”")
        check(page.locator(".acct-dirty").count() == 0, "unsaved dot gone after saving")

        # rename, then delete with the inline confirm
        menu(page, "acct-projects")
        page.click('[data-act="acct-edit"]')
        page.fill("#r-name", "Test B")
        page.press("#r-name", "Enter")
        page.wait_for_selector('.proj-n:has-text("Test B")')
        check(page.inner_text(".acct-pname") == "Test B", "renamed project name in the header")
        page.click('[data-act="acct-del"]')
        page.click('[data-act="acct-del-yes"]')
        page.wait_for_function("document.querySelectorAll('.proj').length === 0")
        check(page.locator(".acct-pname").count() == 0, "deleted project no longer open")
        page.click('[data-act="acct-close"]')

        # sign out, then a wrong password shows the server's message inline
        menu(page, "acct-signout")
        page.wait_for_selector('[data-act="acct-signin"]')
        page.click('[data-act="acct-signin"]')
        check(page.get_attribute("#a-pass", "autocomplete") == "current-password", "current-password autocomplete when signing in")
        check(page.get_attribute("#a-user", "autocomplete") == "username", "username autocomplete")
        page.fill("#a-user", user)
        page.fill("#a-pass", "not-the-password")
        page.click('dialog#dlg button[type="submit"]')
        page.wait_for_selector("#a-err:not(:empty)")
        check("Wrong username or password." in page.inner_text("#a-err"), f"server message inline: {page.inner_text('#a-err')!r}")
        check(page.input_value("#a-pass") == "", "password field cleared after the attempt")
        page.screenshot(path="/tmp/ui-account-signin-desktop.png")
        page.fill("#a-pass", PASSWORD)
        page.click('dialog#dlg button[type="submit"]')
        page.wait_for_selector(".acct-user")

        # 390 px: header, menu and the form dialog stay inside the viewport
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(300)
        page.screenshot(path="/tmp/ui-account-390-header.png")
        check(page.evaluate("document.documentElement.scrollWidth") <= 390, "no horizontal overflow at 390 px")
        page.click('[data-act="acct-menu"]')
        page.screenshot(path="/tmp/ui-account-390-menu.png")
        page.keyboard.press("Escape")
        page.click('#left [data-act="form-new"]')
        page.wait_for_selector("dialog#dlg[open] #f-p")
        page.click('dialog#dlg button[type="submit"]')
        page.wait_for_timeout(300)
        sw = page.evaluate("document.documentElement.scrollWidth")
        check(sw <= 390, f"form dialog fits at 390 px (scrollWidth {sw})")
        page.screenshot(path="/tmp/ui-account-390-form.png")
        page.evaluate("document.querySelector('dialog#dlg').scrollTop = 10000")
        page.screenshot(path="/tmp/ui-account-390-form-bottom.png")
        check(errors == [], f"page errors: {errors}")


def demo_run():
    with workspace(port=8162, env={"GRIDFORM_DEMO": "1"}) as (page, errors):
        idle(page)
        page.wait_for_timeout(500)
        check(page.locator('[data-act^="acct-"]').count() == 0, "no account controls in demo mode")
        check(page.is_hidden("#account"), "account container hidden in demo mode")
        to_training_street(page)
        add_request(page, 11, "house_4")
        check(rows(page) == 9, "request form works in demo mode")
        page.screenshot(path="/tmp/ui-account-demo.png")
        check(errors == [], f"page errors: {errors}")


if __name__ == "__main__":
    accounts_run()
    demo_run()
    print("ok")
