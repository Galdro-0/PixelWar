"""Expérience locale. Crée une manche, interrompt uniquement Spark et vérifie le rattrapage."""
import json
import subprocess
import time
from pathlib import Path
from charge import request

host='http://127.0.0.1:8765'
def state():
    return request(host,'state')

def compose(*args):
    subprocess.run(['docker','compose',*args],check=True)

def check(condition,limit):
    start=time.monotonic()
    while time.monotonic()-start<limit:
        current=state()
        if condition(current):
            return current
        time.sleep(.4)
    raise AssertionError('Délai dépassé. Consulter docker compose logs spark')

if __name__=='__main__':
    assert all(state()[k] for k in ['spark','kafka'])
    initial=request(host,'new',{'duration':300})
    key=initial['match_id']
    compose('stop','spark')
    try:
        request(host,'sim',{'scenario':'load','seconds':15,'rate':20,'seed':48})
        during=check(lambda s:s['actions']==300,28)
        assert not during['zones'] and during['match_id']==key
        print('300 coups arbitrés pendant la pause, aucun agrégat.',flush=True)
    finally:
        t=time.monotonic()
        compose('start','spark')
    final=check(lambda s:sum(z['actions'] for z in s['zones'])==300,150)
    elapsed=round(time.monotonic()-t,1)
    assert sum(z['captures'] for z in final['zones'])==during['captures']
    assert len(request(host,'replay?match_id='+key))==300
    result={'match_id':key,'coups_pendant_pause':300,'coups_spark_apres_reprise':300,
            'reprises':during['captures'],'relance_et_rattrapage_secondes':elapsed,
            'fin_fenetre_ms':final['window_end']}
    print(result)
    (Path(__file__).resolve().parents[1]/'livrables'/'reprise.json').write_text(
        json.dumps(result,indent=2),encoding='utf-8')
