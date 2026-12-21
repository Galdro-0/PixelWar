/// <reference types="vite/client" />
import { memo, useEffect, useState } from "react";
import {
  ChartNoAxesColumn,
  Download,
  Grid2X2,
  RotateCcw,
  SlidersHorizontal,
} from "lucide-react";
import csvUrl from "../livrables/benchmark.csv?url";
import "./bench.css";

const defaultThreshold = 2;
const splits = { test: "Test", calibration: "Calibration", stress: "Stress" };
const families: Record<string, string> = {
  dessin: "Dessin",
  retouche: "Retouche",
  voisins: "Équipes voisines",
  conquete: "Conquête à sens unique",
  relais: "Relais à trois équipes",
  disperse: "Activité dispersée",
  duel: "Duel",
  duel_lent: "Duel lent",
  duel_dessin: "Duel et dessin",
  melee: "Mêlée à trois équipes",
  duel_etale: "Duel prolongé",
};

// Le générateur écrit des identifiants sans virgules, des nombres et des champs vides.
function parseEpisodes(csv: string) {
  const [header, ...lines] = csv.trim().split(/\r?\n/);
  const columns = header.split(",");
  const fields = [
    "split",
    "family",
    "label",
    "max_reciproques",
    "A_prereg",
    "B_prereg",
    "B_calib",
    "D_calib",
  ];
  const indices = fields.map((field) => columns.indexOf(field));
  if (!lines.length || indices.includes(-1))
    throw new Error("Colonnes du banc manquantes");
  return lines.map((line) => {
    const cells = line.split(",");
    const [split, family, label, max, a, b, calibrated, d] = indices.map(
      (i) => cells[i],
    );
    if (
      !Object.hasOwn(splits, split) ||
      !Object.hasOwn(families, family) ||
      !/^\d+$/.test(max) ||
      ![label, a, b, calibrated, d].every((v) => v === "0" || v === "1")
    ) {
      throw new Error("Épisode invalide");
    }
    return {
      split,
      family,
      duel: label === "1",
      max: Number(max),
      A: a === "1",
      B: b === "1",
      calibrated: calibrated === "1",
      D: d === "1",
    };
  });
}
type Episode = ReturnType<typeof parseEpisodes>[number];

function evaluate(rows: Episode[], alerts: (row: Episode) => boolean) {
  let vp = 0,
    fp = 0,
    fn = 0,
    vn = 0;
  for (const row of rows) {
    if (alerts(row)) {
      if (row.duel) vp++;
      else fp++;
    } else if (row.duel) fn++;
    else vn++;
  }
  return {
    vp,
    fp,
    fn,
    vn,
    // Mêmes conventions que spark/benchmark.py pour les dénominateurs nuls.
    f1: vp ? (2 * vp) / (2 * vp + fp + fn) : 0,
    precision: vp + fp ? vp / (vp + fp) : null,
    recall: vp + fn ? vp / (vp + fn) : null,
  };
}

const ratio = new Intl.NumberFormat("fr-FR", {
  minimumFractionDigits: 3,
  maximumFractionDigits: 3,
});
const pct = new Intl.NumberFormat("fr-FR", {
  style: "percent",
  maximumFractionDigits: 1,
});
const percent = (value: number | null) =>
  value === null ? "—" : pct.format(value);

export default memo(function Bench() {
  const [data, setData] = useState<Episode[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [split, setSplit] = useState("test");
  const [family, setFamily] = useState("all");
  const [threshold, setThreshold] = useState(defaultThreshold);

  useEffect(() => {
    if (failed) return;
    const controller = new AbortController();
    fetch(csvUrl, { signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw new Error("CSV indisponible");
        return response.text();
      })
      .then((csv) => setData(parseEpisodes(csv)))
      .catch(() => {
        if (!controller.signal.aborted) setFailed(true);
      });
    return () => controller.abort();
  }, [failed]);

  if (failed)
    return (
      <section id="banc" role="alert">
        <p>Impossible de lire les résultats du banc d’essai.</p>
        <button className="action alt" onClick={() => setFailed(false)}>
          <RotateCcw /> Réessayer
        </button>
      </section>
    );
  if (!data)
    return (
      <section id="banc" role="status">
        Chargement des épisodes…
      </section>
    );

  const rows = data.filter(
    (e) => e.split === split && (family === "all" || family === e.family),
  );
  // Une seule fenêtre qui atteint le seuil suffit pour classer l’épisode en alerte.
  const c = evaluate(rows, (e) => e.max >= threshold);
  const reference =
    threshold === defaultThreshold
      ? c
      : evaluate(rows, (e) => e.max >= defaultThreshold);
  const duels = c.vp + c.fn;
  const methods = [
    {
      id: "A",
      name: "Volume",
      rule: "40 coups",
      result: evaluate(rows, (e) => e.A),
    },
    {
      id: "B",
      name: "Conflits",
      rule: "40 coups · 50 % de reprises",
      result: evaluate(rows, (e) => e.B),
    },
    {
      id: "B",
      name: "Calibrée",
      rule: "5 coups · 30 % de reprises",
      result: evaluate(rows, (e) => e.calibrated),
    },
    {
      id: "C",
      name: "Duels",
      rule:
        threshold === 1
          ? "1 reprise réciproque"
          : threshold + " reprises réciproques",
      result: c,
    },
    {
      id: "D",
      name: "Exploratoire",
      rule: "Engagement ≥ 4",
      result: evaluate(rows, (e) => e.D),
    },
  ];

  return (
    <div id="banc">
      <section className="bench-controls" aria-label="Sélection des épisodes">
        <div className="seg" role="group" aria-label="Jeu de données">
          {Object.entries(splits).map(([key, label]) => (
            <button
              key={key}
              data-split={key}
              aria-pressed={split === key}
              className={split === key ? "active" : ""}
              onClick={() => setSplit(key)}
            >
              {label}
            </button>
          ))}
        </div>
        <select
          id="bench-family"
          aria-label="Famille de scénarios"
          value={family}
          onChange={(e) => setFamily(e.target.value)}
        >
          <option value="all">Toutes les familles</option>
          {Object.entries(families).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </select>
        <span className="mono" id="bench-size" role="status">
          {rows.length.toLocaleString("fr-FR")} épisodes · {duels} duels
        </span>
        <a
          id="bench-download"
          className="action alt"
          href={csvUrl}
          download="benchmark.csv"
        >
          <Download /> CSV complet
        </a>
      </section>
      {rows.length === 0 ? (
        <section role="status">Aucun épisode pour cette sélection.</section>
      ) : (
        <div className="bench-grid">
          <section>
            <div className="row spread bench-heading">
              <h3>
                <SlidersHorizontal />
                <label htmlFor="bench-threshold">Seuil de la méthode C</label>
              </h3>
              <button
                id="bench-reset"
                disabled={threshold === defaultThreshold}
                onClick={() => setThreshold(defaultThreshold)}
              >
                <RotateCcw /> Revenir à 2
              </button>
            </div>
            <div className="bench-slider">
              <input
                id="bench-threshold"
                type="range"
                min={1}
                max={20}
                step={1}
                value={threshold}
                onChange={(e) => setThreshold(e.target.valueAsNumber)}
                aria-describedby="bench-rule"
              />
              <output htmlFor="bench-threshold">{threshold}</output>
            </div>
            <p id="bench-rule">
              C signale un duel si le total des reprises réciproques dans la
              zone atteint ce seuil sur au moins une fenêtre de 30 s.
            </p>
            <dl className="bench-metrics" aria-live="polite" aria-atomic="true">
              <div>
                <dt>Score F1</dt>
                <dd id="bench-f1">{ratio.format(c.f1)}</dd>
              </div>
              <div>
                <dt>Précision</dt>
                <dd id="bench-precision">{percent(c.precision)}</dd>
              </div>
              <div>
                <dt>Rappel</dt>
                <dd id="bench-recall">{percent(c.recall)}</dd>
              </div>
            </dl>
            <h3 id="bench-matrix">
              <Grid2X2 /> Matrice de confusion
            </h3>
            <table aria-labelledby="bench-matrix">
              <thead>
                <tr>
                  <th scope="col">Réalité</th>
                  <th scope="col">Alerte C</th>
                  <th scope="col">Sans alerte</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <th scope="row">Duel</th>
                  <td>
                    <b data-count="vp">{c.vp}</b>Vrais positifs
                  </td>
                  <td className="miss">
                    <b data-count="fn">{c.fn}</b>Duels manqués
                  </td>
                </tr>
                <tr>
                  <th scope="row">Sans duel</th>
                  <td className="miss">
                    <b data-count="fp">{c.fp}</b>Fausses alertes
                  </td>
                  <td>
                    <b data-count="vn">{c.vn}</b>Vrais négatifs
                  </td>
                </tr>
              </tbody>
            </table>
            {(c.precision === null || c.recall === null) && (
              <p className="bench-note">
                Le tiret indique un ratio indéfini faute d’alertes ou de duels.
                Le banc attribue un F1 de 0 en l’absence de vrais positifs.
              </p>
            )}
          </section>
          <section>
            <h3>
              <ChartNoAxesColumn />
              {duels ? "Score F1 par méthode" : "Taux de fausses alertes"}
            </h3>
            <p>
              {duels
                ? "Le score F1 combine précision et rappel. Plus il est proche de 1, meilleure est la détection."
                : "Aucun duel dans cette famille. Plus la part d’épisodes signalés est faible, mieux la méthode évite les fausses alertes."}
            </p>
            <ul className="bench-chart">
              {methods.map(({ id, name, rule, result }) => {
                const score = duels ? result.f1 : result.fp / rows.length;
                return (
                  <li key={name} data-method={id}>
                    <div className="row">
                      <span className={"badge " + id}>{id}</span>
                      <b>{name}</b>
                      <small>{rule}</small>
                      <strong>
                        {duels ? ratio.format(score) : percent(score)}
                      </strong>
                    </div>
                    <div className="bench-track" aria-hidden="true">
                      <div style={{ width: 100 * score + "%" }} />
                    </div>
                  </li>
                );
              })}
            </ul>
            <p className="bench-note">
              {split === "test" &&
                "Le lot de test contient des épisodes distincts de ceux utilisés pour choisir le seuil."}
              {split === "calibration" &&
                "Le seuil de 2 maximise le score F1 de C sur toutes les familles du lot de calibration."}
              {split === "stress" &&
                "Le lot de stress ajoute davantage de coups aléatoires pour éprouver la détection."}{" "}
              Seule la méthode C varie avec le curseur.
            </p>
            <div className="bench-baseline">
              <b>Référence C au seuil de 2</b>
              <span>
                Fausses alertes <strong>{reference.fp}</strong>
              </span>
              <span>
                Duels manqués <strong>{reference.fn}</strong>
              </span>
            </div>
          </section>
        </div>
      )}
      <div className="hint">
        {data.length.toLocaleString("fr-FR")} épisodes synthétiques traités par
        Spark. Le curseur simule un seuil dans le navigateur. Le seuil du jeu
        reste fixé à 2.
      </div>
    </div>
  );
});
