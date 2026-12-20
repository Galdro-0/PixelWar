# Analyse des conflits avec Spark

Le programme `stream.py` lit les coups confirmés dans le topic Kafka `pixel.resolved`. Les boutons du jeu et le simulateur produisent les mêmes événements. Spark reçoit le résultat de chaque coup, sans étiquette indiquant le scénario ou la présence attendue d’un conflit.

## Lancer et vérifier

Depuis la racine du projet, démarrer la pile avec `docker compose up -d --build`. Le conteneur Spark attend que l’API ait initialisé les topics et le schéma PostgreSQL. Pour vérifier les calculs séparément, utiliser l’image déjà construite.

```sh
docker compose run --rm --no-deps spark /opt/pixelwar/test_stream.py
```

Ce test déclenche deux requêtes successives de **Structured Streaming** sur deux lots de fichiers JSON locaux. Il ne touche ni au topic du jeu ni au point de reprise de la partie. Il vérifie les deux zones du scénario témoin, la reprise du traitement, les doublons, les coordonnées invalides et les bornes des fenêtres. La dernière ligne doit commencer par `OK · dessin 80/0, duel 80/70`.

Pour observer les données réellement reçues de Kafka pendant une partie, utiliser les commandes suivantes.

```sh
docker compose logs --tail 30 spark
docker compose exec db psql -U pixel -d pixel -c "SELECT * FROM spark_status;"
docker compose exec db psql -U pixel -d pixel -c "SELECT match_id, to_timestamp(window_end / 1000) AS fin, zx, zy, actions, captures FROM zone_metrics ORDER BY updated_ms DESC, window_end LIMIT 12;"
```

Pour vérifier toutes les fenêtres avec un calcul indépendant, exécuter la commande PowerShell suivante une fois la simulation terminée et le flux entièrement traité.

```powershell
Get-Content -Raw spark/audit.sql | docker compose exec -T db psql -U pixel -d pixel
```

La colonne `ecarts` compte les paires zone-fenêtre manquantes, supplémentaires ou différentes du journal des coups. Pendant une simulation, des écarts provisoires sont possibles entre le dernier coup arbitré et l’écriture de son agrégat.

## Lire une mesure

- `ts` est l’heure du coup en millisecondes UTC, fixée côté serveur. Un identifiant republié par la boîte d’envoi conserve son horodatage. Spark déduplique sur la manche, l’identifiant du coup et son heure.
- `zx` et `zy` valent les coordonnées du pixel divisées par dix et arrondies à l’entier inférieur. Les zones vont de 0 à 9 sur chaque axe.
- Pour une fin de fenêtre `E`, compter les coups dans `[E − 30 000, E[`. Les fins de fenêtre sont alignées sur des multiples de 5 000 ms. Un coup à la borne de fin appartient à la fenêtre suivante.
- `actions` compte tous les coups valides distincts. `captures` compte ceux qui ont changé le propriétaire d’une case déjà occupée. Une pose sur une case de la même équipe compte comme action.
- Le taux de reprise est le quotient des deux compteurs, exprimé en pourcentage. Les alertes sont calculées à la lecture des mesures. L’absence de ligne pour une zone indique zéro action si le traitement est à jour.

**Une action contribue à six fenêtres qui se chevauchent.** Additionner les lignes de tout l’export compterait donc plusieurs fois chaque coup. Comparer deux zones sur la même fin de fenêtre. Un lot émet les valeurs provisoires des fenêtres concernées, y compris celles dont la fin est encore à venir.

## Exploitation

Les micro-lots démarrent au mieux toutes les deux secondes. Le calcul est piloté par l’heure de l’événement. Un retard de deux minutes par rapport au plus grand horodatage observé est toléré par le watermark. Les événements plus anciens peuvent être écartés. Le filtrage rejette les dates de plus de trente secondes dans le futur pour éviter de faire avancer ce seuil par erreur.

Le volume `/checkpoint` conserve les offsets Kafka et les états des agrégations. Une reprise lit les offsets enregistrés. Sur un premier lancement, Spark part des plus anciens événements encore disponibles. PostgreSQL reçoit une mise à jour des totaux par manche, fenêtre et zone. Rejouer un micro-lot remplace les mêmes compteurs et ne les additionne pas.

La table `spark_status` indique l’heure de vie de la requête et les détails du dernier lot non vide. Le champ `rows` y compte des lignes de mesure. Le champ `max_ts` indique le dernier horodatage de coup agrégé. Une requête active peut avoir du retard. Le redémarrage de la JVM et le premier calcul demandent davantage de temps que les lots suivants.

L’exécution locale utilise deux fils de calcul et trois partitions de mélange. Le programme ne rapatrie sur le pilote que les agrégats modifiés. Pour plusieurs milliers de manches simultanées, il faudrait répartir les écritures PostgreSQL entre partitions et utiliser un stockage de points de reprise partagé.

## Comparer les détecteurs

Depuis la racine, lancer la commande ci-dessous quand les quatre services sont actifs. Le script ouvre une nouvelle manche. Laisser le simulateur et les autres joueurs au repos pendant l’envoi.

```sh
python tests/evaluation.py --seed 42 --sortie evaluation-locale.csv
```

Le script envoie 615 coups via l’API. Les dix zones sont choisies sans répétition. Dans chacune, une séquence différente est jouée, puis une **même fenêtre Spark** couvrant les dix séquences est recherchée dans l’export. Le script vérifie le nombre d’actions et de reprises de chaque scénario avant de produire le tableau.

Les cinq cas positifs incluent un duel lent et un duel mêlé à un dessin. Les cinq cas négatifs incluent deux équipes voisines qui ne se disputent aucune case et une conquête à sens unique. Par convention, on recherche des **reprises réciproques**. Une conquête à sens unique peut avoir un taux de reprise élevé sans correspondre à cette définition.

- La méthode A déclenche une alerte à partir de 40 actions.
- La méthode B ajoute au seuil de 40 actions un minimum de 50 % de reprises.
- Chaque ligne du fichier vaut une observation dans la matrice de confusion. Un même coup ne crée donc pas six observations.

Modifier la graine change les emplacements du scénario. Les totaux attendus restent identiques. Cette expérience contrôlée permet d’expliquer les erreurs des deux règles. Elle ne permet pas d’estimer leurs performances sur des parties humaines inédites.
