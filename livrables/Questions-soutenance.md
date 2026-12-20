# PixelWar — 16 questions pour préparer la soutenance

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

La méthode B exige au moins 40 coups et 50 % de reprises. Si une équipe occupe 40 cases puis qu’une autre les conquiert une seule fois, les 40 reprises sur 80 coups produisent une fausse alerte. À l’inverse, un duel de 20 coups reste sous le seuil. Une amélioration serait de compter les reprises réciproques sur les mêmes cases.

### 15. Que mesure réellement le test de charge ? Comment passer à l’échelle ?

[charge.py](../tests/charge.py) compare le débit demandé au nombre de coups arbitrés divisé par la durée observée. Le script interroge l’API environ toutes les 200 ms, ce qui limite la précision du délai final. Avec Spark actif, il vérifie aussi les totaux d’une fenêtre. Le prototype utilise un seul broker, un arbitre et Spark en mode local. Pour grandir, il faudrait séparer les services, répartir les partitions entre arbitres et mesurer le coût des écritures SQL. Une case très disputée restera liée à une seule partition.

### 16. Quelle part du travail a été réalisée avec l’IA ?

ChatGPT et Codex ont aidé à choisir le sujet, définir les scénarios, produire le code, réaliser des tests et préparer les livrables. Précise les parties que tu as personnellement relues, modifiées ou exécutées. Pour montrer ta compréhension, explique le calcul des 70 reprises puis montre ce qui se passe lorsqu’on envoie deux fois le même identifiant dans [le test en direct](../api/test_live.py).
