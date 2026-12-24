import { memo, useEffect, useState } from "react";
import {
  BrainCircuit,
  ChartNoAxesColumn,
  ChartSpline,
  HardDrive,
  Radar,
  RefreshCw,
  Swords,
} from "lucide-react";
import lab from "../livrables/federation.json";
import runs from "../livrables/adaptation.json";
import { clock, fmt, verdict, type State } from "./board";
import { Bars, Lines, colors, two } from "./charts";
import "./federation.css";

const regions = ["Nord-ouest", "Nord-est", "Sud-ouest", "Sud-est"];
type Forecasts = {
  forecasts: { t: number; zx: number; zy: number; p: number; alert: boolean }[];
  score: {
    judged: number;
    tp: number;
    fp: number;
    fn: number;
    onsets: number;
    anticipated: number;
    lead_ms: number | null;
  };
};
type Source = "federe" | "mllib";
type Live = {
  now: number;
  model: { round: number; version: number; threshold: number } | null;
  nodes: {
    node: number;
    alive: boolean;
    events: number;
    samples: number;
    holdout: number;
    positives: number;
    trained: boolean;
  }[];
  rounds: {
    round: number;
    at_ms: number;
    participants: number;
    examples: number;
    loss_served: number | null;
    loss_candidate: number | null;
    promoted: boolean;
    version: number;
  }[];
  totals: { rounds: number; bytes: number };
  mllib: Forecasts & {
    alive: boolean;
    modele?: string;
    delai_ms?: number | null;
  };
} & Forecasts;
const sources: [Source, string][] = [
  ["federe", "Fédéré"],
  ["mllib", "Spark MLlib"],
];
const f1Of = ({ tp, fp, fn }: Forecasts["score"]) =>
  tp ? (2 * tp) / (2 * tp + fp + fn) : 0;
const percent = (p: number) => Math.round(100 * p) + " %";
const ramp = ["#edf0e9", "#cdeae1", "#9ad5c5", "#5cb8a2", "#22937a", "#0b5f4e"];

function useLive(match: string) {
  const [data, set] = useState<Live | null>(null),
    [failed, fail] = useState(false);
  useEffect(() => {
    if (!match) return;
    const controller = new AbortController();
    const { signal } = controller;
    let timer: number;
    async function load() {
      try {
        const r = await fetch(
          "/api/federation?match_id=" + encodeURIComponent(match),
          { signal },
        );
        if (!r.ok) throw Error();
        const next = await r.json();
        if (signal.aborted) return;
        set(next);
        fail(false);
      } catch {
        if (!signal.aborted) fail(true);
      } finally {
        if (!signal.aborted) timer = window.setTimeout(load, 2500);
      }
    }
    set(null);
    load();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [match]);
  return { data, failed };
}

function ForecastMap({
  s,
  data,
  source,
  choose,
}: {
  s: State;
  data: Live | null;
  source: Source;
  choose: (v: Source) => void;
}) {
  const [picked, pick] = useState<number | null>(null);
  const list = (source === "mllib" ? data?.mllib : data)?.forecasts ?? [];
  // Une prévision périmée ne vaut plus rien : mieux vaut une carte vide.
  const t = list[0]?.t ?? 0;
  const current = data && data.now - t < 20_000 ? list : [];
  const chance = new Map(current.map((f) => [f.zx + 10 * f.zy, f]));
  const duels = new Set(
    s.zones.filter((z) => verdict(z, s.rules).C).map((z) => z.zx + 10 * z.zy),
  );
  const describe = (i: number) => {
    const f = chance.get(i);
    return (
      "Zone (" +
      (i % 10) +
      ", " +
      Math.floor(i / 10) +
      ") · " +
      (duels.has(i)
        ? "duel déjà détecté par C"
        : f
          ? percent(f.p) +
            " de risque de duel dans les 15 s" +
            (f.alert ? " · alerte anticipée" : "")
          : "aucune prévision")
    );
  };
  return (
    <section>
      <h3>
        <Radar />
        Duels à venir dans les 15 s
      </h3>
      <div className="seg row" role="group" aria-label="Modèle affiché">
        {sources.map(([key, name]) => (
          <button
            key={key}
            className={key === source ? "active" : ""}
            aria-pressed={key === source}
            onClick={() => choose(key)}
          >
            {name}
          </button>
        ))}
      </div>
      <div className="fl-map" role="group" aria-label="Prévisions par zone">
        {Array.from({ length: 100 }, (_, i) => {
          const f = chance.get(i),
            duel = duels.has(i);
          const step = f ? Math.min(5, Math.floor(f.p * 5) + 1) : 0;
          return (
            <button
              key={i}
              aria-label={describe(i)}
              data-alert={!!f?.alert && !duel}
              data-duel={duel}
              data-empty={!f && !duel}
              onPointerEnter={() => pick(i)}
              onFocus={() => pick(i)}
              onClick={() => pick(i)}
              style={{
                // La colonne et la ligne 6 de la grille sont les gouttières.
                gridColumn: (i % 10) + 1 + +(i % 10 > 4),
                gridRow: Math.floor(i / 10) + 1 + +(i > 49),
                background: duel ? undefined : ramp[step],
                color: step > 3 || duel ? "white" : undefined,
              }}
            >
              {duel ? "C" : f?.alert ? Math.round(100 * f.p) : ""}
            </button>
          );
        })}
      </div>
      <p className="fl-read" role="status">
        {picked === null
          ? current.length
            ? "Prévisions émises pour " +
              clock(t) +
              " · survolez une zone pour lire son risque."
            : "Aucune prévision en cours. Lancez une Conquête dans le simulateur."
          : describe(picked)}
      </p>
      <div className="fl-key">
        <span>
          {ramp.slice(1).map((c) => (
            <i key={c} style={{ background: c }} />
          ))}
          0 → 100 %
        </span>
        <span>
          <i className="alert" /> Alerte anticipée
        </span>
        <span>
          <i className="duel" /> Duel détecté (C)
        </span>
      </div>
    </section>
  );
}

/** Les deux modèles jugés par la même requête, sur la manche en cours. */
function Duo({ data }: { data: Live | null }) {
  const rows: [string, string, Forecasts["score"] | undefined][] = [
    ["Fédéré", "apprend pendant le jeu", data?.score],
    ["Spark MLlib", "appris sur l’historique", data?.mllib.score],
  ];
  const ms = data?.mllib.delai_ms;
  return (
    <section>
      <h3>
        <Swords />
        Deux modèles, la même manche
      </h3>
      <div className="fl-scroll">
        <table>
          <thead>
            <tr>
              <th scope="col">Modèle</th>
              <th scope="col">Duels anticipés</th>
              <th scope="col">F1</th>
              <th scope="col">Fausses alertes</th>
              <th scope="col">Avance</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(([name, note, r]) => (
              <tr key={name}>
                <th scope="row">
                  {name}
                  <small>{note}</small>
                </th>
                <td>{r?.onsets ? r.anticipated + " / " + r.onsets : "—"}</td>
                <td>{r && r.tp + r.fn ? two.format(f1Of(r)) : "—"}</td>
                <td>{r?.judged ? fmt(r.fp) : "—"}</td>
                <td>{r?.lead_ms ? fmt(r.lead_ms / 1000) + " s" : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p>
        {data?.mllib.alive
          ? "Spark prévoit toutes les 5 s à partir des 30 dernières secondes" +
            (ms
              ? ". Dernière prévision écrite " +
                two.format(ms / 1000) +
                " s après la fin de sa fenêtre."
              : ".")
          : "Le service spark-ml ne répond pas. Le modèle fédéré continue seul."}
      </p>
    </section>
  );
}

const { green, orange, blue, gray } = colors;
const curve = runs.mediane_min_max;
const isolated = Object.entries(lab.test.isoles);
const bars: [string, string, number, string][] = [
  ["Centralisé", "tous les coups réunis", lab.test.centralise.ap, gray],
  ["Fédéré", "seuls les poids circulent", lab.test.federe.ap, green],
  ...isolated
    .map(
      ([name, r]) =>
        [name + " seul", "un nœud isolé", r.ap, gray] as [
          string,
          string,
          number,
          string,
        ],
    )
    .sort((a, b) => b[2] - a[2]),
  ["Meilleure règle", "une variable, un seuil", lab.test.regle.ap, gray],
];

export default memo(function Federation({ s }: { s: State }) {
  const { data, failed } = useLive(s.match_id);
  const [source, choose] = useState<Source>("federe");
  const score = (source === "mllib" ? data?.mllib : data)?.score;
  const found = score ? score.tp + score.fn : 0;
  const f1 = score ? f1Of(score) : 0;
  const kept = data?.nodes.reduce((a, n) => a + n.events, 0) ?? 0;
  const rounds = data?.rounds ?? [];
  return (
    <div id="federation">
      {failed && (
        <p role="alert" className="fl-alert">
          Suivi de l’apprentissage indisponible. Nouvelle tentative…
        </p>
      )}
      <div className="stats fl-stats">
        <div className="row">
          <span>Modèle affiché</span>
          <strong>
            {source === "mllib"
              ? data?.mllib.alive
                ? "MLlib"
                : "—"
              : data?.model
                ? "Fédéré v" + data.model.version
                : "—"}
          </strong>
        </div>
        <div
          className="row"
          title="Zones dont le premier duel a été annoncé avant l’alerte C, dans cette manche"
        >
          <span>Duels anticipés</span>
          <strong>
            {score?.onsets ? score.anticipated + " / " + score.onsets : "—"}
          </strong>
        </div>
        <div
          className="row"
          title="Prévisions de cette manche, jugées quinze secondes après leur émission"
        >
          <span>F1 de la manche</span>
          <strong>{found ? two.format(f1) : "—"}</strong>
        </div>
        <div
          className="row"
          title="Médiane entre la première prévision en alerte et la première alerte C"
        >
          <span>Avance médiane</span>
          <strong>
            {score?.lead_ms ? fmt(score.lead_ms / 1000) + " s" : "—"}
          </strong>
        </div>
      </div>
      <div className="fl-grid">
        <ForecastMap s={s} data={data} source={source} choose={choose} />
        <div className="fl-stack">
          <Duo data={data} />
          <section>
            <h3>
              <HardDrive />
              Quatre nœuds, quatre journaux privés
            </h3>
            <div className="fl-scroll">
              <table className="fl-nodes">
                <thead>
                  <tr>
                    <th scope="col">Région</th>
                    <th scope="col">Coups gardés</th>
                    <th scope="col">Exemples</th>
                    <th scope="col">Duels</th>
                    <th scope="col">État</th>
                  </tr>
                </thead>
                <tbody>
                  {regions.map((name, i) => {
                    const n = data?.nodes.find((v) => v.node === i);
                    return (
                      <tr key={name}>
                        <th scope="row">{name}</th>
                        <td>{n ? fmt(n.events) : "—"}</td>
                        <td>{n ? fmt(n.samples) : "—"}</td>
                        <td>{n ? fmt(n.positives) : "—"}</td>
                        <td>
                          <span className={"pill " + (n?.alive ? "on" : "")}>
                            <i />
                            {!n?.alive
                              ? "Absent"
                              : n.trained
                                ? "A appris"
                                : "En veille"}
                          </span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <p>
              {fmt(kept)} coups sont restés dans les nœuds. Seuls des poids et
              des comptes ont circulé dans Kafka, soit{" "}
              <b>{fmt((data?.totals.bytes ?? 0) / 1000)} ko</b> en{" "}
              {fmt(data?.totals.rounds ?? 0)} tours.
            </p>
          </section>
          <section>
            <h3>
              <RefreshCw />
              Tours d’apprentissage
            </h3>
            {rounds.length ? (
              <>
                <Lines
                  caption="Perte du modèle servi et du candidat à chaque tour, sur les zones de contrôle"
                  unit="Tour"
                  labels={rounds.map((r) => "Tour " + r.round)}
                  marks={rounds.map((r) => r.promoted)}
                  lines={[
                    {
                      name: "Modèle servi",
                      color: orange,
                      values: rounds.map((r) => r.loss_served),
                    },
                    {
                      name: "Candidat",
                      color: green,
                      values: rounds.map((r) => r.loss_candidate),
                    },
                  ]}
                />
                <p>
                  Perte sur les zones de contrôle, plus basse est meilleure. Un
                  triangle marque un candidat devenu modèle servi.
                </p>
              </>
            ) : (
              <p>
                Le premier tour commence quand deux nœuds ont chacun 40 exemples
                dont 3 duels. Une ou deux Conquêtes suffisent.
              </p>
            )}
          </section>
        </div>
        <section>
          <h3>
            <ChartSpline />
            Le modèle s’adapte-t-il au jeu ?
          </h3>
          <Lines
            caption="Score F1 médian de quatre prévisionnistes sur huit manches successives"
            unit="Manche"
            max={1}
            labels={curve.map((r) => "Manche " + r.manche)}
            lines={[
              {
                name: "Fédéré",
                color: green,
                values: curve.map((r) => r.federe.f1[0]),
              },
              {
                name: "Nœuds isolés",
                color: blue,
                values: curve.map((r) => r.isoles.f1[0]),
              },
              {
                name: "Règle recalibrée",
                color: orange,
                values: curve.map((r) => r.regle.f1[0]),
              },
              {
                name: "Modèle figé",
                color: gray,
                values: curve.map((r) => r.fige.f1[0]),
                quiet: true,
              },
            ]}
          />
          <p>
            Score F1 médian de {runs.suites.length} suites de huit manches
            simulées. Le modèle de laboratoire échoue sur ce jeu qu’il n’a
            jamais vu. Les tours fédérés le corrigent. La règle, recalibrée avec
            les données de tous les nœuds, reste meilleure à la deuxième manche.
          </p>
        </section>
        <section>
          <h3>
            <ChartNoAxesColumn />
            Que coûte le partage des seuls poids ?
          </h3>
          <Bars
            max={1}
            bars={bars.map(([name, note, value, color]) => ({
              name,
              note,
              value,
              text: two.format(value),
              color,
            }))}
          />
          <p>
            Précision moyenne sur {fmt(lab.test.exemples)} fenêtres de test en
            laboratoire. L’écart entre fédéré et centralisé n’est pas
            significatif (IC 95 % [
            {two.format(lab.test.ecart_federe_centralise_ic95[0])} ;{" "}
            {two.format(lab.test.ecart_federe_centralise_ic95[1])}]).
          </p>
        </section>
      </div>
      <div className="hint">
        <BrainCircuit /> Réseau de {lab.parametres} paramètres · la prévision
        complète la méthode C et ne la remplace pas.
      </div>
    </div>
  );
});
