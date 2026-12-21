# Analyse des conflits avec Spark

Le programme `stream.py` lit les coups confirmés dans le topic Kafka `pixel.resolved`. Les boutons du jeu et le simulateur produisent les mêmes événements. Spark reçoit le résultat de chaque coup, sans étiquette indiquant le scénario ou la présence attendue d’un conflit.

## Lancer et vérifier

Depuis la racine du projet, démarrer la pile avec `docker compose up -d --build`. Le conteneur Spark attend que l’API ait initialisé les topics et le schéma PostgreSQL. Pour vérifier les calculs séparément, utiliser l’image déjà construite.

```sh
docker compose run --rm --no-deps spark /opt/pixelwar/test_stream.py
```

Ce test déclenche deux requêtes successives de **Structured Streaming** sur deux lots de fichiers JSON locaux. Il ne touche ni au topic du jeu ni au point de reprise de la partie. Il vérifie les deux zones du scénario témoin, une conquête à sens unique, la reprise du traitement, les doublons, les coordonnées et les équipes invalides et les bornes des fenêtres. La dernière ligne doit commencer par `OK · dessin 80/0, duel 80/70 dont 30 réciproques`.

Pour observer les données réellement reçues de Kafka pendant une partie, utiliser les commandes suivantes.

```sh
docker compose logs --tail 30 spark
docker compose exec db psql -U pixel -d pixel -c "SELECT * FROM spark_status;"
docker compose exec db psql -U pixel -d pixel -c "SELECT match_id, to_timestamp(window_end / 1000) AS fin, zx, zy, actions, captures, reciprocal, flows FROM zone_metrics ORDER BY updated_ms DESC, window_end LIMIT 12;"
```

Pour vérifier toutes les fenêtres avec un calcul indépendant, exécuter la commande PowerShell suivante une fois la simulation terminée et le flux entièrement traité.

```powershell
Get-Content -Raw spark/audit.sql | docker compose exec -T db psql -U pixel -d pixel
```

La colonne `ecarts` compte les paires zone-fenêtre manquantes, supplémentaires ou différentes du journal des coups, y compris pour les reprises réciproques, recalculées en SQL à partir des flux orientés. Pendant une simulation, des écarts provisoires sont possibles entre le dernier coup arbitré et l’écriture de son agrégat.

## Lire une mesure

- `ts` est l’heure du coup en millisecondes UTC, fixée côté serveur. Un identifiant republié par la boîte d’envoi conserve son horodatage. Spark déduplique sur la manche, l’identifiant du coup et son heure.
- `zx` et `zy` valent les coordonnées du pixel divisées par dix et arrondies à l’entier inférieur. Les zones vont de 0 à 9 sur chaque axe.
- Pour une fin de fenêtre `E`, compter les coups dans `[E − 30 000, E[`. Les fins de fenêtre sont alignées sur des multiples de 5 000 ms. Un coup à la borne de fin appartient à la fenêtre suivante.
- `actions` compte tous les coups valides distincts. `captures` compte ceux qui ont changé le propriétaire d’une case déjà occupée. Une pose sur une case de la même équipe compte comme action.
- `flows` contient douze compteurs de reprises orientées, dans l’ordre de `FLOWS` : Azure reprend à Crimson, Azure reprend à Emerald, et ainsi de suite. `reciprocal` additionne, pour chacune des six paires d’équipes, le plus petit des deux sens. Le duel témoin donne 40 reprises rouges et 30 bleues, donc 30 réciproques. Une conquête à sens unique donne 0.
- Les douze compteurs sont des sommes conditionnelles de la même agrégation. Spark n’enchaîne donc pas deux agrégations avec état, ce que le mode `update` interdit. Les réciproques sont une simple projection du résultat.
- Le taux de reprise vaut `100 × captures / actions` pour une zone active. Les alertes sont calculées à la lecture des mesures avec les seuils de `api/rules.py`. L’absence de ligne pour une zone indique zéro action si le traitement est à jour.

**Une action contribue à six fenêtres qui se chevauchent.** Additionner les lignes de tout l’export compterait donc plusieurs fois chaque coup. Comparer deux zones sur la même fin de fenêtre. Un lot émet les valeurs provisoires des fenêtres concernées, y compris celles dont la fin est encore à venir.

## Exploitation

Les micro-lots démarrent au mieux toutes les deux secondes. Le calcul est piloté par l’heure de l’événement. Un retard de deux minutes par rapport au plus grand horodatage observé est toléré par le watermark. Les événements plus anciens peuvent être écartés. Le filtrage rejette les dates de plus de trente secondes dans le futur pour éviter de faire avancer ce seuil par erreur.

Le volume `/checkpoint` conserve les offsets Kafka et les états des agrégations. La version 2 ajoute des colonnes d’état et utilise donc le dossier `/checkpoint/pixelwar-v2` : au premier lancement, Spark relit les événements encore conservés par Kafka et réécrit les mêmes totaux, complétés des réciproques. Une reprise lit les offsets enregistrés. Sur un premier lancement, Spark part des plus anciens événements encore disponibles. PostgreSQL reçoit une mise à jour des totaux par manche, fenêtre et zone. Rejouer un micro-lot remplace les mêmes compteurs et ne les additionne pas.

La table `spark_status` indique l’heure de vie de la requête, les détails du dernier lot non vide et un résumé de `lastProgress` : débits d’entrée et de traitement, durée du micro-lot, watermark, lignes d’état et offsets traités. L’API compare ces offsets aux derniers offsets de `pixel.resolved` pour afficher le retard réel de Spark dans **Système**. Le statut est aussi écrit dans la transaction des agrégats, pour mesurer le retard de l’analyse sans attendre le signal de vie. Le champ `rows` y compte des lignes de mesure. Le champ `max_ts` indique le dernier horodatage de coup agrégé. Une requête active peut avoir du retard. Le redémarrage de la JVM et le premier calcul demandent davantage de temps que les lots suivants.

L’exécution locale utilise deux fils de calcul et trois partitions de mélange. Le programme ne rapatrie sur le pilote que les agrégats modifiés. Pour plusieurs milliers de manches simultanées, il faudrait répartir les écritures PostgreSQL entre partitions et utiliser un stockage de points de reprise partagé.

## Comparer les détecteurs en direct

Depuis la racine, lancer la commande ci-dessous quand les quatre services sont actifs. Le script ouvre une nouvelle manche. Laisser le simulateur et les autres joueurs au repos pendant l’envoi.

```sh
python tests/evaluation.py --seed 42 --sortie evaluation-locale.csv
```

Le script envoie 615 coups via l’API. Les dix zones sont choisies sans répétition. Dans chacune, une séquence différente est jouée, puis une **même fenêtre Spark** couvrant les dix séquences est recherchée dans l’export. Le script vérifie le nombre d’actions et de reprises de chaque scénario avant de produire le tableau.

Les cinq cas positifs incluent un duel lent et un duel mêlé à un dessin. Les cinq cas négatifs incluent deux équipes voisines qui ne se disputent aucune case et une conquête à sens unique. Par convention, on recherche des **reprises réciproques**. Une conquête à sens unique peut avoir un taux de reprise élevé sans correspondre à cette définition.

- La méthode A déclenche une alerte à partir de 40 actions.
- La méthode B ajoute au seuil de 40 actions un minimum de 50 % de reprises.
- La méthode C déclenche une alerte dès que `reciprocal ≥ 2` dans une zone et une fenêtre de 30 s, sans seuil de volume. La calibration ci-dessous fixe ce seuil pour les six paires réunies.

Avec 7 reprises bleues sur les Rouges et 1 rouge sur les Bleus, la première paire apporte `min(7, 1) = 1`. Si les Verts et les Jaunes se reprennent aussi chacun une case dans la même zone et la même fenêtre, le score atteint `1 + 1 = 2`. C déclenche alors une alerte. Un cycle où les Bleus reprennent aux Rouges, les Rouges aux Verts et les Verts aux Bleus donne 0 si aucune paire n’échange dans les deux sens.

Résultat sur la chaîne réelle : A donne VP 4, FP 4, FN 1. B donne VP 3, FP 1, FN 2. C donne VP 5, FP 0, FN 0. Le script vérifie aussi que les réciproques mesurées par Spark égalent celles d’un arbitrage hors ligne des mêmes séquences.
- Chaque ligne du fichier vaut une observation dans la matrice de confusion. Un même coup ne crée donc pas six observations.

Modifier la graine change les emplacements du scénario. Les totaux attendus restent identiques. Cette expérience contrôlée permet d’expliquer les erreurs des deux règles. Elle ne permet pas d’estimer leurs performances sur des parties humaines inédites.

## Banc d’essai statistique

Les dix cas précédents ont été construits à la main. Pour estimer les erreurs avec une marge connue, `benchmark.py` exécute **la même fonction `metrics()`** sur 3 600 épisodes générés, soit environ 190 000 coups. Aucun courtier n’est nécessaire.

```sh
docker compose run --rm --no-deps -v ./livrables:/out spark /opt/pixelwar/benchmark.py
```

1. **Étiquettes fixées avant la génération.** Onze familles, dont six négatives (dessin, retouche, voisins, conquête à sens unique, relais à trois équipes, activité dispersée) et cinq positives (duel, duel lent, duel mêlé à un dessin, mêlée à trois équipes, duel plus long que la fenêtre). Chaque zone reçoit un épisode, avec une durée, une largeur, un nombre de passages et un bruit de Poisson aléatoires.
2. **Arbitrage identique au jeu**, puis agrégation par Spark en Structured Streaming. Le script vérifie que chaque coup apparaît dans exactement six fenêtres.
3. **Décision par épisode.** Une méthode alerte si une fenêtre quelconque de la zone vérifie sa règle. Le délai est mesuré jusqu’à la fin de la première fenêtre en alerte : c’est une borne supérieure, au plus cinq secondes au-dessus du déclenchement en mode `update`.
4. **Calibration puis test.** Les variantes calibrées maximisent F1 sur 1 200 épisodes. Leurs seuils restent fixes sur les 1 200 épisodes de test générés avec d’autres graines, puis sur les 1 200 épisodes de **stress**. Le paramètre λ du bruit de Poisson est tiré uniformément entre 0 et 6 pour la calibration et le test, entre 6 et 15 pour le stress. Les seuils du cahier des charges restent inchangés.
5. **Incertitude.** Intervalles de Wilson à 95 % pour la précision et le rappel, bootstrap de 2 000 tirages pour F1, test exact de McNemar pour comparer deux méthodes sur les mêmes épisodes.

| Méthode, seuils | F1 test [IC 95 %] | F1 stress | Point faible observé |
|---|---:|---:|---|
| A · 40 coups (cahier) | 0,423 [0,388 ; 0,456] | 0,436 | Ignore le duel lent, signale le dessin |
| B · 40 coups et 50 % (cahier) | 0,393 [0,350 ; 0,433] | 0,453 | Manque les petits duels, signale la conquête |
| A calibrée · 5 coups | 0,625 | 0,625 | Dégénère en « toujours alerter » |
| B calibrée · 5 coups et 30 % | 0,818 [0,794 ; 0,841] | 0,806 | 100 % de fausses alertes sur conquêtes et relais |
| **C calibrée · 2 réciproques** | **0,959 [0,946 ; 0,971]** | **0,879** | Mêlée cyclique à trois équipes, 72 % détectées |
| D exploratoire · engagement ≥ 4 | 0,894 [0,875 ; 0,912] | 0,808 | Détecte la mêlée mais signale tous les relais |

Sur le test, C classe correctement 235 épisodes que B calibrée classe mal. L’inverse arrive 40 fois (McNemar, p < 10⁻³⁴). **À volume et taux de reprise identiques, A et B ne peuvent pas distinguer une conquête d’un duel**, car ces deux règles ignorent le sens des reprises. La méthode D compte pour chaque équipe le minimum entre reprises faites et subies. Elle a été écartée, car elle confond l’équipe du milieu d’un relais avec un duelliste.

Limites. Les familles et leurs paramètres restent des hypothèses du générateur. Le test et le stress mesurent la robustesse au hasard et au bruit, pas la ressemblance avec des joueurs humains. Une activité aléatoire très dense, comme le test de charge à 1 000 coups/s sur toute la grille, produit des reprises croisées dans chaque zone : C la signale comme une mêlée générale, au même titre que B.
