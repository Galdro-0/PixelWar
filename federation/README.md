# Prévoir les duels par apprentissage fédéré

La méthode C constate un duel. Ce module estime la probabilité qu’elle se déclenche dans les **quinze prochaines secondes**. Quatre nœuds apprennent, chacun avec les coups de sa région. Les coups restent dans les nœuds. Seuls des poids et des comptes agrégés circulent dans Kafka.

## Correspondance avec le sujet du TP

| Étape proposée | Dans PixelWar |
|---|---|
| 1. Collecter des données en temps réel | Coups des joueurs et du simulateur, API FastAPI |
| 2. Les envoyer vers des topics Kafka | `pixel.actions`, `pixel.resolved`, puis `pixel.region.0` à `3` |
| 3. Plusieurs consommateurs, un par client | Quatre conteneurs `noeud-0` à `noeud-3`, chacun abonné à sa seule région |
| 4. Traiter et entraîner localement | `node.py` : journal SQLite privé, seize variables, réseau de 217 paramètres |
| 5. Garder les données locales, transmettre les poids | `fl.updates` contient des poids, des pertes et des comptes d’erreurs |
| 6. Agréger | `server.py` : moyenne pondérée FedAvg avec élan |
| 7. Répéter | Un tour toutes les 15 s, `fl.rounds` |
| 8. Évaluer et comparer | Nœuds isolés, modèle centralisé, règle calibrée, modèle figé |

## Circuit

```text
pixel.resolved ──► routeur ──► pixel.region.N ──► nœud N ──► fl.forecasts ──► agrégateur ──► PostgreSQL
                                                    │ ▲
                                     poids, comptes │ │ modèle servi, candidat
                                         fl.updates ▼ │ fl.rounds
                                                 agrégateur
```

- **routeur** joue le rôle des capteurs. Dans un déploiement réel, chaque nœud collecterait directement les coups de sa région. Il n’a pas d’état et se réplique : `docker compose up -d --scale routeur=3`. Trois est le nombre de partitions de `pixel.resolved`.
- **nœud** écrit les coups et l’offset Kafka dans la même transaction SQLite. Un redémarrage reprend au bon endroit et les répétitions sont écartées par leur identifiant. Le conteneur ne reçoit pas l’adresse de PostgreSQL.
- **agrégateur** ne lit jamais les coups. Il sert le modèle, archive les tours et les prévisions.

Les topics de cette partie ne gardent leurs messages qu’une heure.

## Fichiers

| Fichier | Contenu |
|---|---|
| [features.py](features.py) | Fenêtres, seize variables, étiquettes. Même score de réciprocité que Spark |
| [model.py](model.py) | Réseau, gradient, FedAvg, élan, précision moyenne, en NumPy seul |
| [node.py](node.py), [server.py](server.py), [router.py](router.py), [bus.py](bus.py) | Les trois programmes et leurs topics |
| [experience.py](experience.py) | Laboratoire : fédéré, isolé, centralisé, règle |
| [adaptation.py](adaptation.py) | Huit manches successives, prévisions jugées après coup |
| [test_federation.py](test_federation.py) | Seize tests sans Kafka ni base |
| `modele.json` | Modèle de départ, produit par `experience.py` |

## Lire les choix

**L’étiquette.** À une fin de fenêtre `t`, les variables n’utilisent que les coups de `[t − 30 s, t[`. L’étiquette vaut 1 si C se déclenche en `t + 5`, `t + 10` ou `t + 15` s. Les zones où C est déjà déclenchée sont exclues. Un test vérifie que le nœud, coup par coup, fabrique exactement les mêmes exemples que l’expérience hors ligne.

**Une manche interrompue.** Si une nouvelle manche commence pendant ces quinze secondes, la suite n’a pas pu se produire. L’exemple est écarté, car « pas de duel » serait faux.

**Pas de moyenne globale.** Les variables sont ramenées à une échelle fixe par un logarithme. Calculer une moyenne commune aurait demandé un échange de plus entre les nœuds.

**Modèle servi et candidat.** Le candidat reçoit les tours. Les nœuds comparent les deux modèles sur un quart de leurs zones, jamais utilisées pour apprendre. Le candidat n’est promu que si la perte baisse d’au moins 0,5 %. Après quatre contrôles perdus, il repart du modèle servi. Il faut au moins deux nœuds pour agréger, sinon le candidat ne serait plus qu’un modèle local.

**Un nœud absent** ne bloque rien. L’agrégateur clôt le tour après six secondes avec les réponses reçues.

## Reproduire

```sh
docker compose run --rm --no-deps agregateur test_federation.py
docker compose run --rm --no-deps -v ./livrables:/out agregateur experience.py
docker compose run --rm --no-deps -v ./livrables:/out agregateur adaptation.py
python tests/federation_direct.py --manches 5 --sortie livrables/federation-direct.json
```

Les deux expériences durent chacune moins d’une minute. `experience.py` écrit aussi `livrables/modele.json`. Pour livrer un nouveau modèle, le copier dans `federation/` et reconstruire l’image. `federation_direct.py` ouvre de vraies manches et dure environ 80 s par manche.

## Résultats

Voir le [README principal](../README.md#prévisions-fédérées). Les réglages ont été choisis sur la validation. Une première version relançait l’optimiseur Adam à chaque tour dans chaque nœud. Ses premiers pas normalisés éloignaient les nœuds les uns des autres : 0,55 de précision moyenne en validation. La descente de gradient simple avec un élan de 0,9 côté serveur atteint 0,69, contre 0,72 pour le modèle centralisé. Cette première version avait aussi été mesurée sur le test avant le changement, avec 0,65 au lieu de 0,73. Le test n’a pas servi à choisir la nouvelle.

## Limites

- Les joueurs sont simulés. Les scénarios d’adaptation viennent tous du générateur « Conquête ».
- Les quatre nœuds partagent une machine et un courtier. L’isolation est logique : abonnements et volumes séparés, sans authentification Kafka.
- Les poids ne sont ni chiffrés ni bruités. Un agrégateur curieux pourrait en déduire des informations. L’agrégation sécurisée et la confidentialité différentielle seraient les étapes suivantes.
- La dernière étiquette d’une manche arrivée à son terme peut manquer un duel que la clôture a empêché.
- L’avance se mesure entre deux fins de fenêtre, par pas de cinq secondes.
