"""Passage à l'échelle : cœurs, volume, format de stockage et zones déséquilibrées.

Les durées des tâches et les octets lus viennent du journal d'événements de Spark,
pas d'une estimation. Fermer les autres programmes pendant la mesure.

    docker compose run --rm --no-deps -v ./livrables:/out spark-ml passage.py

Écrit passage.json. Chaque durée est la médiane de plusieurs répétitions.
"""
import argparse
import json
import os
import shutil
import statistics
import time
from pathlib import Path

from pyspark.sql import functions as F

from lac import CASE, LAC, SOURCES, exemples, lire_jeu, session

JOURNAL = Path("/tmp/journal-spark")


class Mesure:
    """Une session Spark avec n cœurs, dont on relit le journal après l'arrêt."""

    def __init__(self, coeurs, **conf):
        shutil.rmtree(JOURNAL, ignore_errors=True)
        JOURNAL.mkdir()
        self.spark = session("passage", **{
            "spark.master": f"local[{coeurs}]", "spark.eventLog.enabled": "true",
            "spark.eventLog.dir": JOURNAL.as_uri(), "spark.eventLog.compress": "false",
            "spark.eventLog.rolling.enabled": "false", **conf})
        self.bornes = {}

    def chrono(self, nom, travail, repetitions=3):
        durees = []
        for _ in range(repetitions):
            self.spark.sparkContext._jvm.System.gc()
            debut, t = time.time() * 1000, time.monotonic()
            travail()
            durees.append(round(time.monotonic() - t, 2))
            self.bornes.setdefault(nom, []).append((debut, time.time() * 1000))
        print(nom, durees, flush=True)
        return {"secondes": statistics.median(durees), "essais": durees}

    def fermer(self):
        """Tâches et octets de la dernière répétition de chaque travail."""
        self.spark.stop()
        taches = []
        for ligne in next(f for f in JOURNAL.iterdir() if f.is_file() and not f.name.startswith(".")).open():
            e = json.loads(ligne)
            if e["Event"] == "SparkListenerTaskEnd" and e.get("Task Metrics"):
                i, m = e["Task Info"], e["Task Metrics"]
                taches.append((i["Launch Time"], i["Finish Time"], e["Stage ID"],
                               m["Input Metrics"]["Bytes Read"], m["Shuffle Read Metrics"]["Remote Bytes Read"]
                               + m["Shuffle Read Metrics"]["Local Bytes Read"], m["Disk Bytes Spilled"]))
        sortie = {}
        for nom, essais in self.bornes.items():
            a, b = essais[-1]
            siennes = [t for t in taches if a - 5 <= t[0] and t[1] <= b + 5]
            sortie[nom] = {"octets_lus": sum(t[3] for t in siennes), "octets_redistribues": sum(t[4] for t in siennes),
                           "octets_deverses": sum(t[5] for t in siennes), "taches": len(siennes),
                           "tache_max_s": round(max(t[1] - t[0] for t in siennes) / 1000, 2),
                           "travail_total_s": round(sum(t[1] - t[0] for t in siennes) / 1000, 2)}
        return sortie


def calcul(df, **options):
    """Exécute toute la chaîne des variables sans écrire le résultat."""
    exemples(df, **SOURCES["jeu"], **options).write.format("noop").mode("overwrite").save()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--lac", type=Path, default=LAC / "jeu")
    parser.add_argument("--heures", type=int, default=6, help="heures de jeu pour la mesure des cœurs")
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--etapes", nargs="+", default=["coeurs", "volume", "formats", "desequilibre"])
    parser.add_argument("--sortie", type=Path, default=Path("/out"))
    args = parser.parse_args()
    argent, bronze, n = str(args.lac / "argent"), str(args.lac / "bronze"), args.repetitions
    total = len(os.sched_getaffinity(0))
    paliers = [c for c in (1, 2, 4, 8, 16) if c <= total]
    heures = sorted(p.name.split("=")[1] for p in Path(argent).glob("heure=*"))
    # La première et la dernière heure sont incomplètes.
    pleines = heures[1:-1] or heures
    lot = lambda spark, k: spark.read.parquet(argent).where(F.col("heure").isin(pleines[:k]))
    fichier = args.sortie / "passage.json"
    bilan = json.loads(fichier.read_text()) if fichier.exists() else {}
    bilan["machine"] = {"coeurs": total, "heures_disponibles": len(pleines)}

    if "coeurs" in args.etapes:
        bilan["coeurs"] = []
        for c in paliers:
            m = Mesure(c)
            df = lot(m.spark, args.heures)
            coups = df.count()
            calcul(lot(m.spark, 1))           # préchauffage de la machine virtuelle Java
            r = m.chrono("calcul", lambda: calcul(df), n)
            bilan["coeurs"].append({"coeurs": c, "coups": coups, **r, **m.fermer()["calcul"]})
        un = bilan["coeurs"][0]["secondes"]
        for r in bilan["coeurs"]:
            r["acceleration"] = round(un / r["secondes"], 2)
            r["coups_par_s"] = round(r["coups"] / r["secondes"])

    if "volume" in args.etapes:
        m, bilan["volume"] = Mesure(total), []
        calcul(lot(m.spark, 1))
        for k in sorted({k for k in (1, 3, 9, 18, len(pleines)) if k <= len(pleines)}):
            coups = lot(m.spark, k).count()
            r = m.chrono(f"h{k}", lambda: calcul(lot(m.spark, k)), n if k < 18 else 1)
            bilan["volume"].append({"heures": k, "coups": coups, **r, "coups_par_s": round(coups / r["secondes"])})
        journal = m.fermer()
        for r in bilan["volume"]:
            r.update(journal[f"h{r['heures']}"])

    if "formats" in args.etapes:
        m, bilan["formats"] = Mesure(total), {}
        lire = {"csv": lambda: lire_jeu(m.spark, bronze), "parquet": lambda: m.spark.read.parquet(argent)}
        debut = F.unix_millis(F.to_timestamp(F.lit(pleines[0]), "yyyy-MM-dd-HH"))
        filtres = {
            "tout": {k: (lambda d: d) for k in lire},
            "une_heure": {"csv": lambda d: d.where((F.col("ts") >= debut) & (F.col("ts") < debut + 3_600_000)),
                          "parquet": lambda d: d.where(F.col("heure") == pleines[0])},
        }
        reponses = {}
        for requete, par_format in filtres.items():
            for nom, filtre in par_format.items():
                def question():
                    reponses[requete, nom] = sorted(map(tuple, filtre(lire[nom]()).groupBy("equipe").count().collect()))
                question()
                bilan["formats"][f"{requete}_{nom}"] = m.chrono(f"{requete}_{nom}", question, n)
            assert reponses[requete, "csv"] == reponses[requete, "parquet"], requete
        for nom, v in m.fermer().items():
            bilan["formats"][nom].update(v)

    if "desequilibre" in args.etapes:
        # 40 % des zones sont fondues en une seule, comme une case célèbre que tout le monde vise.
        m, bilan["desequilibre"] = Mesure(total), {}
        chaude = F.pmod(F.xxhash64("partie", F.floor(F.col("x") / 10), F.floor(F.col("y") / 10)), F.lit(100)) < 40
        def fondre(d):
            return (d.withColumn("_c", chaude).withColumn("partie", F.when(F.col("_c"), "chaude").otherwise(F.col("partie")))
                    .withColumn("x", F.when(F.col("_c"), F.col("x") % 10).otherwise(F.col("x")))
                    .withColumn("y", F.when(F.col("_c"), F.col("y") % 10).otherwise(F.col("y"))).drop("_c"))
        calcul(lot(m.spark, 1))
        for etat, prepare in (("uniforme", lambda d: d), ("desequilibre", fondre)):
            for nom, options in (("par_zone", {}), ("par_case", {"cle": CASE})):
                df = prepare(lot(m.spark, args.heures))
                bilan["desequilibre"][f"{etat}_{nom}"] = m.chrono(f"{etat}_{nom}", lambda: calcul(df, **options), n)
        for nom, v in m.fermer().items():
            bilan["desequilibre"][nom].update(v)

    fichier.write_text(json.dumps(bilan, indent=1, ensure_ascii=False), encoding="utf-8")
    print("OK ·", json.dumps(bilan)[:1500])


if __name__ == "__main__":
    main()
