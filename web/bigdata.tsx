import { useState } from "react";
import {
  ArrowRight,
  Cpu,
  Database,
  FileArchive,
  Flame,
  Gauge,
  ListOrdered,
  Sparkles,
  TrendingUp,
} from "lucide-react";
import lake from "../livrables/lac-jeu.json";
import ml from "../livrables/mllib-jeu.json";
import scale from "../livrables/passage.json";
import fl from "../livrables/federation.json";
import { fmt } from "./board";
import { Bars, Lines, colors, two, type Bar } from "./charts";
import { RealPlayers } from "./rplace";
import "./bigdata.css";

const { green, orange, blue, gray } = colors;
const million = (n: number) =>
  n >= 1e6 ? fmt(Math.round(n / 1e5) / 10) + " M" : fmt(n);
const size = (n: number) =>
  n >= 1e9
    ? two.format(n / 1e9) + " Go"
    : n >= 1e6
      ? fmt(Math.round(n / 1e6)) + " Mo"
      : fmt(Math.round(n / 1e3)) + " ko";
const seconds = (n: number) => fmt(Math.round(n * 10) / 10) + " s";

function Choice<T extends string>({
  label,
  options,
  value,
  set,
}: {
  label: string;
  options: readonly (readonly [T, string])[];
  value: T;
  set: (v: T) => void;
}) {
  return (
    <div className="seg row" role="group" aria-label={label}>
      {options.map(([key, text]) => (
        <button
          key={key}
          className={key === value ? "active" : ""}
          aria-pressed={key === value}
          onClick={() => set(key)}
        >
          {text}
        </button>
      ))}
    </div>
  );
}

const names = {
  boosting: ["Boosting", "arbres corrigés un à un"],
  foret: ["Forêt aléatoire", "arbres indépendants"],
  logistique: ["Régression logistique", "modèle linéaire"],
} as const;
type Model = keyof typeof names;
const models = Object.keys(names) as Model[];
const lots = [
  ["grand", "Dernières heures"],
  ["test", "Lot fédéré"],
  ["stress", "Lot bruité"],
] as const;

function Models() {
  const [lot, choose] = useState<(typeof lots)[number][0]>("grand");
  const results = (m: Model) =>
    lot === "grand"
      ? ml.modeles[m].test
      : lot === "test"
        ? ml.federation_test[m]
        : ml.federation_stress[m];
  const count = results("boosting").exemples;
  const bars: Bar[] = models.map((m) => ({
    name: names[m][0],
    note: names[m][1],
    value: results(m).ap,
    text: two.format(results(m).ap),
    color: m === ml.servi ? green : gray,
  }));
  if (lot === "grand")
    bars.push({
      name: "Meilleure règle",
      note: "une variable, un seuil",
      value: ml.regle.ap,
      text: two.format(ml.regle.ap),
      color: gray,
    });
  else {
    const f = fl[lot];
    bars.push(
      {
        name: "Réseau centralisé",
        note: "217 paramètres",
        value: f.centralise.ap,
        text: two.format(f.centralise.ap),
        color: gray,
      },
      {
        name: "Réseau fédéré",
        note: "coups gardés par région",
        value: f.federe.ap,
        text: two.format(f.federe.ap),
        color: orange,
      },
      {
        name: "Meilleure règle",
        note: "une variable, un seuil",
        value: f.regle.ap,
        text: two.format(f.regle.ap),
        color: gray,
      },
    );
  }
  return (
    <section>
      <h3>
        <Sparkles />
        Quel modèle prévoit le mieux ?
      </h3>
      <Choice label="Lot de test" options={lots} value={lot} set={choose} />
      <Bars bars={bars.sort((a, b) => b.value - a.value)} max={1} />
      <p>
        Précision moyenne sur {fmt(count)} fenêtres jamais vues.{" "}
        {lot === "grand"
          ? "Les modèles ont appris sur les premières heures et sont jugés sur les dernières."
          : "Ce sont les épisodes du chapitre fédéré : les modèles se comparent directement. Spark a eu accès à tous les coups et à bien plus d’exemples."}
      </p>
    </section>
  );
}

const questions = [
  ["tout", "Lire tout"],
  ["une_heure", "Une heure"],
] as const;
function Formats() {
  const [q, ask] = useState<(typeof questions)[number][0]>("une_heure");
  const csv = scale.formats[`${q}_csv`],
    parquet = scale.formats[`${q}_parquet`];
  const row = (name: string, r: typeof csv, color: string): Bar => ({
    name,
    note: size(r.octets_lus) + " lus",
    value: r.secondes,
    text: seconds(r.secondes),
    color,
  });
  return (
    <section>
      <h3>
        <FileArchive />
        CSV ou Parquet ?
      </h3>
      <Choice label="Requête" options={questions} value={q} set={ask} />
      <Bars
        bars={[
          row("CSV compressé", csv, gray),
          row("Parquet partitionné", parquet, green),
        ]}
      />
      <p>
        Compter les coups de chaque équipe{" "}
        {q === "tout" ? "sur tout l’historique" : "pendant une heure de jeu"}.{" "}
        {q === "tout"
          ? "Parquet ne lit que la colonne utile."
          : "Parquet ouvre un seul dossier horaire. Le CSV doit être relu en entier."}
      </p>
    </section>
  );
}

function Skew() {
  const d = scale.desequilibre;
  const row = (
    name: string,
    r: (typeof d)["uniforme_par_zone"],
    color: string,
  ): Bar => ({
    name,
    note: "tâche la plus longue " + seconds(r.tache_max_s),
    value: r.secondes,
    text: seconds(r.secondes),
    color,
  });
  return (
    <section>
      <h3>
        <Flame />
        Et si tout le monde vise la même zone ?
      </h3>
      <Bars
        bars={[
          row("Coups répartis · clé zone", d.uniforme_par_zone, gray),
          row("Coups répartis · clé case", d.uniforme_par_case, gray),
          row("Zone brûlante · clé zone", d.desequilibre_par_zone, green),
          row("Zone brûlante · clé case", d.desequilibre_par_case, orange),
        ]}
      />
      <p>
        Ici, 40 % des zones sont fondues en une seule, traitée par une seule
        tâche. Le remède classique, une clé plus fine, raccourcit cette tâche
        mais déplace{" "}
        {fmt(
          Math.round(
            d.desequilibre_par_case.octets_redistribues /
              d.desequilibre_par_zone.octets_redistribues,
          ),
        )}{" "}
        fois plus de données. Avec {scale.machine.coeurs} cœurs, il coûte plus
        qu’il ne rapporte : la clé « zone » est conservée.
      </p>    </section>
  );
}

const stages = [
  {
    name: "Bronze",
    tool: "CSV compressé",
    n: million(lake.etages.bronze.lignes),
    unit: "coups bruts",
    weight: size(lake.etages.bronze.octets),
  },
  {
    name: "Argent",
    tool: "Parquet par heure",
    n: million(lake.etages.argent.lignes),
    unit: "coups validés",
    weight: size(lake.etages.argent.octets),
  },
  {
    name: "Or",
    tool: "16 variables",
    n: million(lake.etages.or.lignes),
    unit: "exemples étiquetés",
    weight: size(lake.etages.or.octets),
  },
  {
    name: "Modèle",
    tool: "Spark MLlib",
    n: two.format(ml.modeles[ml.servi as Model].test.ap),
    unit: "précision moyenne",
    weight: "servi en direct",
  },
];
const importance = Object.entries(ml.modeles.boosting.importance)
  .sort((a, b) => b[1] - a[1])
  .slice(0, 8);
const labels: Record<string, string> = {
  coups_30s: "Coups sur 30 s",
  coups_10s: "Coups sur 10 s",
  coups_5s: "Coups sur 5 s",
  reprises_30s: "Reprises sur 30 s",
  reprises_10s: "Reprises sur 10 s",
  reprises_5s: "Reprises sur 5 s",
  reciproques: "Reprises réciproques",
  flux_dominant: "Plus gros flux entre deux équipes",
  cases_jouees: "Cases jouées",
  cases_reprises: "Cases reprises",
  retours_ancien_proprietaire: "Retours d’un ancien propriétaire",
  coups_max_par_case: "Coups sur la case la plus jouée",
  equipes: "Nombre d’équipes",
  part_equipe_dominante: "Part de l’équipe dominante",
  part_reprises: "Part de reprises",
  calme_depuis_reprise_s: "Temps depuis la dernière reprise",
};
const last = scale.coeurs[scale.coeurs.length - 1];

export default function BigData() {
  return (
    <div id="bigdata">
      <ol className="lake" aria-label="Étages du lac de données">
        {stages.map((s, i) => (
          <li key={s.name} className={i === 3 ? "final" : ""}>
            <span>
              <b>{s.name}</b> {s.tool}
            </span>
            <strong>{s.n}</strong>
            <span>{s.unit}</span>
            <small>{s.weight}</small>
            {i < 3 && <ArrowRight aria-hidden="true" />}
          </li>
        ))}
      </ol>
      <div className="big-grid">
        <Models />
        <section>
          <h3>
            <TrendingUp />
            Plus de données aident-elles ?
          </h3>
          <Lines
            caption="Précision moyenne selon le nombre d’exemples d’apprentissage"
            unit="Exemples"
            max={1}
            labels={ml.volume.map((v) => fmt(v.exemples) + " ex.")}
            lines={[
              {
                name: "Boosting",
                color: green,
                values: ml.volume.map((v) => v.boosting.ap),
              },
              {
                name: "Régression logistique",
                color: blue,
                values: ml.volume.map((v) => v.logistique.ap),
              },
            ]}
          />
          <p>
            Chaque point réentraîne le modèle avec environ trois fois plus
            d’exemples. La régression logistique plafonne vite. Le boosting
            continue de progresser : c’est lui qui justifie un gros volume.
          </p>
        </section>
        <section>
          <h3>
            <Cpu />
            Que gagne-t-on avec plus de cœurs ?
          </h3>
          <Bars
            max={last.coeurs}
            bars={scale.coeurs.map((r) => ({
              name: r.coeurs + (r.coeurs > 1 ? " cœurs" : " cœur"),
              note: seconds(r.secondes),
              value: r.acceleration,
              text: "× " + two.format(r.acceleration),
              color: r === last ? green : gray,
            }))}
          />
          <p>
            Calcul des variables sur {million(last.coups)} de coups. Une barre
            pleine serait une accélération parfaite, de ×&nbsp;{last.coeurs}. Avec{" "}
            {last.coeurs} cœurs, Spark traite {fmt(last.coups_par_s)} coups par
            seconde.
          </p>
        </section>
        <section>
          <h3>
            <Gauge />
            Le débit tient-il quand le volume grandit ?
          </h3>
          <Bars
            bars={scale.volume.map((v, i) => ({
              name: million(v.coups) + " de coups",
              note: seconds(v.secondes),
              value: v.coups_par_s,
              text: fmt(Math.round(v.coups_par_s / 1000)) + " k/s",
              color: i === scale.volume.length - 1 ? green : gray,
            }))}
          />
          <p>
            Milliers de coups traités par seconde, avec {last.coeurs} cœurs. Une
            barre stable signifie qu’un volume double demande un temps double.
          </p>
        </section>
        <Formats />
        <Skew />
        <section>
          <h3>
            <ListOrdered />
            Que regarde le modèle ?
          </h3>
          <Bars
            bars={importance.map(([k, v]) => ({
              name: labels[k],
              value: v,
              text: fmt(Math.round(100 * v)) + " %",
              color: green,
            }))}
          />
          <p>
            Part de chaque variable dans les décisions du boosting, huit
            premières sur seize.
          </p>
        </section>
        <section>
          <h3>
            <Database />
            Un seul code, deux usages
          </h3>
          <p>
            Les variables sont écrites une seule fois, dans{" "}
            <code>bigdata/variables.py</code>. Spark les calcule en bloc sur
            l’historique pour apprendre, puis toutes les cinq secondes sur les
            trente dernières secondes reçues de Kafka pour prévoir.
          </p>
          <p>
            Un test vérifie que les deux calculs donnent exactement les mêmes
            valeurs, et qu’elles égalent celles des nœuds fédérés.
          </p>
          <a className="action lime" href="#previsions">
            Voir les prévisions en direct <ArrowRight />
          </a>
        </section>
      </div>
      <RealPlayers />
      <div className="hint">
        Sauf r/place, joueurs simulés par le moteur du jeu · mesures reproductibles sur une
        seule machine de {scale.machine.coeurs} cœurs.
      </div>
    </div>
  );
}
