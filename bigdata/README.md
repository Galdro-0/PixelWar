# Big Data : lac de données, Spark MLlib et passage à l'échelle

Le jeu produit quelques milliers de coups par manche. Ce dossier traite la même question, « cette zone va-t-elle entrer en duel dans les quinze secondes ? », avec des dizaines de millions de coups et les outils prévus pour ce volume.

```text
générateur ou CSV r/place ─► bronze (CSV) ─► argent (Parquet, par heure) ─► or (16 variables, étiquette)
                                                                              │
                                                       Spark MLlib : logistique, forêt, boosting
                                                                              │ modèle/
Kafka pixel.resolved ─► prevision.py, toutes les 5 s ◄────────────────────────┘
                              └─► PostgreSQL ml_forecasts ─► onglet Prévisions
```

| Fichier | Rôle |
|---|---|
| [generateur.py](generateur.py) | Coups synthétiques, produits en parallèle par les exécuteurs. Une partie ne dépend que de son numéro et de la graine. |
| [lac.py](lac.py) | Les trois étages du lac. Lit aussi le format officiel de r/place 2022. |
| [telecharger.py](telecharger.py) | Six fichiers officiels de r/place 2022, consécutifs dans le temps |
| [variables.py](variables.py) | Les seize variables et l'étiquette, uniquement avec des opérations Spark |
| [apprentissage.py](apprentissage.py) | Trois modèles MLlib, réglage sur la validation, mesure sur le test, effet du volume |
| [passage.py](passage.py) | Cœurs, volume, CSV contre Parquet, zone brûlante. Relit le journal d'événements de Spark. |
| [prevision.py](prevision.py) | Le modèle appliqué à la manche en cours |
| [modele/](modele/) | Modèle MLlib livré et son seuil |
| [test_bigdata.py](test_bigdata.py) | Égalité avec le calcul Python de référence, sur l'historique et en direct |

## Reproduire

Arrêter la plateforme avant ces calculs (`docker compose stop`) pour leur laisser la mémoire. Adapter `--driver-memory` à celle de Docker et `--parties` à la durée souhaitée. Une partie représente environ 9 000 coups.

```sh
docker compose run --rm --no-deps spark-ml /opt/pixelwar/test_bigdata.py
docker compose run --rm --no-deps -v ./livrables:/out spark-ml --master "local[*]" --driver-memory 4g /opt/pixelwar/lac.py --parties 2400
docker compose run --rm --no-deps -v ./livrables:/out spark-ml --master "local[*]" --driver-memory 4g /opt/pixelwar/apprentissage.py
docker compose run --rm --no-deps -v ./livrables:/out spark-ml --driver-memory 4g /opt/pixelwar/passage.py
```

Avec de vrais joueurs (0,9 Go à télécharger) :

```sh
docker compose run --rm --no-deps --entrypoint python3 spark-ml /opt/pixelwar/telecharger.py
docker compose run --rm --no-deps -v ./livrables:/out spark-ml --master "local[*]" --driver-memory 6g /opt/pixelwar/lac.py --source rplace
docker compose run --rm --no-deps -v ./livrables:/out spark-ml --master "local[*]" --driver-memory 6g /opt/pixelwar/apprentissage.py --source rplace
```

Le lac reste dans le volume Docker `lac`. Le nouveau modèle est écrit dans `/lac/modele`. Pour le servir, ajouter `MODELE: /lac/modele` à l'environnement de `spark-ml` dans `compose.yaml`.

## Choix techniques

**Un seul transfert entre tâches.** Retrouver l'ancien propriétaire demande de regrouper par case, compter les équipes de regrouper par zone. Les coups sont répartis une fois par zone. Tous les regroupements suivants contiennent la zone dans leur clé, donc Spark n'a plus rien à déplacer.

**Ni jointure ni boucle Python.** Compter les cases, les équipes et les paires d'adversaires d'une fenêtre demande trois regroupements différents. Chaque ligne est émise avec trois clés, puis une dernière agrégation rassemble tout.

**Zone brûlante.** Répartir par zone a une faiblesse : une zone très disputée occupe une seule tâche. La clé `CASE` de `lac.py` répartit par case, au prix de redistributions supplémentaires. Nous attendions un gain. `passage.py` montre l'inverse sur quatre cœurs : la tâche la plus longue raccourcit, mais le calcul complet ralentit. La clé par zone reste donc le réglage par défaut. Avec beaucoup plus de cœurs, la plus longue tâche deviendrait la limite et la conclusion pourrait changer.

**r/place.** Une personne y attend cinq minutes entre deux coups. Les fenêtres durent donc vingt fois plus longtemps que dans le jeu. Il n'y a pas d'équipes, seulement des couleurs : deux communautés qui utilisent la même couleur se confondent, et un dessin réparé avec une autre couleur ressemble à un duel. Le propriétaire d'une case est inconnu avant son premier coup du 3 avril à 12 h 28.

**Découpage chronologique.** Deux fenêtres voisines partagent 25 secondes de coups. Un tirage au hasard en placerait une dans l'apprentissage et l'autre dans le test. Les modèles apprennent donc sur les premières heures et sont jugés sur les dernières, avec une marge entre les lots.

**Même calcul en direct.** `prevision.py` appelle `variables.py`. Il ne garde que les trente dernières secondes et reconstitue le propriétaire de chaque case à l'ouverture de la fenêtre.
