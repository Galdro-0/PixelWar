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
for key, win, linux, fallback in zip(
    ('Text', 'Strong', 'Mono'), ('segoeui','segoeuib','consola'),
    ('DejaVuSans','DejaVuSans-Bold','DejaVuSansMono'),
    ('Vera', 'VeraBd', 'Vera')):
    path = next((p for p in [Path('C:/Windows/Fonts') / (win+'.ttf'),
                 Path('/usr/share/fonts/truetype/dejavu') / (linux+'.ttf')] if p.exists()), fallback+'.ttf')
    fm.registerFont(TTFont(key,str(path)))
fm.registerFontFamily('Text', normal='Text', bold='Strong')


def read(name):
    f = OUT / (name+'.csv')
    if not f.exists():
        return []
    with f.open(encoding='utf-8-sig', newline='') as h:
        return list(csv.DictReader(h))


cases, charge = read('evaluation'), read('charge')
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
    label(W-M,801,f'{idx:02d}    /    09',10,ink,'Mono','right')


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
label(M,205,'Apache Kafka     +     Spark Structured Streaming',12,white,'Mono')
shot('guerre',251,362,'')
label(M,631,'FIG. 01    /    CONQUÊTE SIMULÉE SUR LA FRESQUE PARTAGÉE',9,lime,'Mono')
p(668,'<b>À nombre de coups égal, comment distinguer un dessin collectif d’un duel ?</b> '
  'Le projet suit les changements de propriétaire de chaque pixel et compare deux méthodes '
  'de détection sur des parties reproductibles.',size=13,color=white)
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
        'Quatre équipes se partagent <b>10 000 cases</b>. Une case occupée vaut un point à son '
        'propriétaire actuel. Un clic supplémentaire de la même équipe compte comme activité, '
        'sans augmenter son territoire. La durée par défaut est de cinq minutes.',M,241,692,10.6)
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
if not shot('conflit',195,317,'Fig. 05   •   La zone (7, 2) dépasse les deux seuils. Les mesures sont disponibles dans fenetres.csv.'):
    shot('sim',195,317,'Fig. 05   •   Les scénarios du simulateur permettent de rejouer la comparaison.')
section(548,'À gauche, le dessin',
        'Dans la zone (2, 2), les Bleus occupent 80 cases distinctes. Chaque coup rencontre une '
        'case libre. Le taux de reprise est donc nul malgré une activité importante.',M,240,650,10.6)
section(548,'À droite, le duel',
        'Dans la zone (7, 2), deux équipes alternent sur les mêmes dix cases. Après le premier '
        'passage, sept passages de dix coups donnent 70 reprises sur 80, soit <b>87,5 %</b>.',
        M+263,B-263,650,10.6)
table(661,['Décision sur la fenêtre commune','Dessin','Duel'],[
    ['A   /   Au moins 40 coups','Alerte','Alerte'],
    ['B   /   Au moins 40 coups et au moins 50 % de reprises','Calme','Alerte'],
], [342,83,86],26)
p(752,'Le plateau final comporte 90 cases occupées pour 160 coups. Le volume seul produit une fausse alerte.',size=10)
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
page('05   /   Évaluation des méthodes','Moins de fausses alertes, à quel prix ?',
     'Les étiquettes de référence sont fixées avant l’envoi. Le test alterne les coups entre dix '
     'zones et extrait une fenêtre commune. Chaque zone fournit une seule décision par méthode.')
if cases:
    yesno = lambda v: 'Oui' if int(v) else 'Non'
    rows=[[r['scenario'],r['actions'],r['captures'],fmt(r['taux_pct'])+' %',
           yesno(r['duel_attendu']),yesno(r['alerte_A']),yesno(r['alerte_B'])] for r in cases]
    table(195,['Scénario','Coups','Reprises','Taux','Duel réel','A','B'],rows,
          [144,55,67,69,76,50,50],24,lambda i,j:j in (5,6) and rows[i][j]!=rows[i][4])
    label(M,467,f"En orange, les erreurs de décision.   •   evaluation.csv   /   {sum(int(r['actions']) for r in cases)} coups   /   graine {cases[0]['seed']}   /   manche {cases[0]['match_id']}",9,muted,width=B)
    table(500,['Règle','Vrais positifs','Faux positifs','Duels manqués','Précision','Rappel','F1'],
          [performance('A'),performance('B')],[47,83,84,94,70,65,68],25)
    p(588,'La <b>précision</b> est la part de duels réels parmi les alertes. Le <b>rappel</b> est la part des '
      'duels détectés parmi les cinq duels prévus. Le score F1 est leur moyenne harmonique.',
      size=10.7,limit=641)
    section(648,'Interprétation des erreurs',
            'La règle B élimine trois fausses alertes, mais manque un duel mêlé à du dessin. '
            'Les deux règles échouent sur le duel lent, qui reste sous 40 coups. Elles signalent '
            'aussi la conquête à sens unique, car une reprise peut avoir lieu sans riposte. '
            'Tester la réciprocité des captures serait la suite logique. Ces dix cas construits '
            'à la main ne permettent pas d’estimer la fréquence des erreurs en jeu libre.')
else:
    section(220,'Protocole de validation',
            'Le programme tests/evaluation.py compare les décisions du fichier exporté par '
            'l’application avec les duels attendus. Le fichier de mesures ne figure pas dans cette édition.')
c.showPage()

# 7 · Charge
page('06   /   Évaluation du système','Quel débit la chaîne absorbe-t-elle ?',
     'Le test ouvre une manche par palier et génère des positions et des équipes aléatoires '
     'avec la graine 42. Chaque palier dure 20 secondes. Un sondage suit l’état de la partie '
     'à intervalles d’environ 200 millisecondes.')
if charge:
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
note(699,'Environnement de mesure',
     'Windows 11, Intel Core i7-11375H. Docker dispose de 8 processeurs logiques et '
     'd’environ 15,5 Gio de mémoire. Spark fonctionne en mode local avec deux fils d’exécution.')
c.showPage()

# 8 · Incidents
page('07   /   Retour sur la mise en œuvre','Conserver un historique cohérent',
     'Le journal PostgreSQL alimente aussi la relecture. En rejouant les coups dans l’ordre, '
     'on peut examiner l’évolution de la fresque et vérifier le classement à un instant donné.')
shot('relecture',193,203,'Fig. 07   •   Relecture à vitesse réglable à partir de la séquence SQL. La partie active reste indépendante.')
section(431,'Au démarrage, Kafka ne pouvait pas écrire sur son volume',
        'Le volume Docker était inaccessible en écriture à l’utilisateur de Kafka. Le conteneur '
        '<b>init-kafka</b> attribue désormais le dossier au compte 1000 et au groupe 1000. '
        'Compose attend la fin de cette opération avant de lancer le courtier.',end=505,size=10.6)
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

# 9 · Contribution de l’IA et sources
page('08   /   Bilan et transparence','Usage de l’intelligence artificielle',
     'La conception, le développement et la préparation des livrables ont bénéficié d’une '
     'assistance automatisée. Le tableau distingue le rôle de chaque outil et les vérifications possibles.')
table(202,['Outil','Contribution','Vérification possible'],[
    ['ChatGPT','Sujet, hypothèse et cahier des charges','Recalcul manuel des 70 reprises'],
    ['Codex','Application, infrastructure et tests','Comparaison du journal et des fenêtres'],
    ['Codex','Rapport, texte et montage de la vidéo','Vérification des captures et des CSV'],
    ['Piper SIWIS','Synthèse locale du commentaire','Écoute et lecture de la transcription'],
], [88,204,219],28)
section(365,'Lecture du code et vérifications',
        'Dans <b>api/pipeline.py</b>, pixel_key associe les coups d’une case à une partition. '
        'Dans <b>api/storage.py</b>, apply écarte un identifiant déjà traité et lit la couleur précédente. '
        'Deux clics distincts sur la même case restent donc deux actions. Le test <b>test_live.py</b> '
        'vérifie que quatre envois dont un doublon donnent trois actions et une reprise.',end=462,size=10.6)
note(475,'Conclusion',
     'L’ancien propriétaire est l’information déterminante pour distinguer un dessin d’un duel '
     'à volume égal. Le test élargi montre aussi pourquoi le taux de reprise seul ne suffit pas '
     'à établir qu’une équipe a riposté.',92)
label(M,593,'Références et données de reproduction',14,ink,'Strong')
links=[
    ('[1]   Apache Kafka 3.9   /   Introduction, clés et partitions','https://kafka.apache.org/39/getting-started/introduction/'),
    ('[2]   Apache Spark 4.0.1   /   Fenêtres temporelles et gestion du retard','https://spark.apache.org/docs/4.0.1/streaming/apis-on-dataframes-and-datasets.html'),
    ('[3]   Apache Spark 4.0.1   /   Intégration de Kafka et reprise des lectures','https://spark.apache.org/docs/4.0.1/streaming/structured-streaming-kafka-integration.html'),
    ('[4]   Yamagishi et al. (2017)   /   Corpus français SIWIS, Université d’Édimbourg, CC BY 4.0','https://doi.org/10.7488/ds/1705'),
]
for i,(name,url) in enumerate(links):
    y=622+22*i
    label(M,y,name,10.2,blue,'Text',width=B)
    c.linkURL(url,(M,H-y-15,W-M,H-y),relative=0,thickness=0)
p(727,'Mesures et scripts fournis avec le projet. Les commandes <b>python tests/evaluation.py</b> et '
  '<b>python tests/charge.py</b> lancent de nouvelles manches et remplacent les CSV correspondants. '
  'Les crédits de la voix synthétique [4] figurent dans <b>video/VOIX.md</b>.',size=10.3)
c.showPage()
c.save()
print(TARGET, '·',len(cases),'cas ·',len(charge),'paliers · mesures Spark',spark_ok)
