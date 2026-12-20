import React, { useEffect, useRef, useState } from "react";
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
} from "lucide-react";
import "@fontsource/space-grotesk/latin-500.css";
import "@fontsource/space-grotesk/latin-700.css";
import "@fontsource/ibm-plex-mono/latin-500.css";
import "@fontsource/jersey-10/latin-400.css";
import { teams, Sprite } from "./art";
import {
  Board,
  Heatmap,
  clock,
  fmt,
  isHot,
  pct,
  score,
  State,
  Event,
} from "./board";
import "./style.css";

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
function Ranking({ board }: { board: string }) {
  const n = score(board);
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
      {teams
        .map((_, i) => i)
        .sort((a, b) => n[b + 1] - n[a + 1])
        .map((i) => (
          <div key={i} className="rank row">
            <Sprite i={i} />
            <b>{teams[i].name}</b>
            <span className="mono">{fmt(n[i + 1])}</span>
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
    [mode, view] = useState<"Fresque" | "Activité" | "Conflits">("Fresque");
  const [id, rename] = useState(defaultId);
  const [duration, dur] = useState(300),
    [scenario, sel] = useState("battle"),
    [rate, setRate] = useState(250),
    [seconds, setSeconds] = useState(40),
    [seed, random] = useState(42),
    [busy, lock] = useState(false),
    [watch, spectate] = useState(false);
  const [history, record] = useState<number[]>([]);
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
  const hot = s.zones.filter(isHot),
    total = s.zones.reduce((a, z) => a + z.actions, 0);
  const simName = modes.find((m) => m[0] === s.scenario)?.[1];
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
        if (kind !== "play")
          await post("sim", { scenario: kind, rate, seconds, seed });
        go(kind === "duel" ? 1 : 0);
        if (kind === "duel")
          toast("Dessin et duel démarrent au prochain pas de 5 secondes.");
        if (kind === "play")
          toast("Cliquez sur la fresque pour placer un pixel.");
      }
    } catch (e) {
      toast(String(e));
    } finally {
      lock(false);
    }
  };
  async function play(x: number, y: number) {
    if (!online || !s.kafka) return toast("Connexion à Kafka en attente.");
    if (over) return show("play");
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
    ["Coups", fmt(s.actions), MousePointer2],
    ["Joueurs", fmt(s.players), Users],
    ["Coups / s", fmt(s.rate), Zap],
    ["Reprises", fmt(s.captures), Swords],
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
          {(["Fresque", "Activité", "Conflits"] as const)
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
                ) : (
                  <Flame />
                )}
                {m}
              </button>
            ))}
        </div>
        <span className="mono">
          {tab === 0 && mode === "Fresque" ? "100 × 100" : "30 s / 5 s"}
        </span>
      </div>
      {mode === "Fresque" && tab === 0 ? (
        <Board
          board={s.board}
          team={team}
          preview={preview}
          onPlay={watch ? undefined : play}
        />
      ) : (
        <Heatmap s={s} mode={mode === "Conflits" ? "Conflits" : "Activité"} />
      )}
    </section>
  );
  const sparkText = !s.spark
    ? "Spark hors ligne ou en démarrage"
    : !s.window_end
      ? "En attente des premières mesures"
      : "Fenêtre du " +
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
              <span className="timer row">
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
                <div className="num">{hot.length}</div>
                <p>zones de conflit</p>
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
                  <Flame />
                  Règle de conflit
                </h3>
                <p>
                  Au moins 40 coups dans une zone et 50 % de reprises sur une
                  fenêtre de 30 secondes.
                </p>
                <div className="row spread zone">
                  <span>A · Volume seul</span>
                  <b>{s.zones.filter((z) => z.actions >= 40).length} zone(s)</b>
                </div>
                <div className="row spread zone">
                  <span>B · Avec reprises</span>
                  <b>{hot.length} zone(s)</b>
                </div>
                <p>
                  La dernière fenêtre reste visible en l’absence de nouveaux
                  coups.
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
                <div className="subt">Zone · coups · reprises · taux</div>
                {s.zones
                  .slice()
                  .sort(
                    (a, b) => b.captures - a.captures || b.actions - a.actions,
                  )
                  .slice(0, 8)
                  .map((z) => (
                    <div
                      className={"row spread zone " + (isHot(z) ? "hot" : "")}
                      key={z.zy * 10 + z.zx}
                    >
                      <b>
                        ({z.zx}, {z.zy})
                      </b>
                      <span>{z.actions}</span>
                      <span>{z.captures}</span>
                      <b>{pct(z.captures, z.actions)}</b>
                    </div>
                  ))}
                {!s.zones.length && (
                  <p>
                    Les zones occupées apparaîtront avec les premiers résultats
                    de Spark.
                  </p>
                )}
              </section>
              <section className="tinted">
                <h3>
                  <FlaskConical />
                  Expérience
                </h3>
                <p>
                  À volume égal, un dessin et un duel produisent-ils les mêmes
                  alertes ?
                </p>
                <button
                  className="action lime wide"
                  onClick={() => show("duel")}
                  disabled={!online || busy || !!s.scenario}
                >
                  Dessin & duel <ArrowRight />
                </button>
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
                FastAPI → pixel.actions → Arbitre
                <br />→ pixel.resolved → Spark → PostgreSQL
              </div>
            </section>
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
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
