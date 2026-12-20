# PixelWar | TP 8 de Big Data

**Comment distinguer un dessin collectif d’une bataille quand les deux produisent exactement 80 coups ?** PixelWar conserve l’ancien propriétaire de chaque case, puis mesure les reprises de territoire avec Kafka et Spark Structured Streaming.

![Une partie avec quatre équipes](docs/guerre.jpg)

## Démarrer la démonstration

Le dossier contient l’interface déjà compilée. Pour jouer, il suffit de disposer d’un navigateur et de Docker avec Compose v2 en mode conteneurs Linux. La première installation télécharge les images et dépendances. Prévoir plusieurs minutes et une connexion Internet. Une fois les images construites, la démonstration fonctionne localement.

**Windows** — Extraire le dossier complet. Ouvrir Docker Desktop, puis double-cliquer sur **Lancer-PixelWar.cmd**. Quand Kafka et Spark répondent, le navigateur ouvre l’arène. Pour arrêter la plateforme, double-cliquer sur **Arreter-PixelWar.cmd**. Les parties sont conservées dans les volumes Docker.

**Terminal** — Dans le dossier qui contient `compose.yaml`, utiliser les commandes suivantes.

```sh
docker compose up -d --build
docker compose ps
```

Ouvrir [PixelWar](http://127.0.0.1:8765/) puis **Système**. Les trois voyants doivent être actifs. Le premier calcul Spark prend parfois quelques dizaines de secondes. Le conteneur `init-kafka` se termine normalement après avoir préparé le volume. Les quatre autres services restent actifs.

- [Tableau d’analyse](http://127.0.0.1:8765/#analyse)
- [Documentation interactive de l’API](http://127.0.0.1:8765/docs)
- [État de santé](http://127.0.0.1:8765/api/health)

Pour les lancements suivants, utiliser `docker compose up -d --no-build` pour réutiliser les images locales ou `docker compose stop` pour arrêter les services. Après un changement du code Python, relancer avec `--build`. La configuration réserve l’accès à la machine locale, avec un environnement de démonstration partagé et sans comptes. Les boutons de contrôle agissent sur la partie de tous les participants.

## Démonstration en moins de trois minutes

1. Dans **Arène**, ouvrir une nouvelle manche. Ouvrir un deuxième navigateur ou une fenêtre privée sur la même adresse. Choisir Azure à gauche et Crimson à droite. Donner à chaque joueur un pseudo distinct. Le château est un décor d’accueil qui disparaît au premier coup.
2. Sur la même case, jouer deux coups bleus et un rouge. Les deux vues doivent afficher trois coups, une reprise et une seule case occupée. Montrer l’événement dans **Système**.
3. Ouvrir **Analyse**, choisir **Dessin & duel**, confirmer. Le simulateur ouvre une manche vierge et démarre au prochain multiple de cinq secondes. Attendre 160 coups et la fin du calcul Spark. Ne pas intervenir pendant cette manche.
4. Comparer **Activité** et **Conflits**. La zone (2, 2) affiche 80 coups et 0 reprise. La zone (7, 2) affiche 80 coups et 70 reprises, soit 87,5 %. Le critère de volume signale deux zones, le critère combiné en signale une. Exporter le CSV.
5. Dans **Simulateur**, sélectionner **Conquête**, régler le débit à 400 coups/s et la durée à 28 s, conserver la graine 42. Les équipes construisent leur territoire puis se disputent les frontières. Après l’arrêt du simulateur, ouvrir **Replays**, sélectionner la manche et lancer la lecture accélérée. Le journal JSON et le graphique des territoires sont disponibles à droite.

Pour commenter les résultats et préparer les questions, voir les [16 questions de soutenance](livrables/Questions-soutenance.md).

## Livrables

| Fichier | Contenu |
|---|---|
| [Rapport](livrables/Rapport-PixelWar.pdf) | Neuf pages sur le problème, les méthodes, les résultats, les limites, les difficultés et l’usage de l’IA |
| [Vidéo de présentation](livrables/PixelWar.mp4) | 10 min 29,8 s, démonstration de l’application et du rapport, commentaire français de synthèse |
| [Sous-titres](livrables/PixelWar.srt) et [texte](video/narration.md) | Sous-titres également intégrés au MP4, texte modifiable et [crédits de la voix](video/VOIX.md) |
| [Journal du duel](livrables/duel.json) et [fenêtres Spark](livrables/fenetres.csv) | Données du scénario témoin, avec heure et identifiants du journal |
| [Évaluation](livrables/evaluation.csv) | Dix situations connues simulées sur dix zones, 615 coups |
| [Charge](livrables/charge.csv) | Trois manches de vingt secondes sur la chaîne réelle |
| [Reprise](livrables/reprise.json) et [audit SQL](livrables/audit.csv) | Expérience d’interruption et comparaison indépendante de toutes les fenêtres de douze manches |

Le graphique du replay et les compteurs comparatifs de l’analyse dans la version finale complètent les captures réalisées pendant les essais. Les données des essais sont synthétiques. Les mesures ont été obtenues sur un déploiement local avec un seul courtier Kafka et un seul arbitre. Le projet ne mesure pas les performances d’un cluster de production.

## Méthode et résultats

Une reprise correspond à un changement de propriétaire sur une case déjà occupée. La première occupation et les nouvelles actions de la même équipe comptent dans l’activité. Un doublon technique portant le même identifiant dans la manche est écarté.

- **Méthode A** — Alerte dès 40 coups dans une zone.
- **Méthode B** — Même seuil et au moins 50 % de reprises.
- **Référence** — Les scénarios définissent les duels attendus avant l’envoi. Les étiquettes restent hors du flux transmis à Spark.

| Règle | Vrais positifs | Fausses alertes | Duels manqués | Précision | Rappel | F1 |
|---|---:|---:|---:|---:|---:|---:|
| A | 4 | 4 | 1 | 50 % | 80 % | 61,5 % |
| B | 3 | 1 | 2 | 75 % | 60 % | 66,7 % |

La méthode B écarte trois fausses alertes. Elle manque aussi un duel mêlé à un dessin. Les deux règles confondent la conquête à sens unique avec un duel et ignorent le duel lent. Ces dix cas ont été construits pour tester des comportements particuliers.

Les trois paliers ont donné 9,95, 49,54 et 99,39 coups arbitrés par seconde pour des cibles de 10, 50 et 100. Les 3 200 coups ont été retrouvés par Spark. Une expérience distincte a interrompu Spark pendant une simulation de quinze secondes. Le jeu a traité 300 coups et Spark les a tous retrouvés en 17,6 secondes à partir de la commande de redémarrage.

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
```

| Dossier | Rôle |
|---|---|
| [web](web/) | Interface React et TypeScript, illustration originale, Canvas et graphiques SVG. Le serveur monte `web/dist` en lecture seule. |
| [api/main.py](api/main.py) et [api/arena.py](api/arena.py) | Requêtes HTTP, validation, cycle de la manche, moteur de simulation et WebSocket |
| [api/game.py](api/game.py) | Règles de propriété et trois scénarios reproductibles |
| [api/pipeline.py](api/pipeline.py) | Producteur et consommateurs Kafka, clé `match_id:x:y`, transmission des décisions |
| [api/storage.py](api/storage.py) et [schéma SQL](api/schema.sql) | Mise à jour transactionnelle de la grille et du journal, file des coups restant à publier |
| [spark](spark/README.md) | Flux Kafka, validation, déduplication, fenêtres et écriture des totaux en base |
| [tests](tests/) | Expériences reproductibles, mesures et contrôle des données du dossier de remise |

Chaque topic compte trois partitions et conserve les événements pendant sept jours par défaut. Le replay de l’interface repose sur la séquence PostgreSQL, ce qui permet de reconstruire les scores même après la période de conservation Kafka. L’arbitre et le service de publication sont intégrés à l’API. Conserver un seul processus d’API pour cette version.

**Interpréter les cartes.** Les zones font 10 × 10 pixels. Spark travaille en temps événementiel avec des fenêtres de 30 s et un pas de 5 s, sur des micro-lots demandés toutes les 2 s. Chaque coup contribue à six fenêtres. Pour vérifier les totaux, sélectionner une seule fin de fenêtre couvrant tout le scénario. L’affichage garde la dernière fenêtre utile quand le jeu s’arrête. Le premier aperçu peut être partiel. Les données peuvent encore être corrigées avant la progression du seuil de retard de 120 s.

## Vérifier et reproduire

Le contrôle hors ligne fonctionne avec Python 3.10 ou plus récent, sans Docker ni dépendance à installer.

```sh
python tests/verifier.py
```

Pour vérifier l’installation active, utiliser les tests suivants. Le premier utilise un schéma temporaire et le deuxième un point de reprise isolé.

```sh
docker compose exec api python -m unittest -v test_game
docker compose run --rm --no-deps spark /opt/pixelwar/test_stream.py
```

Les commandes suivantes ouvrent de nouvelles manches. Les exécuter séparément et laisser les autres joueurs au repos. Les chemins de sortie indiqués préservent les mesures du rapport. Le test de reprise interrompt volontairement le conteneur Spark, le relance, puis actualise `livrables/reprise.json`.

```sh
docker compose exec -e RUN_LIVE=1 api python -m unittest -v test_live
python tests/evaluation.py --sortie evaluation-locale.csv
python tests/charge.py --sortie charge-locale.csv
python tests/reprise.py
```

Après le rattrapage de Spark, exécuter ce contrôle PowerShell. La colonne `ecarts` doit valoir zéro.

```powershell
Get-Content -Raw spark/audit.sql | docker compose exec -T db psql -U pixel -d pixel
```

Le test facultatif `python tests/parcours.py` utilise Playwright et Chromium. Il contrôle les interactions réelles, le résultat de Spark, les téléchargements et les cinq onglets sur trois dimensions d’écran. Installer dans un environnement Python dédié avec `python -m pip install playwright` puis `python -m playwright install chromium --only-shell`.

## Maintenance et dépannage

- **Port déjà utilisé** — Sous PowerShell, utiliser `$env:PIXEL_PORT='8766'` avant de démarrer Compose. Ouvrir ensuite [le port alternatif](http://127.0.0.1:8766/). Les scripts de test utilisent la valeur par défaut sauf option `--host` pour la charge et l’évaluation ou variable `PIXEL_URL` pour le test navigateur.
- **Spark en attente** — Vérifier `docker compose logs --tail 40 spark`, puis `docker compose logs --tail 30 api kafka`. Le voyant suit un signal de vie. La fenêtre affichée indique la fraîcheur des calculs.
- **Manche terminée** — Choisir **Nouvelle manche** pour recommencer sur une grille vierge. Les anciens coups restent accessibles dans les replays des 50 dernières manches.
- **Modifier l’interface** — Dans `web`, lancer `npm ci` puis `npm run build` avec une version récente de Node.js. Recharger le navigateur. La compilation utilise TypeScript et Vite.
- **Reproduire les supports** — Les captures fixes du rapport sont dans `docs`. Installer `reportlab` et `Pillow`, puis lancer `python tools/rapport.py`. Les scripts du montage sont fournis dans `tools` et `video`. Pour refaire les séquences de jeu sur Windows, lancer `python tools/capture.py jeu` puis `python tools/capture.py duel` avec Playwright et Spark actifs. Ces scripts remplacent les exports du duel. Suivre [la notice de la voix](video/VOIX.md) puis exécuter `python tools/montage.py` avec Pillow, PyMuPDF et imageio-ffmpeg. La vidéo livrée reste lisible sans ces outils.

L’identité de l’équipe n’a pas été renseignée. Avant un dépôt nominatif, joindre les noms demandés par l’établissement. La section finale du rapport documente la contribution des assistants et explique le traitement d’un doublon. Les étudiants doivent pouvoir justifier personnellement les choix techniques et les résultats.
