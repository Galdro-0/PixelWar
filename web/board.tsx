import { useEffect, useRef, useState } from "react";
import { Crosshair, Minus, Plus, Scan, Clock3 } from "lucide-react";
import { teams, landscape } from "./art";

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
};
export const fmt = (n: number) =>
  n.toLocaleString("fr-FR", { maximumFractionDigits: 1 });
export const pct = (n: number, d: number) => fmt(d ? (n / d) * 100 : 0) + " %";
export const clock = (n: number) => new Date(n).toLocaleTimeString("fr-FR");
export const isHot = (z: Zone) =>
  z.actions >= 40 && z.captures * 2 >= z.actions;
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
}: {
  board: string;
  team: number;
  onPlay?: (x: number, y: number) => void;
  preview?: boolean;
}) {
  const canvas = useRef<HTMLCanvasElement>(null),
    viewport = useRef<HTMLDivElement>(null);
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
            onPlay?.(a, b);
          }}
        >
          <canvas
            ref={canvas}
            width={100}
            height={100}
            aria-label="Fresque de cent cases par cent"
          />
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
export function Heatmap({
  s,
  mode,
}: {
  s: State;
  mode: "Conflits" | "Activité";
}) {
  const [index, select] = useState(27);
  const a = Array.from({ length: 100 }, (_, i) =>
    s.zones.find((z) => z.zx + z.zy * 10 === i),
  );
  const z = a[index],
    hot = mode === "Conflits";
  const max = Math.max(1, ...s.zones.map((z) => z.actions));
  const ramp = hot
    ? ["#edf0e9", "#ffd5be", "#ffac87", "#ff7659", "#e83e3e", "#902139"]
    : ["#edf0e9", "#cfe3ff", "#9ac2ff", "#629fff", "#3477eb", "#164fbb"];
  return (
    <>
      <div className="heat">
        {a.map((v, i) => {
          const n = v ? (hot ? v.captures / v.actions : v.actions / max) : 0;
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
            >
              {v &&
                (hot
                  ? pct(v.captures, v.actions).replace(" %", "%")
                  : fmt(v.actions))}
            </button>
          );
        })}
      </div>
      <div className="row spread zoneinfo">
        <b>
          Zone ({index % 10}, {Math.floor(index / 10)})
        </b>
        <span>
          {z?.actions || 0} coups · {z?.captures || 0} reprises
        </span>
      </div>
      <div className="row spread subt">
        <span className="row">
          <Clock3 />
          {s.window_end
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
          {hot ? "100 %" : fmt(max)}
        </span>
      </div>
    </>
  );
}
