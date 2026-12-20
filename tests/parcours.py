"""Test navigateur facultatif. Ouvre une nouvelle manche à partir du simulateur."""
import os
from playwright.sync_api import sync_playwright,expect
host=os.getenv('PIXEL_URL','http://127.0.0.1:8765')
with sync_playwright() as pw:
    b=pw.chromium.launch()
    p=b.new_page(viewport={'width':1440,'height':900})
    errors=[]
    p.on('pageerror',lambda e:errors.append(str(e)))
    p.goto(host+'/#analyse')
    p.get_by_text('En ligne',exact=True).wait_for()
    p.get_by_role('button',name='Dessin & duel').click()
    p.get_by_text('Confirmer le lancement').click()
    expect(p.locator('.num').first).to_have_text('160',timeout=90000)
    expect(p.locator('.num').last).to_have_text('1')
    expect(p.locator('.zone').first).to_contain_text('2 zone')
    expect(p.locator('.zone').nth(1)).to_contain_text('1 zone')
    p.get_by_role('button',name='Conflits',exact=True).click()
    expect(p.locator('.heat button').nth(27)).to_have_text('87,5%')
    with p.expect_download() as dl:
        p.get_by_text('Exporter le CSV').click()
    assert '87.50' in dl.value.path().read_text()
    p.locator('nav a[href="#replays"]').click()
    p.get_by_role('button',name='Lire',exact=True).click()
    expect(p.get_by_text('160 / 160 coups',exact=True)).to_be_visible(timeout=15000)
    expect(p.locator('.rank').first.locator('span')).to_have_text('80')
    expect(p.locator('.rank').nth(1).locator('span')).to_have_text('10')
    expect(p.locator('.free b')).to_have_text('9 910 / 10 000')
    expect(p.locator('svg[role="img"] polyline')).to_have_count(4)
    with p.expect_download() as dl:
        p.get_by_text('Journal JSON').click()
    import json
    assert len(json.loads(dl.value.path().read_text()))==160
    for w,h in [(390,840),(1280,720),(1536,960)]:
        p.set_viewport_size({'width':w,'height':h})
        for item in p.locator('nav a').all():
            item.click()
            p.wait_for_timeout(250)
            assert p.evaluate('document.documentElement.scrollWidth<=innerWidth'), (item.inner_text(),w)
    assert not errors,errors
    b.close()
    print('OK · scénario témoin, comparaison A/B, CSV, replay, JSON, courbes, 3 tailles et 5 onglets.')
