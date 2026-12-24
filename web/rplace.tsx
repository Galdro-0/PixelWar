import { useEffect, useRef, useState } from "react";
import { Users } from "lucide-react";
import lake from "../livrables/lac-rplace.json";
import ml from "../livrables/mllib-rplace.json";
import map from "../livrables/rplace-carte.json";
import { fmt } from "./board";
import { Bars, colors, two } from "./charts";

const { green, orange, gray } = colors;
const views = [
  ["activite", "Coups"],
  ["duels", "Duels"],
] as const;
type View = (typeof views)[number][0];
// Une seule teinte, du clair au foncé.
const ramps: Record<View, [number[], number[]]> = {
  activite: [
    [238, 241, 232],
    [10, 78, 62],
  ],
  duels: [
    [240, 237, 246],
    [74, 32, 160],
  ],
};

function Canvas({ view }: { view: View }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const { largeur: w, hauteur: h } = map;
  useEffect(() => {
    const ctx = ref.current!.getContext("2d")!;
    const image = ctx.createImageData(w, h);
    const [from, to] = ramps[view];
    for (let i = 0; i < w * h; i++) {
      const t = Number(map[view][i]) / 9;
      for (let c = 0; c < 3; c++)
        image.data[4 * i + c] = from[c] + (to[c] - from[c]) * t;
      image.data[4 * i + 3] = 255;
    }
    ctx.putImageData(image, 0, 0);
  }, [view, w, h]);
  return (
    <canvas
      ref={ref}
      width={w}
      height={h}
      role="img"
      aria-label={
        view === "activite"
          ? "Nombre de coups par zone de la toile r/place"
          : "Nombre de fenêtres en duel par zone de la toile r/place"
      }
    />
  );
}

export function RealPlayers() {
  const [view, show] = useState<View>("activite");
  const real = lake.reel;
  const facts = [
    [two.format(real.joueurs / 1e6) + " M", "de joueurs"],
    [two.format(lake.etages.argent.lignes / 1e6) + " M", "de coups"],
    [fmt(Math.round(100 * real.part_1pct)) + " %", "des coups sur 1 % des zones"],
  ];
  const best = ml.modeles[ml.servi as keyof typeof ml.modeles].test;
  const color = (m: string) => (m === ml.servi ? green : gray);
  const base = best.positifs / best.exemples;
  return (
    <section className="real">
      <h3>
        <Users />
        Et avec de vrais joueurs ?
      </h3>
      <div className="real-grid">
        <div>
          <div className="seg row" role="group" aria-label="Carte affichée">
            {views.map(([key, text]) => (
              <button
                key={key}
                className={key === view ? "active" : ""}
                aria-pressed={key === view}
                onClick={() => show(key)}
              >
                {text}
              </button>
            ))}
          </div>
          <Canvas view={view} />
          <p>
            r/place, 3 avril 2022, {fmt(Math.round(real.heures * 10) / 10)}{" "}
            heures. Un point représente une zone de 10 × 10 pixels, plus foncé
            s’il y a plus {view === "activite" ? "de coups" : "de duels"}{" "}
            (échelle logarithmique).
          </p>
        </div>
        <div>
          <dl>
            {facts.map(([value, text]) => (
              <div key={text}>
                <dt>{text}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
          <Bars
            max={1}
            bars={[
              {
                name: "Boosting",
                note: "entraîné sur r/place",
                value: ml.modeles.boosting.test.ap,
                color: color("boosting"),
              },
              {
                name: "Forêt aléatoire",
                note: "entraînée sur r/place",
                value: ml.modeles.foret.test.ap,
                color: color("foret"),
              },
              {
                name: "Régression logistique",
                note: "entraînée sur r/place",
                value: ml.modeles.logistique.test.ap,
                color: color("logistique"),
              },
              {
                name: "Meilleure règle",
                note: "une variable, un seuil",
                value: ml.regle.ap,
                color: gray,
              },
              {
                name: "Modèle du jeu",
                note: "entraîné sur des bots",
                value: ml.transfert.ap,
                color: orange,
              },
            ]
              .sort((a, b) => b.value - a.value)
              .map((b) => ({ ...b, text: two.format(b.value) }))}
          />
          <p>
            Précision moyenne sur {fmt(best.exemples)} fenêtres. Prévoir au
            hasard donnerait {two.format(base)}. r/place n’a pas d’équipes : la
            couleur posée en tient lieu, et les durées sont multipliées par
            vingt.
          </p>
        </div>
      </div>
    </section>
  );
}
