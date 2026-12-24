"""Télécharge quelques fichiers officiels de r/place 2022 dans le lac.

Les 79 fichiers publiés par Reddit ne sont pas numérotés dans l'ordre du temps.
Ceux par défaut se suivent : le 3 avril 2022 de 12 h 28 à 18 h 22 (UTC), 0,9 Go.

    docker compose run --rm --no-deps --entrypoint python3 spark-ml /opt/pixelwar/telecharger.py
"""
import argparse
import shutil
import urllib.request
from pathlib import Path

SITE = "https://placedata.reddit.com/data/canvas-history/2022_place_canvas_history-{:012d}.csv.gzip"

parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
parser.add_argument("--fichiers", type=int, nargs="+", default=[39, 42, 36, 37, 38, 43])
parser.add_argument("--dossier", type=Path, default=Path("/lac/rplace/bronze"))
args = parser.parse_args()
args.dossier.mkdir(parents=True, exist_ok=True)
for n in args.fichiers:
    # Spark reconnaît la compression à l'extension : .gz, et non .gzip.
    cible = args.dossier / f"{n}.csv.gz"
    if cible.exists():
        print(cible, "déjà présent")
        continue
    partiel = cible.with_suffix(".partiel")
    with urllib.request.urlopen(SITE.format(n), timeout=60) as source, partiel.open("wb") as sortie:
        shutil.copyfileobj(source, sortie, 1 << 20)
    partiel.rename(cible)
    print(cible, cible.stat().st_size, "octets", flush=True)
