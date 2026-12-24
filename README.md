# PixelWar | TP 8 de Big Data

[![CI](https://github.com/Galdro-0/PixelWar/actions/workflows/ci.yml/badge.svg)](https://github.com/Galdro-0/PixelWar/actions/workflows/ci.yml)

**Comment distinguer un dessin collectif d’une bataille quand les deux produisent exactement 80 coups ?** PixelWar conserve l’ancien propriétaire de chaque case, puis mesure les reprises de territoire avec Kafka et Spark Structured Streaming.

**Version 2.** Une conquête à sens unique peut atteindre 50 % de reprises sans aucune riposte. La méthode C compte les reprises **dans chaque sens** pour chaque paire d’équipes, puis les combine par zone. Sur 1 200 épisodes de test distincts de la calibration, le score F1 passe de 0,39 pour la règle B du cahier des charges à **0,96 [0,95 ; 0,97]** pour C.

**Version 3.** Un modèle annonce les duels probables des quinze prochaines secondes. Quatre nœuds l’entraînent par **apprentissage fédéré** : chacun garde les coups de sa région et n’envoie que des poids dans Kafka. En laboratoire, la précision moyenne atteint 0,73, contre 0,74 en réunissant tous les coups et 0,27 pour la meilleure règle à une variable. Voir [Prévisions fédérées](#prévisions-fédérées).

**Version 4.** Spark construit un lac de données de 21,3 millions de coups et entraîne trois modèles MLlib. Le meilleur atteint une précision moyenne de 0,83 et prévoit aussi les duels en direct, à côté du modèle fédéré. Voir [Big Data avec Spark](#big-data-avec-spark).

L’application affiche les latences p50, p95 et p99, le retard de Spark sur Kafka et une chronologie des alertes. Les duels apparaissent sur la fresque. Les effets de jeu incluent des ondes de reprise, un classement animé, des sons désactivables et des vibrations sur téléphone. L’intégration continue vérifie les résultats fournis avec le projet.

## Nouveautés de l’application locale

- **Big Data**. Les étages du lac, la comparaison des modèles, l’effet du volume, des cœurs, du format et d’une zone trop chargée.
- **Prévisions**. Un sélecteur compare le modèle fédéré et Spark MLlib sur la manche en cours. La carte indique le risque de duel de chaque zone et l’onglet suit les quatre nœuds, les tours d’apprentissage et les duels anticipés.
- **Défi 60 s**. Choisissez une équipe dans l’arène et lancez le défi. Gardez au moins 25 des 100 cases de la zone (4, 4) à la fin. Les trois autres équipes y jouent chacune une fois par seconde. Les fenêtres connectées rejoignent la même équipe. Le classement porte sur les 100 cases de cette zone et le serveur contrôle chaque coup.
- **Fresque**. Utilisez les flèches et Entrée pour jouer au clavier. Maj et les flèches déplacent le curseur de dix cases. Les touches + et − règlent le zoom, 0 rétablit la vue complète. La souris permet de faire glisser la vue ou de zoomer avec Maj et la molette. Sur écran tactile, touchez une case puis confirmez. Le viseur recentre la cible du défi.
- **Analyse**. Cliquez sur une zone active ou une alerte pour la retrouver sur la carte actuelle. Ouvrez le détail du score C pour examiner chaque paire d’équipes. Les alertes antérieures indiquent les horaires des fenêtres concernées.
- **Banc d’essai**. Filtrez 3 600 épisodes synthétiques par lot et par famille. Le curseur de C recalcule la matrice de confusion et les mesures pour le lot choisi. Le seuil de Spark reste fixé à 2. Sur le lot de test, passer de 2 à 1 fait monter les fausses alertes de 12 à 99.
- **Replays**. Sautez à la prochaine reprise et choisissez une seconde manche dans le bilan pour comparer les coups, les joueurs, les cases, les reprises et le pic de réciprocité. Le bouton d’actualisation recharge l’historique. Le lecteur mémorise des états intermédiaires pour limiter le travail à chaque déplacement du curseur.

![Une partie avec quatre équipes](docs/guerre.jpg)

## Démarrer la démonstration

Le dossier contient l’interface déjà compilée. Pour jouer, il suffit de disposer d’un navigateur et de Docker avec Compose v2 en mode conteneurs Linux. La première installation télécharge les images et dépendances. Prévoir plusieurs minutes et une connexion Internet. Une fois les images construites, la démonstration fonctionne localement.

**Windows** — Extraire le dossier complet. Ouvrir Docker Desktop, puis double-cliquer sur **Lancer-PixelWar.cmd**. Quand Kafka et Spark répondent, le navigateur ouvre l’arène. Pour arrêter la plateforme, double-cliquer sur **Arreter-PixelWar.cmd**. Les parties sont conservées dans les volumes Docker.

**Terminal** — Dans le dossier qui contient `compose.yaml`, utiliser les commandes suivantes.

```sh
docker compose up -d --build
docker compose ps
```

Ouvrir [PixelWar](http://127.0.0.1:8765/) puis **Système**. Les trois voyants doivent être actifs. Le premier calcul Spark prend parfois quelques dizaines de secondes. Le conteneur `init-kafka` se termine normalement après avoir préparé le volume. Les onze autres services restent actifs : base, Kafka, API, Spark, Spark MLlib, routeur, agrégateur et quatre nœuds. Au repos, les nœuds, le routeur et l’agrégateur utilisent environ 30 Mo de mémoire chacun, `spark-ml` environ 1,5 Go pendant une manche. Sur une petite machine, `docker compose stop spark-ml` le coupe sans gêner le jeu ni le modèle fédéré.

- [Tableau d’analyse](http://127.0.0.1:8765/#analyse)
- [Prévisions fédérées](http://127.0.0.1:8765/#previsions)
- [Big Data avec Spark](http://127.0.0.1:8765/#bigdata)
- [Banc d’essai interactif](http://127.0.0.1:8765/#banc)
- [Replays et comparaison](http://127.0.0.1:8765/#replays)
- [Documentation interactive de l’API](http://127.0.0.1:8765/docs)
- [État de santé](http://127.0.0.1:8765/api/health)

Pour les lancements suivants, utiliser `docker compose up -d --no-build` pour réutiliser les images locales ou `docker compose stop` pour arrêter les services. Après un changement du code Python, relancer avec `--build`. La configuration réserve l’accès à la machine locale, avec un environnement de démonstration partagé et sans comptes. Les boutons de contrôle agissent sur la partie de tous les participants.

## Démonstration en moins de trois minutes

1. Dans **Arène**, ouvrir une nouvelle manche. Ouvrir un deuxième navigateur ou une fenêtre privée sur la même adresse. Choisir Azure à gauche et Crimson à droite. Donner à chaque joueur un pseudo distinct. Le château est un décor d’accueil qui disparaît au premier coup.
2. Sur la même case, jouer deux coups bleus et un rouge. Les deux vues doivent afficher trois coups, une reprise et une seule case occupée. Montrer l’événement dans **Système**.
3. Ouvrir **Analyse**, choisir **Dessin & duel**, confirmer. Le simulateur ouvre une manche vierge et démarre au prochain multiple de cinq secondes. Attendre 160 coups et la fin du calcul Spark. Ne pas intervenir pendant cette manche.
4. Comparer **Activité**, **Conflits** et **Duels**. La zone (2, 2) affiche 80 coups et 0 reprise. La zone (7, 2) affiche 80 coups, 70 reprises, soit 87,5 %, et 30 reprises réciproques. Le critère de volume signale deux zones, les critères B et C en signalent une. Exporter le CSV.
5. Toujours dans **Analyse**, lancer **Conquête & duel**. En (2, 2), Azure occupe 40 cases puis Crimson les reprend une seule fois : 80 coups et 50 % de reprises. **B signale les deux zones, C ne retient que le duel.** Survoler (2, 2) dans **Duels** : le détail montre 40 reprises dans un seul sens. La **Chronologie des alertes** nomme les rivaux du duel.
6. Dans **Simulateur**, sélectionner **Conquête**, régler le débit à 400 coups/s et la durée à 28 s, conserver la graine 42. Les équipes construisent leur territoire puis se disputent les frontières. Dans **Arène**, le bouton **Alertes** encadre en violet les zones en duel et en pointillés orange les zones signalées par B sous le seuil de C. Ouvrir **Système** pour suivre le retard de l’arbitre et de Spark, puis les latences p50, p95 et p99. Après l’arrêt du simulateur, ouvrir **Replays**, sélectionner la manche et lancer la lecture accélérée.
7. Pour les prévisions, prévoir deux ou trois Conquêtes de 55 s à 250 coups/s, avec des graines différentes, dans des manches successives. Ouvrir **Prévisions** pendant chacune. Le modèle de départ manque presque tous les duels. Les nœuds passent ensuite à « A appris », le numéro du modèle servi augmente et des alertes encadrées apparaissent avant les cases violettes de C. Lancer les premières manches avant l’enregistrement de la vidéo.

Pour commenter les résultats et préparer les questions, voir les [37 questions de soutenance](livrables/Questions-soutenance.md).

## Livrables

| Fichier | Contenu |
|---|---|
| [Rapport](livrables/Rapport-PixelWar.pdf) | Dix-sept pages sur le problème, les trois méthodes, le banc d’essai, l’apprentissage fédéré, Spark MLlib et le passage à l’échelle, la charge, les limites, les difficultés et l’usage de l’IA |
| [Rapport LaTeX](livrables/Rapport-PixelWar-LaTeX.pdf) | Dix-neuf pages, même travail en LaTeX, avec en plus la configuration de Kafka et de Spark, les variables du modèle et le protocole de reproduction. Source et notice dans [`rapport/`](rapport/) |
| [Vidéo de présentation V4](livrables/PixelWar.mp4) | 13 min 43 s, 22 scènes, commentaire français. Démonstration de l’application seule, sans page du rapport à l’écran. Reprend les scènes de la V1 et ajoute la méthode C, les prévisions fédérées, le lac Spark MLlib et le passage à l’échelle. La V1, de 10 min 29,8 s, reste dans son archive séparée |
| [Sous-titres](livrables/PixelWar.srt) et [texte](video/narration.md) | Sous-titres également intégrés au MP4, texte modifiable et [crédits de la voix](video/VOIX.md) |
| [Journal du duel](livrables/duel.json) et [fenêtres Spark](livrables/fenetres.csv) | Données du scénario témoin, avec heure et identifiants du journal |
| [Conquête & duel](livrables/conquete.json) et [fenêtres](livrables/conquete.csv) | Le piège de la méthode B, mesuré sur la chaîne réelle |
| [Évaluation](livrables/evaluation.csv) | Dix situations connues simulées sur dix zones, 615 coups, trois méthodes |
| [Banc d’essai](livrables/benchmark.json) et [épisodes](livrables/benchmark.csv) | 3 600 épisodes générés, calibration, test et stress, intervalles de confiance |
| [Charge](livrables/charge.csv) | Six paliers de 10 à 1 000 coups/s, trois répétitions chacun, latences et retards |
| [Fédération](livrables/federation.json) et [prévisions](livrables/federation.csv) | Comparaison en laboratoire, une ligne par fenêtre de test et de stress |
| [Adaptation](livrables/adaptation.json) et [essai en direct](livrables/federation-direct.json) | Huit manches successives simulées, puis cinq manches sur la chaîne réelle |
| [Lac](livrables/lac-jeu.json), [modèles MLlib](livrables/mllib-jeu.json) et [passage à l’échelle](livrables/passage.json) | Volumes de chaque étage, scores, effet du volume, cœurs, formats et déséquilibre |
| r/place : [lac](livrables/lac-rplace.json), [modèles](livrables/mllib-rplace.json) et [carte](livrables/rplace-carte.json) | Coups de vrais joueurs, scores des modèles et activité par zone |
| [Comparaison en direct](livrables/comparaison-direct.json) | Cinq manches prévues par les deux modèles |
| [Reprise](livrables/reprise.json) et [audit SQL](livrables/audit.csv) | Expérience d’interruption et comparaison indépendante de toutes les fenêtres de 36 manches |

La vidéo existante présente la version 1. Le dossier de l’application V2 ne contient pas les fichiers MP4 et SRT. Les données des essais sont synthétiques. Les mesures ont été obtenues sur un déploiement local avec un seul courtier Kafka et un seul arbitre. Le projet ne mesure pas les performances d’un cluster de production.

## Méthode et résultats

Une reprise correspond à un changement de propriétaire sur une case déjà occupée. La première occupation et les nouvelles actions de la même équipe comptent dans l’activité. Un doublon technique portant le même identifiant dans la manche est écarté.

- **Méthode A** — Alerte dès 40 coups dans une zone.
- **Méthode B** — Même seuil et au moins 50 % de reprises.
- **Méthode C** — Au moins 2 reprises réciproques dans la zone sur 30 s, toutes paires confondues. Pour chacune des six paires d’équipes, Spark retient le plus petit des deux nombres de reprises en sens opposés. Il additionne ensuite ces six minima.
- **Référence** — Les scénarios définissent les duels attendus avant l’envoi. Les étiquettes restent hors du flux transmis à Spark.

**Exemple avec quatre équipes.** Les Bleus et les Rouges se reprennent chacun une case. Les Verts et les Jaunes font de même dans la même zone et la même fenêtre. Chaque paire apporte 1 au score. Le total atteint 2 et C déclenche une alerte. Les reprises peuvent porter sur des pixels différents.

**En direct, sur dix situations construites à la main** (615 coups à travers toute la chaîne) :

| Règle | Vrais positifs | Fausses alertes | Duels manqués | Précision | Rappel | F1 |
|---|---:|---:|---:|---:|---:|---:|
| A | 4 | 4 | 1 | 50 % | 80 % | 61,5 % |
| B | 3 | 1 | 2 | 75 % | 60 % | 66,7 % |
| **C** | **5** | **0** | **0** | **100 %** | **100 %** | **100 %** |

**Le [banc d’essai](spark/README.md#banc-dessai-statistique) traite 3 600 épisodes générés** avec la fonction Spark de production. Les seuils calibrés sur 1 200 épisodes restent fixes pour les 1 200 épisodes de test et les 1 200 épisodes de stress. Pour le stress, le paramètre du bruit de Poisson varie de 6 à 15 au lieu de 0 à 6.

| Règle | F1 test [IC 95 %] | F1 stress |
|---|---:|---:|
| A · cahier, 40 coups | 0,423 [0,388 ; 0,456] | 0,436 |
| B · cahier, 40 coups et 50 % | 0,393 [0,350 ; 0,433] | 0,453 |
| B · calibrée, 5 coups et 30 % | 0,818 [0,794 ; 0,841] | 0,806 |
| **C · calibrée, 2 réciproques** | **0,959 [0,946 ; 0,971]** | **0,879** |

Sur le test, B calibrée signale 100 % des conquêtes à sens unique et des relais. À volume et taux de reprise identiques, elle ne peut pas les distinguer d’un duel. C détecte 72 % des mêlées cycliques à trois équipes. La variante D les détecte toutes, mais signale aussi tous les relais. Ces résultats mesurent la robustesse au bruit dans des épisodes synthétiques. Leur validité avec des joueurs humains reste à étudier.

**Charge.** Après un préchauffage, six paliers de 20 s ont été mesurés trois fois chacun, de 10 à 1 000 coups/s, la limite du simulateur. Les 114 600 coups des 18 manches ont été retrouvés par Spark. Médianes des trois mesures :

| Cible (coups/s) | Débit arbitré | Latence p50 | p95 (min – max) | p99 | Retard de Spark max. |
|---:|---:|---:|---:|---:|---:|
| 10 | 10,0 | 4 ms | 10 ms (10 – 19) | 16 ms | 117 msg |
| 50 | 48,6 | 5 ms | 14 ms (13 – 437) | 210 ms | 295 msg |
| 100 | 99,3 | 5 ms | 14 ms (11 – 16) | 33 ms | 577 msg |
| 250 | 247,2 | 6 ms | 251 ms (14 – 289) | 374 ms | 1 399 msg |
| 500 | 497,2 | 10 ms | 109 ms (48 – 234) | 372 ms | 2 904 msg |
| 1 000 | 985,8 | 41 ms | 476 ms (55 – 609) | 554 ms | 6 627 msg |

La latence va de l’acceptation HTTP à l’écriture de l’arbitre. La médiane reste sous 50 ms, mais la queue de distribution varie beaucoup d’une répétition à l’autre : une seule mesure par palier aurait été trompeuse. Le retard de Spark compte les résultats publiés que Spark n’a pas encore traités. L’analyse reste au plus à environ 7 s du jeu. Une expérience distincte a interrompu Spark pendant une simulation de quinze secondes : le jeu a traité 300 coups et Spark les a tous retrouvés 26,3 secondes après la commande de redémarrage. L’audit SQL de 36 manches, soit 155 575 coups, ne relève aucun écart, réciproques comprises.

![Simulation du seuil sur le lot de test](docs/banc.jpg)

## Prévisions fédérées

La méthode C constate un duel. Le modèle de l’onglet **Prévisions** estime s’il va commencer dans les quinze secondes. Le détail du protocole se trouve dans [federation/README.md](federation/README.md).

![Prévisions pendant une Conquête, après plusieurs manches d’apprentissage](docs/previsions.jpg)

**En laboratoire**, quatre nœuds reçoivent des familles d’épisodes différentes et en quantités inégales. Précision moyenne (aire sous la courbe précision-rappel) sur des épisodes jamais vus :

| Modèle | Test [IC 95 %] | Stress |
|---|---:|---:|
| Centralisé, tous les coups réunis | 0,739 [0,703 ; 0,773] | 0,695 |
| **Fédéré, seuls les poids circulent** | **0,732 [0,701 ; 0,764]** | **0,699** |
| Meilleur nœud isolé (Expansion) | 0,664 | 0,652 |
| Meilleure règle à une variable | 0,269 [0,248 ; 0,295] | 0,297 |

Les nœuds ont gardé 17,83 Mo de coups et échangé 0,56 Mo de poids en 80 tours.

**Dans le jeu**, ce modèle de laboratoire échoue d’abord. Les tours fédérés l’adaptent. Voici cinq manches Conquête sur la chaîne réelle, à 250 coups/s, en partant d’une installation neuve. Spark fournit les duels constatés :

| Manche | Duels anticipés | F1 des prévisions | Avance médiane | Modèle servi en fin de manche |
|---:|---:|---:|---:|---:|
| 1 | 3 / 36 | 0,05 | 15 s | v2 |
| 2 | 33 / 34 | 0,74 | 10 s | v4 |
| 3 | 34 / 36 | 0,70 | 10 s | v6 |
| 4 | 33 / 35 | 0,73 | 10 s | v8 |
| 5 | 35 / 35 | 0,86 | 15 s | v11 |

Sur dix suites simulées de huit manches, le F1 médian de la dernière manche atteint 0,80 pour le modèle fédéré, 0,75 pour des nœuds isolés, 0,74 pour une règle recalibrée avec les coups de tous les nœuds et 0,05 pour le modèle figé. À la deuxième manche, la règle reste devant (0,64 contre 0,17).

Les joueurs sont simulés et les cinq manches viennent du même générateur. Le modèle ne reçoit pas la position des zones. Ces résultats montrent une adaptation à ce type de partie, pas à des joueurs humains.

## Big Data avec Spark

Les nœuds fédérés apprennent sur quelques manches. Ici, Spark traite la même question sur **21,3 millions de coups** produits par le moteur du jeu, soit 2 400 parties. Le code et les commandes sont décrits dans [bigdata/README.md](bigdata/README.md), les résultats dans l’onglet **Big Data**.

![Lac de données, modèles et passage à l’échelle](docs/bigdata.jpg)

**Lac de données.** Les coups bruts (bronze) sont validés et rangés par heure en Parquet (argent). Spark en tire 2,1 millions d’exemples de seize variables (or). `test_bigdata.py` vérifie que ce calcul distribué donne exactement les valeurs du code Python des nœuds.

**Modèles MLlib.** Précision moyenne sur des coups jamais vus. Les deux dernières colonnes reprennent les épisodes de l’apprentissage fédéré :

| Modèle | Dernières heures du lac | F1 | Lot de test fédéré | Lot bruité |
|---|---:|---:|---:|---:|
| **Boosting d’arbres (GBT)** | 0,834 | 0,75 | 0,833 | 0,772 |
| Forêt aléatoire | 0,812 | 0,73 | 0,798 | 0,752 |
| Régression logistique | 0,606 | 0,61 | 0,518 | 0,523 |
| Modèle fédéré (rappel) | | | 0,732 | 0,699 |
| Meilleure règle à une variable | 0,313 | 0,55 | 0,269 | 0,297 |

Le boosting profite du volume : sa précision moyenne passe de 0,69 avec 4 395 exemples à 0,83 avec 1 474 848. La régression logistique plafonne à 0,61. La comparaison avec le modèle fédéré n’est pas à armes égales : MLlib a lu tous les coups et bien plus d’exemples.

**Passage à l’échelle**, sur une machine de 4 cœurs :

- 4 cœurs vont **3,43 fois** plus vite qu’un seul, sur 1,6 million de coups.
- De 0,5 à 20,8 millions de coups, le débit reste entre 105 000 et 157 000 coups/s : la durée suit le volume, sans décrochage.
- Compter les coups d’une heure : 7,29 s, 221,5 Mo lus en CSV contre 0,32 s, 0,2 Mo lus en Parquet.
- Quand 40 % des zones sont fondues en une seule, une clé de répartition plus fine raccourcit la plus longue tâche (9,6 s à 6,8 s), mais redistribue 216 Mo au lieu de 28. Le calcul complet passe de 10,5 s à 12,1 s. Le remède classique ne vaut pas son coût sur cette machine et n’a pas été retenu.

**De vrais joueurs.** Le même code lit l’historique publié par Reddit pour r/place : 11,8 millions de coups posés par 2,4 millions de personnes le 3 avril 2022, en 5,9 heures. Un centième des zones reçoit 22 % des coups. r/place n’a pas d’équipes : la couleur en tient lieu, et les durées sont multipliées par vingt.

| Modèle, jugé sur les dernières heures de r/place | Précision moyenne | F1 |
|---|---:|---:|
| Boosting appris sur r/place | 0,411 | 0,45 |
| Forêt aléatoire apprise sur r/place | 0,412 | 0,45 |
| Régression logistique apprise sur r/place | 0,392 | 0,44 |
| Meilleure règle à une variable | 0,264 | 0,36 |
| Modèle du jeu, appris sur des bots | 0,249 | 0,27 |
| Hasard | 0,135 | |

Les scores sont bien plus bas que sur le jeu : de vraies personnes sont moins prévisibles que nos bots. Les scores obtenus sur les parties simulées ne valent donc pas pour des joueurs humains.

**En direct**, le service `spark-ml` suit Kafka avec Structured Streaming et prévoit toutes les cinq secondes à partir des trente dernières. Sa dernière prévision a été écrite 2,6 s après la fin de sa fenêtre : ce retard se déduit des quinze secondes d’avance annoncées. Les premières fenêtres après un démarrage peuvent prendre une dizaine de secondes. Les deux modèles prévoient la même manche et sont jugés par la même requête. MLlib en a un peu moins à juger (716 à 811 prévisions par manche, contre environ 869), faute de prévoir toutes les fenêtres. Cinq Conquêtes à 250 coups/s, sur une installation neuve :

| Manche | Fédéré : duels anticipés | F1 | Spark MLlib : duels anticipés | F1 |
|---:|---:|---:|---:|---:|
| 1 | 2 / 36 | 0,04 | 36 / 36 | 0,87 |
| 2 | 34 / 34 | 0,80 | 34 / 34 | 0,84 |
| 3 | 34 / 36 | 0,69 | 35 / 36 | 0,80 |
| 4 | 34 / 35 | 0,75 | 33 / 35 | 0,82 |
| 5 | 34 / 35 | 0,84 | 34 / 35 | 0,83 |

MLlib connaît déjà ce type de partie, car le lac en contient 1 200 avec d’autres graines. Le modèle fédéré part du laboratoire et l’apprend en jouant.

## Parcours du code

```text
React + Canvas ── HTTP ──► FastAPI ◄── simulateur Python
                              │
                       Kafka pixel.actions
                              │ clé par manche et pixel
                           arbitre ──► PostgreSQL (grille et journal)
                              │              │
                       Kafka pixel.resolved  └── relecture ordonnée
                         │            │
                  WebSocket       Spark Structured Streaming
                         │            │
                       arène     PostgreSQL zone_metrics ──► cartes, alertes et CSV

Kafka pixel.resolved ──► routeur ──► pixel.region.0 à 3 ──► quatre nœuds, un journal privé chacun
                                                               │ poids      ▲ modèle
                                                               ▼            │
                                                            agrégateur ─────┘ ──► PostgreSQL ──► Prévisions

moteur du jeu ──► lac Parquet ──► variables Spark ──► MLlib ──► modèle
                                                                  │
Kafka pixel.resolved, 30 dernières secondes ──► spark-ml ◄────────┘ ──► PostgreSQL ──► Prévisions
```

| Dossier | Rôle |
|---|---|
| [web](web/) | Interface React et TypeScript, illustration originale, Canvas et graphiques SVG. Le serveur monte `web/dist` en lecture seule. |
| [api/main.py](api/main.py) et [api/arena.py](api/arena.py) | Requêtes HTTP, validation, cycle de la manche, moteur de simulation et WebSocket |
| [api/game.py](api/game.py) et [api/rules.py](api/rules.py) | Règles de propriété, défi chronométré, quatre scénarios reproductibles et seuils des trois méthodes, source unique de l’API, de l’interface et des contrôles |
| [api/pipeline.py](api/pipeline.py) | Producteur et consommateurs Kafka, clé `match_id:x:y`, transmission des décisions |
| [api/storage.py](api/storage.py) et [schéma SQL](api/schema.sql) | Mise à jour transactionnelle de la grille et du journal, file des coups restant à publier |
| [spark](spark/README.md) | Flux Kafka, validation, déduplication, fenêtres, flux de reprises orientés, écriture des totaux et banc d’essai statistique |
| [federation](federation/README.md) | Routeur, nœuds et agrégateur, variables, modèle NumPy, FedAvg et deux expériences |
| [bigdata](bigdata/README.md) | Lac de données, variables distribuées, modèles MLlib, passage à l’échelle et prévision en direct |
| [tests](tests/) | Expériences reproductibles, mesures et contrôle des données du dossier de remise |
| [.github/workflows/ci.yml](.github/workflows/ci.yml) | Contrôle hors ligne, tests de l’API avec PostgreSQL, compilation de l’interface, tests Spark, banc réduit et plateforme complète |

Chaque topic compte trois partitions et conserve les événements pendant sept jours par défaut. Le replay de l’interface repose sur la séquence PostgreSQL, ce qui permet de reconstruire les scores même après la période de conservation Kafka. L’arbitre et le service de publication sont intégrés à l’API. Conserver un seul processus d’API pour cette version.

**Interpréter les cartes.** Les zones font 10 × 10 pixels. Spark travaille en temps événementiel avec des fenêtres de 30 s et un pas de 5 s, sur des micro-lots demandés toutes les 2 s. Chaque coup contribue à six fenêtres. Pour vérifier les totaux, sélectionner une seule fin de fenêtre couvrant tout le scénario. L’affichage garde la dernière fenêtre utile quand le jeu s’arrête. Le premier aperçu peut être partiel. Les données peuvent encore être corrigées avant la progression du seuil de retard de 120 s.

## Vérifier et reproduire

Les contrôles hors ligne fonctionnent avec Python 3.10 ou plus récent, sans Docker ni dépendance à installer.

```sh
python tests/test_regles.py
python tests/test_defi.py
python tests/verifier.py
```

`verifier.py` recalcule aussi les 17 421 prévisions du laboratoire et les scores d’adaptation. `test_defi.py` vérifie les 180 coups prévus, les quatre choix d’équipe et les limites de la zone. `test_regles.py` teste la méthode C sur plusieurs paires et compare ses décisions aux épisodes de `benchmark.csv`. `verifier.py` recalcule les fenêtres du duel, les décisions, les matrices de confusion et le seuil C, puis contrôle les résultats de charge, de reprise et d’audit SQL.

Sur une installation active, la première commande teste les règles du jeu et le stockage dans un schéma PostgreSQL temporaire. La deuxième vérifie Spark avec un point de reprise isolé et la troisième exécute le banc d’essai.

```sh
docker compose exec api python -m unittest -v test_game
docker compose run --rm --no-deps spark /opt/pixelwar/test_stream.py
docker compose run --rm --no-deps -v ./livrables:/out spark /opt/pixelwar/benchmark.py
docker compose run --rm --no-deps agregateur test_federation.py
docker compose run --rm --no-deps spark-ml /opt/pixelwar/test_bigdata.py
docker compose run --rm --no-deps -v ./livrables:/out agregateur experience.py
docker compose run --rm --no-deps -v ./livrables:/out agregateur adaptation.py
```

Le banc d’essai dure environ 30 secondes et remplace `benchmark.csv` et `benchmark.json`. Après une modification des données, exécuter `npm --prefix web ci` puis `npm --prefix web run build` pour actualiser le CSV embarqué dans l’interface.

Les commandes suivantes ouvrent de nouvelles manches. Les exécuter séparément et laisser les autres joueurs au repos. Les chemins de sortie indiqués préservent les mesures du rapport. Le test de reprise interrompt volontairement le conteneur Spark, le relance, puis actualise `livrables/reprise.json`.

```sh
docker compose exec -e RUN_LIVE=1 api python -m unittest -v test_live
python tests/temoin.py --sortie .work/temoin
python tests/evaluation.py --sortie evaluation-locale.csv
python tests/charge.py --sortie charge-locale.csv
python tests/reprise.py
python tests/federation_direct.py --sortie federation-locale.json
```

`tests/temoin.py` rejoue **Dessin & duel** et **Conquête & duel**, vérifie les trois décisions et place les journaux de ces nouveaux essais dans `.work/temoin`. `tests/charge.py` dure environ huit minutes. Ne jouer sur aucun onglet pendant ces mesures : un coup extérieur invalide le palier. Après le rattrapage de Spark, exécuter ce contrôle PowerShell. La colonne `ecarts` doit valoir zéro, y compris pour les reprises réciproques.

```powershell
Get-Content -Raw spark/audit.sql | docker compose exec -T db psql -U pixel -d pixel
```

Les tests facultatifs `python tests/parcours.py` et `python tests/parcours_defi.py` utilisent Playwright et Chromium. Ils créent des manches et doivent être exécutés séparément. Le premier contrôle les interactions, le résultat de Spark, le banc, les téléchargements et les huit onglets sur quatre tailles d’écran. Le second joue un défi de 60 secondes jusqu’au résultat final. Installer dans un environnement Python dédié avec `python -m pip install playwright` puis `python -m playwright install chromium --only-shell`.

## Maintenance et dépannage

- **Port déjà utilisé** — Sous PowerShell, utiliser `$env:PIXEL_PORT='8766'` avant de démarrer Compose. Ouvrir ensuite [le port alternatif](http://127.0.0.1:8766/). Les scripts de test utilisent la valeur par défaut sauf option `--host` pour la charge et l’évaluation ou variable `PIXEL_URL` pour le test navigateur.
- **Spark en attente** — Vérifier `docker compose logs --tail 40 spark`, puis `docker compose logs --tail 30 api kafka`. Le voyant suit un signal de vie. La fenêtre affichée indique la fraîcheur des calculs.
- **Prévisions vides** — Elles n’existent que pour les zones actives et disparaissent après vingt secondes. Vérifier `docker compose logs --tail 20 routeur noeud-0 agregateur`.
- **Repartir d’un modèle neuf** — `docker compose down -v` efface les parties, les journaux des nœuds et le modèle appris.
- **Manche terminée** — Choisir **Nouvelle manche** pour recommencer sur une grille vierge. Les anciens coups restent accessibles dans les replays des 50 dernières manches.
- **Coexistence avec la V1** — Le projet Compose `pixelwar-v2` utilise ses propres volumes. La V1 et ses parties restent séparées. Si elle utilise déjà le port 8765, l’arrêter depuis son dossier ou régler `PIXEL_PORT` sur un port libre avant de démarrer la V2.
- **Carte hachurée** — Spark a plus de huit secondes de retard sur le jeu. Les zones sans mesure sont alors inconnues, et non calmes. Consulter **Système**.
- **Modifier l’interface** — Dans `web`, lancer `npm ci` puis `npm run build` avec une version récente de Node.js. Recharger le navigateur. La compilation utilise TypeScript et Vite.
- **Reproduire les supports** — Les captures fixes du rapport sont dans `docs`. Installer `reportlab` et `Pillow`, puis lancer `python tools/rapport.py`. Les scripts du montage sont fournis dans `tools` et `video`. Pour refaire les séquences sur Windows, avec Playwright et Spark actifs, lancer dans l’ordre `python tools/capture.py jeu`, `duel`, `methodeC`, `v4`, puis `prevision 3`. Les deux premiers remplacent les exports du duel ; `methodeC` filme les cartes B et C du scénario Conquête & duel, `v4` les onglets Prévisions, Big Data et Banc d’essai, et `prevision` enchaîne des Conquêtes pour que le modèle fédéré ait appris avant la prise. Suivre [la notice de la voix](video/VOIX.md) puis exécuter `python tools/montage.py` avec Pillow et imageio-ffmpeg. La vidéo livrée reste lisible sans ces outils.

L’identité de l’équipe n’a pas été renseignée. Les versions 2 et 3 ont été réalisées avec Claude (Anthropic), comme l’indique la section du rapport consacrée à l’IA. Avant un dépôt nominatif, joindre les noms demandés par l’établissement. La section finale du rapport documente la contribution des assistants et explique le traitement d’un doublon. Les étudiants doivent pouvoir justifier personnellement les choix techniques et les résultats.
