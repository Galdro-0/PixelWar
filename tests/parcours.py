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
    previous=p.locator('.round .mono').inner_text()
    p.get_by_role('button',name='Dessin & duel').click()
    p.get_by_text('Confirmer le lancement').click()
    # La manche précédente peut aussi compter exactement 160 coups.
    expect(p.locator('.round .mono')).not_to_have_text(previous)
    expect(p.locator('.num').first).to_have_text('160',timeout=90000)
    expect(p.locator('.num').last).to_have_text('1')
    # Trois détecteurs : A signale le dessin et le duel, B et C seulement le duel.
    for i,count in enumerate(('2','1','1')):
        expect(p.locator('.method strong').nth(i)).to_have_text(count)
    expect(p.locator('.tl').first).to_contain_text('30 reprises réciproques',timeout=20000)
    p.locator('.tl').first.click()
    expect(p.locator('.heat button').nth(27)).to_have_attribute('aria-pressed','true')
    expect(p.locator('.toolbar .active')).to_have_text('Duels')
    p.get_by_role('button',name='Conflits',exact=True).click()
    expect(p.locator('.heat button').nth(27)).to_have_text('87,5%')
    with p.expect_download() as dl:
        p.get_by_text('Exporter le CSV').click()
    assert '87.50' in dl.value.path().read_text()
    p.locator('nav a[href="#banc"]').click()
    expect(p.locator('#bench-f1')).to_have_text('0,959')
    p.locator('#bench-threshold').press('Home')
    expect(p.locator('#bench-f1')).to_have_text('0,889')
    expect(p.locator('[data-count="fp"]')).to_contain_text('99')
    p.locator('#bench-reset').click()
    p.locator('#bench-family').select_option('conquete')
    expect(p.locator('[data-count="fp"]')).to_contain_text('4')
    p.locator('#bench-family').select_option('all')
    p.locator('[data-split="stress"]').click()
    expect(p.locator('#bench-f1')).to_have_text('0,879')
    with p.expect_download() as dl:
        p.locator('#bench-download').click()
    assert len(dl.value.path().read_text(encoding='utf-8').splitlines())==3601
    p.locator('nav a[href="#replays"]').click()
    expect(p.locator('.insights table tbody tr').first.locator('td').first).to_have_text('160')
    if p.locator('.insights select').count():
        p.locator('.insights select').select_option(index=1)
        expect(p.locator('.insights table thead th')).to_have_count(3)
    p.get_by_role('button',name='Reprise suivante').click()
    expect(p.locator('.shortcuts button').first).to_be_enabled()
    p.get_by_role('button',name='Début',exact=True).click()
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
    for w,h in [(320,680),(390,840),(1280,720),(1536,960)]:
        p.set_viewport_size({'width':w,'height':h})
        for item in p.locator('nav a').all():
            item.click()
            p.wait_for_timeout(250)
            assert p.evaluate('document.documentElement.scrollWidth<=innerWidth'), (item.inner_text(),w)
    assert not errors,errors
    b.close()
    print('OK · scénario témoin, A/B/C, chronologie, banc, CSV, comparaison, replay, JSON, courbes, 4 tailles et 6 onglets.')
