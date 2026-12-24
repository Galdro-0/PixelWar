# PixelWar — 37 questions pour préparer la soutenance

Pour chaque question, essaie d’abord de répondre avec tes propres mots, puis retrouve le passage du code qui le démontre. Garde les onglets **Arène**, **Analyse** et **Système** accessibles pendant la présentation.

## Le problème et les données

### 1. Quelle hypothèse testez-vous ?

Une zone très active peut correspondre à un dessin collectif paisible. Nous testons si la proportion de changements de propriétaire permet de mieux repérer les duels qu’un simple compteur de coups. Les deux méthodes sont évaluées sur les mêmes zones et pendant la même fenêtre temporelle.

### 2. Pourquoi utiliser des joueurs simulés ?

On peut provoquer un duel à volonté, contrôler le débit et connaître le comportement attendu avant la mesure. Une graine fixe reproduit les choix pseudo-aléatoires. Les heures exactes et les identifiants des coups changent à chaque exécution. Les scénarios synthétiques ne suffisent pas à prédire les habitudes de vrais joueurs.

À montrer dans [game.py](../api/game.py) et [evaluation.py](../tests/evaluation.py).

### 3. Comment distinguez-vous une action d’une conquête ?

Un coup sur une case vierge est une première occupation. Sur une case de la même équipe, il augmente l’activité sans modifier le score. Sur une case adverse, il compte comme reprise. Après une séquence bleu, bleu, rouge sur une case vide, il y a trois actions, une reprise et une seule case occupée, rouge.

### 4. Comment justifier les 87,5 % du duel ?

Les deux équipes alternent huit fois sur les mêmes dix cases. Le premier passage remplit dix cases vierges. Les sept autres provoquent chacun dix reprises. On obtient donc 70 reprises sur 80 coups. Dans la zone de dessin, 80 cases différentes donnent zéro reprise. Les deux zones réunies occupent 90 cases sur 10 000.

À vérifier avec le scénario **Dessin & duel**, puis les zones **(2, 2)** et **(7, 2)** dans **Analyse**.

## Kafka, cohérence et reprise

### 5. Que se passe-t-il après un clic ?

FastAPI valide le coup et lui attribue une heure. Kafka reçoit la demande dans `pixel.actions`. L’arbitre consulte le propriétaire précédent, met à jour la grille et conserve le résultat dans PostgreSQL. Le résultat enrichi rejoint `pixel.resolved`. Le code HTTP 202 indique que Kafka a accepté le coup. La confirmation visuelle suit l’arbitrage.

### 6. Pourquoi deux topics Kafka ?

Le premier conserve les demandes de placement. Le deuxième contient les décisions, avec l’ancien propriétaire, le type de coup et la version du pixel. Spark et le service WebSocket utilisent ces décisions indépendamment. Le jeu peut ainsi continuer pendant une interruption temporaire de Spark.

### 7. Qui gagne quand deux joueurs cliquent au même moment ?

La clé Kafka `match_id:x:y` envoie les coups d’une même case dans une même partition. L’arbitre suit l’ordre d’écriture dans cette partition. Le dernier coup distinct traité détermine le propriétaire final. Deux cases différentes peuvent être traitées dans un ordre différent de celui des clics.

Voir [pixel_key et les consommateurs](../api/pipeline.py).

### 8. Que se passe-t-il si Kafka livre deux fois le même message ?

L’arbitre élimine les identifiants déjà traités, y compris les doublons du lot en cours. PostgreSQL impose aussi l’unicité du couple `(match_id, event_id)`. Spark déduplique les republications par manche, identifiant et heure du coup. Si un client réessaie avec un **nouvel** identifiant, il soumet un nouveau coup.

### 9. Et si le serveur s’arrête entre la mise à jour de la grille et la publication du résultat ?

Le changement de propriétaire et le coup marqué `sent=false` sont enregistrés dans la même transaction SQL. Au redémarrage, le service republie les lignes en attente. Une panne juste après la publication peut provoquer une seconde livraison. C’est pourquoi les traitements doivent accepter les rejeux.

À montrer dans [Store.apply, pending et sent](../api/storage.py) et [Pipeline.publish](../api/pipeline.py).

### 10. Le replay relit-il directement Kafka ?

Le navigateur récupère les coups confirmés dans le journal PostgreSQL, triés par `seq`. Cet ordre permet de reconstruire la fresque sans lire les partitions Kafka depuis le navigateur. La durée de conservation du replay dépend du journal SQL. Le point de reprise de Spark, lui, sert à reprendre le traitement du flux.

## Spark et interprétation des résultats

### 11. Pourquoi trois durées différentes pour Spark ?

**30 secondes** définissent les coups à agréger. **5 secondes** séparent les débuts de deux fenêtres consécutives. **2 secondes** correspondent au rythme demandé pour déclencher un micro-lot. Comme un coup peut appartenir à six fenêtres, il faut choisir une seule fenêtre pour comparer les totaux au journal.

### 12. Quel est le rôle du watermark de 120 secondes ?

Spark utilise l’heure attribuée au coup par le serveur. Le watermark suit la progression des heures observées et permet de libérer les anciens états. Les événements très tardifs peuvent être écartés. Ce réglage n’impose pas deux minutes d’attente avant d’afficher une mesure. Le mode `update` permet de corriger une fenêtre déjà affichée.

À montrer dans [metrics et main](../spark/stream.py).

### 13. Comment interpréter la précision et le rappel ?

La précision indique quelle fraction des alertes correspond à de vrais duels. Le rappel indique quelle fraction des duels connus a déclenché une alerte. Dans [le test comparatif](../tests/evaluation.py), les étiquettes sont fixées avant l’envoi des événements et ne participent pas au calcul Spark. Il faut lire les deux indicateurs ensemble.

### 14. Dans quels cas votre détecteur se trompe-t-il ?

La méthode B exige au moins 40 coups et 50 % de reprises. Si une équipe occupe 40 cases puis qu’une autre les conquiert une seule fois, les 40 reprises sur 80 coups produisent une fausse alerte. À l’inverse, un duel de 20 coups reste sous le seuil. La version 2 corrige ces deux erreurs avec la méthode C, qui compte les reprises dans chaque sens (questions 17 et 18). C se trompe encore sur une rotation stricte à trois équipes, où chaque équipe reprend à la suivante sans jamais reprendre à celle qui l’a dépossédée.

### 15. Que mesure réellement le test de charge ? Comment passer à l’échelle ?

[charge.py](../tests/charge.py) compare le débit demandé au nombre de coups arbitrés divisé par la durée observée. Le script interroge l’API environ toutes les 200 ms, ce qui limite la précision du délai final. Avec Spark actif, il vérifie aussi les totaux d’une fenêtre. Le prototype utilise un seul broker, un arbitre et Spark en mode local. Pour grandir, il faudrait séparer les services, répartir les partitions entre arbitres et mesurer le coût des écritures SQL. Une case très disputée restera liée à une seule partition.

### 16. Quelle part du travail a été réalisée avec l’IA ?

ChatGPT et Codex ont aidé à choisir le sujet, définir les scénarios, produire le code, réaliser des tests et préparer les livrables. Claude (Anthropic) a réalisé la version 2 : méthode C dans Spark, banc d’essai statistique, mesures de latence et de retard, chronologie des alertes, intégration continue et mise à jour du rapport. Chaque chiffre publié est recalculé par `python tests/verifier.py`. Précise les parties que tu as personnellement relues, modifiées ou exécutées. Pour montrer ta compréhension, explique le calcul des 70 reprises puis montre ce qui se passe lorsqu’on envoie deux fois le même identifiant dans [le test en direct](../api/test_live.py).

## Version 2 · méthode C, banc d’essai et observabilité

### 17. Comment Spark calcule-t-il les reprises réciproques ?

Dans la même agrégation que les coups et les reprises, Spark calcule douze sommes conditionnelles, une par flux orienté : « Crimson reprend à Azure », « Azure reprend à Crimson », etc. Une projection ajoute, pour chacune des six paires d’équipes, le plus petit des deux sens. Le duel témoin donne 40 reprises rouges et 30 bleues, soit **30 réciproques**. La conquête à sens unique donne 40 et 0, soit **zéro**. Il n’y a qu’une agrégation avec état, ce qui reste compatible avec le mode `update`. Le contrôle `spark/audit.sql` recalcule la même valeur en SQL par une auto-jointure des flux.

À montrer dans [metrics](../spark/stream.py), puis lancer **Conquête & duel** dans **Analyse** : A et B signalent deux zones, C une seule.

### 18. Pourquoi un seuil de 2, et comment savez-vous qu’il n’est pas surajusté ?

Le seuil maximise F1 sur 1 200 épisodes de **calibration**. Il est ensuite figé dans [api/rules.py](../api/rules.py) et mesuré une seule fois sur 1 200 épisodes de **test** générés avec d’autres graines : F1 = 0,959, intervalle bootstrap [0,946 ; 0,971]. Sur 1 200 épisodes de **stress**, avec un bruit deux fois plus fort, F1 descend à 0,879. A et B ont eu droit au même réglage, et leur meilleur F1 reste 0,625 et 0,818. Le test de McNemar sur les mêmes épisodes donne p < 10⁻³⁴ contre B calibrée. Limite : ces épisodes viennent d’un générateur. Ils ne remplacent pas des parties humaines.

À montrer dans [benchmark.py](../spark/benchmark.py) et [benchmark.json](benchmark.json).

### 19. Que mesurent les latences p50, p95 et p99 ?

`ts` est fixé par l’API à l’acceptation. PostgreSQL horodate l’arbitrage avec `applied_ms`, et le service de publication note `sent_ms` après l’accusé Kafka du résultat enrichi. Les deux horloges sont celles du même hôte Docker. Les percentiles portent sur chaque coup d’une manche, et le test de charge répète chaque palier trois fois après un préchauffage. Ces délais ne comprennent ni le rafraîchissement WebSocket, toutes les 0,5 s au plus, ni le calcul Spark, mesuré séparément par le retard de l’analyse.

À montrer dans [Store.latency](../api/storage.py) et l’onglet **Système**.

### 20. Comment savez-vous que Spark est en retard ?

Spark publie les offsets traités de `pixel.resolved`. L’API lit les derniers offsets du même topic avec son propre consommateur et affiche la différence, en messages. Le champ `kafka_lag` de `lastProgress` ne suffisait pas : il compare la fin du micro-lot à l’offset connu au moment de sa planification et vaut presque toujours zéro. L’onglet **Système** affiche aussi le retard en temps : dernier coup arbitré moins dernier coup agrégé. Au-delà de 8 secondes, la carte hachure les zones sans données au lieu de les afficher comme calmes.

## Version 3 · prévisions et apprentissage fédéré

### 21. Qu’apporte le modèle que la méthode C n’apporte pas ?

C constate un duel une fois que deux reprises réciproques ont eu lieu. Le modèle estime s’il va commencer dans les quinze secondes, à partir de seize variables calculées sur les coups déjà joués. Il complète C et ne la remplace pas. Les zones déjà signalées par C sont exclues de l’apprentissage et du score.

À montrer dans [features.py](../federation/features.py), fonctions `vector` et `samples`.

### 22. Qu’est-ce qui est fédéré, exactement ?

La fresque est coupée en quatre régions. Chaque nœud lit le topic de sa région, garde les coups dans sa base SQLite et entraîne le modèle sur place. Il envoie 217 poids, des pertes et des comptes d’erreurs. L’agrégateur calcule la moyenne des poids, pondérée par le nombre d’exemples, puis renvoie le résultat.

À montrer dans [node.py](../federation/node.py), méthode `learn`, et dans le test `test_reply_never_contains_moves`.

### 23. Les données restent-elles vraiment locales ?

Dans cette démonstration, les coups passent d’abord par `pixel.resolved`, car l’arbitre est central. Le routeur simule donc des capteurs régionaux. L’isolation vaut pour l’apprentissage : un nœud n’est abonné qu’à sa région, il n’a pas l’adresse de PostgreSQL et l’agrégateur ne lit aucun coup. Il faut le dire avant qu’on vous le demande.

### 24. Pourquoi le modèle fédéré n’égale-t-il pas toujours le modèle centralisé ?

Les nœuds ont des données différentes. Chacun tire les poids vers son propre cas et la moyenne perd une partie de l’information. Sur le lot de test, l’écart est de 0,007 et son intervalle de confiance contient zéro. Sur les autres initialisations, le centralisé garde souvent quelques centièmes d’avance. Voir `ap_par_graine` dans [federation.json](federation.json).

### 25. Pourquoi avoir abandonné Adam dans les nœuds ?

Adam adapte ses pas grâce à une mémoire des gradients. Cette mémoire repartait de zéro à chaque tour, et les premiers pas éloignaient les nœuds les uns des autres. La précision moyenne plafonnait à 0,55 sur la validation. La descente simple avec un élan côté serveur atteint 0,69.

### 26. Pourquoi le modèle échoue-t-il à la première Conquête ?

Il a appris sur des épisodes de laboratoire, avec quelques dizaines de coups par zone. Une Conquête produit une autre activité. Son F1 reste proche de 0,05 s’il n’apprend plus. Après huit manches de tours fédérés, la médiane atteint 0,80. À la deuxième manche, une simple règle recalibrée avec les coups de tous les nœuds fait encore mieux que lui.

### 27. Comment évitez-vous de servir un modèle dégradé ?

Les tours modifient un candidat. Chaque nœud compare le candidat et le modèle servi sur un quart de ses zones, réservé au contrôle. Le candidat est promu seulement si sa perte baisse. Après quatre contrôles perdus, il repart du modèle servi.

À montrer dans [server.py](../federation/server.py), méthode `close`.

### 28. Comment ce système passerait-il à l’échelle ?

Le routeur n’a pas d’état et se réplique jusqu’au nombre de partitions. On peut ajouter des régions, donc des nœuds, sans changer l’agrégateur : un tour échange quelques kilo-octets, quel que soit le nombre de coups. Il resterait à répartir l’arbitre, à ajouter des courtiers Kafka et à protéger les poids par une agrégation sécurisée.

## Version 4 · Spark MLlib et données massives

### 29. Pourquoi avoir besoin de Spark ici ?

Une manche tient dans un programme Python. 21,3 millions de coups demandent de répartir le tri, les regroupements et l’entraînement. Le volume a une utilité mesurée : le boosting passe d’une précision moyenne de 0,69 avec 4 395 exemples à 0,83 avec 1 474 848.

À montrer dans l’onglet **Big Data** et dans [mllib-jeu.json](mllib-jeu.json).

### 30. Que signifient bronze, argent et or ?

Ce sont trois états des mêmes données. Bronze garde les coups comme ils arrivent. Argent contient les coups validés, dédoublonnés et rangés en Parquet, une partition par heure. Or contient une ligne par zone et par fenêtre, avec seize variables et l’étiquette. Si une règle de calcul change, on reconstruit or sans redemander les données.

À montrer dans [lac.py](../bigdata/lac.py), fonctions `argent` et `exemples`.

### 31. Pourquoi Parquet est-il plus rapide que le CSV ?

Parquet range les données par colonne. Compter les coups par équipe ne lit que la colonne `equipe`. Le dossier par heure permet d’ignorer les autres heures. Pour une heure de jeu, Spark lit 0,2 Mo en Parquet contre 221 Mo en CSV. La taille totale sur le disque est presque la même, car notre CSV est compressé.

### 32. Pourquoi 4 cœurs ne vont-ils pas 4 fois plus vite ?

Nous mesurons × 3,43. Une partie du travail reste séquentielle : planifier, attendre la tâche la plus lente, écrire et relire les données redistribuées. Les cœurs partagent aussi la mémoire et le disque. C’est la loi d’Amdahl.

À montrer dans [passage.py](../bigdata/passage.py).

### 33. Qu’est-ce qu’une zone brûlante, et comment la traiter ?

Spark envoie toutes les lignes d’une même clé à la même tâche. Si une zone reçoit une grande part des coups, sa tâche dure plus longtemps et les cœurs libres attendent. Le remède classique répartit avec une clé plus fine, ici la case, puis regroupe par zone des résultats déjà réduits. Nous l’avons testé : la plus longue tâche passe de 9,6 s à 6,8 s, mais Spark déplace 8 fois plus de données et le calcul complet ralentit, de 10,5 s à 12,1 s. Nous avons gardé la clé par zone. Avec beaucoup plus de cœurs, la plus longue tâche deviendrait la limite et le choix pourrait s’inverser.

À montrer dans [passage.json](passage.json), clé `desequilibre`.

### 34. Comment évitez-vous que le modèle triche ?

Les seize variables n’utilisent que les coups antérieurs à la prévision. Le découpage suit le temps : apprentissage sur les premières heures, réglage sur les suivantes, mesure sur les dernières, avec une marge entre les lots. Le seuil d’alerte est choisi sur la validation. Le test n’a servi à aucun choix.

### 35. MLlib bat le modèle fédéré. Pourquoi garder les deux ?

Ils répondent à deux contraintes. MLlib suppose que tous les coups peuvent être réunis. Le modèle fédéré convient quand les données doivent rester sur place, et il s’adapte pendant le jeu. L’écart, 0,833 contre 0,732 sur le même lot, vient aussi du nombre d’exemples et de la taille du modèle : 217 poids d’un côté, cent arbres de l’autre.

### 36. Les données sont-elles vraies ?

Les deux existent. Le jeu et le lac principal sont simulés. Le même code a aussi traité 11,8 millions de coups de r/place 2022, posés par 2,4 millions de vraies personnes. La précision moyenne y tombe à 0,41, contre 0,83 sur nos parties. Le hasard donnerait 0,14. Il n’y a pas d’équipes dans r/place : la couleur en tient lieu, ce qui est une approximation.

À montrer dans [lac.py](../bigdata/lac.py), fonction `lire_rplace`, et dans [mllib-rplace.json](mllib-rplace.json).

### 37. Un modèle entraîné sur des bots fonctionne-t-il sur des humains ?

Le modèle du jeu obtient 0,25 sur r/place, contre 0,41 pour un modèle appris sur r/place et 0,14 au hasard. C’est pourquoi il faut des données réelles avant de conclure sur un usage réel.
