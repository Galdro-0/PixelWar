"""Capture les parcours réels dans Chromium. Réserver les manches pendant la prise."""
import json, time, sys
from pathlib import Path
from urllib.request import urlopen, Request
from playwright.sync_api import sync_playwright

base='http://127.0.0.1:8765'
root=Path('.work/shots')
root.mkdir(exist_ok=True,parents=True)
def req(path,body=None):
    return json.load(urlopen(Request(base+'/api/'+path,headers={'Content-Type':'application/json'},data=None if body is None else json.dumps(body).encode()),timeout=15))

def wait(fn,sec=35):
    start=time.time()
    while time.time()-start<sec:
        state=req('state')
        if fn(state): return state
        time.sleep(.25)
    raise RuntimeError(str({k:v for k,v in state.items() if k not in ('board','recent')}))

def screen(p,name):
    p.screenshot(path=root/(name+'.jpg'),quality=95)
def clip(p,name,duration):
    start=time.time()
    i=0
    while time.time()-start<duration:
        p.screenshot(path=root/f'{name}-{i:04}.jpg',quality=91)
        i+=1
        time.sleep(max(0,start+i/5-time.time()))
    print(name,i,flush=True)
def tab(p,path):
    p.locator('nav [href="#'+path+'"]').click()
    p.wait_for_timeout(420)

def run(p):
    b=p.chromium.launch()
    errors=[]
    def page():
        q=b.new_page(viewport={'width':1320,'height':950},locale='fr-FR',timezone_id='Africa/Casablanca')
        q.on('pageerror',lambda e:errors.append(str(e)))
        q.goto(base)
        q.get_by_text('En ligne').wait_for()
        q.wait_for_timeout(500)
        return q
    if sys.argv[1]=='jeu':
        req('new',{'duration':300})
        a=page()
        screen(a,'accueil')
        c=page()
        for pg,n in [(a,'Milo'),(c,'Inès')]:
            pg.locator('.pseudo input').fill(n)
            pg.locator('.pseudo input').blur()
        c.get_by_role('button',name='Crimson').click()
        for i,q in enumerate([a,a,c]):
            rect=q.locator('canvas').first.bounding_box()
            q.mouse.click(rect['x']+rect['width']*.505,rect['y']+rect['height']*.505)
            q.mouse.move(22,84)
            s=wait(lambda st:st['actions']==i+1)
            q.wait_for_timeout(850)
            screen(q,'coup'+str(i+1))
            assert s['captures']==int(i==2)
        assert 'Reprise' in a.locator('.feed').first.inner_text()
        tab(c,'systeme')
        screen(c,'event')
        tab(a,'simulation')
        screen(a,'sim')
        a.get_by_role('spinbutton').nth(0).fill('400')
        a.get_by_role('spinbutton').nth(1).fill('28')
        a.get_by_text('Démarrer le scénario').click()
        a.get_by_text('Confirmer le lancement').click()
        clip(a,'battle',25)
        screen(a,'guerre')
        wait(lambda s: s['scenario']==None and s['actions']==11200)
        tab(a,'replays')
        a.get_by_text('Lire',exact=True).click()
        clip(a,'replay',6.5)
        screen(a,'relecture')
        a.set_viewport_size({'width':390,'height':844})
        for t in ['arena','analyse','simulation','replays','systeme']:
            tab(a,t)
            assert a.evaluate("document.documentElement.scrollWidth<=innerWidth"), t
        print('Multijoueur, simulateur, replay et vue mobile testés.',flush=True)
    elif sys.argv[1]=='v4':
        a=page()
        for name,path,scrolls in [('previsions','previsions',['noeuds']),('bigdata','bigdata',['modeles','passage']),('banc','banc',[])]:
            tab(a,path)
            a.wait_for_timeout(2600)
            screen(a,name)
            for extra in scrolls:
                a.mouse.wheel(0,780)
                a.wait_for_timeout(1100)
                screen(a,extra)
        print('Prévisions, Big Data et banc d’essai capturés.',flush=True)
    elif sys.argv[1]=='methodeC':
        a=page()
        assert req('health')['spark']
        tab(a,'simulation')
        a.locator('.option').nth(2).click()
        a.get_by_text('Démarrer le scénario').click()
        a.get_by_text('Confirmer le lancement').click()
        s=wait(lambda s:sum(z['actions'] for z in s['zones'])==160,90)
        a.wait_for_timeout(3200)
        tab(a,'analyse')
        for name,mode,cell in [('carteB','Conflits',22),('carteC','Duels',22)]:
            a.get_by_role('button',name=mode,exact=True).click()
            a.wait_for_timeout(700)
            a.locator('.heat button').nth(cell).hover()
            a.wait_for_timeout(600)
            screen(a,name)
        print('Conquête & duel capturée',s['match_id'],flush=True)
    elif sys.argv[1]=='prevision':
        a=page()
        assert req('health')['spark']
        for essai in range(int(sys.argv[2]) if len(sys.argv)>2 else 3):
            tab(a,'simulation')
            a.locator('.option').nth(0).click()
            a.get_by_role('spinbutton').nth(0).fill('250')
            a.get_by_role('spinbutton').nth(1).fill('55')
            a.get_by_text('Démarrer le scénario').click()
            a.get_by_text('Confirmer le lancement').click()
            # Le lancement d'un scénario renvoie vers l'Arène : attendre cette redirection.
            a.wait_for_timeout(6000)
            tab(a,'previsions')
            a.wait_for_timeout(9000)
            assert 'Prévisions' in a.locator('h1,h2').first.inner_text(),a.locator('h1,h2').first.inner_text()
            print('manche',essai+1,flush=True)
            if essai==(int(sys.argv[2]) if len(sys.argv)>2 else 3)-1:
                clip(a,'prevoir',26)
                screen(a,'previsions')
                a.mouse.wheel(0,780)
                a.wait_for_timeout(1100)
                screen(a,'noeuds')
            wait(lambda s:s['scenario']==None,90)
            a.wait_for_timeout(2500)
        print('Prévisions en direct capturées.',flush=True)
    else:
        a=page()
        assert req('health')['spark']
        tab(a,'simulation')
        a.locator('.option').nth(1).click()
        screen(a,'choix')
        a.get_by_text('Démarrer le scénario').click()
        a.get_by_text('Confirmer le lancement').click()
        clip(a,'duel',24)
        s=wait(lambda s:sum(z['actions'] for z in s['zones'])==160,80)
        assert sorted((z['actions'],z['captures']) for z in s['zones'])==[(80,0),(80,70)]
        a.wait_for_timeout(2400)
        a.get_by_role('button',name='Activité',exact=True).click()
        a.locator('.heat button').nth(22).hover()
        screen(a,'volume')
        a.get_by_role('button',name='Conflits',exact=True).click()
        a.locator('.heat button').nth(27).hover()
        screen(a,'conflit')
        tab(a,'systeme')
        screen(a,'systeme')
        mid=s['match_id']
        Path('livrables/duel.json').write_text(json.dumps(req('replay?match_id='+mid),indent=2),encoding='utf-8')
        Path('livrables/fenetres.csv').write_bytes(urlopen(base+'/api/export.csv?match_id='+mid).read())
        print('Duel validé',mid)
    b.close()
    assert not errors,errors
with sync_playwright() as p: run(p)
