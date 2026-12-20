"""Contrôle hors ligne des résultats fournis. Python 3.10+, sans dépendance."""
import csv
import json
from collections import Counter,defaultdict
from pathlib import Path

root=Path(__file__).resolve().parents[1]/'livrables'
def table(name):
    with (root/name).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))
def read(name):
    return json.loads((root/name).read_text(encoding='utf-8'))

def main():
    events=read('duel.json')
    assert len(events)==len(set(e['event_id'] for e in events))==160
    board={}
    windows=defaultdict(Counter)
    for e in events:
        xy=e['x'],e['y']
        prev=board.get(xy)
        assert prev==e['previous_team']
        outcome='first_claim' if prev is None else 'same_team' if prev==e['team'] else 'capture'
        assert e['outcome']==outcome
        board[xy]=e['team']
        for i in range(1,7):
            w=windows[(e['ts']//5000+i)*5000,xy[0]//10,xy[1]//10]
            w['actions']+=1
            w['captures']+=int(outcome=='capture')
    assert Counter(board.values())=={'blue':80,'red':10}
    spark=table('fenetres.csv')
    assert len(windows)==len(spark)
    for row in spark:
        key=tuple(int(row[k]) for k in ('window_end','zx','zy'))
        values=windows.pop(key)
        assert all(int(row[k])==values[k] for k in ('actions','captures'))
    assert not windows
    print('Duel : 160 événements, 90 cases, toutes les fenêtres concordent.')
    cases=table('evaluation.csv')
    assert len(cases)==10 and sum(int(r['actions']) for r in cases)==615
    for r in cases:
        a,b=int(r['actions']),int(r['captures'])
        assert (a>=40)==bool(int(r['alerte_A']))
        assert (a>=40 and b*2>=a)==bool(int(r['alerte_B']))
    for code,ref in [('A',(4,4,1)),('B',(3,1,2))]:
        counts=Counter((int(r['duel_attendu']),int(r['alerte_'+code])) for r in cases)
        assert (counts[1,1],counts[0,1],counts[1,0])==ref
    print('Évaluation : décisions et matrices de confusion vérifiées.')
    charge=table('charge.csv')
    assert len(charge)==3
    for row in charge:
        assert row['coups_emis']==row['coups_arbitres']==row['coups_spark']
        assert int(row['coups_emis'])==int(row['cible_coups_s'])*int(row['duree_cible_s'])
    r=read('reprise.json')
    assert r['coups_spark_apres_reprise']==r['coups_pendant_pause']==300
    audit=table('audit.csv')
    assert audit and all(row['ecarts']=='0' and row['coups_journal']==row['coups_spark'] for row in audit)
    print('Charge, reprise et contrôle SQL validés sur',len(audit),'manches du banc d’essai.')
if __name__=='__main__': main()
