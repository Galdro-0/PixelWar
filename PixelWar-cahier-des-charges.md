# PixelWar — Détecter les batailles de territoire en temps réel

**Cahier des charges proposé pour le TP 8 de Big Data · Deux semaines**

Sur une fresque partagée, chaque équipe cherche à conserver le plus de pixels jusqu’à la fin de la manche. Un observateur peut superposer une carte d’activité et une carte des conflits. Le projet vise à répondre à une question précise.

> À nombre de coups égal, comment distinguer une équipe qui dessine d’une bataille pour les mêmes pixels ?

La démonstration repose sur deux zones qui reçoivent chacune 80 coups en 30 secondes. Une seule est disputée. On peut donc évaluer l’intérêt du traitement en temps réel en comparant deux méthodes de détection sur les mêmes événements.

## 1. Ce que le TP attend

| Attente du sujet | Réponse proposée | Preuve à préparer |
|---|---|---|
| Collecter et transmettre des données avec Kafka au centre de l’application | Clics humains et simulateur Python, même API et même circuit Kafka | Suivre un coup depuis le navigateur jusqu’à son traitement grâce à son identifiant |
| Constituer et préparer un jeu de données | Générer des parties reproductibles, valider les entrées, dédupliquer et enrichir chaque coup avec l’ancien propriétaire | Dictionnaire des champs, extrait anonymisé et bilan des rejets |
| Traiter et analyser un flux avec un outil Big Data | Spark Structured Streaming calcule l’activité et les reprises par zone sur des fenêtres glissantes | Expliquer une fenêtre et vérifier ses résultats sur un cas calculé à la main |
| Présenter et interpréter les résultats | Fresque, classement, deux cartes comparables et chronologie des alertes | Captures des mêmes zones au même instant et comparaison chiffrée des méthodes |
| Concevoir une architecture évolutive adaptée au matériel | Répartir les pixels entre partitions, séparer le jeu et l’analyse, faire varier le débit | Graphique du débit traité et du retard, configuration de la machine et limites observées |
| Expliquer le travail et l’usage de l’IA | Rapport, section consacrée aux outils d’IA, vidéo de 10 à 15 minutes | Présenter les choix, les difficultés, les résultats et les vérifications effectuées par l’équipe |

Le sujet laisse le domaine libre. Les valeurs de grille, les seuils et les technologies complémentaires ci-dessous sont des choix de conception à ajuster après les essais. Le TP donne l’apprentissage fédéré en exemple. L’API externe, le machine learning et un volume massif de données restent facultatifs.

## 2. Règles de la manche

- La fresque contient **100 × 100 pixels**, répartis en **100 zones de 10 × 10 pixels**. Les coordonnées vont de 0 à 99. La zone d’un pixel est donnée par `(x // 10, y // 10)`.
- Quatre équipes disposent chacune d’une couleur et d’un symbole. Chaque joueur choisit son équipe en début de manche. Un identifiant de session pseudonyme suffit.
- Une manche dure cinq minutes par défaut. On part d’une fresque vide. Un clic valide pose la couleur de l’équipe sur une case. Le serveur fixe l’heure du coup et vérifie que la manche est ouverte.
- Le classement compte les cases **actuellement détenues**. À la fin du temps imparti, fermer les entrées, terminer le traitement des coups acceptés, puis afficher le score final. En cas d’égalité, partager la première place.
- Chaque nouvelle manche possède son propre identifiant. Les événements d’une ancienne partie ne doivent jamais modifier la nouvelle.

| État avant le coup | Coup des Bleus | Effet sur le classement | Reprise |
|---|---|---|---|
| Case vierge | Première occupation | Bleu +1 | Non |
| Case bleue | Même équipe | Aucun changement | Non |
| Case rouge | Changement de propriétaire | Rouge −1, Bleu +1 | Oui |
| Identifiant de coup déjà traité | Doublon technique | Ignorer entièrement | Exclu des calculs |

**Invariant à tester après chaque série de coups** — La somme des scores des quatre équipes et du nombre de cases vierges doit toujours être égale à 10 000.

## 3. Fonctionnalités et critères de validation

Les lignes F1 à F8 forment la version à livrer en priorité. Les tests proposés servent également de plan de démonstration.

| Réf. | Fonction à développer | Critère de réussite |
|---|---|---|
| F1 | Créer une manche, la rejoindre, choisir son équipe et afficher le compte à rebours | Deux navigateurs voient la même manche. Un coup envoyé après la clôture est refusé. |
| F2 | Dessiner sur la grille et diffuser les changements par WebSocket | Un clic dans un navigateur apparaît dans l’autre sans actualisation. Une reconnexion recharge la bonne fresque. |
| F3 | Publier les coups dans Kafka et appliquer les règles dans l’ordre de chaque pixel | Trois coups Bleu, Bleu, Rouge sur une case vide donnent exactement une reprise et une case rouge. |
| F4 | Afficher le classement territorial et le nombre de cases libres | Une reprise retire une case à l’ancien propriétaire et en donne une au nouveau. Les totaux restent cohérents. |
| F5 | Piloter un simulateur depuis une page de démonstration ou une commande | Choisir le scénario, la zone, la durée, le débit et la graine aléatoire. Relancer la même séquence de coups. |
| F6 | Calculer avec Spark les indicateurs des 30 dernières secondes, par pas de 5 secondes | Retrouver les nombres attendus du scénario témoin sur la fenêtre correspondante. Une zone inactive redevient neutre. |
| F7 | Basculer entre fresque, activité et conflits, avec un détail par zone | Les deux zones témoins sont aussi actives. Seule la zone disputée déclenche l’alerte de conflit. |
| F8 | Exporter les résultats d’une partie et les mesures de performance | Fournir un CSV des indicateurs par zone et fenêtre, ainsi qu’un tableau comparant les paliers de charge. |

### Écran de jeu

La barre supérieure indique la manche, le temps restant et le statut de connexion. La grille occupe le centre. Une colonne présente les équipes, leurs scores et les cases libres. Le survol d’une case affiche ses coordonnées et son propriétaire. Un bouton permet de rejoindre la partie ou de rester spectateur.

### Écran d’analyse

Conserver la même orientation et les mêmes coordonnées sur les deux cartes. Afficher la légende, l’heure de la dernière fenêtre disponible et les valeurs au survol. Une alerte doit être vérifiable, par exemple **« Zone (7, 2) · 70 reprises sur 80 coups · 87,5 % »**. Afficher les données manquantes ou en retard distinctement d’une zone sans activité.

### Commandes de démonstration

Prévoir trois préréglages, **Dessin**, **Duel** et **Montée en charge**, ainsi qu’un arrêt du simulateur. Lancer le dessin et le duel ensemble en un clic pour faciliter la vidéo. Un script en ligne de commande suffit pour la première version.

## 4. Circuit des données

```text
Navigateurs et simulateur Python
             │
             ▼
       FastAPI · validation
             │
             ▼
     Kafka · pixel.actions
             │
             ▼
   Arbitre Python ───► PostgreSQL · grille, coups traités
             │                         │
             │                         └──► API · état initial et classement
             ▼
     Kafka · pixel.resolved
             ├──► Passerelle WebSocket ──► Fresque en direct
             └──► Spark Structured Streaming
                          │
                          ▼
              PostgreSQL · indicateurs par fenêtre
                          │
                          ▼
                    API · cartes et alertes
```

**Le jeu et l’analyse avancent à des rythmes différents.** Les joueurs reçoivent chaque coup confirmé sans attendre le calcul des fenêtres Spark. Si Spark prend du retard, la page d’analyse indique l’heure des dernières données disponibles.

### Responsabilités

1. **React et Canvas** affichent la grille. Charger un état initial, puis appliquer les changements reçus. Après une coupure, recharger l’état et ignorer les versions de pixel plus anciennes.
2. **FastAPI** vérifie les coordonnées, l’équipe, le format du message et l’ouverture de la manche. Une demande envoyée à Kafka est en attente jusqu’à sa résolution par l’arbitre.
3. **Kafka** reçoit les coups dans `pixel.actions`. Utiliser la clé `match_id:x:y` pour regrouper les coups d’une même case dans une même partition. Garder le nombre de partitions fixe pendant la manche. Trois partitions constituent un point de départ local. L’ordre utile est celui de chaque case, sans supposer un ordre global. Voir [les notions de base de Kafka](https://kafka.apache.org/41/getting-started/introduction/).
4. **L’arbitre Python** traite les coups dans l’ordre de chaque partition. Il vérifie l’identifiant, lit l’ancien propriétaire, détermine le résultat et met à jour la grille. Pour 10 000 cases, un comptage par équipe sur la grille suffit au classement.
5. **Le flux enrichi** `pixel.resolved` alimente les consommateurs du jeu et de l’analyse indépendamment. Utiliser la même clé de pixel et conserver l’ordre d’émission des mises à jour pour chaque case.
6. **Spark Structured Streaming** lit les coups enrichis, contrôle leur schéma et calcule les indicateurs. Enregistrer les points de reprise de la requête sur un volume persistant. Voir [l’intégration de Kafka à Spark](https://spark.apache.org/docs/latest/streaming/structured-streaming-kafka-integration.html).
7. **PostgreSQL** conserve les tables `matches`, `pixels`, `moves` et `zone_metrics`. Une ligne de mesure est identifiée par la manche, la zone, le début et la fin de fenêtre. Mettre à jour cette ligne si Spark recalcule la fenêtre.

### Exemple de coup enrichi

```json
{
  "event_id": "m01-000042",
  "match_id": "m01",
  "player_id": "p17",
  "event_time": "2026-01-15T14:30:08.250Z",
  "x": 74,
  "y": 23,
  "team": "blue",
  "previous_team": "red",
  "outcome": "capture",
  "pixel_version": 6
}
```

L’API associe le joueur à son équipe. L’arbitre produit les champs `previous_team`, `outcome` et `pixel_version`. Les résultats possibles sont `first_claim`, `same_team` et `capture`. Le simulateur conserve dans un fichier séparé la liste des scénarios et les zones attendues. Spark ne reçoit aucune réponse attendue.

### Fiabilité à vérifier

- Conserver le même `event_id` lors d’une nouvelle tentative. Une contrainte d’unicité sur les coups empêche d’appliquer deux fois un même coup à la grille.
- Enregistrer le coup enrichi et la modification de la grille dans une même transaction. Conserver les coups à publier avec un statut en attente. Un processus les transmet dans l’ordre puis les marque comme envoyés après confirmation Kafka. Une reprise peut republier un message, d’où la déduplication avant les statistiques.
- Pour la première version, un seul arbitre et un seul processus de publication simplifient l’ordonnancement. Tester une interruption avant et après publication. Documenter les garanties réellement vérifiées.
- Séparer les entrées refusées, les doublons et les coups valides sur une case déjà détenue. Seuls les derniers comptent comme activité.

## 5. Expérience principale

### Deux méthodes à comparer

Pour chaque manche et chaque zone, Spark calcule sur une fenêtre de **30 secondes décalée de 5 secondes** le nombre de coups valides distincts A, le nombre de reprises R et le taux R/A. Si A vaut zéro, la zone est inactive. Les fenêtres utilisent l’heure du coup enregistrée par le serveur. Voir [les fenêtres glissantes et les données tardives dans Spark](https://spark.apache.org/docs/latest/streaming/apis-on-dataframes-and-datasets.html).

| Méthode | Règle initiale pour signaler un conflit | Hypothèse à vérifier |
|---|---|---|
| A · Volume seul | Au moins 40 coups | Une zone très active peut être signalée même quand une seule équipe dessine. |
| B · Volume et reprises | Au moins 40 coups et un taux de reprise d’au moins 50 % | Les reprises devraient éliminer certaines fausses alertes de la méthode A. |

Ce sont des seuils de départ. Les régler sur des parties d’essai, puis les figer pour l’évaluation. Le minimum de 40 coups évite qu’une seule reprise sur un seul coup suffise à déclencher une alerte. Il risque aussi de masquer un duel lent.

### Cas témoin calculable à la main

Partir de deux zones vierges. Aligner le scénario sur une fenêtre Spark complète, par exemple de 14 h 30 min 00 s inclus à 14 h 30 min 30 s exclu. Répartir les coups à l’intérieur de cette fenêtre et empêcher les autres joueurs d’intervenir dans ces deux zones pendant le test.

| Zone | Séquence | Coups | Reprises | Taux | Méthode A | Méthode B |
|---|---|---:|---:|---:|---|---|
| (2, 2) · Dessin | Les Bleus colorient 80 cases différentes. | 80 | 0 | 0 % | Alerte | Calme |
| (7, 2) · Duel | Deux équipes alternent sur les mêmes 10 cases pendant 8 passages complets. | 80 | 70 | 87,5 % | Alerte | Alerte |

Au premier passage du duel, les 10 cases sont vierges. Les 7 passages suivants provoquent chacun 10 reprises. La fresque termine donc avec **90 cases occupées et 9 910 cases libres**. Il s’agit de résultats attendus à vérifier pendant le développement.

### Évaluation sur plusieurs parties

1. Générer des scénarios complémentaires avec des graines différentes. Inclure un dessin rapide, un duel lent, un duel intense, une activité dispersée et une conquête à sens unique.
2. Définir le conflit visé avant de tester. Si l’on recherche un duel durable, une conquête à sens unique est un contre-exemple important. Le seul taux de reprise peut alors produire une fausse alerte.
3. Pour chaque scénario, conserver dans le fichier de référence les zones, les fenêtres complètes évaluées et la présence prévue d’un conflit. Écarter les fenêtres de transition ambiguës selon une règle annoncée à l’avance.
4. Comparer les deux méthodes sur les mêmes parties inédites. Compter les vrais positifs, les faux positifs et les faux négatifs. Calculer la **précision** `VP / (VP + FP)` et le **rappel** `VP / (VP + FN)`. Indiquer « non calculable » si le dénominateur est nul.
5. Mesurer aussi le temps entre le début d’un duel et la première alerte. Expliquer les conflits manqués. Si les conquêtes à sens unique déclenchent trop d’alertes, tester en bonus une condition de reprises réciproques entre équipes.

## 6. Charge, reprise et passage à l’échelle

Déployer localement avec Docker Compose, un broker Kafka, Spark en mode local, PostgreSQL et les services applicatifs. Indiquer dans le rapport le processeur, la mémoire disponible, les ressources allouées et les versions utilisées. Un déploiement local permet de tester la montée en charge, mais ne démontre pas la haute disponibilité d’un cluster.

| Essai proposé | Protocole | Mesures à consigner |
|---|---|---|
| Débit progressif | Après préchauffage, viser 10, 50 puis 100 coups/s pendant 60 s par palier. Réduire les paliers si nécessaire. | Débit demandé, accepté et traité, retard accumulé, CPU, RAM |
| Réactivité | Suivre l’identifiant de chaque coup entre l’envoi et la confirmation dans le navigateur. | Médiane et 95e percentile de la latence, séparés du délai de détection Spark |
| Concentration | Envoyer un même volume sur des cases réparties puis sur une seule case. | Répartition entre partitions et temps de traitement. Une case très sollicitée reste ordonnée dans une seule partition. |
| Redémarrage | Arrêter Spark pendant 15 s, continuer à jouer, puis le relancer avec son point de reprise. | Temps de rattrapage et comparaison des totaux avec le journal des coups uniques |
| Qualité des données | Envoyer une coordonnée invalide et rejouer deux fois un même identifiant. | Motif de rejet, absence de double comptage et conservation du bon score |

Pour grandir, ajouter des consommateurs dans le groupe des arbitres, dans la limite des partitions disponibles, et augmenter les ressources Spark. Mesurer aussi le coût des écritures PostgreSQL et de la diffusion WebSocket. Si le navigateur ralentit, regrouper les changements par petits lots en conservant tous les coups pour l’analyse.

## 7. Planning proposé

| Jours | Travail | Jalons vérifiables |
|---|---|---|
| 1–2 | Docker Compose, schémas de données, Kafka et premier producteur | Un clic de test est lisible dans le topic des actions. |
| 3–4 | Arbitre, PostgreSQL, publication des coups enrichis et tests des règles | Les trois cas de propriété et les doublons sont traités correctement. |
| 5–6 | Grille, WebSocket, manche, classement et simulateur | Deux navigateurs voient la même partie. Les deux scénarios sont reproductibles. |
| 7–8 | Spark, fenêtres et stockage des indicateurs | Les totaux du cas témoin sont vérifiés. |
| 9–10 | Cartes, alertes, gestion de la fin de manche et export CSV | Le parcours complet fonctionne en direct. |
| 11–12 | Tests de charge, comparaison des méthodes, redémarrage et corrections | Les mesures et limites sont documentées. |
| 13–14 | Rapport, notice de démarrage, répétition et vidéo | L’application est relancée à partir de la notice et la vidéo respecte la durée. |

**Répartition possible** — À deux, une personne prend le jeu, l’API et la grille, l’autre le simulateur, Kafka et Spark. Concevoir ensemble le contrat des événements et tester l’intégration chaque jour. À trois, confier l’interface et les visualisations au troisième membre. Chacun doit pouvoir expliquer toute la chaîne.

**Si le temps manque**, conserver une interface simple avec deux vues et un simulateur en ligne de commande. Reporter le replay animé, les modèles de détection de robots, l’authentification complète et les effets graphiques. La comparaison des méthodes et les tests de charge restent prioritaires.

## 8. Rapport et démonstration

### Plan du rapport

1. **Problème et défis** — Pourquoi le volume seul confond-il dessin et conflit ? Quels problèmes posent les coups simultanés et les doublons ?
2. **Méthodologie** — Génération du jeu de données, règles, schéma d’architecture, rôle de Kafka, calcul Spark et justification des seuils.
3. **Problèmes rencontrés** — Décrire uniquement les difficultés effectivement observées, les corrections et leurs tests.
4. **Résultats** — Montrer les deux cartes, comparer précision et rappel, tracer débit et latence, discuter les limites des scénarios simulés et du matériel.
5. **Utilisation de l’IA** — Indiquer chaque outil, sa contribution réelle, ce que l’équipe a vérifié ou modifié et ce qu’elle sait expliquer. Mentionner dès maintenant l’aide de ChatGPT pour l’idéation de PixelWar et la conception de cette expérience. Compléter au fil du développement.

### Vidéo proposée de 12 minutes

| Temps | Contenu |
|---|---|
| 0–1 min | Poser la question de départ et présenter la règle de victoire. |
| 1–3 min | Montrer le schéma du rapport et suivre un coup dans les deux topics Kafka. |
| 3–5 min | Jouer dans deux navigateurs et vérifier une reprise au classement. |
| 5–8 min | Lancer le dessin et le duel, comparer les cartes et expliquer les 70 reprises. |
| 8–10 min | Montrer une montée en charge, les mesures obtenues et une limite de la machine. |
| 10–12 min | Présenter les résultats du rapport, une erreur de détection, les difficultés, l’usage de l’IA et les améliorations possibles. |

### Dossier de remise conseillé

- Code source, configuration Docker Compose, exemples de configuration et notice de lancement.
- Simulateur, scénarios reproductibles, tests et résultats exportés.
- Rapport contenant la section consacrée à l’IA.
- Vidéo de 10 à 15 minutes présentant le rapport et l’application.
