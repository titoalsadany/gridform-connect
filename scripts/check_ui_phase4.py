"""Real browser acceptance of the changed Phase 4 UI and downloads."""
from io import BytesIO
import json
from pathlib import Path
import secrets
from zipfile import ZipFile

from browser import workspace

ROOT = Path(__file__).resolve().parents[1]


def run():
    with workspace(port=8200, env={'GRIDFORM_DEMO':'0', 'GRIDFORM_SECURE_COOKIES':'0'}) as (page, errors):
        # Create a disposable account through the API; this check targets export UI.
        response = page.context.request.post('http://127.0.0.1:8200/api/auth/register',
            data={'username':'phase4_' + secrets.token_hex(4), 'password':'correct-horse-battery'})
        assert response.status == 201, response.text()
        page.reload()
        page.screenshot(path='/tmp/gridform-phase4-app-initial.png')
        print('App initial:', page.locator('#account').count(), flush=True)
        page.wait_for_selector('.acct-user')
        page.click('#pj-nav')
        page.click('[data-act="pj-new"]')
        page.fill('#pj-name', 'Native export browser test')
        page.check('input[name="net"][value="simbench_urban6_v1"]', force=True)
        page.click('form[data-form="pj-new"] button[type="submit"]')
        page.wait_for_selector('#pjbar .pj-save.ok', timeout=120000)
        page.wait_for_function("!document.body.classList.contains('busy')", timeout=120000)
        for include in (True, False):
            page.click('[data-act="pj-dl-menu"]')
            option = page.locator('#pj-native-diagram')
            assert option.is_checked()
            if not include:
                option.uncheck()
            with page.expect_download(timeout=120000) as download:
                page.click('[data-act="pj-dl"][data-v="powerfactory"]')
            data = Path(download.value.path()).read_bytes()
            with ZipFile(BytesIO(data)) as archive:
                study = json.loads(archive.read('study.json'))
                assert study['version'] == 0 and study['step'] == 0
                case = study['cases'][0]['file']
                assert (b'$$IntGrfnet' in archive.read(case)) == include
                assert json.loads(archive.read(case.replace('.dgs', '.manifest.json')))['graphics']['included'] == include
        page.click('#langsw [data-lang="de"]')
        page.click('[data-act="pj-dl-menu"]')
        assert 'Natives einpoliges Schaltbild einschließen' in page.inner_text('#pj-dl-menu')
        assert not page.locator('#pj-native-diagram').is_checked()
        page.screenshot(path='/tmp/gridform-phase4-export-de.png')
        for name in ('project-overview.html', 'research-evidence.html'):
            page.goto('http://127.0.0.1:8200/' + name)
            assert page.locator('h1').count() == 1
            for width in (390, 1440):
                page.set_viewport_size({'width':width, 'height':900})
                assert page.evaluate('document.documentElement.scrollWidth') <= width
            page.screenshot(path='/tmp/gridform-phase4-' + name + '.png', full_page=True)
        assert not errors, errors
        print('PASS: API-created account/project UI, native default, electrical-only fallback, selected version/step, German option, both research pages, responsive layout; no page errors')


if __name__ == '__main__':
    run()
