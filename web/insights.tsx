import { memo, useEffect, useState } from "react";
import { GitCompareArrows, MapPin, Star, Swords } from "lucide-react";
import { teams } from "./art";
import { clock, fmt, pct, type Event, type State } from "./board";

// Les temps peuvent reculer entre partitions Kafka. L'ordre du journal fait foi.
// On conserve au plus 128 points de reprise, même pour les tests de charge.
export function indexReplay(events: Event[]) {
  const stride = Math.max(500, Math.ceil(events.length / 128));
  const digits = new Map(teams.map((t, i) => [t.id, String(i + 1)]));
  const cells = Array<string>(10000).fill("0");
  const snapshots = [cells.join("")];
  const captures: number[] = [];
  function apply(b: string[], e: Event) {
    b[e.y * 100 + e.x] = digits.get(e.team)!;
  }
  let t = 0;
  const steps = events.map((e, i) => {
    t = Math.max(t, e.ts - events[0].ts);
    apply(cells, e);
    if ((i + 1) % stride === 0) snapshots.push(cells.join(""));
    if (e.outcome === "capture") captures.push(t);
    return t;
  });
  function upperBound(a: number[], at: number) {
    let lo = 0,
      hi = a.length;
    while (lo < hi) {
      const mid = (lo + hi) >>> 1;
      if (a[mid] <= at) lo = mid + 1;
      else hi = mid;
    }
    return lo;
  }
  return {
    end: steps.at(-1) || 0,
    read(at: number) {
      const k = upperBound(steps, at);
      const checkpoint = Math.floor(k / stride);
      const b = snapshots[checkpoint].split("");
      for (let i = checkpoint * stride; i < k; i++) apply(b, events[i]);
      return { k, board: b.join(""), next: captures[upperBound(captures, at)] };
    },
  };
}

type Summary = {
  match_id: string;
  actions: number;
  captures: number;
  occupied: number;
  players: number;
  top_player: { player_id: string; actions: number; captures: number } | null;
  most_contested: { x: number; y: number; captures: number } | null;
  peak_zone: {
    zx: number;
    zy: number;
    reciprocal: number;
    window_end: number;
  } | null;
};

function useSummary(id: string) {
  const [result, set] = useState<Summary | null>(null);
  const [failed, fail] = useState("");
  useEffect(() => {
    if (!id) return;
    const controller = new AbortController();
    const { signal } = controller;
    fail("");
    fetch("/api/summary?match_id=" + encodeURIComponent(id), { signal })
      .then((r) => {
        if (!r.ok) throw Error();
        return r.json();
      })
      .then((d) => {
        if (!signal.aborted) set(d);
      })
      .catch(() => {
        if (!signal.aborted) fail(id);
      });
    return () => controller.abort();
  }, [id]);
  return {
    result: result?.match_id === id ? result : null,
    error: !!id && failed === id,
  };
}

export const Insights = memo(function Insights({
  selected,
  list,
}: {
  selected: string;
  list: State[];
}) {
  const others = list.filter((m) => m.match_id !== selected && m.actions > 0);
  const [compare, select] = useState("");
  const otherId = compare === selected ? "" : compare;
  const { result: a, error } = useSummary(selected);
  const { result: b, error: otherError } = useSummary(otherId);
  if (!selected || !list.some((m) => m.actions && m.match_id === selected))
    return null;
  if (!a)
    return (
      <section role="status">
        {error ? "Bilan indisponible" : "Calcul du bilan…"}
      </section>
    );
  const { top_player: player, most_contested: pixel, peak_zone: peak } = a;
  const metrics: [string, (m: Summary) => string][] = [
    ["Coups", (m) => fmt(m.actions)],
    ["Joueurs", (m) => fmt(m.players)],
    ["Cases prises", (m) => fmt(m.occupied)],
    ["Reprises", (m) => fmt(m.captures)],
    ["Taux", (m) => (m.actions ? pct(m.captures, m.actions) : "—")],
    [
      "Pic réciproque",
      (m) => (m.peak_zone ? fmt(m.peak_zone.reciprocal) : "—"),
    ],
  ];
  return (
    <section className="insights">
      <h3>
        <GitCompareArrows />
        Bilan de manche
      </h3>
      {others.length > 0 && (
        <select
          aria-label="Comparer avec une autre manche"
          value={otherId}
          onChange={(e) => select(e.target.value)}
        >
          <option value="">Comparer avec…</option>
          {others.map((m) => (
            <option value={m.match_id} key={m.match_id}>
              {new Date(m.started_at).toLocaleString("fr-FR")} ·{" "}
              {fmt(m.actions)} coups
            </option>
          ))}
        </select>
      )}
      {otherId && !b && (
        <p role="status">
          {otherError ? "Comparaison indisponible" : "Chargement…"}
        </p>
      )}
      <table aria-label="Statistiques des manches">
        <thead>
          <tr>
            <th>Mesure</th>
            <th>Replay</th>
            {b && <th>Autre</th>}
          </tr>
        </thead>
        <tbody>
          {metrics.map(([label, format]) => (
            <tr key={label}>
              <th scope="row">{label}</th>
              <td>{format(a)}</td>
              {b && <td>{format(b)}</td>}
            </tr>
          ))}
        </tbody>
      </table>
      {player && (
        <div className="row">
          <Star />
          <span>
            Plus actif · <b>{player.player_id}</b>
            <br />
            {fmt(player.actions)} coups, {fmt(player.captures)} reprises
          </span>
        </div>
      )}
      {pixel && (
        <div className="row">
          <MapPin />
          <span>
            Case la plus disputée
            <br />
            <b>
              ({pixel.x}, {pixel.y})
            </b>{" "}
            · {fmt(pixel.captures)} reprises
          </span>
        </div>
      )}
      {peak && (
        <div className="row">
          <Swords />
          <span>
            Pic de réciprocité sur 30 s<br />
            Zone{" "}
            <b>
              ({peak.zx}, {peak.zy})
            </b>{" "}
            · fin à {clock(peak.window_end)}
          </span>
        </div>
      )}
      <p className="subt">
        Bilan au chargement. Les pics dépendent des fenêtres déjà traitées par
        Spark.
      </p>
    </section>
  );
});
