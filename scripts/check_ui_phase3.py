"""Saved-plan capacity and simultaneous research through the normal Capacity view."""
from pathlib import Path
from tempfile import TemporaryDirectory
from browser import workspace
from check_ui_phase1 import sign_in
from gridform.accounts import AccountStore


def main():
    with TemporaryDirectory() as folder:
        db = str(Path(folder) / 'studies.sqlite3')
        AccountStore(db).register('tito', '12345')
        with workspace(port=8179, env={'GRIDFORM_DB': db}) as (page, errors):
            page.set_default_timeout(300_000)
            sign_in(page)
            page.click('[data-act=pj-new]')
            page.fill('#pj-name', 'Saved-plan capacity')
            page.check('[name=net][value=five_house_v1]', force=True)
            page.click('[data-form=pj-new] button[type=submit]')
            page.wait_for_selector('#pj-ver')
            page.click('[data-act=pj-view][data-v=capacity]')
            page.select_option('#capacity-home', 'house_1')
            calls = []
            page.on('request', lambda r: calls.append(r.url) if '/capacity?' in r.url else None)
            page.click('[data-act=project-capacity]')
            page.wait_for_selector('[data-project-capacity]')
            assert calls and 'version=0&step=0&bus_id=house_1' in calls[-1], calls
            assert 'Selected saved version and step' in page.inner_text('#right')
            page.fill('[data-form=project-research] [name=homes]', 'house_1,house_2')
            page.fill('[data-form=project-research] [name=powers]', '0,5')
            page.click('[data-form=project-research] button')
            page.wait_for_selector('#right table tbody tr')
            assert page.locator('#right table tbody tr').count() == 2
            page.select_option('#capacity-home', 'house_2')
            assert page.locator('[data-project-capacity]').count() == 0
            page.click('[data-act=research-history]')
            page.wait_for_selector('[data-act=research-open]')
            assert page.locator('[data-act=research-open]').count() >= 2
            page.locator('[data-act=research-open]').first.click()
            page.wait_for_selector('#right table tbody tr')
            assert not errors, errors
    print('Passed saved-version capacity, simultaneous research and capacity input invalidation.')


if __name__ == '__main__':
    main()
