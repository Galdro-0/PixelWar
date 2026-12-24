"""Composer le rapport à partir des captures et des résultats expérimentaux."""
import csv
import json
from pathlib import Path
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph

ROOT = Path(__file__).resolve().parents[1]
OUT, SHOTS = ROOT / 'livrables', ROOT / 'docs'
OUT.mkdir(exist_ok=True)
TARGET = OUT / 'Rapport-PixelWar.pdf'
W, H = A4
M, B = 42, W - 84
ink, paper, green, lime, blue, muted, white, line, peach = map(HexColor, (
    '#192426', '#F8F8F1', '#19623E', '#B8F983', '#245BC2', '#48595C',
    '#FFFFFF', '#CCD4CD', '#FCE9D9'))
mint = HexColor('#E2F4D6')
# Open Sans (paquet fonts-open-sans) a presque la chasse de Segoe UI : la mise en
# page reste la même sous Linux. DejaVu, plus large, fait déborder certains blocs.
for key, win, opened, linux, fallback in zip(
    ('Text', 'Strong', 'Mono'), ('segoeui','segoeuib','consola'),
    ('OpenSans-Regular','OpenSans-Bold','absent'),
    ('DejaVuSans','DejaVuSans-Bold','DejaVuSansMono'),
    ('Vera', 'VeraBd', 'Vera')):
    path = next((p for p in [Path('C:/Windows/Fonts') / (win+'.ttf'),
                 Path('/usr/share/fonts/truetype/open-sans') / (opened+'.ttf'),
                 Path('/usr/share/fonts/truetype/dejavu') / (linux+'.ttf')] if p.exists()), fallback+'.ttf')
    fm.registerFont(TTFont(key,str(path)))
fm.registerFontFamily('Text', normal='Text', bold='Strong')


def read(name):
    f = OUT / (name+'.csv')
    if not f.exists():
        return []
    with f.open(encoding='utf-8-sig', newline='') as h:
        return list(csv.DictReader(h))


cases, charge, trap = read('evaluation'), read('charge'), read('conquete')
bench_path = OUT / 'benchmark.json'
bench = json.loads(bench_path.read_text(encoding='utf8')) if bench_path.is_file() else None
PAGES = 17
lab, adapt, direct = (json.loads((OUT / (name+'.json')).read_text(encoding='utf8'))
                     for name in ('federation', 'adaptation', 'federation-direct'))
lac, mllib, echelle, duo = (json.loads((OUT / (name+'.json')).read_text(encoding='utf8'))
                            for name in ('lac-jeu', 'mllib-jeu', 'passage', 'comparaison-direct'))


def median(values):
    v = sorted(values)
    n = len(v)
    return (v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2) if n else 0


levels = []
for goal in sorted({int(r['cible_coups_s']) for r in charge}):
    runs = [r for r in charge if int(r['cible_coups_s']) == goal]
    get = lambda k: [float(r[k]) for r in runs if r.get(k) not in (None, '')]
    levels.append({
        'cible': goal, 'n': len(runs), 'debit': median(get('debit_arbitre_coups_s')),
        'p50': median(get('latence_arbitrage_p50_ms')), 'p95': median(get('latence_arbitrage_p95_ms')),
        'p99': median(get('latence_arbitrage_p99_ms')), 'pub95': median(get('latence_publication_p95_ms')),
        'p95_lo': min(get('latence_arbitrage_p95_ms') or [0]), 'p95_hi': max(get('latence_arbitrage_p95_ms') or [0]),
        'coups': sum(int(r['coups_arbitres']) for r in runs),
        'spark': all(r.get('coups_spark') == r['coups_emis'] for r in runs),
        'retard': max(get('retard_analyse_max_ms') or [0]),
    })
recovery_path = OUT / 'reprise.json'
recovery = json.loads(recovery_path.read_text(encoding='utf8')) if recovery_path.is_file() else None
spark_ok = bool(charge) and all(r.get('coups_spark') for r in charge)
c = Canvas(str(TARGET), pagesize=A4, pageCompression=1)
c.setTitle('PixelWar | Détecter les conflits territoriaux en temps réel')
c.setAuthor('PixelWar · Projet Big Data')
c.setSubject('TP 8 · Apache Kafka et Spark Structured Streaming')


def rect(x,y,w,h,color):
    c.setFillColor(color)
    c.rect(x, H-y-h, w, h, stroke=0, fill=1)


def label(x,y,s,size=10,color=ink,font='Text',anchor='left',width=None):
    s=str(s)
    if width:
        size = min(size, size * width / max(1, fm.stringWidth(s,font,size)))
    c.setFillColor(color)
    c.setFont(font,size)
    {'right':c.drawRightString, 'center':c.drawCentredString,
     'left':c.drawString}[anchor](x,H-y-size,s)


def p(y,s,x=M,w=B,size=11,color=ink,limit=None):
    t=Paragraph(s,ParagraphStyle('corps',fontName='Text',textColor=color,fontSize=size,
                                 leading=size*1.42,splitLongWords=False))
    _,h=t.wrap(w,H)
    if y+h>(limit or H-62)+0.5:
        print('Vérifier p.',c.getPageNumber(), round(y+h), 'limite',limit,s[:40])
    t.drawOn(c,x,H-y-h)
    return y+h


def logo(x,y,color):
    for j,row in enumerate(('1100011','1110111','1011101','1001001','1111111','0011100','0011100')):
        for i,ch in enumerate(row):
            if ch=='1':
                rect(x+i*2.5,y+j*2.5,2.52,2.52,color)


def page(kind,title,lead):
    idx=c.getPageNumber()
    c.bookmarkPage(str(idx))
    c.addOutlineEntry(title,str(idx))
    rect(0,0,W,H,paper)
    logo(M,26,ink)
    label(M+25,25,'PIXELWAR',12,ink,'Strong')
    label(W-M,28,'BIG DATA   /   TP 08     +     RAPPORT DE PROJET',9,muted,'Mono','right')
    rect(M,54,B,1,ink)
    label(M,73,kind.upper(),10,green,'Mono')
    label(M,91,title,25,ink,'Strong',width=B)
    p(138,lead,size=12,color=muted,limit=195)
    rect(M,791,B,0.7,line)
    label(M,802,'PIXELWAR    /    TRAITEMENT DE FLUX',9,muted,'Mono')
    label(W-M,801,f'{idx:02d}    /    {PAGES:02d}',10,ink,'Mono','right')


def section(y,title,body,x=M,w=B,end=None,size=11):
    label(x,y,title,14,ink,'Strong',width=w)
    return p(y+24,body,x,w,size=size,limit=end)


def shot(name,y,h,caption):
    path = SHOTS/(name+'.jpg')
    if not path.is_file():
        return False
    img=ImageReader(str(path))
    iw,ih=img.getSize()
    w=min(B-2,h*iw/ih)
    h=w*ih/iw
    x=(W-w)/2
    rect(x-1,y-1,w+2,h+2,ink)
    c.drawImage(img,x,H-y-h,w,h)
    if caption:
        label(M,y+h+7,caption,9,muted,'Text',width=B)
    return True


def table(y,columns,rows,widths,step=26,emphasis=None):
    norm = B/sum(widths)
    for idx,row in enumerate([columns]+rows):
        x=M
        rect(x,y,B,step,ink if idx==0 else (white if idx%2 else HexColor('#EAF0EC')))
        for j,(value,unit) in enumerate(zip(row,widths)):
            w=unit*norm
            err = idx>0 and emphasis is not None and emphasis(idx-1,j)
            if err:
                rect(x,y,w,step,peach)
            label(x+(8 if not j else w-8),y+(step-11)/2-1,value,9.8,
                  white if not idx else (HexColor('#91390D') if err else ink),
                  'Strong' if not idx or not j or err else 'Text',
                  'left' if not j else 'right',w-16)
            x+=w
        y+=step
    rect(M,y,B,.7,line)
    return y


def note(y,title,body,h=79):
    rect(M,y,B,h,mint)
    rect(M,y,3,h,green)
    label(M+14,y+10,title,11,green,'Strong')
    p(y+29,body,M+14,B-28,10.6,ink,y+h-6)


def fmt(v,n=1):
    return f'{float(v):,.{n}f}'.replace(',',' ').replace('.',',')


# 1 · Couverture
c.bookmarkPage('1')
c.addOutlineEntry('PixelWar','1')
rect(0,0,W,H,ink)
logo(M,36,lime)
label(M+27,36,'BIG DATA    /    TRAVAUX PRATIQUES    08',11,lime,'Mono')
label(W-M,36,'PROJET   2 / 2',11,white,'Mono','right')
rect(M,68,B,1,muted)
label(M-3,77,'PixelWar',58,white,'Strong')
label(M,166,'Détecter les conflits territoriaux en temps réel',21,lime,'Strong',width=B)
label(M,205,'Kafka   +   Spark Structured Streaming   +   Apprentissage fédéré',12,white,'Mono')
shot('guerre',251,362,'')
label(M,631,'FIG. 01    /    CONQUÊTE SIMULÉE SUR LA FRESQUE PARTAGÉE',9,lime,'Mono')
p(668,'<b>À nombre de coups égal, comment distinguer un dessin collectif d’un duel ?</b> '
  'Le projet suit les changements de propriétaire de chaque pixel et compare trois méthodes '
  'de détection, en direct et sur 3 600 épisodes reproductibles. Quatre nœuds fédérés tentent '
  'ensuite de prévoir les duels, puis Spark MLlib apprend sur des millions de coups.',size=13,color=white)
rect(M,773,B,1,muted)
label(M,791,'RAPPORT DE PROJET',10,white,'Mono')
label(W-M,791,'APPLICATION    /    EXPÉRIENCES    /    RÉSULTATS',10,lime,'Mono','right')
c.showPage()

# 2 · Problématique et interface
page('01   /   Problème et terrain d’étude','Que mesure vraiment un clic ?',
     'Sur un tableau partagé, un pic de clics peut signaler une coopération ou une rivalité. '
     'Pour les distinguer, il faut connaître la couleur de la case avant chaque coup.')
shot('accueil',195,324,'Fig. 02   •   Début d’une manche. Le décor disparaît au premier coup. Le terrain est encore libre.')
section(559,'Les règles du jeu',
        'Quatre équipes se partagent <b>10 000 cases</b>. Chaque case occupée vaut un point. '
        'En mode <b>Défi 60 s</b>, trois adversaires jouent dans une même zone. Pour gagner, '
        'il faut y garder au moins 25 des 100 cases à la fin de la minute.',M,241,692,10.6)
section(559,'Le phénomène recherché',
        'Un duel est une succession de reprises réciproques entre adversaires. La grille est '
        'découpée en <b>100 zones</b> de dix cases de côté. Chaque zone est observée sur une '
        'même durée pour pouvoir comparer les comportements.',M+263,B-263,692,10.6)
note(702,'Contrôle de cohérence',
     'Sur une case libre, la séquence bleu, bleu, rouge doit donner trois coups, une seule reprise '
     'et un point rouge. La somme des scores et des cases libres reste égale à 10 000.')
c.showPage()

# 3 · Architecture
page('02   /   Méthodologie','Deux flux pour une même partie',
     'Le jeu doit rester réactif pendant le calcul des indicateurs. Kafka sépare la publication '
     'des demandes, leur arbitrage et la consommation des résultats par plusieurs services.')
rect(M,199,B,240,ink)
def node(x,y,w,t,d,fill=paper):
    rect(x,y,w,46,fill)
    label(x+w/2,y+7,t,11,ink,'Strong','center',w-10)
    label(x+w/2,y+25,d,8.8,muted,'Mono','center',w-10)


def arrow(x,y,x1,y1):
    c.setStrokeColor(lime)
    c.setLineWidth(1.5)
    c.line(x,H-y,x1,H-y1)
    for k in (-1,1):
        if y==y1:
            c.line(x1,H-y1,x1+(-5 if x1>x else 5),H-y1+4*k)
        else:
            c.line(x1,H-y1,x1+4*k,H-y1+5)


node(58,216,139,'Clients','React + simulateur')
node(228,216,139,'API Python','FastAPI')
node(398,216,139,'Kafka · entrée','pixel.actions',lime)
arrow(197,239,226,239)
arrow(367,239,396,239)
arrow(467,262,467,295)
node(398,297,139,'Arbitre','État + journal SQL')
node(228,297,139,'Kafka · sortie','pixel.resolved',lime)
arrow(398,320,369,320)
node(58,297,139,'Diffusion','WebSocket')
arrow(228,320,199,320)
node(228,377,139,'Spark','Fenêtres glissantes')
arrow(297,343,297,375)
node(398,377,139,'PostgreSQL','zone_metrics')
arrow(367,400,396,400)
label(63,382,'KAFKA   /   KRaft',9,lime,'Mono')
label(63,400,'3 partitions par flux',9,white)
label(M,448,'Fig. 03   •   Du coup brut aux indicateurs. La diffusion WebSocket relit le journal SQL pour actualiser la grille.',9,muted,width=B)
section(483,'Pourquoi une clé par pixel ?',
        'Chaque message utilise la clé <b>manche:x:y</b>. À nombre de partitions constant, les actions '
        'sur un même pixel rejoignent la même partition. L’arbitre les traite dans leur ordre '
        'd’écriture, sans supposer que Kafka ordonne toute la grille. Deux cases différentes '
        'peuvent ainsi progresser indépendamment [1].',end=588)
section(599,'Un journal pour reconstruire l’état',
        'Une transaction PostgreSQL enregistre les coups dans <b>moves</b> et le dernier propriétaire '
        'dans <b>pixels</b>. Le service de publication lit les résultats en attente, les transmet à Kafka '
        'et les marque comme envoyés après confirmation. La grille peut être reconstruite en '
        'relisant les coups dans l’ordre de séquence SQL.',end=696)
note(703,'Déploiement local',
     'Docker Compose réunit un courtier Kafka, PostgreSQL, une API avec un seul arbitre et '
     'un processus Spark local. Les données et points de reprise persistent dans des volumes.')
c.showPage()

# 4 · ETL
page('03   /   Construction du jeu de données','Du message à la fenêtre de temps',
     'Les clics du navigateur et les coups du simulateur alimentent le même flux. '
     'L’arbitre enrichit chaque événement avant son analyse, sans renseigner le type de scénario.')
section(196,'Collecte et nettoyage',
        'FastAPI accepte quatre couleurs et des coordonnées entières de 0 à 99. Une manche '
        'fermée ou remplacée est refusée. Le serveur horodate les coups. Spark contrôle le '
        'schéma JSON et les bornes spatiales, puis écarte les doublons de même manche, '
        'identifiant et heure de coup.',end=293)
table(303,['Champs du message enrichi','Utilité analytique'],[
    ['match_id, event_id, ts','Manche, identité du coup et heure en millisecondes UTC'],
    ['player_id, team, x, y','Pseudonyme, équipe et position sur la fresque'],
    ['previous_team, outcome','Ancien titulaire et effet du coup sur la case'],
    ['pixel_version, seq','Version locale de la case et ordre du journal SQL'],
], [180,331],26)
section(458,'Agrégation en temps événementiel',
        'Les divisions entières de x et y par dix donnent la zone. Spark Structured Streaming '
        'groupe les événements par manche, zone et fenêtre. Il compte les coups valides et les '
        'captures. Une occupation initiale ou un clic de la même équipe ne vaut aucune reprise [2].',end=549)
for i in range(3):
    y=559+24*i
    label(M,y+1,f'Fenêtre {i+1}',10,muted)
    rect(M+78+i*43,y,6*43,18,[blue,green,ink][i])
    label(M+87+i*43,y+2,f'{i*5:02} s    à    {30+i*5:02} s',9,white,'Mono')
label(M,638,'Fig. 04   •   Fenêtres de 30 secondes, décalées de 5 secondes. Deux fenêtres voisines partagent 25 secondes.',9,muted,width=B)
note(676,'Pourquoi ne pas additionner les fenêtres ?',
     'Un coup appartient à six fenêtres. Le test retient une seule fenêtre commune. Spark '
     'gère les arrivées tardives avec un décalage de 120 secondes sur le temps maximal observé. '
     'Les événements plus anciens que cette borne risquent d’être écartés [2].',99)
c.showPage()

# 5 · Expérience témoin
page('04   /   Expérience témoin','Même volume, deux comportements',
     'Le scénario « Dessin & duel » alterne pendant quinze secondes entre deux zones vierges. '
     'Les coups manuels y sont temporairement bloqués pour isoler le phénomène.')
if not shot('conflit',195,317,'Fig. 05   •   La zone (7, 2) déclenche les trois alertes. Les mesures sont disponibles dans fenetres.csv.'):
    shot('sim',195,317,'Fig. 05   •   Les scénarios du simulateur permettent de rejouer la comparaison.')
section(548,'À gauche, le dessin',
        'Dans la zone (2, 2), les Bleus occupent 80 cases distinctes. Chaque coup rencontre une '
        'case libre. Le taux de reprise est donc nul malgré une activité importante.',M,240,645,10.6)
section(548,'À droite, le duel',
        'Dans la zone (7, 2), deux équipes alternent sur les mêmes dix cases. Après le premier '
        'passage, sept passages de dix coups donnent 70 reprises sur 80, soit <b>87,5 %</b>.',
        M+263,B-263,645,10.6)
table(655,['Décision sur la fenêtre commune','Dessin','Duel'],[
    ['A   /   Au moins 40 coups','Alerte','Alerte'],
    ['B   /   Au moins 40 coups et au moins 50 % de reprises','Calme','Alerte'],
    ['C   /   Au moins 2 reprises réciproques au total dans la zone','Calme','Alerte'],
], [342,83,86],24,lambda i,j: i==0 and j==1)
p(758,'Le duel compte 40 reprises rouges et 30 bleues, soit 30 réciproques. Le volume seul produit une fausse alerte.',size=10)
c.showPage()

# 6 · Méthode C
page('05   /   Méthode C','Le sens des reprises fait la différence',
     'Une conquête et un duel peuvent produire autant de coups et de reprises. La méthode C '
     'distingue les échanges en comptant combien de fois les équipes se reprennent des cases.')
shot('conquete',195,248,'Fig. 06   •   Scénario « Conquête & duel » : B signale les deux zones, C ne retient que (7, 2), avec 30 réciproques.')
section(474,'Douze compteurs, une agrégation',
        'Pour chaque paire, Spark retient le plus petit des deux compteurs de reprises. Il additionne '
        'les six minima par zone sur 30 s. Si deux paires apportent chacune un point, le total atteint '
        '2 et C déclenche une alerte.',M,241,592,10.4)
section(474,'Le piège de la conquête',
        'En (2, 2), Azure occupe 40 cases puis Crimson les reprend une seule fois : 80 coups et '
        '50 % de reprises. B déclenche, car il ignore qui reprend à qui. C compte <b>40 et 0</b>, '
        'soit zéro reprise réciproque.',M+263,B-263,592,10.4)
full = {}
for r in trap:
    if int(r['actions']) == 80:
        full[int(r['zx']), int(r['zy'])] = r
if len(full) == 2:
    yes = lambda v: 'Alerte' if v == 'True' else 'Calme'
    zc, zd = full[2, 2], full[7, 2]
    rows = [['Coups   /   reprises',zc['actions']+'  /  '+zc['captures'],zd['actions']+'  /  '+zd['captures']],
            ['Reprises réciproques (Spark)',zc['reciprocal'],zd['reciprocal']],
            ['A   /   Volume seul',yes(zc['volume_alert']),yes(zd['volume_alert'])],
            ['B   /   Volume et taux de reprise',yes(zc['conflict_alert']),yes(zd['conflict_alert'])],
            ['C   /   Reprises réciproques',yes(zc['duel_alert']),yes(zd['duel_alert'])]]
    table(600,['Fenêtre complète, données de conquete.csv','Conquête (2, 2)','Duel (7, 2)'],rows,
          [300,105,106],22,lambda i,j: j==1 and i in (2,3))
p(741,'En orange, les fausses alertes de A et de B sur la conquête. Le contrôle <b>spark/audit.sql</b> recalcule aussi les réciproques '
  'en SQL, par auto-jointure des flux orientés : aucun écart.',size=10)
c.showPage()


def performance(method):
    tp=fp=fn=0
    for row in cases:
        is_duel,alert = int(row['duel_attendu']),int(row['alerte_'+method])
        tp += is_duel*alert
        fp += (1-is_duel)*alert
        fn += is_duel*(1-alert)
    def percent(n,d):
        return fmt(100*n/d)+' %' if d else 'n.d.'
    return [method,tp,fp,fn,percent(tp,tp+fp),percent(tp,tp+fn),percent(2*tp,2*tp+fp+fn)]


# 6 · Résultats des scénarios
page('06   /   Évaluation en direct','Dix situations, trois décisions',
     'Les étiquettes de référence sont fixées avant l’envoi. Les 615 coups traversent l’API, Kafka, '
     'l’arbitre et Spark. Le test extrait une fenêtre commune : une décision par zone et par méthode.')
if cases:
    yesno = lambda v: 'Oui' if int(v) else 'Non'
    rows=[[r['scenario'],r['actions'],r['captures'],r.get('reciproques','—'),fmt(r['taux_pct'])+' %',
           yesno(r['duel_attendu']),yesno(r['alerte_A']),yesno(r['alerte_B']),yesno(r.get('alerte_C',0))] for r in cases]
    table(195,['Scénario','Coups','Repr.','Récip.','Taux','Duel','A','B','C'],rows,
          [138,50,50,52,64,50,36,36,36],23,lambda i,j:j in (6,7,8) and rows[i][j]!=rows[i][5])
    label(M,455,f"En orange, les erreurs de décision.   •   evaluation.csv   /   {sum(int(r['actions']) for r in cases)} coups   /   graine {cases[0]['seed']}   /   manche {cases[0]['match_id']}",9,muted,width=B)
    table(484,['Règle','Vrais positifs','Faux positifs','Duels manqués','Précision','Rappel','F1'],
          [performance(m) for m in 'ABC'],[47,83,84,94,70,65,68],24)
    p(592,'La <b>précision</b> est la part de duels réels parmi les alertes. Le <b>rappel</b> est la part des '
      'duels détectés parmi les cinq duels prévus. Le score F1 est leur moyenne harmonique.',
      size=10.4,limit=641)
    section(646,'Interprétation des erreurs',
            'B élimine trois fausses alertes de A mais manque le duel mêlé à du dessin. A et B échouent '
            'sur le duel lent, sous 40 coups, et signalent la conquête à sens unique. C ne commet '
            'aucune erreur ici. Ces dix cas, construits à la main, ne mesurent pas une fréquence '
            'd’erreur : le banc d’essai de la page suivante le fait sur 3 600 épisodes.',size=10.4)
else:
    section(220,'Protocole de validation',
            'Le programme tests/evaluation.py compare les décisions du fichier exporté par '
            'l’application avec les duels attendus. Le fichier de mesures ne figure pas dans cette édition.')
c.showPage()

# 8 · Banc d'essai statistique
page('07   /   Banc d’essai statistique','Calibrer sur une partie, mesurer sur une autre',
     'La fonction Spark de production traite 3 600 épisodes générés, étiquetés avant leur génération. '
     'Les seuils sont choisis sur la calibration, puis figés pour le test et le stress.')
if bench:
    names = {'A_prereg':'A   /   cahier','B_prereg':'B   /   cahier','A_calib':'A   /   calibrée',
             'B_calib':'B   /   calibrée','C_calib':'C   /   calibrée','D_calib':'D   /   exploratoire'}
    def rule(k):
        r = bench['regles'][k]
        if r['methode'] == 'A': return f"{r['min_actions']} coups"
        if r['methode'] == 'B': return f"{r['min_actions']} coups, {round(100*r['min_rate'])} %"
        if r['methode'] == 'C': return f"{r['min_reciprocal']} réciproques"
        return f"engagement {r['min_engagement']}"
    pc = lambda v: fmt(100*v)+' %' if v is not None else 'n.d.'
    rows = []
    for k in names:
        t, x = bench['test'][k], bench['stress'][k]
        rows.append([names[k], rule(k), pc(t['precision']), pc(t['rappel']),
                     f"{fmt(t['f1'],3)}  [{fmt(t['f1_ic95'][0],3)} ; {fmt(t['f1_ic95'][1],3)}]", fmt(x['f1'],3)])
    table(195,['Méthode','Seuils','Précision','Rappel','F1 test  [IC 95 %]','F1 stress'],rows,
          [96,104,62,58,130,60],22)
    label(M,357,f"Test : {bench['cas']['test']} épisodes, dont {bench['positifs_test']} duels. Stress : bruit "
          f"λ de 6 à 15 au lieu de 0 à 6. IC : Wilson et bootstrap de 2 000 tirages. benchmark.json",8.8,muted,width=B)
    fams = [('dessin','Dessin'),('retouche','Retouche'),('voisins','Voisins'),('conquete','Conquête'),
            ('relais','Relais'),('disperse','Dispersé'),('duel','Duel'),('duel_lent','Duel lent'),
            ('duel_dessin','Duel + dessin'),('melee','Mêlée à trois'),('duel_etale','Duel de 60-120 s')]
    keys = ['A_prereg','B_prereg','B_calib','C_calib','D_calib']
    frows = [[label_, 'Oui' if bench['familles_test'][f]['duel'] else 'Non',
              *[fmt(100*bench['familles_test'][f][k],0)+' %' for k in keys]] for f, label_ in fams]
    def wrong(i,j):
        if j < 2: return False
        v = bench['familles_test'][fams[i][0]][keys[j-2]]
        return v < 0.8 if bench['familles_test'][fams[i][0]]['duel'] else v > 0.2
    table(383,['Famille   /   part des épisodes signalés','Duel','A cahier','B cahier','B calib.','C','D'],
          frows,[150,44,60,60,60,50,50],18.5,wrong)
    m = bench['mcnemar_test']['C_vs_B_calib']
    note(624,'Ce que montre le banc',
         f"Sur le test, B calibrée signale 100 % des conquêtes et des relais. C classe correctement "
         f"{m['seule_C_calib']} épisodes que B calibrée classe mal. L’inverse arrive {m['seule_B_calib']} fois "
         f"(McNemar, p &lt; 10<super>−34</super>). C détecte 72 % des mêlées cycliques. D les détecte toutes, mais signale tous les relais.",96)
    p(728,'Limite : les familles et leurs paramètres sont des hypothèses du générateur. Le banc mesure la '
      'robustesse au bruit et aux épisodes lents, pas la ressemblance avec des joueurs humains.',size=10.2)
c.showPage()

# 7 · Charge
page('08   /   Évaluation du système','Débit, latence et retard de l’analyse',
     'Après un préchauffage, chaque palier de 20 secondes est mesuré trois fois sur une nouvelle manche. '
     'Les coups sont aléatoires. PostgreSQL horodate chaque arbitrage et chaque publication.')
if levels:
    rect(M,198,B,48+29*len(levels),white)
    label(M+13,207,'Débit de l’arbitre, médiane de trois mesures',11,ink,'Strong')
    rect(M+360,213,9,9,blue)
    label(M+375,209,'Mesuré',9,muted)
    rect(M+433,211,2,13,ink)
    label(M+444,209,'Cible',9,muted)
    top=max(max(l['debit'],l['cible']) for l in levels)
    for i,l in enumerate(levels):
        y=236+i*29
        left=M+91
        label(M+13,y,f"{l['cible']} coups/s",10,muted)
        rect(left,y,320,14,line)
        rect(left,y,320*l['debit']/top,14,blue)
        rect(left+320*l['cible']/top-1,y-3,2,20,ink)
        label(M+B-15,y-1,fmt(l['debit'],1),11,ink,'Strong','right')
    y0=198+48+29*len(levels)+16
    rows=[[f"{l['cible']} / s",fmt(l['coups'],0),'Oui' if l['spark'] else 'Non',fmt(l['p50'],0),fmt(l['p95'],0),
           f"{fmt(l['p95_lo'],0)}-{fmt(l['p95_hi'],0)}",fmt(l['p99'],0),fmt(l['pub95'],0),fmt(l['retard']/1000,1)] for l in levels]
    end=table(y0,['Cible','Coups','Spark','p50','p95','p95 min-max','p99','Pub. p95','Retard s'],rows,
              [52,58,46,44,46,70,48,58,58],22)
    label(M,end+6,'Latences en ms de l’acceptation HTTP à l’arbitrage (Pub. : jusqu’à l’accusé Kafka du résultat). '
          'Retard : maximum de l’écart entre jeu et analyse.',8.6,muted,width=B)
    worst=levels[-1]
    section(end+30,'Lecture des mesures',
            f"Les {fmt(sum(l['coups'] for l in levels),0)} coups des {sum(l['n'] for l in levels)} manches ont été retrouvés par Spark. "
            f"À {worst['cible']} coups/s, limite du simulateur, l’arbitre suit encore la cible avec {fmt(worst['debit'],1)} coups/s ; "
            f"la médiane reste de {fmt(worst['p50'],0)} ms, mais le p99 atteint {fmt(worst['p99'],0)} ms. "
            'La dispersion entre répétitions montre l’intérêt de répéter chaque palier.',end=715,size=10.4)
elif charge:
    rect(M,205,B,153,white)
    label(M+13,214,'Débit de l’arbitre en coups par seconde',11,ink,'Strong')
    rect(M+360,220,9,9,blue)
    label(M+375,216,'Mesuré',9,muted)
    rect(M+433,218,2,13,ink)
    label(M+444,216,'Cible',9,muted)
    max_val=max(max(float(r['debit_arbitre_coups_s']),int(r['cible_coups_s'])) for r in charge)
    for i,r in enumerate(charge):
        y=246+i*35
        value=float(r['debit_arbitre_coups_s'])
        goal=int(r['cible_coups_s'])
        left=M+91
        label(M+13,y,f'Palier {i+1}',10,muted)
        rect(left,y,320,15,line)
        rect(left,y,320*value/max_val,15,blue)
        rect(left+320*goal/max_val-1,y-3,2,21,ink)
        label(M+B-15,y-1,fmt(value,2),11,ink,'Strong','right')
    label(M,366,'Fig. 06   •   Coups arbitrés divisés par la durée observée, du départ au premier sondage complet. Données de charge.csv.',8.8,muted,width=B)
    rows=[[r['cible_coups_s']+' / s',fmt(r['coups_emis'],0),fmt(r['coups_arbitres'],0),
           fmt(r['coups_spark'],0) if r.get('coups_spark') else '—',r['reprises'],
           r['ecart_max_observe_coups'],r.get('delai_derniere_ecriture_spark_ms') or '—'] for r in charge]
    table(398,['Cible','Émis','Arbitrés','Spark','Reprises','Écart max.','Délai Spark (ms)'],rows,
          [59,53,67,59,67,78,128],26)
    p(516,'L’écart maximal mesure la plus grande différence observée entre coups soumis et arbitrés. '
      'Le délai Spark va de l’horodatage du dernier coup à la dernière écriture des agrégats '
      'de la fenêtre choisie. Ce délai ne mesure pas la latence individuelle des clics.',size=10.6,limit=579)
    obs=charge[-1]
    total=sum(int(r['coups_arbitres']) for r in charge)
    measured=f"Sur les trois manches, le journal contient <b>{fmt(total,0)} coups arbitrés</b>. "
    measured+=(f"Les totaux de Spark concordent avec ceux du journal à chaque palier. La dernière "
               f"écriture du palier à {obs['cible_coups_s']} coups/s intervient {fmt(obs['delai_derniere_ecriture_spark_ms'],0)} ms après le dernier coup. "
               if spark_ok else 'Les mesures disponibles portent sur l’arbitrage. Les tirets indiquent que les mesures Spark ne sont pas disponibles. ')
    measured+='Ces paliers courts ne déterminent pas le débit maximal soutenable.'
    section(593,'Lecture des mesures',measured,end=693,size=10.7)
else:
    p(215,'Les résultats de tests/charge.py ne figurent pas dans cette édition.')
note(716,'Environnement de mesure (version 2)',
     'Windows 11, Intel Core i7-12650H, 15,7 Go. Docker 28 : 16 processeurs logiques, 5,8 Gio. '
     'Un courtier Kafka, un arbitre, Spark local à deux fils.',66)
c.showPage()

# 8 · Incidents
page('09   /   Retour sur la mise en œuvre','Conserver un historique cohérent',
     'Le journal PostgreSQL alimente aussi la relecture. En rejouant les coups dans l’ordre, '
     'on peut examiner l’évolution de la fresque et vérifier le classement à un instant donné.')
shot('relecture',193,150,'Fig. 07   •   Relecture à vitesse réglable à partir de la séquence SQL. La partie active reste indépendante.')
section(368,'Version 2 : quatre problèmes trouvés par les mesures',
        '<b>array_agg</b> d’une colonne <b>int[]</b> donnait un tableau à deux dimensions : la chronologie '
        'perdait les équipes rivales, ce que le test SQL a révélé. Le <b>kafka_lag</b> de Spark valait '
        'toujours zéro, car il compare la fin d’un lot à l’offset connu à sa planification ; l’API '
        'compare désormais aux derniers offsets du topic. Le navigateur gardait un ancien <b>index.html</b> '
        'après compilation : il est maintenant revalidé. Enfin, deux tests de charge ont été invalidés '
        'par des clics extérieurs, que le script détecte et refuse.',end=505,size=10.3)
section(515,'Comment éviter de compter un coup deux fois ?',
        'Une interruption après publication peut provoquer un renvoi. L’unicité du couple '
        'manche et identifiant protège le journal. Spark déduplique le flux et remplace les '
        'totaux par fenêtre en base. Le test <b>spark/test_stream.py</b> a confirmé la reprise '
        'avec doublons. Le recalcul indépendant de <b>spark/audit.sql</b> n’a révélé aucun écart.',
        end=603,size=10.6)
recovery_note = (
    f"Pendant quinze secondes de simulation sans Spark, le jeu a traité {recovery['coups_pendant_pause']} coups. "
    f"Après relance, Spark a retrouvé {recovery['coups_spark_apres_reprise']} coups, dont {recovery['reprises']} reprises. "
    f"Le démarrage et le rattrapage ont pris {fmt(recovery['relance_et_rattrapage_secondes'])} s au total [3]."
    if recovery else 'Le point de reprise persiste sur un volume dédié. Le test sur flux contrôlé '
    'a confirmé 80 coups dans chacune des deux zones après redémarrage [3].')
note(615,'Interruption du traitement Spark',recovery_note,79)
section(705,'Les limites du parallélisme',
        'Un seul courtier et un arbitre central limitent ce déploiement. Répartir les arbitres '
        'entre partitions demanderait de revoir la coordination des écritures. Une case très '
        'sollicitée resterait affectée à une seule partition pour préserver son ordre.',size=10.6)
c.showPage()

# Parcours interactif
page('10   /   Démonstration interactive','Un seuil plus bas détecte-t-il mieux les duels ?',
     'Dans le banc d’essai, le curseur permet de rejouer la décision de C sur les mêmes '
     'fenêtres synthétiques. La détection en direct conserve son seuil de deux.')
shot('banc',198,319,'Fig. 08   •   Lot de test au seuil de deux reprises réciproques par zone, toutes paires confondues.')
section(551,'1. Lire la matrice',
        'Choisir <b>Test</b> et toutes les familles. Les 1 200 épisodes comprennent 545 duels. '
        'Au seuil de deux, C en retrouve 513 et en manque 32. Parmi les 655 autres épisodes, '
        '12 déclenchent une fausse alerte.',M,241,680,10.5)
section(551,'2. Essayer le seuil de un',
        'Déplacer le curseur à <b>1</b>. Le nombre de fausses alertes passe à 99. Le score F1, '
        'qui combine précision et rappel, baisse de 0,959 à 0,889. Utiliser <b>Revenir à 2</b> '
        'pour retrouver le seuil calibré.',M+263,B-263,680,10.5)
note(691,'3. Confronter la règle à une partie',
     'Dans Analyse, lancer « Conquête et duel ». Épingler la zone (2, 2) et ouvrir le détail du '
     'score C. Les 40 reprises vont toutes dans le même sens. La zone (7, 2) totalise, elle, '
     '30 reprises réciproques. Replays permet de retrouver les coups correspondants.',89)
c.showPage()

# Apprentissage fédéré : méthode et laboratoire
teal, orange, gray = HexColor('#0E8A72'), HexColor('#D9622B'), HexColor('#8B918C')
t = lab['test']
kept = sum(n['octets_bruts_gardes'] for n in lab['noeuds'].values())
sent = sum(n['octets_echanges'] for n in lab['noeuds'].values())
page('11   /   Apprentissage fédéré','Prévoir un duel sans réunir les coups',
     'La méthode C constate un duel. Un petit réseau de neurones estime s’il va commencer dans '
     'les quinze secondes. Quatre nœuds l’entraînent, chacun avec les coups de sa seule région.')
boxes = [('pixel.resolved','coups arbitrés'),('routeur','un topic par région'),('4 nœuds','journal privé, SGD'),
         ('agrégateur','moyenne FedAvgM')]
for i,(name,text) in enumerate(boxes):
    x = M+i*(B+18)/4
    w = (B+18)/4-18
    rect(x,200,w,46,ink if i==2 else white)
    label(x+w/2,208,name,11,lime if i==2 else ink,'Strong','center',w-8)
    label(x+w/2,226,text,8.8,white if i==2 else muted,'Text','center',w-8)
    if i:
        # Flèche tracée : toutes les polices de repli n'ont pas ce caractère.
        c.setStrokeColor(green); c.setLineWidth(1.2)
        c.line(x-14,H-220,x-5,H-220)
        c.lines([(x-8.5,H-216.5,x-5,H-220),(x-8.5,H-223.5,x-5,H-220)])
label(M,254,f"Fig. 09   •   Retour au nœud par fl.rounds. Un message porte {lab['parametres']} poids de 32 bits et des comptes d’erreurs, jamais un coup.",8.8,muted,width=B)
section(276,'Une question précise',
        'À chaque fin de fenêtre, le nœud résume 30 s de coups en seize variables : volume, reprises, '
        'cases disputées, équipe dominante. L’étiquette est connue quinze secondes plus tard. Les zones '
        'déjà en duel sont exclues, car il n’y a plus rien à prévoir.',M,241,415,10.3)
section(276,'Des nœuds volontairement différents',
        'En laboratoire, un nœud voit surtout des dessins, un autre surtout des duels. La part de '
        f"duels à venir va de {fmt(100*min(n['part_positifs'] for n in lab['noeuds'].values()))} % à "
        f"{fmt(100*max(n['part_positifs'] for n in lab['noeuds'].values()))} %. C’est le cas difficile de "
        'l’apprentissage fédéré.',M+263,B-263,415,10.3)
label(M,424,'Précision moyenne sur le lot de test, graines jamais vues',12,ink,'Strong')
alone = sorted(((k+' seul',v['ap']) for k,v in t['isoles'].items()),key=lambda v:-v[1])
bars = [('Centralisé, coups réunis',t['centralise']['ap']),('Fédéré, poids seuls',t['federe']['ap']),
        *alone,('Meilleure règle à une variable',t['regle']['ap'])]
for i,(name,value) in enumerate(bars):
    y = 446+i*19
    label(M,y,name,10,ink,'Strong' if i==1 else 'Text')
    rect(M+176,y+1,285,11,line)
    rect(M+176,y+1,285*value,11,teal if i==1 else gray)
    label(W-M,y,fmt(value,3),10,ink,'Strong','right')
label(M,582,'Fig. 10   •   Aire sous la courbe précision-rappel. Données de federation.csv, recalculées par tests/verifier.py.',8.8,muted,width=B)
low, high = t['ecart_federe_centralise_ic95']
section(602,'Lecture',
        f"Le modèle fédéré atteint <b>{fmt(t['federe']['ap'],3)}</b>, contre {fmt(t['centralise']['ap'],3)} pour le modèle "
        f"centralisé. L’intervalle à 95 % de l’écart, [{fmt(low,3)} ; {fmt(high,3)}], contient zéro. "
        f"Il dépasse chaque nœud isolé. Les nœuds ont gardé {fmt(kept/1e6)} Mo de coups et échangé {fmt(sent/1e6,2)} Mo de poids "
        f"en {lab['tours']} tours. L’avance médiane sur la méthode C reste courte : {fmt(t['federe']['avance_mediane_s'],0)} s, un seul pas de fenêtre.",end=692,size=10.6)
note(700,'Difficulté rencontrée : l’optimiseur des nœuds',
     'Une première version relançait Adam dans chaque nœud à chaque tour et plafonnait à 0,55 sur la '
     'validation. La descente de gradient simple, avec un élan côté serveur, atteint 0,69. '
     'Le réglage a été choisi sur la validation, puis mesuré sur le test.',84)
c.showPage()

# Apprentissage fédéré : adaptation au jeu
curve = adapt['mediane_min_max']
page('12   /   Du laboratoire au jeu','Le modèle doit continuer à apprendre',
     'Dans une Conquête, l’activité ne ressemble pas aux épisodes du laboratoire. '
     'Chaque prévision est jugée quinze secondes après son émission.')
x0, y0, w, h = M+26, 214, B-140, 190
for k in (0,.25,.5,.75,1):
    rect(x0,y0+h*(1-k),w,.6,line)
    label(x0-7,y0+h*(1-k)-6,fmt(k,2),9,muted,anchor='right')
names = [('federe','Fédéré',teal),('isoles','Nœuds isolés',blue),('regle','Règle recalibrée',orange),('fige','Modèle figé',gray)]
ends = sorted((y0+h*(1-curve[-1][k]['f1'][0]),k,name,color) for k,name,color in names)
c.setLineWidth(1.8)
for k,name,color in names:
    c.setStrokeColor(color)
    path = c.beginPath()
    for i,row in enumerate(curve):
        (path.lineTo if i else path.moveTo)(x0+i*w/(len(curve)-1),H-(y0+h*(1-row[k]['f1'][0])))
    c.drawPath(path)
at = 0
for y,k,name,color in ends:
    at = max(at+15,y-6)          # écarter les noms, reliés à leur courbe par un trait
    c.setStrokeColor(color)
    c.setLineWidth(.8)
    c.line(x0+w,H-y,x0+w+11,H-at-6)
    label(x0+w+14,at,f"{name} {fmt(curve[-1][k]['f1'][0],2)}",9.5,ink,'Strong' if k=='federe' else 'Text',width=98)
for i in range(len(curve)):
    label(x0+i*w/(len(curve)-1),y0+h+5,str(i+1),9,muted,anchor='center')
label(M,424,f"Fig. 11   •   Score F1 par manche, médiane de {len(adapt['suites'])} suites simulées avec le code des nœuds et de l’agrégateur.",8.8,muted,width=B)
f = {k: curve[-1][k]['f1'] for k in ('federe','isoles','regle','fige')}
section(444,'Ce que montre la courbe',
        f"Le modèle figé reste à {fmt(f['fige'][0],2)}. Les tours fédérés atteignent <b>{fmt(f['federe'][0],2)}</b> "
        f"[{fmt(f['federe'][1],2)} ; {fmt(f['federe'][2],2)}] à la manche 8, contre {fmt(f['isoles'][0],2)} pour des nœuds isolés. "
        f"La règle recalibrée voit les coups de tous les nœuds. Elle gagne à la manche 2, "
        f"{fmt(curve[1]['regle']['f1'][0],2)} contre {fmt(curve[1]['federe']['f1'][0],2)}, puis finit à {fmt(f['regle'][0],2)}.",M,241,602,10.3)
section(444,'Un modèle servi seulement s’il progresse',
        'Le candidat reçoit les tours. Chaque nœud le compare au modèle servi sur un quart de ses zones, '
        'jamais utilisées pour apprendre. Le candidat est promu si sa perte baisse d’au moins 0,5 %. Après '
        'quatre contrôles perdus, il repart du modèle servi.',M+263,B-263,602,10.3)
label(M,610,'Vérification sur la chaîne réelle : Kafka, quatre conteneurs, étiquettes de Spark',12,ink,'Strong',width=B)
table(630,['Manche','Coups','Prévisions jugées','Duels anticipés','F1','Modèle servi'],
      [[str(i+1),fmt(m['coups'],0),fmt(m['judged'],0),f"{m['anticipated']} / {m['onsets']}",fmt(m['f1'],2),f"v{m['version']}"]
       for i,m in enumerate(direct['manches'])],[60,80,110,110,70,90],19)
p(630+19*(len(direct['manches'])+1)+7,'<b>Limites.</b> Les joueurs sont simulés. Les quatre nœuds tournent sur une seule machine. '
  'Les poids ne sont ni chiffrés ni bruités : un agrégateur curieux pourrait en déduire des informations.',size=10)
c.showPage()

# Big Data : lac de données et Spark MLlib
def barres(y,rows,step=19,scale=1.0,left=176,wide=285):
    for i,(name,value,text,strong) in enumerate(rows):
        yy = y+i*step
        label(M,yy,name,10,ink,'Strong' if strong else 'Text',width=left-8)
        rect(M+left,yy+1,wide,11,line)
        rect(M+left,yy+1,wide*value/scale,11,teal if strong else gray)
        label(W-M,yy,text,10,ink,'Strong','right')
    return y+len(rows)*step


def courbe(x0,y0,w,h,series,ticks,top,labels,value=lambda v: fmt(v,2)):
    for k in ticks:
        rect(x0,y0+h*(1-k/top),w,.6,line)
        label(x0-6,y0+h*(1-k/top)-6,value(k),8.8,muted,anchor='right')
    for name,color,values in series:
        c.setStrokeColor(color); c.setLineWidth(1.8)
        path = c.beginPath()
        for i,v in enumerate(values):
            (path.lineTo if i else path.moveTo)(x0+i*w/(len(values)-1),H-(y0+h*(1-v/top)))
        c.drawPath(path)
    for i,text in enumerate(labels):
        label(x0+i*w/(len(labels)-1),y0+h+5,text,8.8,muted,anchor='center')


etages, gros, servi = lac['etages'], mllib['modeles'], mllib['servi']
noms = {'boosting':'Boosting d’arbres','foret':'Forêt aléatoire','logistique':'Régression logistique'}
moteur = lambda n: f"{fmt(n/1e6)} M"
mega = lambda n: f"{fmt(n/1e6,0)} Mo"
page('13   /   Données massives','Apprendre sur des millions de coups',
     f"Une manche contient quelques milliers de coups. Un lac de données en réunit {fmt(etages['argent']['lignes']/1e6)} millions, "
     'produits par le moteur du jeu, pour entraîner des modèles avec Spark MLlib.')
boxes = [('Bronze','CSV compressé',f"{moteur(etages['bronze']['lignes'])} coups · {mega(etages['bronze']['octets'])}"),
         ('Argent','Parquet par heure',f"{moteur(etages['argent']['lignes'])} coups · {mega(etages['argent']['octets'])}"),
         ('Or','16 variables',f"{moteur(etages['or']['lignes'])} exemples · {mega(etages['or']['octets'])}"),
         ('Modèle',noms[servi],f"AP {fmt(gros[servi]['test']['ap'],2)} · servi en direct")]
for i,(name,text,count) in enumerate(boxes):
    x, w = M+i*(B+18)/4, (B+18)/4-18
    rect(x,200,w,58,ink if i==3 else white)
    label(x+w/2,206,name,11,lime if i==3 else ink,'Strong','center',w-8)
    label(x+w/2,223,text,9,white if i==3 else muted,'Text','center',w-8)
    label(x+w/2,239,count,8.8,white if i==3 else ink,'Text','center',w-8)
    if i:
        c.setStrokeColor(green); c.setLineWidth(1.2)
        c.line(x-14,H-229,x-5,H-229)
        c.lines([(x-8.5,H-225.5,x-5,H-229),(x-8.5,H-232.5,x-5,H-229)])
label(M,265,'Fig. 12   •   Les trois étages du lac, puis le modèle.',8.8,muted,width=B)
section(286,'Un calcul sans boucle Python',
        'Les seize variables demandent de compter des cases, des équipes et des paires d’adversaires. '
        'Spark les calcule avec des fenêtres et des agrégations, après une seule répartition par zone. '
        'Un test vérifie l’égalité exacte avec le code des nœuds fédérés.',M,241,418,10.3)
section(286,'Un découpage dans le temps',
        'Deux fenêtres voisines partagent 25 s de coups. Un tirage au hasard ferait fuir des réponses vers '
        f"le test. Les modèles apprennent sur les premières heures ({moteur(mllib['lots']['apprentissage']['exemples'])} d’exemples) "
        'et sont jugés sur les dernières.',M+263,B-263,418,10.3)
label(M,424,f"Précision moyenne sur {fmt(mllib['lots']['test']['exemples'],0)} fenêtres de test",12,ink,'Strong',width=B)
rows = sorted(((noms[k],v['test']['ap'],fmt(v['test']['ap'],3),k==servi) for k,v in gros.items()),key=lambda r:-r[1])
fin = barres(446,rows+[('Meilleure règle à une variable',mllib['regle']['ap'],fmt(mllib['regle']['ap'],3),False)])
label(M,fin+4,'Fig. 13   •   Réglages choisis sur la validation, une seule mesure sur le test. Données de mllib-jeu.json.',8.8,muted,width=B)
vol = mllib['volume']
label(M,554,'Le volume aide-t-il ?',14,ink,'Strong')
courbe(M+30,582,B-175,104,[('b',teal,[v['boosting']['ap'] for v in vol]),('l',blue,[v['logistique']['ap'] for v in vol])],
       (0,.5,1),1,[fmt(v['exemples'],0) for v in vol])
for nom,cle,couleur in (('Boosting','boosting',teal),('Logistique','logistique',blue)):
    v = vol[-1][cle]['ap']
    rect(M+30+B-175+8,582+104*(1-v)-1,10,2.4,couleur)
    label(M+30+B-175+22,582+104*(1-v)-7,f"{nom} {fmt(v,2)}",9.5,ink,'Strong' if cle=='boosting' else 'Text')
label(M,706,'Fig. 14   •   Précision moyenne selon le nombre d’exemples d’apprentissage.',8.8,muted,width=B)
p(724,f"La régression logistique plafonne à {fmt(vol[-1]['logistique']['ap'],2)}, même avec dix fois plus d’exemples. "
      f"Le boosting passe de {fmt(vol[-3]['boosting']['ap'],2)} à <b>{fmt(vol[-1]['boosting']['ap'],2)}</b>. Sur le lot de test du chapitre 11, il "
      f"obtient {fmt(mllib['federation_test'][servi]['ap'],3)} contre {fmt(t['federe']['ap'],3)} pour le modèle fédéré, mais il a lu tous les coups "
      'et bien plus d’exemples.',size=10.4)
c.showPage()

un, tous = echelle['coeurs'][0], echelle['coeurs'][-1]
page('14   /   Passage à l’échelle','Que se passe-t-il quand les données grossissent ?',
     'Quatre expériences sur le calcul des variables. Les durées des tâches et les octets lus viennent du '
     'journal d’événements de Spark.')
label(M,204,'Cœurs',14,ink,'Strong')
table(224,['Cœurs','Durée','Accélération','Coups/s'],
      [[str(r['coeurs']),f"{fmt(r['secondes'])} s",f"× {fmt(r['acceleration'],2)}",fmt(r['coups_par_s'],0)] for r in echelle['coeurs']],[60,70,90,90],17)
yy = 224+17*(len(echelle['coeurs'])+1)+7
yy = p(yy,f"Sur {moteur(un['coups'])} de coups, {tous['coeurs']} cœurs vont {fmt(tous['acceleration'],2)} fois plus vite qu’un seul. "
     f"De {moteur(echelle['volume'][0]['coups'])} à {moteur(echelle['volume'][-1]['coups'])} de coups, le débit reste entre {fmt(min(v['coups_par_s'] for v in echelle['volume'])/1000,0)} 000 et {fmt(max(v['coups_par_s'] for v in echelle['volume'])/1000,0)} 000 coups/s.",size=10.2)+10
F_ = echelle['formats']
label(M,yy,'Format de stockage',14,ink,'Strong')
yy = table(yy+21,['Requête','CSV compressé','Parquet','Octets lus, CSV','Octets lus, Parquet'],
      [[titre,f"{fmt(F_[q+'_csv']['secondes'],2)} s",f"{fmt(F_[q+'_parquet']['secondes'],2)} s",
        f"{fmt(F_[q+'_csv']['octets_lus']/1e6)} Mo",f"{fmt(F_[q+'_parquet']['octets_lus']/1e6)} Mo"]
       for q,titre in (('tout','Tout l’historique'),('une_heure','Une heure'))],[110,90,80,110,120],17)
yy = p(yy+6,'Les deux formats occupent presque la même place, car le CSV est compressé. L’écart vient de la lecture : '
     'Parquet lit une seule colonne et ouvre un seul dossier horaire.',size=10.2)+10
D_ = echelle['desequilibre']
label(M,yy,'Zone brûlante',14,ink,'Strong')
yy = table(yy+21,['Répartition des coups','Clé de répartition','Durée','Tâche la plus longue','Octets redistribués'],
      [[a if j==0 else '',b,f"{fmt(D_[k]['secondes'])} s",f"{fmt(D_[k]['tache_max_s'])} s",mega(D_[k]['octets_redistribues'])]
       for a,cles in (('Équilibrée',('uniforme_par_zone','uniforme_par_case')),('40 % dans une zone',('desequilibre_par_zone','desequilibre_par_case')))
       for j,(k,b) in enumerate(zip(cles,('zone','case')))],[130,100,70,110,110],17)
yy = p(yy+6,'La clé par case raccourcit la plus longue tâche, mais déplace beaucoup plus de données. Sur quatre cœurs, le calcul complet '
     'ralentit : nous attendions l’inverse. La clé par zone a été conservée.',size=10.2)+10
label(M,yy,'Les deux modèles sur la même manche, en direct',14,ink,'Strong',width=B)
yy = table(yy+21,['Manche','Fédéré : duels','F1','Spark MLlib : duels','F1'],
      [[str(i+1),f"{m['anticipated']} / {m['onsets']}",fmt(m['f1'],2),f"{m['mllib']['anticipated']} / {m['mllib']['onsets']}",fmt(m['mllib']['f1'],2)]
       for i,m in enumerate(duo['manches'])],[60,120,60,140,60],17)
p(yy+7,f"MLlib a déjà vu ce type de partie dans le lac, avec d’autres graines. Le modèle fédéré part du laboratoire et l’apprend en jouant. "
     f"Une prévision MLlib est écrite {fmt(duo['manches'][-1]['mllib']['delai_ms']/1000)} s après la fin de sa fenêtre.",size=10.2)
c.showPage()

# De vrais joueurs : r/place
reel, vrais, carte = (json.loads((OUT/f'{n}.json').read_text(encoding='utf8')) for n in ('lac-rplace','mllib-rplace','rplace-carte'))
r_, gagnant = reel['reel'], vrais['modeles'][vrais['servi']]['test']
hasard = gagnant['positifs']/gagnant['exemples']
page('15   /   Vrais joueurs','Et avec de vraies personnes ?',
     f"Reddit a publié les coups de r/place 2022. Le même code en a traité {fmt(reel['etages']['argent']['lignes']/1e6)} millions, "
     f"posés par {fmt(r_['joueurs']/1e6)} millions de personnes en {fmt(r_['heures'])} heures.")
def toile(x,y,w,nom,clair,fonce):
    from io import BytesIO
    from PIL import Image
    from reportlab.lib.utils import ImageReader
    im = Image.new('RGB',(carte['largeur'],carte['hauteur']))
    im.putdata([tuple(round(a+(b-a)*int(v)/9) for a,b in zip(clair,fonce)) for v in carte[nom]])
    im = im.resize((im.width*5,im.height*5),Image.NEAREST)
    f = BytesIO(); im.save(f,'PNG'); f.seek(0)
    h = w*carte['hauteur']/carte['largeur']
    c.drawImage(ImageReader(f),x,H-y-h,w,h)
    return h
w_ = (B-16)/2
label(M,206,'Nombre de coups',11,ink,'Strong'); label(M+w_+16,206,'Fenêtres en duel',11,ink,'Strong')
h_ = toile(M,224,w_,'activite',(238,241,232),(10,78,62)); toile(M+w_+16,224,w_,'duels',(240,237,246),(74,32,160))
label(M,230+h_,'Fig. 15   •   La toile vue par zones de 10 × 10 pixels, du plus clair au plus foncé. Échelle logarithmique.',8.8,muted,width=B)
yy = p(256+h_,f"L’activité est très inégale : un centième des zones reçoit {fmt(100*r_['part_1pct'],0)} % des coups. La zone la plus jouée en compte "
     f"{fmt(r_['zone_max'],0)}, la zone médiane {fmt(r_['zone_mediane'],0)}.",size=10.6)+14
label(M,yy,f"Précision moyenne sur {fmt(gagnant['exemples'],0)} fenêtres de test",12,ink,'Strong',width=B)
rangs = sorted([(noms[k],v['test']['ap'],k==vrais['servi']) for k,v in vrais['modeles'].items()]
               +[('Modèle du jeu, appris sur des bots',vrais['transfert']['ap'],False),('Meilleure règle',vrais['regle']['ap'],False),
                 ('Hasard',hasard,False)],key=lambda r:-r[1])
fin = barres(yy+22,[(n,v,fmt(v,3),g) for n,v,g in rangs],left=200,wide=265)
yy = p(fin+12,f"Les vraies personnes sont bien plus difficiles à prévoir que nos bots : {fmt(gagnant['ap'],2)} ici, contre "
     f"{fmt(gros[servi]['test']['ap'],2)} sur les parties simulées. Nos résultats simulés ne valent donc pas pour des joueurs humains.",size=10.6)+12
section(yy,'Les limites de cette comparaison',
        'r/place n’a pas d’équipes : la couleur en tient lieu, et deux communautés peuvent partager la même. Une personne attend cinq '
        'minutes entre deux coups, donc toutes les durées sont multipliées par vingt. Six fichiers sur 79 ont été utilisés.',end=775,size=10.6)
c.showPage()

# Contribution de l’IA et sources
page('16   /   Bilan et transparence','Usage de l’intelligence artificielle',
     'La conception, le développement et la préparation des livrables ont bénéficié d’une '
     'assistance automatisée. Le tableau distingue le rôle de chaque outil et les vérifications possibles.')
table(202,['Outil','Contribution','Vérification possible'],[
    ['ChatGPT','Sujet, hypothèse et cahier des charges','Recalcul manuel des 70 reprises'],
    ['Codex','Jeu, défi, replays et banc interactif','Parcours Chromium et comparaison des CSV'],
    ['Codex','Infrastructure, tests, rapport et vidéo V1','Comparaison du journal et des fenêtres'],
    ['Piper SIWIS','Synthèse locale du commentaire','Écoute et lecture de la transcription'],
    ['Claude','Version 2 : méthode C, banc, latences, CI','Contrôles de tests/verifier.py'],
    ['Claude','Version 3 : prévisions et apprentissage fédéré','federation/test_federation.py'],
    ['Claude','Version 4 : lac, MLlib, r/place, mesures','bigdata/test_bigdata.py'],
], [88,204,219],22.5)
section(394,'Lecture du code et vérifications',
        'Dans <b>api/pipeline.py</b>, pixel_key associe les coups d’une case à une partition. '
        'Dans <b>api/storage.py</b>, apply écarte un identifiant déjà traité et lit la couleur précédente. '
        'Deux clics distincts sur la même case restent donc deux actions. Le test <b>test_live.py</b> '
        'vérifie que quatre envois dont un doublon donnent trois actions et une reprise.',end=486,size=10.6)
note(494,'Conclusion',
     'L’ancien propriétaire distingue un dessin d’un duel à volume égal, mais le taux de reprise ne '
     'prouve pas qu’une équipe a riposté. Compter les reprises dans chaque sens, en une seule '
     'agrégation Spark, porte le F1 de 0,39 à 0,96 sur des épisodes jamais vus. '
     'La prévision fédérée ajoute quelques secondes d’avance, à condition de continuer à apprendre. '
     f"Avec {moteur(etages['argent']['lignes'])} de coups, Spark MLlib fait mieux, mais il doit réunir toutes les données.",112)
label(M,612,'Références et données de reproduction',14,ink,'Strong')
links=[
    ('[1]   Apache Kafka 3.9   /   Introduction, clés et partitions','https://kafka.apache.org/39/getting-started/introduction/'),
    ('[2]   Apache Spark 4.0.1   /   Fenêtres temporelles et gestion du retard','https://spark.apache.org/docs/4.0.1/streaming/apis-on-dataframes-and-datasets.html'),
    ('[3]   Apache Spark 4.0.1   /   Intégration de Kafka et reprise des lectures','https://spark.apache.org/docs/4.0.1/streaming/structured-streaming-kafka-integration.html'),
    ('[4]   Yamagishi et al. (2017)   /   Corpus français SIWIS, Université d’Édimbourg, CC BY 4.0','https://doi.org/10.7488/ds/1705'),
    ('[5]   Wilson (1927)   /   Probable inference, the law of succession, and statistical inference','https://doi.org/10.1080/01621459.1927.10502953'),
    ('[6]   McNemar (1947)   /   Note on the sampling error of the difference between correlated proportions','https://doi.org/10.1007/BF02295996'),
    ('[7]   McMahan et al. (2017)   /   Communication-efficient learning of deep networks from decentralized data','https://arxiv.org/abs/1602.05629'),
    ('[8]   Reddit (2022)   /   Historique des coups de r/place 2022','https://placedata.reddit.com/data/canvas-history/index.html'),
]
for i,(name,url) in enumerate(links):
    y=631+13.6*i
    label(M,y,name,9.6,blue,'Text',width=B)
    c.linkURL(url,(M,H-y-15,W-M,H-y),relative=0,thickness=0)
p(739,'Mesures et scripts fournis avec le projet. Les commandes <b>python tests/evaluation.py</b> et '
  '<b>python tests/charge.py</b> lancent de nouvelles manches et remplacent les CSV correspondants. '
  'Les crédits de la voix synthétique [4] figurent dans <b>video/VOIX.md</b>.',size=9.2)
c.showPage()
c.save()
assert c.getPageNumber()-1 == PAGES, c.getPageNumber()
print(TARGET, '·',len(cases),'cas ·',len(charge),'mesures de charge · mesures Spark',spark_ok)
