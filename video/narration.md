# PixelWar — Texte de la démonstration

## 01 — Dessin ou bataille ?

Regardez ces deux zones de la fresque. Chacune reçoit exactement quatre-vingts coups. À gauche, une équipe construit un dessin. À droite, deux équipes se disputent les mêmes cases. Comment les distinguer en direct, à partir du seul flux de données ? C’est la question que pose PixelWar, une application de jeu en réseau. Nous allons suivre un coup depuis le navigateur, voir comment il devient une statistique, puis comparer deux façons de détecter les conflits. Le défi, pour une application de ce type, est de fournir une réponse pendant que les joueurs peuvent encore réagir.


## 02 — Les règles du terrain

La grille compte cent lignes et cent colonnes, soit dix mille cases. Quatre équipes se partagent le terrain. Chaque joueur place la couleur de son équipe à l’endroit de son choix. Au classement, posséder une case rapporte exactement un point. Une équipe peut donc multiplier les clics sans gagner de terrain. Pour lire la carte, on regroupe les pixels en carrés de dix cases de côté. Ces cent zones sont les unités géographiques de notre analyse. Une zone contient donc cent cases. Sur la carte d’activité, un seul carré résume ce qui arrive à ces cent pixels.


## 03 — Une case, trois coups

Suivons maintenant une seule case, dans deux fenêtres du navigateur. Le premier joueur choisit une case vide. Son équipe gagne un point. S’il clique de nouveau sur la même case, on observe une action supplémentaire, mais le score reste identique. Un adversaire prend ensuite la case. Le classement transfère un point vers la deuxième équipe. Au total, on compte trois actions, une seule reprise et une seule case occupée. C’est un premier test pour contrôler la cohérence du jeu. Autre vérification possible, additionner les scores des quatre équipes et le nombre de cases libres. La somme doit toujours donner dix mille.


## 04 — Du navigateur aux statistiques

Pour comprendre ce qui vient de se passer, suivons les flèches de l’architecture. Docker Compose lance les services sur une seule machine. Le navigateur envoie le coup à un service Python construit avec FastAPI. Ce service le publie dans Apache Kafka. Un arbitre détermine ensuite son effet sur la grille. Deux traitements peuvent alors avancer à des vitesses différentes. La connexion WebSocket actualise la partie chez les joueurs. De son côté, Apache Spark regroupe les événements pour produire les statistiques.

## 05 — Les données d’un coup

Un coup contient quelques informations essentielles. L’identifiant de la manche sépare les différentes parties. Les coordonnées désignent la case. L’équipe indique la couleur à poser. Le serveur associe au coup une heure de référence. Cette heure permettra de comparer les actions dans la même fenêtre de temps. Les contrôles commencent dès l’entrée. Par exemple, sur une grille numérotée de zéro à quatre-vingt-dix-neuf, une colonne cent est hors limites. Le serveur doit écarter cette demande. Dans le journal des événements, on peut suivre la demande grâce à son identifiant et retrouver ensuite le résultat associé.


## 06 — L’ordre des événements

Que se passe-t-il si deux joueurs visent la même case presque au même instant ? Dans Kafka, le premier flux s’appelle pixel.actions. Il comprend trois partitions. La clé d’un message associe la manche et les coordonnées du pixel. Cette clé dirige les coups sur une même case vers la même partition. L’arbitre peut donc suivre l’ordre d’écriture des coups sur cette case. Deux pixels éloignés, en revanche, peuvent être traités indépendamment. Ce choix évite d’imposer une file d’attente unique aux dix mille pixels du terrain.


## 07 — Le rôle de l’arbitre

L’arbitre consulte la couleur précédente. Il peut alors distinguer une première occupation, une nouvelle action de la même équipe et une capture adverse. Cette distinction enrichit les données. La base de données PostgreSQL conserve le résultat du coup et son identifiant unique. Un second flux de Kafka, appelé pixel.resolved, transporte ce résultat. Le moteur d’analyse dispose ainsi de l’information qui manquait au clic initial. L’identifiant du coup permet de repérer un message reçu plusieurs fois.

## 08 — Trente secondes sous la loupe

Spark Structured Streaming regroupe les coups par manche, par zone et par fenêtre de trente secondes. La fenêtre avance par pas de cinq secondes. Prenons un exemple. À midi, on examine la demi-minute qui vient de s’écouler. Cinq secondes plus tard, les cinq secondes les plus anciennes sortent de la fenêtre. Les cinq nouvelles y entrent. Les deux observations se recouvrent donc sur vingt-cinq secondes. Additionner leurs totaux reviendrait à compter plusieurs fois une partie des événements.

## 09 — Une expérience reproductible

Revenons dans l’application. Pour tester le détecteur, il faut savoir à l’avance où se déroule une bataille. Le simulateur permet de programmer des coups dont on connaît le sens. Démarrons une manche vierge pour l’expérience témoin. Pendant quinze secondes, le simulateur alterne entre deux zones. Il dessine dans l’une et organise un duel dans l’autre. Les deux zones reçoivent le même nombre de coups. Pour retrouver le conflit, Spark dispose des changements de propriétaire, sans aucune étiquette de scénario.

## 10 — Le dessin

Observons d’abord la zone de gauche. Une seule équipe y choisit quatre-vingts cases différentes. Au fur et à mesure que le motif se forme, son territoire augmente. Chaque coup rencontre une case libre. Une carte qui mesure l’activité fera naturellement ressortir cette zone, car elle reçoit beaucoup de clics en peu de temps. Mais si l’on s’intéresse aux reprises, le compteur doit rester à zéro. L’équipe a pu achever son dessin sans rencontrer le moindre adversaire. Le dessin occupe finalement quatre cases sur cinq dans cette zone. Pourtant, il représente moins d’un pour cent de la grille entière.


## 11 — Le duel

Dans la zone de droite, les joueurs reviennent sans cesse sur les dix mêmes cases. Ils effectuent huit passages, en changeant d’équipe à chaque fois. Le premier passage occupe les dix cases libres. Chacun des sept passages suivants produit dix reprises. Sept fois dix, cela donne soixante-dix reprises. Le duel demande donc autant de coups que le dessin, alors qu’il n’occupe que dix cases à la fin. Cette différence serait invisible sur un simple compteur de clics. Vérifions le bilan sur la fresque. Les deux zones ont reçu cent soixante coups à elles deux. On doit retrouver exactement quatre-vingt-dix cases colorées.


## 12 — Comparer les cartes

Les deux cartes permettent maintenant de comparer les méthodes. La première règle signale une zone dès qu’elle reçoit quarante coups. Les deux zones dépassent ce seuil. La deuxième règle exige aussi qu’au moins la moitié des coups soient des reprises. Pour le dessin, le taux est nul. Pour le duel, on divise soixante-dix par quatre-vingts. On obtient quatre-vingt-sept virgule cinq pour cent. Seule la zone du duel remplit alors les deux conditions. Pourquoi conserver le minimum de quarante coups ? Sans ce seuil, une reprise isolée sur une seule action donnerait un taux de cent pour cent.


## 13 — Que vaut la détection ?

Sur ces deux exemples, la première méthode lance deux alertes, dont une seule est justifiée. La seconde écarte la fausse alerte et conserve le duel. Ce résultat reste limité au cas étudié. Imaginons maintenant qu’une équipe traverse un territoire adverse sans rencontrer de résistance. Elle peut provoquer beaucoup de reprises dans un seul sens. La seconde règle risque alors de signaler un duel. À l’inverse, elle peut manquer une bataille lente, qui reste sous le seuil des quarante coups.

## 14 — Mesurer la charge

Nous avons aussi mesuré la capacité de traitement du système. Le principe consiste à augmenter progressivement la cadence du simulateur. À chaque palier, on relève le nombre de coups reçus et le nombre de coups traités. Il faut distinguer le rythme demandé du débit réellement observé. Une attente peut apparaître à l’entrée du jeu ou au moment du calcul des statistiques. Pour comprendre les limites du système, il faut donc suivre ces deux étapes séparément. Sur une machine unique, les services se partagent les ressources disponibles. Les résultats décrivent donc une configuration locale précise.


## 15 — Faire grandir le système

La répartition des coups compte autant que leur nombre. Mille actions dispersées sur la grille peuvent se répartir entre plusieurs partitions. Mille actions sur un même pixel restent dans une seule partition pour préserver leur ordre. Ajouter des consommateurs ne suffit donc pas à accélérer ce second cas. Sur une installation plus importante, il faudrait aussi mesurer le rythme des écritures en base de données. Et combien de joueurs le serveur peut-il informer en même temps ? Ces mesures aideraient à choisir entre augmenter le nombre de partitions et optimiser la diffusion des données.


## 16 — Reprendre après une interruption

Comment vérifier que les statistiques résistent à une interruption ? On peut arrêter le traitement Spark, continuer à placer des pixels, puis relancer l’analyse. Pendant la pause, la fresque peut évoluer alors que les indicateurs restent anciens. Kafka conserve les événements pendant une durée définie. Spark utilise un point de reprise pour savoir où continuer. Le contrôle décisif consiste à comparer les comptes obtenus après rattrapage avec le journal des coups, sur la même manche et la même fenêtre.

## 17 — Trois notions voisines

La principale difficulté de conception a été de séparer trois notions proches. Un clic peut représenter une nouvelle action, une véritable conquête, ou la retransmission d’un message déjà traité. Les trois arrivent par le même flux. Un test simple les sépare : rejouer le même identifiant, puis contrôler que le score ne bouge pas. Une seconde difficulté venait des fenêtres qui se recouvrent. Additionner deux fenêtres voisines compte deux fois une partie des coups. L’application n’affiche donc qu’une fenêtre à la fois, et le banc d’essai raisonne par épisode plutôt que par fenêtre.

## 18 — Compter dans les deux sens

La question laissée ouverte était celle du sens des reprises. Reprenons-la sur un second scénario, la conquête. Une équipe occupe quarante cases de la zone, puis une équipe adverse les reprend une seule fois. On compte quatre-vingts coups et quarante reprises, soit un taux de cinquante pour cent. La deuxième règle signale donc un duel. Pourtant, personne n’a riposté. La méthode C compte les reprises dans chaque sens, pour chaque paire d’équipes, puis combine les deux sens par zone. Ici, le sens retour reste à zéro, et la zone n’est plus signalée. Sur mille deux cents épisodes de test, le score F un passe de zéro virgule trente-neuf pour la règle B à zéro virgule quatre-vingt-seize pour la méthode C.


## 19 — Prévoir sans partager les coups

Détecter un duel en cours est utile. Peut-on l’annoncer à l’avance ? Un modèle estime le risque de duel des quinze prochaines secondes, zone par zone. Il observe seize variables, comme le nombre de coups récents, la part de reprises, ou le temps écoulé depuis la dernière capture. L’apprentissage est réparti sur quatre nœuds. Chaque nœud garde les coups de sa région et n’envoie que les deux cent dix-sept poids de son modèle dans Kafka. Un agrégateur en calcule la moyenne, puis renvoie le modèle suivant. Après quatre-vingts tours, la précision moyenne atteint zéro virgule soixante-treize. En réunissant tous les coups sur une seule machine, on obtient zéro virgule soixante-quatorze. La meilleure règle à une seule variable plafonne à zéro virgule vingt-sept. En laboratoire, l’alerte précède le duel de cinq secondes en médiane.


## 20 — Un lac de vingt et un millions de coups

La quatrième version change d’échelle. Spark rejoue deux mille quatre cents parties et construit un lac de données en trois étages. L’étage bronze conserve vingt et un millions trois cent mille coups bruts. L’étage argent les nettoie et les ordonne. L’étage or n’en garde que deux millions cent mille lignes, une par zone et par fenêtre, avec son étiquette de duel. Onze pour cent de ces lignes annoncent un duel. Trois modèles de la bibliothèque MLlib apprennent sur ce lac. La régression logistique atteint zéro virgule soixante et un de précision moyenne. La forêt aléatoire monte à zéro virgule quatre-vingt-un. Le gradient boosté atteint zéro virgule quatre-vingt-trois. C’est lui que l’application sert en direct, à côté du modèle fédéré.


## 21 — Ce que coûte le calcul

Reste à savoir si ce calcul tient la charge. Sur un million six cent mille coups, un seul cœur demande trente-six secondes. Deux cœurs descendent à dix-neuf secondes. Quatre cœurs terminent en dix secondes et demie, soit une accélération de trois virgule quatre. Le format de stockage pèse autant que les cœurs. Lire tout le lac en texte demande huit secondes et demie. Le même contenu en Parquet se lit en six dixièmes de seconde. Enfin, nous avons déséquilibré le terrain pour concentrer les coups sur quelques cases. Regrouper par zone reste stable. Regrouper par case multiplie par huit les données échangées entre les machines. Le choix de la clé de regroupement compte donc plus que le déséquilibre lui-même.


## 22 — Ce que montre PixelWar

Reprenons la question de départ. Avec quatre-vingts coups de chaque côté, comment reconnaître la bataille ? Il fallait conserver la couleur précédente de chaque case pour pouvoir compter les reprises. Kafka fait circuler ces événements, et Spark permet de les comparer dans le temps et dans l’espace. Compter ensuite les reprises dans les deux sens sépare le duel d’une simple conquête. Enfin, un modèle appris sur les parties passées annonce les duels avant qu’ils n’éclatent, sans jamais rassembler les coups en un seul endroit. Le journal des événements permet de comparer toutes ces approches en rejouant exactement la même partie. Merci pour votre attention.
