import { useEffect, useRef, useState } from "react";
import { Crosshair, Minus, Plus, Scan, Clock3, ArrowLeft } from "lucide-react";
import { teams, landscape } from "./art";
import { buzz, calm, play } from "./fx";

// Effets de la fresque : apparition, reprise et réticule du dernier clic.
type Spark = { x: number; y: number; color: string; kind: "claim" | "capture" | "ghost"; t: number };
const LIFE = { claim: 340, capture: 560, ghost: 900 };
const CELL = 6; // pixels du calque d'effets par case

export type Event = {
  ts: number;
  x: number;
  y: number;
  seq: number;
  team: string;
  player_id: string;
  previous_team: string | null;
  outcome: string;
};
export type Zone = {
  zx: number;
  zy: number;
  actions: number;
  captures: number;
  reciprocal: number;
  flows: number[] | null;
};
export type Rules = {
  A: { name: string; text: string; min_actions: number };
  B: { name: string; text: string; min_actions: number; min_rate: number };
  C: { name: string; text: string; min_reciprocal: number };
};
export type Pipeline = {
  arbiter_lag: number;
  spark_lag: number | null;
  analysis_delay_ms: number;
  spark: {
    input_rps?: number;
    processed_rps?: number;
    batch_ms?: number;
    state_rows?: number;
    watermark?: string;
    batch_id?: number;
  };
  latency: {
    moves: number;
    arbiter_p50: number | null;
    arbiter_p95: number | null;
    arbiter_p99: number | null;
    resolved_p50: number | null;
    resolved_p95: number | null;
    resolved_p99: number | null;
  } | null;
};
export type State = {
  match_id: string;
  started_at: number;
  ends_at: number;
  now: number;
  board: string;
  actions: number;
  captures: number;
  players: number;
  rate: number;
  scenario: string | null;
  kafka: boolean;
  spark: boolean;
  spark_time: number | null;
  zones: Zone[];
  window_end: number | null;
  recent: Event[];
  rules?: Rules;
  pipeline?: Pipeline;
};
// Seuils du cahier des charges, remplacés par ceux de l'API dès la connexion.
export const defaultRules: Rules = {
  A: { name: "Volume seul", text: "Au moins 40 coups.", min_actions: 40 },
  B: { name: "Volume et reprises", text: "40 coups et 50 % de reprises.", min_actions: 40, min_rate: 0.5 },
  C: { name: "Reprises réciproques", text: "2 reprises dans chaque sens.", min_reciprocal: 2 },
};
// Ordre des douze flux, identique à api/rules.py et spark/stream.py.
const ids = ["blue", "red", "green", "yellow"];
export const flowPairs = ids.flatMap((t) =>
  ids.filter((p) => p !== t).map((p) => [t, p] as const),
);
export const teamOf = (id: string) => teams[ids.indexOf(id)];
export function verdict(z: Zone | undefined, r: Rules = defaultRules) {
  if (!z) return { A: false, B: false, C: false };
  return {
    A: z.actions >= r.A.min_actions,
    B: z.actions >= r.B.min_actions && z.captures >= r.B.min_rate * z.actions,
    C: (z.reciprocal || 0) >= r.C.min_reciprocal,
  };
}
/** Flux non nuls, du plus fort au plus faible : [qui reprend, à qui, combien]. */
export function flowsOf(flows: number[] | null | undefined) {
  return (flows || [])
    .map((n, i) => [flowPairs[i][0], flowPairs[i][1], n] as const)
    .filter(([, , n]) => n > 0)
    .sort((a, b) => b[2] - a[2]);
}
/** Paire la plus engagée dans des reprises croisées. */
export function rivalsOf(flows: number[] | null | undefined) {
  let best: [string, string, number] | null = null;
  const f = (a: string, b: string) => flows?.[flowPairs.findIndex(([t, p]) => t === a && p === b)] || 0;
  ids.forEach((a, i) =>
    ids.slice(i + 1).forEach((b) => {
      const n = Math.min(f(a, b), f(b, a));
      if (n && (!best || n > best[2])) best = [a, b, n];
    }),
  );
  return best as [string, string, number] | null;
}
export const fmt = (n: number) =>
  n.toLocaleString("fr-FR", { maximumFractionDigits: 1 });
export const pct = (n: number, d: number) => fmt(d ? (n / d) * 100 : 0) + " %";
export const clock = (n: number) => new Date(n).toLocaleTimeString("fr-FR");
export function score(board: string) {
  const n = [0, 0, 0, 0, 0];
  for (const t of board) n[Number(t)]++;
  return n;
}
export function Board({
  board,
  team,
  onPlay,
  preview = false,
  overlay,
  rules,
  fx = false,
  mine,
}: {
  board: string;
  team: number;
  onPlay?: (x: number, y: number) => void;
  preview?: boolean;
  overlay?: Zone[];
  rules?: Rules;
  fx?: boolean;
  mine?: string;
}) {
  const canvas = useRef<HTMLCanvasElement>(null),
    viewport = useRef<HTMLDivElement>(null),
    layer = useRef<HTMLCanvasElement>(null),
    before = useRef(""),
    sparks = useRef<Spark[]>([]),
    frame = useRef(0);
  const animate = () => {
    const c = layer.current?.getContext("2d");
    if (!c) return (frame.current = 0);
    const now = performance.now();
    c.clearRect(0, 0, 100 * CELL, 100 * CELL);
    sparks.current = sparks.current.filter((s) => {
      const age = (now - s.t) / LIFE[s.kind];
      if (age >= 1) return false;
      const cx = (s.x + 0.5) * CELL,
        cy = (s.y + 0.5) * CELL,
        fade = 1 - age;
      if (s.kind === "capture") {
        // Onde carrée qui s'élargit, éclair blanc sur la case reprise.
        const r = CELL * (0.7 + 2.8 * Math.sqrt(age));
        c.globalAlpha = fade;
        c.strokeStyle = s.color;
        c.lineWidth = 0.6 + 2.2 * fade;
        c.strokeRect(cx - r, cy - r, 2 * r, 2 * r);
        c.globalAlpha = fade * fade;
        c.fillStyle = "#ffffff";
        c.fillRect(cx - CELL / 2, cy - CELL / 2, CELL, CELL);
      } else if (s.kind === "claim") {
        // Petit rebond : la case naît plus grande puis se pose.
        const r = (CELL / 2) * (1 + 0.9 * fade * fade);
        c.globalAlpha = 0.75 * fade;
        c.fillStyle = s.color;
        c.fillRect(cx - r, cy - r, 2 * r, 2 * r);
      } else {
        const r = CELL * (0.9 + 0.5 * Math.sin(age * Math.PI * 3));
        c.globalAlpha = fade;
        c.strokeStyle = s.color;
        c.lineWidth = 1.6;
        c.strokeRect(cx - r, cy - r, 2 * r, 2 * r);
      }
      return true;
    });
    c.globalAlpha = 1;
    frame.current = sparks.current.length ? requestAnimationFrame(animate) : 0;
  };
  const spark = (s: Spark) => {
    if (sparks.current.length < 600) sparks.current.push(s);
    if (!frame.current) frame.current = requestAnimationFrame(animate);
  };
  useEffect(() => () => cancelAnimationFrame(frame.current), []);
  // Comparer la fresque reçue à la précédente pour animer chaque case changée.
  useEffect(() => {
    const old = before.current;
    before.current = board;
    if (!fx || preview || calm() || old.length !== board.length) return;
    const now = performance.now();
    let shown = 0,
      gained = 0,
      lost = 0;
    for (let i = 0; i < board.length && shown < 280; i++) {
      if (old[i] === board[i] || board[i] === "0") continue;
      const owner = teams[Number(board[i]) - 1],
        was = Number(old[i]);
      spark({ x: i % 100, y: Math.floor(i / 100), color: owner.color, kind: was ? "capture" : "claim", t: now });
      shown++;
      if (was && teams[was - 1].id === mine) lost++;
      else if (was && owner.id === mine) gained++;
    }
    if (lost) {
      play("lost");
      buzz(28);
    } else if (gained) play("capture");
  }, [board, fx, preview, mine]);
  const [hover, point] = useState<number[]>([49, 49]),
    [zoom, scale] = useState(1);
  useEffect(() => {
    const c = canvas.current!.getContext("2d")!;
    if (preview) {
      landscape(c);
      return;
    }
    for (let i = 0; i < 10000; i++) {
      const x = i % 100,
        y = Math.floor(i / 100),
        t = Number(board[i]);
      c.fillStyle = t
        ? teams[t - 1].color
        : (x + y) % 2
          ? "#eef0e8"
          : "#f8f9f1";
      c.fillRect(x, y, 1, 1);
    }
  }, [board, preview]);
  const pos = (e: React.PointerEvent | React.MouseEvent) => {
    const r = e.currentTarget.getBoundingClientRect();
    return [e.clientX - r.left, e.clientY - r.top].map((n) =>
      Math.min(99, Math.max(0, Math.floor((n * 100) / r.width))),
    );
  };
  const [x, y] = hover,
    owner = Number(board[y * 100 + x]);
  const adjust = (n: number) => {
    scale(n);
    requestAnimationFrame(() => {
      const v = viewport.current!;
      v.scrollTo(
        v.clientWidth * ((x * n) / 100 - 0.5),
        v.clientHeight * ((y * n) / 100 - 0.5),
      );
    });
  };
  return (
    <div className="playfield">
      <div className="viewport" ref={viewport}>
        <div
          className={"surface" + (preview ? " scenery" : "")}
          style={{
            width: zoom * 100 + "%",
            cursor: onPlay ? "crosshair" : "default",
          }}
          onPointerMove={(e) => point(pos(e))}
          onClick={(e) => {
            const [a, b] = pos(e);
            point([a, b]);
            if (onPlay && fx && !calm())
              spark({ x: a, y: b, color: teams[team].color, kind: "ghost", t: performance.now() });
            onPlay?.(a, b);
          }}
        >
          <canvas
            ref={canvas}
            width={100}
            height={100}
            aria-label="Fresque de cent cases par cent"
          />
          {fx && (
            <canvas
              ref={layer}
              className="fx"
              width={100 * CELL}
              height={100 * CELL}
              aria-hidden
            />
          )}
          {overlay?.map((z) => {
            const v = verdict(z, rules);
            if (!v.C && !v.B) return null;
            const pair = rivalsOf(z.flows);
            return (
              <div
                key={z.zx + "-" + z.zy}
                className={"mark " + (v.C ? "duelmark" : "pushmark")}
                style={{ left: z.zx * 10 + "%", top: z.zy * 10 + "%" }}
                title={
                  v.C
                    ? "Duel · " + z.reciprocal + " reprises réciproques"
                    : "Reprises à sens unique · " + z.captures + " sur " + z.actions
                }
              >
                {v.C && pair && (
                  <span>
                    <i style={{ background: teamOf(pair[0]).color }} />
                    <i style={{ background: teamOf(pair[1]).color }} />
                  </span>
                )}
              </div>
            );
          })}
          {onPlay && (
            <div
              className="cursor"
              style={{
                left: x + "%",
                top: y + "%",
                background: teams[team].color,
              }}
            />
          )}
        </div>
      </div>
      <div className="row boardfoot">
        <span className="row mono">
          <Crosshair />
          {x}, {y} ·{" "}
          {preview ? "Aperçu" : owner ? teams[owner - 1].name : "Libre"}
        </span>
        <div className="row zoom">
          <button
            title="Réduire"
            disabled={zoom === 1}
            onClick={() => adjust(zoom - 1)}
          >
            <Minus />
          </button>
          <span className="mono">{zoom}×</span>
          <button
            title="Agrandir"
            disabled={zoom === 5}
            onClick={() => adjust(zoom + 1)}
          >
            <Plus />
          </button>
          <button title="Vue entière" onClick={() => adjust(1)}>
            <Scan />
          </button>
        </div>
      </div>
    </div>
  );
}
const ramps = {
  Activité: ["#edf0e9", "#cfe3ff", "#9ac2ff", "#629fff", "#3477eb", "#164fbb"],
  Conflits: ["#edf0e9", "#ffd5be", "#ffac87", "#ff7659", "#e83e3e", "#902139"],
  Duels: ["#edf0e9", "#eadfff", "#cdb6ff", "#a98af7", "#7a55d8", "#4b2a99"],
};
const methodOf = { Activité: "A", Conflits: "B", Duels: "C" } as const;
export type MapMode = keyof typeof ramps;
export function Heatmap({
  s,
  mode,
  stale = false,
}: {
  s: State;
  mode: MapMode;
  stale?: boolean;
}) {
  const [index, select] = useState(27);
  const rules = s.rules || defaultRules;
  const a = Array.from({ length: 100 }, (_, i) =>
    s.zones.find((z) => z.zx + z.zy * 10 === i),
  );
  const z = a[index];
  const max = Math.max(1, ...s.zones.map((z) => z.actions));
  // L'échelle des duels sature à quatre fois le seuil de la méthode C.
  const duelMax = Math.max(4 * rules.C.min_reciprocal, ...s.zones.map((z) => z.reciprocal || 0));
  const ramp = ramps[mode];
  const level = (v: Zone) =>
    mode === "Conflits"
      ? v.captures / v.actions
      : mode === "Duels"
        ? Math.min(1, (v.reciprocal || 0) / duelMax)
        : v.actions / max;
  const label = (v: Zone) =>
    mode === "Conflits"
      ? pct(v.captures, v.actions).replace(" %", "%")
      : mode === "Duels"
        ? fmt(v.reciprocal || 0)
        : fmt(v.actions);
  const verdicts = verdict(z, rules);
  const flows = flowsOf(z?.flows).slice(0, 3);
  return (
    <>
      <div className={"heat" + (stale ? " stale" : "")}>
        {a.map((v, i) => {
          const n = v ? level(v) : 0;
          return (
            <button
              key={i}
              aria-label={"Zone " + (i % 10) + ", " + Math.floor(i / 10)}
              onFocus={() => select(i)}
              onPointerMove={() => select(i)}
              onClick={() => select(i)}
              style={{
                background: ramp[Math.ceil(n * 5)],
                color: n > 0.55 ? "white" : "#182029",
              }}
              data-selected={index === i}
              data-alert={!!v && verdict(v, rules)[methodOf[mode]]}
              data-empty={!v}
            >
              {v && label(v)}
            </button>
          );
        })}
      </div>
      <div className="row spread zoneinfo">
        <b>
          Zone ({index % 10}, {Math.floor(index / 10)})
        </b>
        <span>
          {z?.actions || 0} coups · {z?.captures || 0} reprises ·{" "}
          {z?.reciprocal || 0} réciproques
        </span>
      </div>
      <div className="row spread zonedetail">
        <span className="row verdicts">
          {(["A", "B", "C"] as const).map((m) => (
            <b key={m} className={verdicts[m] ? "on " + m : ""} title={rules[m].name}>
              {m}
            </b>
          ))}
        </span>
        <span className="row flows">
          {flows.length ? (
            flows.map(([t, p, n]) => (
              <span key={t + p} className="row" title={teamOf(t).name + " reprend à " + teamOf(p).name}>
                <i style={{ background: teamOf(t).color }} />
                <ArrowLeft />
                <i style={{ background: teamOf(p).color }} />
                <b>{n}</b>
              </span>
            ))
          ) : (
            <span className="subt">Aucune reprise</span>
          )}
        </span>
      </div>
      <div className="row spread subt">
        <span className="row">
          <Clock3 />
          {stale
            ? "Données en retard"
            : s.window_end
              ? clock(s.window_end - 30000) + " – " + clock(s.window_end)
              : "Fenêtre en attente"}
        </span>
        <span className="row">
          0{" "}
          <span>
            {ramp.map((col) => (
              <i style={{ background: col }} key={col} />
            ))}
          </span>{" "}
          {mode === "Conflits" ? "100 %" : mode === "Duels" ? fmt(duelMax) : fmt(max)}
        </span>
      </div>
    </>
  );
}
