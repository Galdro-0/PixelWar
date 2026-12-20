import React, { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Swords,
  Activity,
  Gauge,
  History,
  CircleHelp,
  Trophy,
  ArrowRight,
  Play,
  Pause,
  X,
  Check,
  Gamepad2,
  Timer,
  Sparkles,
  Download,
  Zap,
  Flame,
  Plus,
  Users,
  FlaskConical,
  MousePointer2,
  StopCircle,
  Grid2X2,
  Radio,
  ChevronRight,
  ChartNoAxesCombined,
  Database,
  Server,
  Layers,
  Eye,
  Siren,
  Radar,
  BellRing,
  Hourglass,
  Crown,
  Volume2,
  VolumeX,
} from "lucide-react";
import "@fontsource/space-grotesk/latin-500.css";
import "@fontsource/space-grotesk/latin-700.css";
import "@fontsource/ibm-plex-mono/latin-500.css";
import "@fontsource/jersey-10/latin-400.css";
import { teams, Sprite } from "./art";
import {
  Board,
  Heatmap,
  MapMode,
  Rules,
  clock,
  defaultRules,
  fmt,
  pct,
  score,
  rivalsOf,
  teamOf,
  verdict,
  State,
  Event,
} from "./board";
import "./style.css";
import { buzz, calm, play, sound, unlock, useTween } from "./fx";

const tabs = ["Arène", "Analyse", "Simulateur", "Replays", "Système"];
const icons = [Swords, ChartNoAxesCombined, FlaskConical, History, Gauge];
const paths = ["arena", "analyse", "simulation", "replays", "systeme"];
const modes = [
  [
    "battle",
    "Conquête",
    "Quatre équipes étendent leurs territoires et se disputent les frontières.",
  ],
  [
    "duel",
    "Dessin & duel",
    "Deux zones, 80 coups chacune. Le dessin occupe 80 cases. Le duel alterne sur 10 cases.",
  ],
  [
    "conquest",
    "Conquête & duel",
    "Deux zones à 80 coups et au moins 50 % de reprises. Une seule abrite un vrai duel : seule la méthode C fait la différence.",
  ],
  [
    "load",
    "Test de charge",
    "Coordonnées et équipes aléatoires. Mesurez le débit observé sous différentes charges.",
  ],
];
const blank = "0".repeat(10000);
const boot: State = {
  match_id: "",
  board: blank,
  actions: 0,
  captures: 0,
  rate: 0,
  started_at: 0,
  players: 0,
  ends_at: 0,
  now: 0,
  zones: [],
  recent: [],
  scenario: null,
  kafka: false,
  spark: false,
  spark_time: null,
  window_end: null,
};
const index = () => Math.max(0, paths.indexOf(location.hash.slice(1)));
const go = (i: number) => (location.hash = paths[i]);
const time = (s: number) =>
  String(Math.floor(s / 60)).padStart(2, "0") +
  ":" +
  String(s % 60).padStart(2, "0");
const uid = () => crypto.randomUUID();
const defaultId = (localStorage.pwPlayer ||= "Nova-" + uid().slice(0, 5));
async function post(url: string, body: object) {
  const res = await fetch("/api/" + url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await res.json();
  if (!res.ok)
    throw Error(
      typeof data.detail === "string"
        ? data.detail
        : "Vérifiez les paramètres de la partie.",
    );
  return data;
}
function Count({ v }: { v: number }) {
  return <>{fmt(useTween(v))}</>;
}
function Ranking({ board }: { board: string }) {
  const n = score(board);
  const order = teams.map((_, i) => i).sort((a, b) => n[b + 1] - n[a + 1]);
  const lead = n[order[0] + 1] > 0 && n[order[0] + 1] > n[order[1] + 1] ? order[0] : -1;
  const rows = useRef<(HTMLDivElement | null)[]>([]),
    tops = useRef<number[]>([]);
  // FLIP : chaque ligne glisse de son ancienne place vers la nouvelle.
  useLayoutEffect(() => {
    rows.current.forEach((el, i) => {
      if (!el) return;
      const top = el.offsetTop,
        was = tops.current[i];
      // Onglet caché : pas d'animation, elle resterait figée à mi-course.
      if (was !== undefined && was !== top && !calm() && !document.hidden)
        el.animate(
          [{ transform: `translateY(${was - top}px)` }, { transform: "none" }],
          { duration: 460, easing: "cubic-bezier(.34,1.56,.64,1)" },
        );
      tops.current[i] = top;
    });
  });
  return (
    <section>
      <h3>
        <Trophy />
        Classement
      </h3>
      <div className="dist">
        {teams.map((t, i) => (
          <i
            key={t.id}
            style={{ background: t.color, width: pctCss(n[i + 1] / 100) }}
          />
        ))}
      </div>
      {order.map((i) => (
        <div
          key={i}
          ref={(el) => {
            rows.current[i] = el;
          }}
          className={"rank row" + (i === lead ? " lead" : "")}
        >
          <Sprite i={i} />
          <b>{teams[i].name}</b>
          {i === lead && <Crown className="crown" aria-label="En tête" />}
          <span className="mono">
            <Count v={n[i + 1]} />
          </span>
          <strong>{pct(n[i + 1], 10000)}</strong>
        </div>
      ))}
      <div className="row spread subt free">
        <span>Cases libres</span>
        <b>{fmt(n[0])} / 10 000</b>
      </div>
    </section>
  );
}
function pctCss(n: number) {
  return n + "%";
}
function Feed({ s }: { s: State }) {
  return (
    <section>
      <h3>
        <Radio />
        Fil de jeu
      </h3>
      {s.recent.slice(0, 5).map((e) => (
        <div className="row feed" key={e.seq}>
          <i
            style={{ background: teams.find((t) => t.id === e.team)?.color }}
          />
          <div>
            <b>{e.player_id}</b>
            <div className="subt">
              {e.outcome === "capture"
                ? "Reprise"
                : e.outcome === "same_team"
                  ? "Défense"
                  : "Pose"}{" "}
              en ({e.x}, {e.y})
            </div>
          </div>
          <small>{clock(e.ts)}</small>
        </div>
      ))}
      {!s.recent.length && (
        <div className="empty">
          <Activity size={29} />
          <b>En attente de coups</b>
          <span>Les dernières actions de la manche apparaîtront ici.</span>
        </div>
      )}
    </section>
  );
}
function Progression({
  events,
  position,
}: {
  events: Event[];
  position: number;
}) {
  // Échantillonner au maximum 121 états, tout en tenant compte de chaque coup.
  const samples = React.useMemo(() => {
    const scores = [0, 0, 0, 0],
      steps = [scores.slice()];
    const stride = Math.max(1, Math.ceil(events.length / 120));
    events.forEach((event, n) => {
      if (event.previous_team)
        scores[teams.findIndex((t) => t.id === event.previous_team)]--;
      scores[teams.findIndex((t) => t.id === event.team)]++;
      if ((n + 1) % stride === 0 || n === events.length - 1)
        steps.push(scores.slice());
    });
    return steps;
  }, [events]);
  const high = Math.max(1, ...samples.flat());
  if (!events.length) return null;
  const marker = (position / events.length) * 300;
  return (
    <section>
      <h3>
        <ChartNoAxesCombined />
        Territoires
      </h3>
      <div className="subt">{fmt(high)} cases</div>
      <svg
        width="100%"
        viewBox="-2 -4 305 129"
        role="img"
        aria-label="Évolution des scores par équipe au fil des coups"
      >
        {[0, 40, 80, 120].map((y) => (
          <path key={y} d={"M0 " + y + " h300"} stroke="#d4d7d0" />
        ))}
        {teams.map((t, i) => (
          <polyline
            key={i}
            fill="none"
            stroke={t.color}
            strokeWidth="2.5"
            points={samples
              .map(
                (row, k) =>
                  (k * 300) / (samples.length - 1) +
                  "," +
                  (120 - (120 * row[i]) / high),
              )
              .join(" ")}
          />
        ))}
        <path
          d={"M" + marker + " 0 v120"}
          stroke="#172329"
          strokeDasharray="3 3"
          strokeWidth="2"
        />
      </svg>
      <div className="row spread subt">
        <span>Départ</span>
        <span>{fmt(events.length)} coups</span>
      </div>
    </section>
  );
}
type Episode = {
  method: "A" | "B" | "C";
  zx: number;
  zy: number;
  first_end: number;
  last_end: number;
  windows: number;
  actions: number;
  captures: number;
  reciprocal: number;
  rivals: { teams: [string, string]; reciprocal: number } | null;
};
function describe(e: Episode) {
  if (e.method === "C")
    return e.rivals
      ? teamOf(e.rivals.teams[0]).name +
          " ⇄ " +
          teamOf(e.rivals.teams[1]).name +
          " · " +
          fmt(e.reciprocal) +
          " reprises réciproques"
      : fmt(e.reciprocal) + " reprises réciproques";
  if (e.method === "B")
    return "Jusqu’à " + fmt(e.captures) + " reprises sur " + fmt(e.actions) + " coups";
  return "Forte activité · jusqu’à " + fmt(e.actions) + " coups";
}
function Timeline({ s }: { s: State }) {
  const [items, set] = useState<Episode[]>([]),
    [only, filter] = useState<"" | "A" | "B" | "C">("C");
  // Relire les épisodes à chaque fenêtre Spark, puis toutes les 5 s : Spark
  // peut encore corriger des fenêtres après l'arrêt des coups.
  useEffect(() => {
    if (!s.match_id) return;
    let keep = true;
    const load = () =>
      fetch("/api/alerts?match_id=" + encodeURIComponent(s.match_id))
        .then((r) => r.json())
        .then((l) => keep && set(l))
        .catch(() => {});
    load();
    const timer = setInterval(load, 5000);
    return () => {
      keep = false;
      clearInterval(timer);
    };
  }, [s.match_id, s.window_end, s.zones.length]);
  const shown = items.filter((e) => !only || e.method === only);
  return (
    <section>
      <h3>
        <BellRing />
        Chronologie des alertes
      </h3>
      <div className="seg chips">
        {(["C", "B", "A", ""] as const).map((m) => (
          <button
            key={m}
            className={only === m ? "active" : ""}
            onClick={() => filter(m)}
          >
            {m || "Toutes"}
          </button>
        ))}
      </div>
      <div className="timeline">
        {shown.slice(0, 7).map((e) => (
          <div
            className="row tl"
            key={e.method + e.zx + e.zy + e.first_end}
          >
            <b className={"badge " + e.method}>{e.method}</b>
            <div>
              <b>
                ({e.zx}, {e.zy}) · {describe(e)}
              </b>
              <div className="subt">
                {clock(e.first_end)} · {e.windows} fenêtre
                {e.windows > 1 ? "s" : ""} de 5 s
              </div>
            </div>
          </div>
        ))}
        {!shown.length && (
          <p>
            Aucun épisode{only ? " pour la méthode " + only : ""} dans cette
            manche.
          </p>
        )}
      </div>
    </section>
  );
}
function Health({ s, online }: { s: State; online: boolean }) {
  const p = s.pipeline,
    sp = p?.spark || {},
    l = p?.latency;
  const ms = (v: number | null | undefined) =>
    v === null || v === undefined ? "—" : fmt(Math.round(v)) + " ms";
  const mark = sp.watermark ? Date.parse(sp.watermark) : 0;
  const rows: [string, string][] = [
    ["Retard de l’arbitre sur pixel.actions", fmt(p?.arbiter_lag ?? 0) + " msg"],
    ["Retard de Spark sur pixel.resolved", p?.spark_lag === null || p?.spark_lag === undefined ? "—" : fmt(p.spark_lag) + " msg"],
    ["Spark · entrée / traitement", fmt(sp.input_rps || 0) + " / " + fmt(sp.processed_rps || 0) + " lignes/s"],
    ["Durée du dernier micro-lot", ms(sp.batch_ms)],
    ["État des agrégations", fmt(sp.state_rows || 0) + " lignes"],
    ["Watermark (temps événementiel)", mark > 1e12 ? clock(mark) : "—"],
    ["Analyse derrière le jeu", fmt((p?.analysis_delay_ms || 0) / 1000) + " s"],
  ];
  return (
    <section>
      <h3>
        <Hourglass />
        Santé du pipeline
      </h3>
      {rows.map(([k, v]) => (
        <div className="row spread service" key={k}>
          <span>{k}</span>
          <b className="mono">{online ? v : "—"}</b>
        </div>
      ))}
      <h3 className="later">
        <Timer />
        Latence par coup · 2 000 derniers
      </h3>
      <div className="lat">
        <span />
        <b>p50</b>
        <b>p95</b>
        <b>p99</b>
        <span>Arbitrage</span>
        <span>{ms(l?.arbiter_p50)}</span>
        <span>{ms(l?.arbiter_p95)}</span>
        <span>{ms(l?.arbiter_p99)}</span>
        <span>Publication</span>
        <span>{ms(l?.resolved_p50)}</span>
        <span>{ms(l?.resolved_p95)}</span>
        <span>{ms(l?.resolved_p99)}</span>
      </div>
      <p>
        Depuis l’acceptation HTTP jusqu’à l’écriture de l’arbitre, puis jusqu’à
        l’accusé Kafka du résultat enrichi.
      </p>
    </section>
  );
}
function Replay({ s, fail }: { s: State; fail: (str: string) => void }) {
  const [list, set] = useState<State[]>([]),
    [selected, choose] = useState(s.match_id),
    [events, receive] = useState<Event[]>([]),
    [p, seek] = useState(0),
    [speed, rate] = useState(5),
    [on, run] = useState(false);
  useEffect(() => {
    fetch("/api/matches")
      .then((r) => r.json())
      .then((l) => {
        set(l);
        choose((l.find((m: State) => m.actions > 0) || l[0])?.match_id || "");
      })
      .catch(() => fail("Historique indisponible"));
  }, []);
  useEffect(() => {
    if (!selected) return;
    let keep = true;
    run(false);
    seek(0);
    receive([]);
    fetch("/api/replay?match_id=" + encodeURIComponent(selected))
      .then((r) => r.json())
      .then((ev) => {
        if (keep) receive(ev);
      })
      .catch(() => fail("Lecture impossible"));
    return () => {
      keep = false;
    };
  }, [selected]);
  // L'ordre SQL fait foi. Deux partitions peuvent produire des temps non monotones.
  const steps = React.useMemo(() => {
    let t = 0;
    return events.map((e) => {
      t = Math.max(t, e.ts - events[0].ts);
      return t;
    });
  }, [events]);
  const end = steps.at(-1) || 0;
  useEffect(() => {
    if (!on) return;
    let last = performance.now();
    const timer = setInterval(() => {
      const n = performance.now();
      const elapsed = (n - last) * speed;
      last = n;
      seek((v) => Math.min(end, v + elapsed));
    }, 50);
    return () => clearInterval(timer);
  }, [on, speed, end]);
  useEffect(() => {
    if (p >= end) run(false);
  }, [p, end]);
  const b = blank.split("");
  let k = 0;
  for (; k < events.length && steps[k] <= p; k++) {
    const e = events[k];
    b[e.y * 100 + e.x] = String(1 + teams.findIndex((t) => t.id === e.team));
  }
  const board = b.join("");
  return (
    <div className="columns replay">
      <aside>
        <section>
          <h3>
            <History />
            Historique
          </h3>
          <p>
            Reconstitution selon le journal des coups confirmés. Choisissez une
            manche à revoir.
          </p>
          <div className="matchlist">
            {list
              .filter((m) => m.actions)
              .map((m) => (
                <button
                  key={m.match_id}
                  className={
                    "option " + (selected === m.match_id ? "chosen" : "")
                  }
                  onClick={() => choose(m.match_id)}
                >
                  <b>{new Date(m.started_at).toLocaleString("fr-FR")}</b>
                  <small>{fmt(m.actions)} coups</small>
                </button>
              ))}
          </div>
          {!list.some((m) => m.actions) && <p>Aucune manche jouée.</p>}
        </section>
      </aside>
      <div className="center">
        <section className="reel">
          <Board board={board} team={0} />
          <div className="row">
            <button
              className="dark"
              disabled={!end}
              onClick={() => {
                if (p === end) seek(0);
                run(!on);
              }}
            >
              {on ? <Pause /> : <Play />}
              {on ? "Pause" : "Lire"}
            </button>
            <input
              aria-label="Position"
              type="range"
              min={0}
              max={end}
              value={p}
              onChange={(e) => seek(+e.target.value)}
            />
            <select
              aria-label="Vitesse"
              value={speed}
              onChange={(e) => rate(+e.target.value)}
            >
              {[1, 2, 5, 10, 30].map((n) => (
                <option key={n} value={n}>
                  ×{n}
                </option>
              ))}
            </select>
          </div>
        </section>
      </div>
      <aside>
        <Ranking board={board} />
        <section>
          <h3>
            <Timer />
            Progression
          </h3>
          <p>
            {fmt(k)} / {fmt(events.length)} coups
          </p>
          <b>
            {time(Math.floor(p / 1000))} / {time(Math.floor(end / 1000))}
          </b>
          <a
            className="link"
            href={"/api/replay?match_id=" + selected}
            download={"journal-" + selected + ".json"}
          >
            <Download />
            Journal JSON
          </a>
        </section>
        <Progression events={events} position={k} />
      </aside>
    </div>
  );
}
function App() {
  const [s, set] = useState(boot),
    [online, connect] = useState(false),
    [team, pick] = useState(Number(localStorage.pwTeam) || 0),
    [tab, browse] = useState(index),
    [modal, show] = useState(""),
    [msg, toast] = useState(""),
    [mode, view] = useState<"Fresque" | MapMode>("Fresque"),
    [overlay, layer] = useState(true);
  const [id, rename] = useState(defaultId);
  const [duration, dur] = useState(300),
    [scenario, sel] = useState("battle"),
    [rate, setRate] = useState(250),
    [seconds, setSeconds] = useState(40),
    [seed, random] = useState(42),
    [busy, lock] = useState(false),
    [watch, spectate] = useState(false);
  const [history, record] = useState<number[]>([]);
  const [audible, hear] = useState(sound.on),
    [alarm, raise] = useState<{ zx: number; zy: number; pair: [string, string, number] | null; more: number } | null>(null),
    [party, celebrate] = useState(""),
    seen = useRef<{ match: string; zones: Set<string>; primed: boolean; won: boolean }>({
      match: "",
      zones: new Set(),
      primed: false,
      won: false,
    });
  const last = useRef(""),
    [tick, tock] = useState(0);
  useEffect(() => {
    let stopped = false,
      ws: WebSocket,
      retry: number;
    function open() {
      ws = new WebSocket(
        (location.protocol === "https:" ? "wss://" : "ws://") +
          location.host +
          "/ws",
      );
      ws.onmessage = (e) => {
        const next = JSON.parse(e.data) as State;
        if (next.match_id !== last.current) {
          last.current = next.match_id;
          record([]);
          view("Fresque");
        }
        set(next);
        connect(true);
        tock(0);
      };
      ws.onclose = () => {
        connect(false);
        if (!stopped) retry = window.setTimeout(open, 1200);
      };
    }
    function change() {
      browse(index());
      window.scrollTo(0, 0);
    }
    open();
    window.addEventListener("hashchange", change);
    // Le son ne peut démarrer qu'après un premier geste.
    window.addEventListener("pointerdown", unlock, { once: true });
    const timer = setInterval(() => tock((v) => v + 1), 1000);
    return () => {
      stopped = true;
      clearInterval(timer);
      clearTimeout(retry);
      ws.close();
      window.removeEventListener("hashchange", change);
    };
  }, []);
  useEffect(() => {
    const t = setTimeout(() => toast(""), 4200);
    return () => clearTimeout(t);
  }, [msg]);
  useEffect(() => {
    record((a) => [...a.slice(-49), s.rate]);
  }, [Math.floor(s.now / 1000)]);
  const left = Math.max(0, Math.ceil((s.ends_at - s.now) / 1000) - tick);
  const over = !left && !!s.match_id,
    fresh = !s.actions && !s.scenario;
  const n = score(s.board),
    wins = teams.filter((_, i) => n[i + 1] === Math.max(...n.slice(1)));
  const preview = fresh && mode === "Fresque" && tab === 0;
  const rules: Rules = s.rules || defaultRules;
  const flagged = { A: 0, B: 0, C: 0 };
  s.zones.forEach((z) => {
    const v = verdict(z, rules);
    (["A", "B", "C"] as const).forEach((m) => (flagged[m] += +v[m]));
  });
  const total = s.zones.reduce((a, z) => a + z.actions, 0);
  const lagging =
    s.spark && s.actions > 0 && (s.pipeline?.analysis_delay_ms || 0) > 8000;
  const stale = !s.spark || lagging;
  // Un nouveau duel (méthode C) déclenche une alarme ; les duels déjà présents
  // à l'ouverture de la page ou d'une manche sont seulement mémorisés.
  useEffect(() => {
    const memo = seen.current;
    if (memo.match !== s.match_id) {
      seen.current = { match: s.match_id, zones: new Set(), primed: false, won: false };
      return;
    }
    const fresh = s.zones.filter(
      (z) => verdict(z, rules).C && !memo.zones.has(z.zx + "," + z.zy),
    );
    fresh.forEach((z) => memo.zones.add(z.zx + "," + z.zy));
    if (!memo.primed) {
      memo.primed = true;
      return;
    }
    if (!fresh.length) return;
    const top = fresh.reduce((a, b) => (b.reciprocal > a.reciprocal ? b : a));
    raise({ zx: top.zx, zy: top.zy, pair: rivalsOf(top.flows), more: fresh.length - 1 });
    play("duel");
    buzz([30, 50, 30]);
  }, [s.zones, s.match_id]);
  useEffect(() => {
    if (!alarm) return;
    const t = setTimeout(() => raise(null), 3600);
    return () => clearTimeout(t);
  }, [alarm]);
  const simName = modes.find((m) => m[0] === s.scenario)?.[1];
  const urgent = !!s.match_id && left > 0 && left <= 10;
  useEffect(() => {
    if (urgent) play("tick");
  }, [left]);
  useEffect(() => {
    const memo = seen.current;
    if (!over || !s.actions || memo.won || memo.match !== s.match_id) return;
    memo.won = true;
    if (!wins.length || wins.length === teams.length) return;
    celebrate(wins[0].color);
    play("win");
    buzz([40, 60, 40, 60, 80]);
    const t = setTimeout(() => celebrate(""), 2600);
    return () => clearTimeout(t);
  }, [over, s.actions]);
  const start = async (kind: string) => {
    if (busy) return;
    lock(true);
    try {
      if (kind === "stop") {
        await post("sim", { scenario: kind });
        toast("Simulation arrêtée.");
      } else {
        const next = await post("new", {
          duration: kind === "play" ? duration : Math.max(300, seconds + 30),
        });
        set(next);
        view("Fresque");
        show("");
        play("start");
        if (kind !== "play")
          await post("sim", { scenario: kind, rate, seconds, seed });
        const witness = kind === "duel" || kind === "conquest";
        go(witness ? 1 : 0);
        if (witness)
          toast(
            (kind === "duel" ? "Dessin et duel" : "Conquête et duel") +
              " démarrent au prochain pas de 5 secondes.",
          );
        if (kind === "play")
          toast("Cliquez sur la fresque pour placer un pixel.");
      }
    } catch (e) {
      toast(String(e));
    } finally {
      lock(false);
    }
  };
  async function place(x: number, y: number) {
    if (!online || !s.kafka) return toast("Connexion à Kafka en attente.");
    if (over) return show("play");
    play("place");
    buzz(8);
    try {
      await post("play", {
        x,
        y,
        team: teams[team].id,
        player_id: id.trim() || defaultId,
        match_id: s.match_id,
        event_id: uid(),
      });
    } catch (e) {
      toast(String(e));
    }
  }
  const stats = [
    ["Coups", <Count v={s.actions} />, MousePointer2],
    ["Joueurs", <Count v={s.players} />, Users],
    ["Coups / s", fmt(s.rate), Zap],
    ["Reprises", <Count v={s.captures} />, Swords],
  ] as const;
  const stopButton = (
    <button className="action alt wide" onClick={() => start("stop")}>
      <StopCircle />
      Arrêter la simulation
    </button>
  );
  const panel = (
    <section>
      <h3>
        <Gamepad2 />
        Votre équipe
      </h3>
      <div className="teamgrid">
        {teams.map((t, i) => (
          <button
            key={i}
            onClick={() => {
              localStorage.pwTeam = String(i);
              pick(i);
              spectate(false);
            }}
            className={"pick " + (team === i && !watch ? "chosen" : "")}
            style={{ background: t.light }}
          >
            <Sprite i={i} size={46} />
            {t.name}
            {team === i && !watch && <Check className="check" />}
          </button>
        ))}
      </div>
      <label className="pseudo">
        Pseudo
        <input
          aria-label="Pseudo"
          maxLength={16}
          value={id}
          onChange={(e) =>
            rename(e.target.value.replace(/[^a-zA-Z0-9À-ÿ ._-]/g, ""))
          }
          onBlur={() => {
            const v = id.trim() || defaultId;
            localStorage.pwPlayer = v;
            rename(v);
          }}
        />
      </label>
      <button className="row viewer spread" onClick={() => spectate(!watch)}>
        <span className="row">
          <Eye />
          Spectateur
        </span>
        <b className={"toggle " + (watch ? "yes" : "")} />
      </button>
      <button
        disabled={!online || busy}
        className="action dark wide"
        onClick={() => show("play")}
      >
        <Plus />
        Nouvelle manche
      </button>
    </section>
  );
  const simPanel = (
    <section className="tinted">
      <h3>
        <FlaskConical />
        Simulateur
      </h3>
      <p>
        {s.scenario
          ? simName +
            " en cours. Les actions traversent Kafka comme les coups humains."
          : "Lancez une bataille entre quatre équipes de joueurs virtuels."}
      </p>
      {s.scenario ? (
        stopButton
      ) : (
        <button
          className="action lime wide"
          disabled={!online || busy}
          onClick={() => show("battle")}
        >
          <Play />
          Lancer une bataille
        </button>
      )}
      <button className="link" onClick={() => go(2)}>
        Tous les scénarios <ArrowRight />
      </button>
    </section>
  );
  const maps = (
    <section className="mapsection">
      <div className="row toolbar">
        <div className="seg">
          {(["Fresque", "Activité", "Conflits", "Duels"] as const)
            .filter((m) => tab === 0 || m !== "Fresque")
            .map((m, i) => (
              <button
                key={m}
                className={
                  (tab === 1 && mode === "Fresque" ? i === 0 : mode === m)
                    ? "active"
                    : ""
                }
                onClick={() => view(m)}
              >
                {m === "Fresque" ? (
                  <Grid2X2 />
                ) : m === "Activité" ? (
                  <Activity />
                ) : m === "Conflits" ? (
                  <Flame />
                ) : (
                  <Siren />
                )}
                {m}
              </button>
            ))}
        </div>
        {tab === 0 && mode === "Fresque" ? (
          <button
            className={"layer " + (overlay ? "on" : "")}
            title="Superposer les alertes Spark : duels (C) et reprises à sens unique (B)"
            aria-pressed={overlay}
            onClick={() => layer(!overlay)}
          >
            <Siren />
            Alertes
          </button>
        ) : (
          <span className="mono">30 s / 5 s</span>
        )}
      </div>
      {mode === "Fresque" && tab === 0 ? (
        <Board
          board={s.board}
          team={team}
          preview={preview}
          onPlay={watch ? undefined : place}
          fx
          mine={watch ? undefined : teams[team].id}
          overlay={overlay && !preview ? s.zones : undefined}
          rules={rules}
        />
      ) : (
        <Heatmap
          s={s}
          mode={mode === "Fresque" ? "Activité" : mode}
          stale={stale}
        />
      )}
    </section>
  );
  const sparkText = !s.spark
    ? "Spark hors ligne ou en démarrage"
    : !s.window_end
      ? "En attente des premières mesures"
      : (lagging
          ? "Analyse en retard de " +
            fmt((s.pipeline?.analysis_delay_ms || 0) / 1000) +
            " s · "
          : "") +
        "Fenêtre du " +
        clock(s.window_end - 30000) +
        " au " +
        clock(s.window_end);
  return (
    <>
      <header>
        <div className="top row">
          <a className="brand row" href="#arena">
            <img src="/logo.svg" alt="" />
            PIXELWAR
          </a>
          <nav>
            {tabs.map((t, i) => {
              const Icon = icons[i];
              return (
                <a
                  className={i === tab ? "here" : ""}
                  key={i}
                  href={"#" + paths[i]}
                >
                  <Icon />
                  {t}
                </a>
              );
            })}
          </nav>
          <div className="right row">
            <span className={"pill " + (online && s.kafka ? "on" : "")}>
              <i />
              {online && s.kafka ? "En ligne" : "Connexion…"}
            </span>
            <button
              title={audible ? "Couper le son" : "Activer le son"}
              aria-pressed={audible}
              onClick={() => {
                sound.on = !audible;
                hear(!audible);
                if (!audible) play("start");
              }}
            >
              {audible ? <Volume2 /> : <VolumeX />}
            </button>
            <button title="Aide" onClick={() => show("help")}>
              <CircleHelp />
            </button>
          </div>
        </div>
      </header>
      <main>
        <div className="row title spread">
          <h1>
            {
              [
                "Arène",
                "Analyse en direct",
                "Simulateur",
                "Replays",
                "État du système",
              ][tab]
            }
          </h1>
          {tab !== 3 && (
            <div className="row round">
              <span className="mono">#{s.match_id.slice(0, 8) || "—"}</span>
              {s.scenario && <span className="pill on">{simName}</span>}
              <span className={"timer row" + (urgent ? " urgent" : "")}>
                <Timer />
                {over ? "Terminée" : time(left)}
              </span>
            </div>
          )}
        </div>
        {over && s.actions > 0 && tab === 0 && (
          <div className="banner row spread">
            <b>
              {wins.length > 1 ? "Égalité · " : "Victoire · "}
              {wins.map((t) => t.name).join(" & ")}
            </b>
            <button onClick={() => show("play")}>
              Rejouer <ArrowRight />
            </button>
          </div>
        )}
        {tab !== 3 && (
          <div className="stats">
            {stats.map(([k, v, I]) => (
              <div key={k} className="row">
                <I />
                <span>{k}</span>
                <strong>{v}</strong>
              </div>
            ))}
          </div>
        )}
        {tab === 0 && (
          <div className="columns">
            <aside>
              {panel}
              {simPanel}
            </aside>
            <div className="center">
              {maps}
              <div className="hint">
                {mode !== "Fresque"
                  ? sparkText
                  : watch
                    ? "Mode spectateur · Sélectionnez une équipe pour jouer."
                    : preview
                      ? "Décor de départ · Cliquez pour poser votre premier pixel."
                      : over
                        ? "Manche terminée · Consultez le replay ou relancez une partie."
                        : "Cliquez pour conquérir une case avec " +
                          teams[team].name +
                          "."}
              </div>
            </div>
            <aside>
              <Ranking board={s.board} />
              <Feed s={s} />
            </aside>
          </div>
        )}
        {tab === 1 && (
          <div className="columns">
            <aside>
              <section>
                <h3>
                  <Activity />
                  Fenêtre Spark
                </h3>
                <p>{sparkText}</p>
                <div className="num">{fmt(total)}</div>
                <p>coups sur la fenêtre affichée</p>
                <div className="num">{flagged.C}</div>
                <p>zones en duel selon la méthode C</p>
                <a
                  href={"/api/export.csv?match_id=" + s.match_id}
                  className="action alt wide"
                >
                  <Download />
                  Exporter le CSV
                </a>
              </section>
              <section>
                <h3>
                  <Radar />
                  Trois détecteurs
                </h3>
                {(["A", "B", "C"] as const).map((m) => (
                  <div
                    className={"row spread method " + (m === "C" ? "best" : "")}
                    key={m}
                  >
                    <div>
                      <b>
                        <span className={"badge " + m}>{m}</span>
                        {rules[m].name}
                      </b>
                      <div className="subt">{rules[m].text}</div>
                    </div>
                    <strong>{flagged[m]}</strong>
                  </div>
                ))}
                <p>
                  {flagged.B > flagged.C
                    ? flagged.B -
                      flagged.C +
                      " zone(s) signalée(s) par B sans échange réciproque : reprise à sens unique probable."
                    : flagged.C > flagged.B
                      ? flagged.C -
                        flagged.B +
                        " duel(s) sous le seuil de volume ou de taux de B."
                      : "Seuil C calibré sur le banc d’essai statistique, puis figé."}
                </p>
              </section>
            </aside>
            <div className="center">{maps}</div>
            <aside>
              <section>
                <h3>
                  <Swords />
                  Zones actives
                </h3>
                <div className="subt">Zone · coups · reprises · taux · réc.</div>
                {s.zones
                  .slice()
                  .sort(
                    (a, b) =>
                      (b.reciprocal || 0) - (a.reciprocal || 0) ||
                      b.captures - a.captures ||
                      b.actions - a.actions,
                  )
                  .slice(0, 6)
                  .map((z) => {
                    const v = verdict(z, rules);
                    return (
                      <div
                        className={
                          "row spread zone " +
                          (v.C ? "hot" : v.B ? "warm" : "")
                        }
                        key={z.zy * 10 + z.zx}
                      >
                        <b>
                          ({z.zx}, {z.zy})
                        </b>
                        <span>{z.actions}</span>
                        <span>{z.captures}</span>
                        <span>{pct(z.captures, z.actions)}</span>
                        <b>{z.reciprocal || 0}</b>
                      </div>
                    );
                  })}
                {!s.zones.length && (
                  <p>
                    Les zones occupées apparaîtront avec les premiers résultats
                    de Spark.
                  </p>
                )}
              </section>
              <Timeline s={s} />
              <section className="tinted">
                <h3>
                  <FlaskConical />
                  Expériences témoins
                </h3>
                <p>
                  À volume égal, un dessin, une conquête et un duel
                  produisent-ils les mêmes alertes ?
                </p>
                <div className="pair">
                  <button
                    className="action lime"
                    onClick={() => show("duel")}
                    disabled={!online || busy || !!s.scenario}
                  >
                    Dessin & duel <ArrowRight />
                  </button>
                  <button
                    className="action lime"
                    onClick={() => show("conquest")}
                    disabled={!online || busy || !!s.scenario}
                  >
                    Conquête & duel <ArrowRight />
                  </button>
                </div>
              </section>
            </aside>
          </div>
        )}
        {tab === 2 && (
          <div className="twocol">
            <section>
              <h3>
                <FlaskConical />
                Choisir un scénario
              </h3>
              {modes.map(([key, label, desc], i) => (
                <button
                  key={key}
                  className={"option " + (scenario === key ? "chosen" : "")}
                  onClick={() => sel(key)}
                >
                  <span className="row spread">
                    <b>
                      0{i + 1}　{label}
                    </b>
                    {scenario === key ? <Check /> : <ChevronRight />}
                  </span>
                  <span>{desc}</span>
                </button>
              ))}
            </section>
            <section>
              <h3>
                <Gauge />
                Paramètres
              </h3>
              {scenario === "duel" ? (
                <>
                  <p>
                    La première équipe dessine un rectangle dans la zone (2, 2).
                    Deux équipes se disputent la zone (7, 2). Les 160 coups sont
                    programmés sur environ 15 secondes.
                  </p>
                  <p>
                    Le premier passage remplit dix cases. Les sept passages
                    suivants devraient produire 70 reprises.
                  </p>
                </>
              ) : scenario === "conquest" ? (
                <>
                  <p>
                    En (2, 2), Azure occupe 40 cases puis Crimson les conquiert
                    une seule fois : 80 coups, 40 reprises, aucune dans l’autre
                    sens. En (7, 2), le duel témoin alterne huit passages.
                  </p>
                  <p>
                    Attendu : A et B signalent deux zones. C ne retient que le
                    duel, avec 30 reprises réciproques.
                  </p>
                </>
              ) : (
                <>
                  {(
                    [
                      ["Débit cible · coups/s", rate, setRate, 1, 1000],
                      ["Durée · secondes", seconds, setSeconds, 1, 300],
                      ["Graine aléatoire", seed, random, 1, 9999],
                    ] as const
                  ).map(([label, val, update, min, max]) => (
                    <label key={label}>
                      {label}
                      <input
                        type="number"
                        min={min}
                        max={max}
                        value={val || ""}
                        onChange={(e) =>
                          update(Math.min(max, Math.trunc(+e.target.value)))
                        }
                        onBlur={() => update(Math.max(min, val))}
                      />
                    </label>
                  ))}
                  <p>
                    Objectif de {fmt(rate * seconds)} coups avant contrôle. Le
                    débit réel dépend du traitement.
                  </p>
                </>
              )}
              {s.scenario ? (
                stopButton
              ) : (
                <button
                  className="action lime wide"
                  disabled={
                    !online || busy || rate < 1 || seconds < 1 || seed < 1
                  }
                  onClick={() => show(scenario)}
                >
                  <Play />
                  Démarrer le scénario
                </button>
              )}
            </section>
          </div>
        )}
        {tab === 3 && <Replay s={s} fail={toast} />}
        {tab === 4 && (
          <div className="twocol">
            <section>
              <h3>
                <Server />
                Services
              </h3>
              {(
                [
                  ["API & WebSocket", online],
                  ["Apache Kafka", online && s.kafka],
                  ["Spark Structured Streaming", online && s.spark],
                ] as const
              ).map(([t, ok]) => (
                <div className="row spread service" key={t}>
                  <b>{t}</b>
                  <span className={"pill " + (ok ? "on" : "")}>
                    <i />
                    {ok ? "Actif" : "En attente"}
                  </span>
                </div>
              ))}
              <p>{sparkText}</p>
              <h3>
                <Layers />
                Circuit des données
              </h3>
              <div className="flow">
                FastAPI → pixel.actions → Arbitre{" "}
                <small>retard {fmt(s.pipeline?.arbiter_lag ?? 0)}</small>
                <br />→ pixel.resolved → Spark{" "}
                <small>retard {fmt(s.pipeline?.spark_lag ?? 0)}</small>
                <br />→ PostgreSQL → API → navigateur
              </div>
            </section>
            <Health s={s} online={online} />
            <section>
              <h3>
                <Activity />
                Débit confirmé
              </h3>
              <div className="num">
                {fmt(s.rate)} <small>coups/s</small>
              </div>
              <div className="bars">
                {history.map((h, i) => (
                  <i
                    title={fmt(h) + " coups/s"}
                    key={i}
                    style={{
                      height: pctCss(2 + (98 * h) / Math.max(1, ...history)),
                    }}
                  />
                ))}
              </div>
              <p>
                Derniers échantillons reçus · maximum{" "}
                {fmt(Math.max(0, ...history))} coups/s
              </p>
            </section>
            <section>
              <h3>
                <Database />
                Dernier événement confirmé
              </h3>
              <pre>
                {s.recent[0]
                  ? JSON.stringify(s.recent[0], null, 2)
                  : "En attente du premier coup"}
              </pre>
            </section>
            <Feed s={s} />
          </div>
        )}
      </main>
      {modal && (
        <div className="veil" onClick={() => show("")}>
          <section
            className="modal"
            role="dialog"
            aria-modal
            onClick={(e) => e.stopPropagation()}
          >
            <button className="close" title="Fermer" onClick={() => show("")}>
              <X />
            </button>
            <h2>
              {modal === "help"
                ? "Comment jouer ?"
                : modal === "play"
                  ? "Nouvelle manche"
                  : modes.find((m) => m[0] === modal)?.[1]}
            </h2>
            {modal === "help" ? (
              <>
                <p>
                  Choisissez une équipe puis cliquez sur la fresque. Le décor de
                  départ disparaît au premier coup. Chaque case détenue rapporte
                  un point.
                </p>
                <p>
                  Une reprise retire un point à l’adversaire. L’équipe qui
                  contrôle le plus de cases à la fin gagne.
                </p>
                <p>
                  Ouvrez le simulateur pour provoquer une bataille ou comparez
                  le dessin et le duel dans l’onglet Analyse.
                </p>
                <button className="action dark wide" onClick={() => show("")}>
                  Compris
                </button>
              </>
            ) : (
              <>
                <p>
                  {modal === "play"
                    ? "Choisissez la durée du jeu."
                    : modes.find((m) => m[0] === modal)?.[2]}
                </p>
                {modal === "play" && (
                  <select
                    aria-label="Durée"
                    value={duration}
                    onChange={(e) => dur(+e.target.value)}
                  >
                    {[60, 180, 300, 600, 900].map((n) => (
                      <option key={n} value={n}>
                        {n / 60} min
                      </option>
                    ))}
                  </select>
                )}
                <p>
                  La nouvelle manche remplacera la manche en cours pour tous les
                  joueurs. Les coups déjà joués restent disponibles dans
                  Replays.
                </p>
                {s.scenario ? (
                  stopButton
                ) : (
                  <button
                    className="action lime wide"
                    disabled={busy || !online}
                    onClick={() => start(modal)}
                  >
                    <Sparkles />
                    Confirmer le lancement
                  </button>
                )}
              </>
            )}
          </section>
        </div>
      )}
      {msg && (
        <div className="toast" role="status" onClick={() => toast("")}>
          {msg}
        </div>
      )}
      {alarm && (
        <button
          className="alarm row"
          role="alert"
          onClick={() => {
            raise(null);
            go(1);
          }}
        >
          <Siren />
          <span>
            <b>Duel détecté · zone ({alarm.zx}, {alarm.zy})</b>
            <small>
              {alarm.pair
                ? teamOf(alarm.pair[0]).name +
                  " ⇄ " +
                  teamOf(alarm.pair[1]).name +
                  " · " +
                  alarm.pair[2] +
                  " reprises réciproques"
                : "Reprises réciproques"}
              {alarm.more > 0 ? " · +" + alarm.more + " autre(s)" : ""}
            </small>
          </span>
          {alarm.pair && (
            <span className="vs row">
              <i style={{ background: teamOf(alarm.pair[0]).color }} />
              VS
              <i style={{ background: teamOf(alarm.pair[1]).color }} />
            </span>
          )}
        </button>
      )}
      {party && (
        <div className="confetti" aria-hidden>
          {Array.from({ length: 48 }, (_, i) => (
            <i
              key={i}
              style={
                {
                  "--x": ((i * 37) % 100) + "vw",
                  "--d": (i % 7) * 0.06 + "s",
                  "--r": ((i * 53) % 360) + "deg",
                  background: i % 3 ? party : "#1c2326",
                } as React.CSSProperties
              }
            />
          ))}
        </div>
      )}
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
