import {
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  Crosshair,
  Minus,
  Plus,
  Scan,
  Clock3,
  Pin,
  Focus,
  Keyboard,
  MapPin,
} from "lucide-react";
import { teams, landscape } from "./art";
import { buzz, calm, play } from "./fx";
import "./board.css";

// Effets de la fresque : apparition, reprise et réticule du dernier clic.
type Spark = {
  x: number;
  y: number;
  color: string;
  kind: "claim" | "capture" | "ghost";
  t: number;
};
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
  challenge_team?: number | null;
  challenge_interrupted?: boolean;
  pending_moves?: boolean;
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
  B: {
    name: "Volume et reprises",
    text: "40 coups et 50 % de reprises.",
    min_actions: 40,
    min_rate: 0.5,
  },
  C: {
    name: "Reprises réciproques",
    text: "Au moins 2 reprises réciproques dans la zone, toutes paires confondues.",
    min_reciprocal: 2,
  },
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
// Les indices du flux aller et du flux retour restent fixes sur la manche.
// Ils servent à la fois au calcul de la paire dominante et à son explication.
const pairs = ids.flatMap((a, i) =>
  ids.slice(i + 1).map((b) => ({
    a,
    b,
    ab: flowPairs.findIndex(([t, p]) => t === a && p === b),
    ba: flowPairs.findIndex(([t, p]) => t === b && p === a),
  })),
);
/** Paire la plus engagée dans des reprises croisées. */
export function rivalsOf(flows: number[] | null | undefined) {
  if (!flows) return null;
  let best: [string, string, number] | null = null;
  for (const { a, b, ab, ba } of pairs) {
    const n = Math.min(flows[ab], flows[ba]);
    if (n > (best?.[2] ?? 0)) best = [a, b, n];
  }
  return best;
}
const numberFormat = new Intl.NumberFormat("fr-FR", {
  maximumFractionDigits: 1,
});
export const fmt = (n: number) => numberFormat.format(n);
const count = (n: number, label: string) =>
  fmt(n) + " " + label + (n > 1 ? "s" : "");
export const pct = (n: number, d: number) => fmt(d ? (n / d) * 100 : 0) + " %";
export const clock = (n: number) => new Date(n).toLocaleTimeString("fr-FR");
export function score(board: string) {
  const n = [0, 0, 0, 0, 0];
  for (const t of board) n[Number(t)]++;
  return n;
}
type Sector = Pick<Zone, "zx" | "zy">;
type Cell = [number, number];
const clamp = (v: number, max = 99) => Math.min(max, Math.max(0, v));
const arrows: Record<string, Cell> = {
  ArrowLeft: [-1, 0],
  ArrowRight: [1, 0],
  ArrowUp: [0, -1],
  ArrowDown: [0, 1],
};
function pointerCell(e: React.PointerEvent<HTMLDivElement>): Cell {
  const r = e.currentTarget.getBoundingClientRect();
  return [
    clamp(Math.floor((100 * (e.clientX - r.left)) / r.width)),
    clamp(Math.floor((100 * (e.clientY - r.top)) / r.height)),
  ];
}
function alertText(z: Zone, r?: Rules) {
  const status = verdict(z, r);
  return status.C
    ? "Duel détecté"
    : status.B
      ? "Conflit sans duel détecté"
      : status.A
        ? "Activité élevée"
        : "Aucun seuil atteint";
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
  target,
}: {
  board: string;
  team: number;
  onPlay?: (x: number, y: number) => void;
  preview?: boolean;
  overlay?: Zone[];
  rules?: Rules;
  fx?: boolean;
  mine?: string;
  target?: Sector;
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
  // Un seul parcours du plateau. Ne peindre que les cases modifiées, y compris
  // lorsqu'un retour en arrière dans le replay libère des pixels.
  useLayoutEffect(() => {
    const c = canvas.current!.getContext("2d")!;
    if (preview) {
      before.current = "";
      landscape(c);
      sparks.current = [];
      return;
    }
    const old = before.current;
    before.current = board;
    if (old === board) return;
    const effects =
      fx && old.length === board.length && !calm() && !document.hidden;
    const now = performance.now();
    let shown = 0,
      gained = 0,
      lost = 0;
    for (let i = 0; i < board.length; i++) {
      if (old[i] === board[i]) continue;
      const x = i % 100,
        y = Math.floor(i / 100);
      const owner = teams[Number(board[i]) - 1];
      c.fillStyle = owner?.color ?? ((x + y) % 2 ? "#eef0e8" : "#f8f9f1");
      c.fillRect(x, y, 1, 1);
      if (!effects || !owner) continue;
      const was = Number(old[i]);
      if (shown++ < 280) {
        spark({
          x,
          y,
          color: owner.color,
          kind: was ? "capture" : "claim",
          t: now,
        });
      }
      if (was && teams[was - 1].id === mine) lost++;
      else if (was && owner.id === mine) gained++;
    }
    if (lost) {
      play("lost");
      buzz(28);
    } else if (gained) play("capture");
  }, [board, fx, preview, mine]);

  const [[x, y], point] = useState<Cell>([49, 49]);
  const [zoom, scale] = useState(1);
  const [touch, setTouch] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [keyboard, setKeyboard] = useState(false);
  const help = useId();
  const pos = useRef<Cell>([49, 49]);
  const gesture = useRef<null | {
    id: number;
    x: number;
    y: number;
    top: number;
    left: number;
    moved: boolean;
  }>(null);
  const focusCell = useCallback((a: number, b: number) => {
    if (pos.current[0] === a && pos.current[1] === b) return;
    pos.current = [a, b];
    point(pos.current);
  }, []);
  // u et v sont des fractions de la surface, dx et dy des décalages en pixels
  // dans la fenêtre visible. Le point d'ancrage reste sous le pointeur.
  const anchor = useRef<{
    u: number;
    v: number;
    dx?: number;
    dy?: number;
  } | null>(null);
  const applyAnchor = useCallback(() => {
    const view = viewport.current,
      surface = canvas.current;
    const a = anchor.current;
    if (!view || !surface || !a) return;
    view.scrollTo(
      a.u * surface.clientWidth - (a.dx ?? view.clientWidth / 2),
      a.v * surface.clientHeight - (a.dy ?? view.clientHeight / 2),
    );
    anchor.current = null;
  }, []);
  const renderedZoom = useRef(zoom);
  useLayoutEffect(() => {
    renderedZoom.current = zoom;
    applyAnchor();
  }, [zoom, applyAnchor]);
  const adjust = (n: number) => {
    anchor.current = { u: (x + 0.5) / 100, v: (y + 0.5) / 100 };
    if (zoom === n) applyAnchor();
    else scale(n);
  };
  const tx = target?.zx,
    ty = target?.zy;
  const centerTarget = useCallback(() => {
    setTouch(false);
    gesture.current = null;
    setDragging(false);
    if (tx === undefined || ty === undefined) {
      anchor.current = null;
      scale(1);
      return;
    }
    focusCell(tx * 10 + 4, ty * 10 + 4);
    anchor.current = { u: (tx + 0.5) / 10, v: (ty + 0.5) / 10 };
    if (renderedZoom.current === 7) applyAnchor();
    else scale(7);
  }, [tx, ty, focusCell, applyAnchor]);
  useLayoutEffect(centerTarget, [centerTarget]);
  // Un changement de largeur (notamment une rotation mobile) ne doit pas
  // décaler la cible hors de la zone visible.
  useLayoutEffect(() => {
    const view = viewport.current!;
    let width = view.clientWidth;
    const observer = new ResizeObserver(() => {
      const next = view.clientWidth;
      if (!next || next === width) return;
      const ratio = next / width;
      width = next;
      if (tx !== undefined && ty !== undefined && renderedZoom.current > 1) {
        anchor.current = { u: (tx + 0.5) / 10, v: (ty + 0.5) / 10 };
        applyAnchor();
      } else if (Number.isFinite(ratio)) {
        view.scrollTo(view.scrollLeft * ratio, view.scrollTop * ratio);
      }
    });
    observer.observe(view);
    return () => observer.disconnect();
  }, [tx, ty, applyAnchor]);
  useEffect(() => {
    const view = viewport.current!;
    let last = -Infinity;
    const wheel = (e: WheelEvent) => {
      if (!e.shiftKey || e.ctrlKey || e.metaKey) return;
      e.preventDefault();
      const now = performance.now();
      const delta = e.deltaY || e.deltaX;
      if (!delta || now - last < 100) return;
      const next = Math.max(
        1,
        Math.min(8, renderedZoom.current - Math.sign(delta)),
      );
      if (next === renderedZoom.current) return;
      last = now;
      const rect = canvas.current!.getBoundingClientRect();
      const dx = e.clientX - rect.left,
        dy = e.clientY - rect.top;
      const u = dx / rect.width,
        v = dy / rect.height;
      setKeyboard(false);
      setTouch(false);
      focusCell(clamp(Math.floor(u * 100)), clamp(Math.floor(v * 100)));
      anchor.current = {
        u,
        v,
        dx: dx - view.scrollLeft,
        dy: dy - view.scrollTop,
      };
      scale(next);
    };
    view.addEventListener("wheel", wheel, { passive: false });
    return () => view.removeEventListener("wheel", wheel);
  }, [focusCell]);
  const owner = Number(board[y * 100 + x]);
  const description = preview
    ? "Aperçu"
    : owner
      ? teams[owner - 1].name
      : "Libre";
  const place = (a: number, b: number) => {
    if (!onPlay) return;
    if (fx && !calm())
      spark({
        x: a,
        y: b,
        color: teams[team].color,
        kind: "ghost",
        t: performance.now(),
      });
    onPlay(a, b);
  };
  const key = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const movement = arrows[e.key];
    if (movement) {
      const step = e.shiftKey ? 10 : 1;
      const a = clamp(x + movement[0] * step),
        b = clamp(y + movement[1] * step);
      focusCell(a, b);
      const v = viewport.current!,
        cell = canvas.current!.clientWidth / 100;
      const xx = (a + 0.5) * cell - v.scrollLeft,
        yy = (b + 0.5) * cell - v.scrollTop;
      const pan = (mid: number, extent: number) =>
        mid - clamp(mid - cell, extent - 2 * cell) - cell;
      v.scrollBy(pan(xx, v.clientWidth), pan(yy, v.clientHeight));
    } else if (e.key === "Enter" || e.key === " ") {
      if (!e.repeat) place(x, y);
    } else if (e.key === "+" || e.key === "=") adjust(Math.min(8, zoom + 1));
    else if (e.key === "-") adjust(Math.max(1, zoom - 1));
    else if (e.key === "0") adjust(1);
    else return;
    e.preventDefault();
    setTouch(false);
    setKeyboard(true);
  };
  const cancel = () => {
    gesture.current = null;
    setDragging(false);
  };
  const down = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!e.isPrimary || e.button !== 0) {
      cancel();
      return;
    }
    const v = viewport.current!;
    setKeyboard(false);
    setTouch(false);
    gesture.current = {
      id: e.pointerId,
      x: e.clientX,
      y: e.clientY,
      left: v.scrollLeft,
      top: v.scrollTop,
      moved: false,
    };
    e.currentTarget.setPointerCapture(e.pointerId);
  };
  const move = (e: React.PointerEvent<HTMLDivElement>) => {
    const g = gesture.current;
    if (g && g.id === e.pointerId) {
      const dx = e.clientX - g.x,
        dy = e.clientY - g.y;
      if (!g.moved && Math.hypot(dx, dy) > 5) {
        g.moved = true;
        setDragging(zoom > 1);
      }
      if (g.moved && zoom > 1 && e.pointerType !== "touch")
        viewport.current!.scrollTo(g.left - dx, g.top - dy);
      return;
    }
    if (e.pointerType === "mouse" && !e.buttons) {
      setKeyboard(false);
      setTouch(false);
      focusCell(...pointerCell(e));
    }
  };
  const up = (e: React.PointerEvent<HTMLDivElement>) => {
    const g = gesture.current;
    cancel();
    if (
      !g ||
      g.id !== e.pointerId ||
      g.moved ||
      Math.hypot(e.clientX - g.x, e.clientY - g.y) > 5
    )
      return;
    const [a, b] = pointerCell(e);
    focusCell(a, b);
    if (e.pointerType === "touch") setTouch(true);
    else place(a, b);
  };
  const zone = overlay?.find(
    (z) => z.zx === Math.floor(x / 10) && z.zy === Math.floor(y / 10),
  );
  const marks = useMemo(
    () =>
      overlay?.map((z) => {
        const v = verdict(z, rules);
        if (!v.C && !v.B) return null;
        const pair = v.C && rivalsOf(z.flows);
        return (
          <div
            key={z.zx + "-" + z.zy}
            className={"mark " + (v.C ? "duelmark" : "pushmark")}
            style={{ left: z.zx * 10 + "%", top: z.zy * 10 + "%" }}
            aria-hidden
          >
            {pair && (
              <span>
                <i style={{ background: teamOf(pair[0]).color }} />
                <i style={{ background: teamOf(pair[1]).color }} />
              </span>
            )}
          </div>
        );
      }),
    [overlay, rules],
  );
  return (
    <div className="playfield">
      <div className="viewport" tabIndex={-1} ref={viewport}>
        <div
          className={"surface" + (preview ? " scenery" : "")}
          tabIndex={0}
          role="application"
          aria-label="Fresque de 100 cases par 100"
          aria-describedby={help}
          data-cursor={keyboard || touch}
          data-dragging={dragging}
          style={{
            width: zoom * 100 + "%",
            cursor: dragging
              ? "grabbing"
              : onPlay
                ? "crosshair"
                : zoom > 1
                  ? "grab"
                  : "default",
          }}
          onPointerMove={move}
          onPointerDown={down}
          onPointerUp={up}
          onPointerCancel={cancel}
          onContextMenu={cancel}
          onLostPointerCapture={cancel}
          onFocus={(e) =>
            setKeyboard(e.currentTarget.matches(":focus-visible"))
          }
          onBlur={() => setKeyboard(false)}
          onKeyDown={key}
        >
          <canvas ref={canvas} width={100} height={100} aria-hidden />
          {fx && (
            <canvas
              ref={layer}
              className="fx"
              width={100 * CELL}
              height={100 * CELL}
              aria-hidden
            />
          )}
          {marks}
          {target && (
            <div
              className="target-sector"
              aria-hidden
              data-top={target.zy === 0}
                style={{ left: target.zx * 10 + "%", top: target.zy * 10 + "%" }}
                data-grid={zoom >= 4}
            >
              <span>Cible</span>
            </div>
          )}
          {(onPlay || keyboard || touch) && (
            <div
              className="cursor"
              aria-hidden
              style={{
                left: x + "%",
                top: y + "%",
                background: onPlay ? teams[team].color : "transparent",
              }}
            />
          )}
        </div>
      </div>
      <div className="row boardfoot">
        <span
          className="row mono"
          aria-live={keyboard ? "polite" : "off"}
          aria-atomic="true"
        >
          <Crosshair />
          {x}, {y} · {description}
        </span>
        <div className="row zoom">
          {target && (
            <button
              title="Revenir à la cible"
              aria-label="Revenir à la cible"
              onClick={centerTarget}
            >
              <Focus />
            </button>
          )}
          <button
            title="Réduire"
            aria-label="Réduire"
            disabled={zoom === 1}
            onClick={() => adjust(zoom - 1)}
          >
            <Minus />
          </button>
          <span className="mono">{zoom}×</span>
          <button
            title="Agrandir"
            aria-label="Agrandir"
            disabled={zoom === 8}
            onClick={() => adjust(zoom + 1)}
          >
            <Plus />
          </button>
          <button
            title="Vue entière"
            aria-label="Vue entière"
            onClick={() => adjust(1)}
          >
            <Scan />
          </button>
        </div>
      </div>
      {touch && onPlay && (
        <button
          className="place-cell"
          onClick={() => {
            place(x, y);
            setTouch(false);
          }}
        >
          <MapPin />
          Poser {teams[team].name} en ({x}, {y})
        </button>
      )}
      {overlay && (
        <div className="sector-focus">
          <b>
            Zone ({Math.floor(x / 10)}, {Math.floor(y / 10)})
          </b>
          {zone ? (
            <span>
              {alertText(zone, rules)} · {count(zone.captures, "reprise")} ·{" "}
              {count(zone.reciprocal || 0, "réciproque")}
            </span>
          ) : (
            <span>Aucune mesure sur cette zone</span>
          )}
        </div>
      )}
      <div className="board-keys" id={help}>
        <Keyboard />
        Flèches pour viser · Maj + flèches par zone
        {onPlay ? " · Entrée pour poser" : ""} · + / − ou Maj + molette pour
        zoomer · 0 pour réinitialiser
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
function PairDetails({ z, threshold }: { z: Zone; threshold: number }) {
  if (!z.flows?.length || !z.captures) return null;
  const flows = z.flows;
  const active = pairs
    .map(({ a, b, ab, ba }) => ({
      a: teamOf(a),
      b: teamOf(b),
      fromB: flows[ab],
      fromA: flows[ba],
      score: Math.min(flows[ab], flows[ba]),
    }))
    .filter((p) => p.fromB + p.fromA > 0)
    .sort((p, q) => q.score - p.score);
  if (!active.length) return null;
  return (
    <details className="pair-details">
      <summary>
        Détail du score C · {fmt(z.reciprocal)}{" "}
        {z.reciprocal >= threshold ? "≥" : "<"} {threshold}
      </summary>
      <p>
        Chaque ligne indique le nombre de reprises de chaque équipe sur l’autre.
        On additionne les minima des six paires. Les paires inactives comptent
        pour zéro. Une somme de {threshold} ou plus déclenche une alerte.
      </p>
      <table>
        <thead>
          <tr>
            <th>Équipe 1</th>
            <th>Équipe 2</th>
            <th>Minimum</th>
          </tr>
        </thead>
        <tbody>
          {active.map(({ a, b, fromB, fromA, score }) => (
            <tr key={a.id + b.id}>
              <td>
                <i style={{ background: a.color }} />
                {a.name} <b>{fromB}</b>
              </td>
              <td>
                <i style={{ background: b.color }} />
                {b.name} <b>{fromA}</b>
              </td>
              <td>
                <b>{score}</b>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}
export function Heatmap({
  s,
  mode,
  stale = false,
  focusZone,
}: {
  s: State;
  mode: MapMode;
  stale?: boolean;
  focusZone?: Sector;
}) {
  const [index, select] = useState(27);
  const [pinned, pin] = useState(false);
  const heat = useRef<HTMLDivElement>(null);
  const keyHelp = useId();
  useEffect(() => {
    if (!focusZone) return;
    select(focusZone.zx + 10 * focusZone.zy);
    pin(true);
    heat.current?.scrollIntoView({ block: "nearest" });
  }, [focusZone]);
  const rules = s.rules || defaultRules;
  const zones = useMemo(() => {
    const a = Array<Zone | undefined>(100).fill(undefined);
    for (const z of s.zones) a[z.zx + 10 * z.zy] = z;
    return a;
  }, [s.zones]);
  const z = zones[index];
  const max = Math.max(1, ...s.zones.map((z) => z.actions));
  // Sur les petites fenêtres, conserver une échelle assez large pour comparer les duels.
  const duelMax = Math.max(
    4 * rules.C.min_reciprocal,
    ...s.zones.map((z) => z.reciprocal || 0),
  );
  const ramp = ramps[mode];
  const level = (v: Zone) =>
    mode === "Conflits"
      ? v.captures / (v.actions || 1)
      : mode === "Duels"
        ? (v.reciprocal || 0) / duelMax
        : v.actions / max;
  const label = (v: Zone) =>
    mode === "Conflits"
      ? pct(v.captures, v.actions).replace(" %", "%")
      : mode === "Duels"
        ? fmt(v.reciprocal || 0)
        : fmt(v.actions);
  const verdicts = verdict(z, rules);
  const navigate = (e: React.KeyboardEvent<HTMLButtonElement>, i: number) => {
    if (e.key === "Escape") {
      pin(false);
      return;
    }
    const dir = arrows[e.key];
    if (!dir || e.ctrlKey || e.metaKey || e.altKey) return;
    e.preventDefault();
    const next =
      clamp((i % 10) + dir[0], 9) + 10 * clamp(Math.floor(i / 10) + dir[1], 9);
    select(next);
    (heat.current!.children[next] as HTMLButtonElement).focus();
  };
  return (
    <>
      <div
        className={"heat" + (stale ? " stale" : "")}
        data-pinned={pinned}
        ref={heat}
        role="group"
        aria-label={"Carte des zones · " + mode}
        aria-describedby={keyHelp}
      >
        {zones.map((v, i) => {
          const step = v ? clamp(Math.ceil(level(v) * 5), 5) : 0;
          const value = v ? label(v) : "";
          const alert = !!v && verdict(v, rules)[methodOf[mode]];
          const info = "Zone " + (i % 10) + ", " + Math.floor(i / 10);
          return (
            <button
              key={i}
              title={info + " · " + (v ? alertText(v, rules) : "Aucune mesure")}
              aria-label={info}
              aria-description={
                v
                  ? mode + " · " + value + (alert ? " · alerte" : "")
                  : "Aucune mesure"
              }
              aria-pressed={pinned && index === i}
              tabIndex={index === i ? 0 : -1}
              onKeyDown={(e) => navigate(e, i)}
              onFocus={(e) => {
                if (e.currentTarget.matches(":focus-visible")) select(i);
              }}
              onPointerEnter={(e) => {
                if (e.pointerType === "mouse" && !pinned && !e.buttons)
                  select(i);
              }}
              onClick={() => {
                select(i);
                pin(!pinned || i !== index);
              }}
              style={{
                background: v ? ramp[step] : undefined,
                color:
                  step === 5 || (mode === "Duels" && step === 4)
                    ? "white"
                    : "#111820",
              }}
              data-selected={index === i}
              data-alert={alert}
              data-empty={!v}
            >
              {value}
            </button>
          );
        })}
      </div>
      <div className="row spread zoneinfo">
        <b>
          Zone ({index % 10}, {Math.floor(index / 10)})
        </b>
        <button
          className="pin-zone"
          aria-pressed={pinned}
          onClick={() => pin(!pinned)}
        >
          <Pin />
          {pinned ? "Détacher" : "Épingler"}
        </button>
      </div>
      <div className="zone-stats">
        {z ? (
          <>
            <span>{count(z.actions, "coup")}</span>
            <span>
              {count(z.captures, "reprise")} ({pct(z.captures, z.actions)})
            </span>
            <span>{count(z.reciprocal || 0, "réciproque")}</span>
          </>
        ) : stale ? (
          "Pas de données récentes pour cette zone"
        ) : (
          "Aucune mesure pour cette zone"
        )}
      </div>
      <div className="row zonedetail">
        <span className="row verdicts">
          {(["A", "B", "C"] as const).map((m) => (
            <b
              key={m}
              className={verdicts[m] ? "on " + m : ""}
              title={m + " · " + rules[m].name + " · " + rules[m].text}
              aria-label={
                m +
                " · " +
                rules[m].name +
                (verdicts[m] ? " · alerte" : " · aucune alerte")
              }
            >
              {m}
            </b>
          ))}
        </span>
        <span className="sector-result">
          {z ? alertText(z, rules) : "En attente"}
        </span>
      </div>
      {z && <PairDetails z={z} threshold={rules.C.min_reciprocal} />}
      <div className="row spread subt map-key">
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
          {mode === "Conflits"
            ? "100 %"
            : mode === "Duels"
              ? fmt(duelMax)
              : fmt(max)}
        </span>
      </div>
      <div className="board-keys" id={keyHelp}>
        <Keyboard />
        Flèches pour changer de zone · Entrée pour épingler · Échap pour
        détacher
      </div>
    </>
  );
}
