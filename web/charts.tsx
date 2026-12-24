import { useRef, useState } from "react";
import { fmt } from "./board";
import "./charts.css";

export const two = new Intl.NumberFormat("fr-FR", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
export const colors = {
  green: "#0e8a72",
  orange: "#d9622b",
  blue: "#3477eb",
  gray: "#8b918c",
};

type Line = {
  name: string;
  color: string;
  values: (number | null)[];
  quiet?: boolean;
};
/** Courbes à une seule échelle, avec réticule, lecture au survol et tableau. */
export function Lines({
  lines,
  labels,
  unit,
  max,
  marks,
  caption,
  show = two.format,
}: {
  lines: Line[];
  labels: string[];
  unit: string;
  max?: number;
  marks?: boolean[];
  caption: string;
  show?: (v: number) => string;
}) {
  const [at, hover] = useState<number | null>(null);
  const box = useRef<SVGSVGElement>(null);
  const W = 520,
    H = 190,
    left = 38,
    right = 10,
    top = 8;
  const all = lines.flatMap((l) => l.values).filter((v) => v !== null);
  const peak = max ?? Math.max(0.1, Math.ceil(10 * Math.max(0, ...all)) / 10);
  const n = labels.length;
  const x = (i: number) =>
    left + (n > 1 ? (i * (W - left - right)) / (n - 1) : (W - left) / 2);
  const y = (v: number) => top + (1 - v / peak) * (H - top);
  const move = (e: React.PointerEvent) => {
    const r = box.current!.getBoundingClientRect();
    const u = ((e.clientX - r.left) / r.width) * W;
    hover(
      Math.max(
        0,
        Math.min(
          n - 1,
          Math.round(((u - left) / (W - left - right)) * (n - 1)),
        ),
      ),
    );
  };
  const shown = at === null || at >= n ? n - 1 : at;
  return (
    <figure className="fl-lines">
      <div className="fl-legend">
        <b>{labels[shown]}</b>
        {lines.map((l) => (
          <span key={l.name}>
            <i style={{ background: l.color }} />
            {l.name}
            <strong>
              {l.values[shown] === null ? "—" : show(l.values[shown]!)}
            </strong>
          </span>
        ))}
      </div>
      <svg
        ref={box}
        viewBox={`0 0 ${W} ${H + 22}`}
        role="img"
        aria-label={caption}
        onPointerMove={move}
        onPointerLeave={() => hover(null)}
      >
        {[0, 0.5, 1].map((k) => (
          <g key={k}>
            <path d={`M${left} ${y(k * peak)}H${W - right}`} className="grid" />
            <text x={left - 7} y={y(k * peak) + 4} textAnchor="end">
              {fmt(k * peak)}
            </text>
          </g>
        ))}
        <text x={left} y={H + 18}>
          {labels[0]}
        </text>
        {n > 1 && (
          <text x={W - right} y={H + 18} textAnchor="end">
            {labels[n - 1]}
          </text>
        )}
        {at !== null && n > 1 && (
          <path d={`M${x(shown)} ${top}V${H}`} className="cross" />
        )}
        {lines.map((l) => (
          <g key={l.name}>
            <polyline
              points={l.values
                .map((v, i) => (v === null ? "" : `${x(i)},${y(v)}`))
                .join(" ")}
              stroke={l.color}
              className="serie"
              opacity={l.quiet ? 0.8 : 1}
            />
            {l.values[shown] !== null && n > 0 && (
              <circle
                cx={x(shown)}
                cy={y(l.values[shown]!)}
                r="4.5"
                fill={l.color}
                className="dot"
              />
            )}
          </g>
        ))}
        {marks?.map(
          (m, i) =>
            m && (
              <path
                key={i}
                d={`M${x(i) - 4} ${H}h8l-4 -7z`}
                className="promo"
              />
            ),
        )}
      </svg>
      <details>
        <summary>Voir les valeurs</summary>
        <div className="fl-scroll">
          <table>
            <thead>
              <tr>
                <th scope="col">{unit}</th>
                {lines.map((l) => (
                  <th scope="col" key={l.name}>
                    {l.name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {labels.map((label, i) => (
                <tr key={label}>
                  <th scope="row">{label}</th>
                  {lines.map((l) => (
                    <td key={l.name}>
                      {l.values[i] === null ? "—" : show(l.values[i]!)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}

export type Bar = {
  name: string;
  note?: string;
  value: number;
  text: string;
  color: string;
};
/** Barres horizontales : la valeur est écrite au bout, sans axe à lire. */
export function Bars({ bars, max }: { bars: Bar[]; max?: number }) {
  const peak = max ?? Math.max(...bars.map((b) => b.value));
  return (
    <ul className="fl-bars">
      {bars.map((b) => (
        <li key={b.name} title={b.name + (b.note ? " · " + b.note : "")}>
          <span>
            <b>{b.name}</b> {b.note && <small>{b.note}</small>}
          </span>
          <div aria-hidden="true">
            <i
              style={{
                width: (100 * b.value) / peak + "%",
                background: b.color,
              }}
            />
          </div>
          <strong>{b.text}</strong>
        </li>
      ))}
    </ul>
  );
}
