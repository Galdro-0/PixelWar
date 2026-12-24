"""Monter les captures du jeu et du rapport avec la voix locale. Exécuter à la racine."""
from pathlib import Path
from functools import lru_cache
import io,json,sys,subprocess,csv,shutil
from PIL import Image,ImageDraw,ImageFont
import imageio_ffmpeg

out=Path("livrables")
voice=Path(".work/voice")
shots=Path(".work/shots")
timeline=json.loads((voice/'timeline.json').read_text(encoding='utf-8'))
total=timeline[-1]['end']
ink='#172329'
paper='#f8f8ee'
lime='#b8f781'
blue='#448aff'
red='#ff625b'
sand='#ffcc5c'
grey='#a8bab9'
slate='#293740'
W,H=1600,900
def font(n,b=False,mono=False):
    return ImageFont.truetype('C:/Windows/Fonts/'+('consola' if mono else 'segoeui'+('b' if b else ''))+'.ttf',n)
font=lru_cache(None)(font)
def tx(x,y,s,n=30,c=paper,b=False,mono=False,align='lt',width=None):
    f=font(n,b,mono)
    if width:
        while d.textlength(str(s),font=f)>width:
            n-=1
            f=font(n,b,mono)
    d.text((x,y),str(s),fill=c,font=f,anchor=align)
def box(x,y,w,h,c=slate,r=15):
    d.rounded_rectangle((x,y,x+w,y+h),radius=r,fill=c)
def lines(x,y,s,w,n,c=grey,b=False):
    top=y
    for para in s.split('\n'):
        row=''
        for word in para.split():
            test=(row+' '+word).strip()
            if d.textlength(test,font=font(n,b))>w and row:
                tx(x,y,row,n,c,b);y+=round(n*1.33);row=word
            else:row=test
        if row:tx(x,y,row,n,c,b);y+=round(n*1.33)
    return y-top
def side(tag,title,text,note=''):
    tx(64,182,tag.upper(),21,lime,mono=True,width=365)
    h=lines(64,240,title,366,47,paper,True)
    lines(64,278+h,text,350,26)
    if note:lines(64,712,note,345,20,lime,True)
def header(i,title):
    for k,c in enumerate([blue,red,lime,sand]):box(64+(k%2)*19,41+k//2*19,16,16,c,1)
    tx(116,44,'PIXELWAR',34,paper,True)
    tx(346,53,'BIG DATA   /   TP 08',20,grey,mono=True)
    tx(1536,47,f'{i:02} / {len(timeline):02}     {title}',24,paper,True,align='rt')
    box(64,101,1472,1,'#42545a',0)
@lru_cache(12)
def pic(name):
    return Image.open(shots/(name+'.jpg')).convert('RGB')
def screen(name,x=455,y=127,w=1080):
    im=pic(name)
    h=round(im.height*w/im.width)
    if h>732:w=int(w*732/h);h=732
    img.paste(im.resize((w,h),Image.Resampling.LANCZOS),(x+(1080-w)//2,y))
def clip(name,t):
    files=sorted(shots.glob(name+'-*.jpg'))
    screen(files[min(len(files)-1,round(max(0,t)*(len(files)-1)))].stem)
def compare(progress=1.0,focus=0):
    for z in (0,1):
        x=466+557*z
        n=round(min(1,progress if focus==z+1 or not focus else 1)*80)
        box(x,175,492,627,slate)
        tx(x+33,207,['DESSIN   /   (2, 2)','DUEL   /   (7, 2)'][z],24,lime,mono=True)
        for j in range(100):
            c='#425158'
            if z==0 and j<n:c=blue
            elif z==1 and 40<=j<50 and j-40<n:
                c=[blue,red][((n-1-(j-40))//10)%2]
            box(x+48+40*(j%10),274+40*(j//10),36,36,c,3)
        tx(x+48,709,f'{n} coups',30,paper,True)
        tx(x+443,717,f'{max(0,n-10) if z else 0} reprises',22,grey,align='rt')
def cards(title,rows,active,desc):
    tx(65,164,title,49,paper,True,width=1460)
    for i,(a,b) in enumerate(rows):
        hi=i==active
        y=275+i*116
        box(64,y,1470,97,lime if hi else slate)
        tx(96,y+32,f'0{i+1}',29,ink if hi else lime,mono=True)
        tx(186,y+30,a,31,ink if hi else paper,True,width=433)
        tx(650,y+35,b,26,ink if hi else grey,width=834)
    lines(70,765,desc,1460,26,paper)
def frame(i,r,t,title):
    global d,img
    img=Image.new('RGB',(W,H),ink)
    d=ImageDraw.Draw(img)
    header(i,title)
    active=min(3,int(r*4))
    if i==1:
        if r<.53:
            side('Projet de streaming','Dessin ou bataille ?','Deux zones de même activité cachent des comportements très différents.','80 coups de chaque côté')
            compare(min(1,r*4))
        else:
            side('Application web','Une fresque partagée','Quatre équipes, un terrain commun et une chaîne d’analyse alimentée par chaque clic.','Apache Kafka  +  Apache Spark')
            screen('accueil')
    if i==2:
        side('Démonstration','10 000 cases','Un pixel occupé vaut un point. La couleur de son dernier propriétaire détermine le classement.','Une zone regroupe 10 × 10 cases.')
        if t<25:clip('battle',t/25)
        else:screen('guerre')
    if i==3:
        j=0 if r<.37 else (1 if r<.60 else 2)
        side('Test multijoueur',['Première pose','Même équipe','Prise adverse'][j],[
            'Milo place un pixel bleu sur la case (50, 50). Les deux navigateurs reçoivent le nouveau plateau.',
            'Milo rejoue la même case. Le compteur passe à deux coups, le territoire reste inchangé.',
            'Inès joue en rouge. Le pixel quitte Azure et rejoint Crimson. Une reprise est comptabilisée.'][j],
            ['Azure 1    /    Crimson 0','Azure 1    /    Crimson 0','Azure 0    /    Crimson 1'][j])
        screen('coup'+str(j+1))
        box(112,623,50,50,blue if j<2 else red,3)
        tx(185,637,'(50, 50)',24,grey,mono=True)
    if i==4:
        cards('De la requête à la carte de conflits',[
          ('React et FastAPI','Le navigateur envoie un coup validé par le serveur.'),
          ('Kafka · pixel.actions','L’arbitre consulte le propriétaire de la case.'),
          ('PostgreSQL','Le journal et la grille changent dans la même transaction.'),
          ('Kafka · pixel.resolved','WebSocket actualise le jeu. Spark alimente les cartes.')],active,
          'Docker Compose réunit le courtier, la base, le serveur de jeu et le traitement analytique.')
    if i==5:
        side('Contrat de données',['Identifier','Localiser','Horodater','Valider'][active],[
            'match_id isole les parties. event_id identifie une action dans sa manche.',
            'Le couple (x, y) désigne une case. team indique la couleur choisie.',
            'Le serveur attribue ts en millisecondes. Spark travaille sur cet instant.',
            'Les coordonnées valides vont de 0 à 99. Une valeur de 100 est rejetée avant publication.'][active],
            'Événement confirmé · API')
        box(481,161,1040,651,slate)
        tx(542,206,'pixel.resolved  /  extrait de duel.json',26,grey,mono=True)
        record=next(e for e in journal if e['outcome']=='capture')
        for j,ln in enumerate(json.dumps(record,indent=2).splitlines()):
            key=ln.strip().split('"')[1] if '"' in ln else ''
            lit=key in [('event_id','match_id'),('x','y','team'),('ts',),('x','y')][active]
            tx(542,272+j*39,ln,28,lime if lit else paper,mono=True)
    if i==6:
        side('Kafka','Une clé par case','Les coups visant un même pixel restent ordonnés dans une partition. Plusieurs cases peuvent partager cette partition.','Clé = manche:x:y')
        for j in range(3):
            y=230+173*j
            tx(505,y-36,'Partition '+str(j),21,grey,mono=True)
            box(505,y,1000,102)
            for k in range(min([5,9,6][j],int(r*14))):
                box(532+103*k,y+15,74,72,[blue,red,lime,sand][(k+j*2)%(2 if j==1 else 4)],5)
                tx(568+103*k,y+48,'50' if j==1 else str(j*20+k),22,ink,True,align='mm')
        tx(505,741,'Exemple illustratif • ligne centrale, même case (50, 50)',23,lime)
    if i==7:
        cards('Comment reconnaître une reprise ?',[
        ('Case vierge → Azure','first_claim   /   Azure gagne une case.'),
        ('Azure → Azure','same_team   /   Le score reste identique.'),
        ('Azure → Crimson','capture   /   Azure perd une case, Crimson en gagne une.'),
        ('Nouvel envoi du même coup','L’identifiant déjà enregistré prévient un second arbitrage.')],active,
        'Le journal PostgreSQL conserve l’ancien propriétaire, le résultat et la version du pixel.')
    if i==8:
        side('Spark Streaming','Fenêtres glissantes','Chaque zone reçoit deux compteurs. Le premier suit les coups, le second suit les reprises.','Durée 30 s    /    Pas 5 s')
        for j in range(2):
            x=478+143*j;y=302+j*180
            tx(x,y-48,['11 h 59 min 30 s','11 h 59 min 35 s'][j],24,paper,True)
            for k in range(6):
                box(x+143*k,y,135,104,blue if j==0 else (lime if r>.34 else slate),9)
                tx(x+143*k+67,y+52,'5 s',29,ink if j else paper,True,align='mm')
            tx(x+850,y-48,['12 h 00 min 00 s','12 h 00 min 05 s'][j],24,paper,True,align='rt')
        if r>.50:
            box(621,635,707,6,lime,1);tx(620,666,'25 secondes en commun',35,lime,True)
    if i==9:
        side('Scénario témoin','Dessin & duel','Les deux zones reçoivent leurs coups en parallèle. Le simulateur garde les étiquettes de référence hors du flux.','160 coups en 15 secondes')
        if t<8:screen('choix')
        else:clip('duel',(t-8)/24)
    if i in [10,11]:
        side('Zone (2, 2)' if i==10 else 'Zone (7, 2)','80 cases libres' if i==10 else '10 cases disputées',
             'Une seule équipe occupe huit lignes de dix cases. Aucune couleur adverse ne disparaît.' if i==10 else
             'Le premier passage occupe les cases libres. Les sept passages suivants changent leur propriétaire.',
             '0 reprise sur 80 coups' if i==10 else '7 × 10 = 70 reprises')
        compare(min(1,r*1.4),i-9)
    if i==12:
        side('Méthode A' if r<.42 else 'Méthode B','Activité' if r<.42 else 'Conflits',
           'Le seuil de 40 coups signale les deux zones. Le volume seul ne suffit pas à les distinguer.' if r<.42 else
           'Le taux de reprise dépasse 50 % uniquement dans la zone de droite. Les deux cartes portent sur la même fenêtre.',
           '80 coups  /  80 coups' if r<.42 else 'Dessin 0 %    /    Duel 87,5 %')
        screen('volume' if r<.42 else 'conflit')
    if i==13:
        cards('La précision progresse, le rappel diminue',[
        ('Volume seul','4 duels repérés sur 5, mais 4 fausses alertes.'),
        ('Volume et reprises','3 duels repérés sur 5, avec une seule fausse alerte.'),
        ('Conquête à sens unique','40 reprises sur 80 coups suffisent pour déclencher B.'),
        ('Duel lent','15 reprises sur 20 coups restent sous le seuil de volume.')],
         active,'Évaluation sur 10 scénarios synthétiques. La précision passe de 50 à 75 % et le rappel de 80 à 60 %.')
    if i==14:
        side('Banc d’essai','Trois paliers','Chaque essai dure 20 secondes. Le débit observé mesure le jeu jusqu’à la confirmation des coups.','Même graine aléatoire  /  42')
        tx(498,189,'Cible',23,grey);tx(763,189,'Débit arbitré',23,grey);tx(1091,189,'Coups',23,grey);tx(1330,189,'Spark',23,grey)
        for j,row in enumerate(charge):
            y=256+144*j
            speed=float(row['debit_arbitre_coups_s'])
            for x,value in zip([498,763,1091,1330],[row['cible_coups_s']+' / s',str(speed).replace('.',',')+' / s',row['coups_arbitres'],row['coups_spark']]):
                tx(x,y,value,38,paper,True)
            box(498,y+75,998,14,slate,5)
            box(498,y+75,max(8,min(998,int(998*speed/_echelle*min(1,max(0,r*6-j))))),14,[blue,lime,sand][j],5)
        tx(498,737,f'Première répétition de trois paliers • {sum(int(x["coups_arbitres"]) for x in charge):,} coups au total'.replace(',',' '),25,lime,True)
    if i==15:
        cards('Où le débit peut-il se bloquer ?',[
        ('Coups dispersés','La clé de chaque pixel répartit les écritures entre partitions.'),
        ('Un seul pixel','Toutes les modifications de cette case restent ordonnées.'),
        ('Écritures PostgreSQL','Mesurer les temps de transaction et les lots en attente.'),
        ('Spectateurs','Comparer la taille des instantanés et le coût de diffusion.')],
        active,'Déploiement évalué sur une machine avec un courtier et un arbitre. Un cluster multi-nœud reste à tester.')
    if i==16:
        cards('Résister à une interruption de Spark',[
        ('Suspendre Spark','Le traitement des statistiques est arrêté.'),
        ('Continuer la partie','L’arbitre enregistre les coups. Kafka conserve les événements.'),
        ('Relancer le traitement','Le point de reprise restaure la progression de la requête.'),
        ('Vérifier les compteurs','Comparer une fenêtre complète au journal de la manche.')],active,
        'Essai local • 300 coups sur 300 récupérés. Relance et rattrapage en '+recovery+' s, avec 4 reprises vérifiées.')
    if i==17:
        cards('Trois notions à ne pas confondre',[
        ('Nouvelle action','Un clic de plus sur la même case. Le score ne change pas.'),
        ('Véritable conquête','La case change de couleur. Un point est transféré.'),
        ('Message retransmis','Le même event_id revient. Le journal l’écarte.'),
        ('Fenêtres qui se recouvrent','Deux fenêtres voisines partagent 25 s. Leurs totaux ne s’additionnent pas.')],active,
        'Test de contrôle : rejouer un identifiant déjà arbitré ne doit modifier ni le plateau ni le classement.')
    if i==18:
        side('Méthode B' if r<.45 else 'Méthode C','Conflits' if r<.45 else 'Reprises réciproques',
          'La conquête atteint 50 % de reprises sans la moindre riposte. Le taux seul signale les deux zones.' if r<.45 else
          'Les reprises sont comptées dans chaque sens, pour chaque paire d’équipes. En (2, 2), le sens retour reste à zéro.',
          'B signale 2 zones' if r<.45 else 'C ne retient que le duel')
        screen('carteB' if r<.45 else 'carteC')
    if i==19:
        if r<.58:
            side('Apprentissage fédéré','Prévoir les duels','Chaque zone reçoit un risque de duel pour les quinze prochaines secondes. Les carrés violets sont déjà confirmés par la méthode C.','Horizon 15 s    /    16 variables')
            clip('prevoir',r/.58)
        else:
            side('Quatre nœuds','Les coups restent sur place',
                 f'Chaque nœud apprend sur sa région et ne publie que {fed["parametres"]} poids dans Kafka. L’agrégateur en calcule la moyenne, puis renvoie le modèle suivant.',
                 'Fédéré 0,73    /    Centralisé 0,74')
            screen('noeuds')
    if i==20:
        if r<.50:
            cards('Un lac de données en trois étages',[
              ('Bronze · CSV compressé','21 288 185 coups bruts, 220 Mo, écrits en 89 s.'),
              ('Argent · Parquet par heure','Les mêmes coups validés et ordonnés, 212 Mo, 68 s.'),
              ('Or · 16 variables','2 107 865 lignes, une par zone et par fenêtre de 30 s.'),
              ('Étiquette de duel','233 926 lignes positives, soit 11 % de l’étage or.')],
              min(3,int(r*8)),'2 400 parties rejouées par Spark 4.0.1 sur une seule machine de 4 cœurs.')
        else:
            side('Spark MLlib','Trois modèles','La régression logistique plafonne vite. Les arbres exploitent les croisements de variables. Le gradient boosté est servi en direct.','Précision moyenne 0,83')
            screen('bigdata')
    if i==21:
        if r<.46:
            side('Passage à l’échelle','Ce que gagnent les cœurs','Le même calcul de variables sur 1,6 million de coups. Une barre pleine vaudrait une accélération parfaite de 4.','3 essais par palier')
            for j,row in enumerate(passage['coeurs']):
                y=222+178*j
                tx(498,y,str(row['coeurs'])+(' cœurs' if row['coeurs']>1 else ' cœur'),34,paper,True)
                tx(1500,y,str(row['secondes']).replace('.',',')+' s',34,paper,True,align='rt')
                box(498,y+58,1002,26,slate,8)
                box(498,y+58,max(10,int(1002*row['acceleration']/4*min(1,max(0,r/.46*3.6-j)))),26,[blue,sand,lime][j],8)
                tx(498,y+98,('× %.2f'%row['acceleration']).replace('.',','),25,grey)
            tx(498,762,'153 992 coups par seconde avec 4 cœurs',25,lime,True)
        else:
            side('Format et clé','Ce qui coûte vraiment','Relire tout le lac en texte demande 8,5 s, contre six dixièmes de seconde en Parquet. Regrouper par case échange 8 fois plus de données que par zone.','CSV 8,5 s    /    Parquet 0,6 s')
            screen('modeles')
    if i==22:
        if r<.50:
            side('Conclusion','La couleur précédente compte.','L’ancien propriétaire permet de distinguer une reprise d’une simple pose.','70 reprises contre zéro')
            compare()
        elif r<.81:
            side('Chaîne complète','Détecter, puis prévoir','Les reprises réciproques séparent le duel de la conquête. Un modèle appris sur les parties passées annonce ensuite les duels à venir.','Relecture du journal SQL')
            clip('replay',(r-.5)/.31)
        else:
            tx(800,269,'PIXELWAR',110,lime,True,align='mt')
            tx(800,441,'Merci pour votre attention',46,paper,True,align='mt')
            tx(800,662,'Voix de synthèse  •  Piper SIWIS, corpus Yamagishi et al.  •  CC BY 4.0',25,grey,align='mt')
            tx(800,716,'Apache Kafka    /    Spark Structured Streaming    /    PostgreSQL',23,grey,mono=True,align='mt')
    box(0,892,1600,8,slate,0)
    box(0,892,int(W*(timeline[i-1]['start']+t)/total),8,lime,0)
    return img
charge=list(csv.DictReader((out/'charge.csv').open(encoding='utf-8')))
# charge.csv couvre six paliers répétés trois fois : garder la première répétition
# du plus bas, d'un palier intermédiaire et du plus haut.
_paliers=sorted({int(r['cible_coups_s']) for r in charge})
charge=[next(r for r in charge if int(r['cible_coups_s'])==p and r['repetition']=='1')
        for p in (_paliers[0],_paliers[len(_paliers)//2],_paliers[-1])]
_echelle=max(float(r['debit_arbitre_coups_s']) for r in charge)
journal=json.loads((out/'duel.json').read_text(encoding='utf-8'))
recovery=str(json.loads((out/'reprise.json').read_text())['relance_et_rattrapage_secondes']).replace('.',',')
fed=json.loads((out/'federation.json').read_text(encoding='utf-8'))
passage=json.loads((out/'passage.json').read_text(encoding='utf-8'))
def generate():
    tmp=Path('.work/frames')
    tmp.mkdir(exist_ok=True)
    frames=[]
    for s in timeline:
        i=s['id']
        print('Scène',i,flush=True)
        if i in [2,9,22,1,6,10,11,14,19]:
            times=list(range(0,round(s['duration']*10),2))
        elif i in [3,8,12,17,18,20,21]:times=list(range(0,round(s['duration']*10),10))
        else:times=[round(s['duration']*10*k/4) for k in range(4)]
        for a in times:
            path=tmp/f'{i:02}-{a:03}.jpg'
            im=frame(i,a/(s['duration']*10),a/10,s['title'])
            im.save(path,quality=94,subsampling=0)
            frames.append((s['start']+a/10,path))
    if 'preview' in sys.argv:return
    lst=Path('.work/images.txt')
    with lst.open('w',encoding='utf-8') as f:
        for j,(start,path) in enumerate(frames):
            end=frames[j+1][0] if j+1<len(frames) else total
            f.write(f"file '{path.relative_to('.work').as_posix()}'\noption framerate 10\nduration {end-start:.1f}\n")
        f.write(f"file '{path.relative_to('.work').as_posix()}'\noption framerate 10\n")
    shutil.copyfile(voice/'narration.srt',out/'PixelWar.srt')
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),'-hide_banner','-loglevel','error','-y','-f','concat','-safe','0','-i',str(lst),'-i',str(voice/'narration.wav'),'-i',str(voice/'narration.srt'),
      '-map','0:v','-map','1:a','-map','2:s','-metadata:s:s:0','language=fra','-metadata:s:a:0','language=fra','-metadata','title=PixelWar | Dessin ou bataille ?',
      '-vf','fps=10,format=yuv420p','-c:v','libx264','-preset','veryfast','-crf','18','-threads','6','-c:a','aac','-b:a','96k','-c:s','mov_text','-t',str(total),'-movflags','+faststart',str(out/'PixelWar.mp4')],check=True)
if __name__=='__main__':generate()
