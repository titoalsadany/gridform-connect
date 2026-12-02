"""Exercise a city connection, restart the server, undo and restore using one temporary database.
Run with Playwright, Chromium and the project installed. Set CHROMIUM_BIN for a system Chromium.
"""
from pathlib import Path
from tempfile import TemporaryDirectory

from browser import workspace
from gridform.accounts import AccountStore


def sign_in(page):
    page.locator('[data-act="acct-signin"]:visible').first.click()
    page.fill('#a-user', 'tito')
    page.fill('#a-pass', '12345')
    page.locator('[data-form="auth"] button[type=submit]').click()


def state(page):
    return page.evaluate("""async () => {
      const id = localStorage.getItem('gridform.project');
      return (await fetch('/api/grid-projects/' + id)).json();
    }""")


def main():
    with TemporaryDirectory() as folder:
        db = str(Path(folder) / 'studies.sqlite3')
        AccountStore(db).register('tito', '12345')
        env = {'GRIDFORM_DB': db}
        with workspace(port=8176, env=env) as (page, errors):
            # Exercise the offline map path even on machines that have a working GPU.
            page.route('**/vendor/three.module.js', lambda route: route.abort())
            page.set_default_timeout(120_000)
            sign_in(page)
            page.click('[data-act="pj-new"]')
            page.fill('#pj-name', 'City connection study')
            page.check('[name=net][value=simbench_urban6_v1]', force=True)
            page.click('[data-form=pj-new] button[type=submit]')
            page.wait_for_selector('#right .verdict.ok')
            page.click('.pj-map [data-bus=home_24]')
            page.click('[data-act=pj-home-request]')
            assert page.input_value('#pj-one-home') == '24'
            page.fill('#pj-one-kw', '11')
            page.click('[data-form=pj-one] button[type=submit]')
            page.wait_for_selector('[data-pj-verdict].ok')
            saved = state(page)
            assert saved['state']['requests'][0]['bus_id'] == 'home_24'
            assert saved['state']['requests'][0]['p_kw'] == 11
            assert not errors, errors
        with workspace(port=8176, env=env) as (page, errors):
            page.set_default_timeout(120_000)
            sign_in(page)
            page.locator('[data-act=pj-open]').first.click()
            page.wait_for_selector('#pj-ver')
            assert state(page)['project']['id'] == saved['project']['id']
            page.click('#pjbar h1')
            page.keyboard.press('Control+z')
            page.wait_for_function("document.querySelector('#pj-ver')?.value === '2'")
            assert state(page)['state']['requests'] == []
            page.select_option('#pj-ver', '1')
            page.click('[data-act=pj-restore]')
            page.wait_for_function("document.querySelector('#pj-ver')?.value === '3'")
            restored = state(page)
            assert restored['state'] == saved['state']
            assert len(restored['versions']) == 4
            assert not errors, errors
    print('Passed city project, map selection, 11 kW joint check, restart, undo and restore.')


if __name__ == '__main__':
    main()
