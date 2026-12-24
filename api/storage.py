"""Stockage transactionnel de la grille et du journal de coups."""
import time
import uuid
from pathlib import Path

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from game import resolve
from rules import RULES, decide, rivals

FIELDS = "seq, event_id, match_id, ts, player_id, team, x, y, previous_team, pixel_version, outcome"
# Un seul instantané SQL, même si la manche se poursuit pendant la consultation.
# Les totaux viennent du journal et de la grille. Seul le pic de réciprocité
# dépend des fenêtres Spark, qui se chevauchent et ne doivent pas être sommées.
SUMMARY = """
    WITH by_player AS (
        SELECT player_id, count(*) AS actions,
               count(*) FILTER (WHERE outcome = 'capture') AS captures
        FROM moves WHERE match_id = %(match)s
        GROUP BY player_id
    ), totals AS (
        SELECT count(*) AS players,
               coalesce(sum(actions), 0)::bigint AS actions,
               coalesce(sum(captures), 0)::bigint AS captures
        FROM by_player
    ), contested AS (
        SELECT x, y, count(*) AS captures
        FROM moves WHERE match_id = %(match)s AND outcome = 'capture'
        GROUP BY x, y ORDER BY captures DESC, y, x LIMIT 1
    ), peak AS (
        SELECT zx, zy, reciprocal, window_end
        FROM zone_metrics WHERE match_id = %(match)s AND reciprocal > 0
        ORDER BY reciprocal DESC, window_end, zy, zx LIMIT 1
    )
    SELECT h.match_id, h.started_at, h.ends_at, t.actions, t.captures, t.players,
           (SELECT count(*) FROM pixels WHERE match_id = %(match)s) AS occupied,
           (SELECT to_jsonb(p) FROM by_player p
            ORDER BY actions DESC, captures DESC, player_id LIMIT 1) AS top_player,
           (SELECT to_jsonb(c) FROM contested c) AS most_contested,
           (SELECT to_jsonb(z) FROM peak z) AS peak_zone
    FROM matches h CROSS JOIN totals t WHERE h.match_id = %(match)s
"""
# Épisodes d'alerte : fenêtres consécutives (pas de 5 s) où une règle est vraie.
# Technique « gaps and islands » : le rang retranché au numéro de pas reste
# constant tant que les fenêtres se suivent sans interruption.
ALERTS = """
    WITH m AS (
        SELECT window_end, zx, zy, actions, captures, reciprocal, flows,
               actions >= %(a)s AS a,
               actions >= %(ba)s AND captures >= %(br)s * actions AS b,
               reciprocal >= %(c)s AS c
        FROM zone_metrics WHERE match_id = %(match)s
    ), hits AS (
        SELECT m.*, v.method FROM m
        CROSS JOIN LATERAL (VALUES ('A', m.a), ('B', m.b), ('C', m.c)) AS v(method, hit)
        WHERE v.hit
    ), islands AS (
        SELECT hits.*, window_end / 5000 - row_number() OVER (
            PARTITION BY zx, zy, method ORDER BY window_end) AS island
        FROM hits
    ), peaks AS (
        -- Flux de la fenêtre la plus disputée de l'épisode (array_agg d'un
        -- tableau donnerait un tableau à deux dimensions).
        SELECT islands.*, first_value(flows) OVER (
            PARTITION BY method, zx, zy, island ORDER BY reciprocal DESC, window_end) AS peak
        FROM islands
    )
    SELECT method, zx, zy, min(window_end) AS first_end, max(window_end) AS last_end,
           count(*) AS windows, max(actions) AS actions, max(captures) AS captures,
           max(reciprocal) AS reciprocal, min(peak) AS flows
    FROM peaks GROUP BY method, zx, zy, island
    ORDER BY first_end DESC, method LIMIT %(limit)s
"""
# Délais mesurés par PostgreSQL et l'API, sur la même horloge de l'hôte Docker.
# ts : acceptation HTTP, applied_ms : arbitrage, sent_ms : accusé Kafka du résultat.
LATENCY = """
    SELECT count(*) AS moves, count(sent_ms) AS confirmed,
           percentile_cont(ARRAY[0.5, 0.95, 0.99])
               WITHIN GROUP (ORDER BY applied_ms - ts) AS arbiter,
           max(applied_ms - ts) AS arbiter_max,
           percentile_cont(ARRAY[0.5, 0.95, 0.99])
               WITHIN GROUP (ORDER BY sent_ms - ts) AS resolved,
           max(sent_ms - ts) AS resolved_max
    FROM (SELECT ts, applied_ms, sent_ms FROM moves
          WHERE match_id = %s AND seq <= COALESCE(%s::bigint, 9223372036854775807)
            AND applied_ms IS NOT NULL
          ORDER BY seq DESC LIMIT %s) AS recent
"""
# Prévisions confrontées à ce que Spark a mesuré ensuite. Une prévision n'est jugée
# qu'une fois ses quinze secondes écoulées. Une manche close trop tôt est exclue.
# Les deux modèles sont jugés par la même requête.
FORECAST_SCORE = """
    WITH judged AS (
        SELECT f.*, EXISTS (
            SELECT 1 FROM zone_metrics z
            WHERE z.match_id = f.match_id AND z.zx = f.zx AND z.zy = f.zy
              AND z.window_end > f.t AND z.window_end <= f.t + 15000 AND z.reciprocal >= %(c)s
        ) AS duel
        FROM {table} f JOIN matches h USING (match_id)
        WHERE match_id = %(match)s AND f.t + 15000 <= least(%(now)s, h.ends_at)
    ), onsets AS (
        SELECT zx, zy, min(window_end) AS onset FROM zone_metrics
        WHERE match_id = %(match)s AND reciprocal >= %(c)s AND window_end <= %(now)s
        GROUP BY zx, zy
    ), leads AS (
        -- Une zone en duel dès sa première fenêtre n'offre aucun instant pour anticiper.
        SELECT o.zx, o.zy, o.onset - min(f.t) FILTER (WHERE f.alert) AS lead
        FROM onsets o JOIN {table} f ON f.match_id = %(match)s AND f.zx = o.zx AND f.zy = o.zy
                                         AND f.t < o.onset AND f.t >= o.onset - 15000
        GROUP BY o.zx, o.zy, o.onset
    )
    SELECT (SELECT count(*) FROM judged) AS judged,
           (SELECT count(*) FROM judged WHERE alert AND duel) AS tp,
           (SELECT count(*) FROM judged WHERE alert AND NOT duel) AS fp,
           (SELECT count(*) FROM judged WHERE NOT alert AND duel) AS fn,
           (SELECT count(*) FROM leads) AS onsets,
           (SELECT count(lead) FROM leads) AS anticipated,
           (SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY lead) FROM leads) AS lead_ms
"""
INSERT_MOVES = """
    INSERT INTO moves(event_id, match_id, ts, player_id, team, x, y, previous_team, pixel_version, outcome)
    SELECT * FROM jsonb_to_recordset(%s)
        AS e(event_id text, match_id text, ts bigint, player_id text, team text,
             x int, y int, previous_team text, pixel_version int, outcome text)
"""
UPDATE_PIXELS = """
    INSERT INTO pixels(match_id, pos, team, pixel_version)
    SELECT %s, pos, team, pixel_version FROM jsonb_to_recordset(%s)
        AS p(pos int, team text, pixel_version int)
    ON CONFLICT (match_id, pos) DO UPDATE
        SET (team, pixel_version) = (excluded.team, excluded.pixel_version)
"""


def now_ms():
    return time.time_ns() // 1_000_000


class Store:
    def __init__(self, url):
        self.pool = AsyncConnectionPool(
            url, min_size=2, max_size=8, open=False, kwargs={"row_factory": dict_row}
        )

    async def query(self, sql, params=()):
        async with self.pool.connection() as con:
            cursor = await con.execute(sql, params)
            return await cursor.fetchall()

    async def start(self):
        await self.pool.open(wait=True)
        async with self.pool.connection() as con:
            await con.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf8"))
        rows = await self.query(
            """SELECT match_id, started_at, ends_at, challenge_team, challenge_interrupted
               FROM matches ORDER BY id DESC LIMIT 1"""
        )
        return rows[0] if rows else await self.new_match(300)

    async def new_match(self, duration, challenge_team=None):
        start = now_ms()
        key = uuid.uuid4().hex[:12]
        async with self.pool.connection() as con:
            await con.execute("UPDATE matches SET ends_at=%s WHERE ends_at>%s", (start, start))
            cursor = await con.execute(
                """INSERT INTO matches(match_id, started_at, ends_at, challenge_team) VALUES (%s,%s,%s,%s)
                   RETURNING match_id, started_at, ends_at, challenge_team, challenge_interrupted""",
                (key, start, start + duration * 1000, challenge_team),
            )
            return await cursor.fetchone()

    async def interrupt_challenge(self, match_id):
        async with self.pool.connection() as con:
            await con.execute("UPDATE matches SET challenge_interrupted=true WHERE match_id=%s", (match_id,))

    async def apply(self, match_id, actions):
        """Un seul arbitre écrit les cases. Les rejeux Kafka sont sans effet."""
        async with self.pool.connection() as con:
            keys = [a["event_id"] for a in actions]
            cursor = await con.execute(
                "SELECT event_id FROM moves WHERE match_id=%s AND event_id=ANY(%s)", (match_id, keys)
            )
            seen = {row["event_id"] for row in await cursor.fetchall()}
            positions = [a["y"] * 100 + a["x"] for a in actions]
            cursor = await con.execute(
                "SELECT * FROM pixels WHERE match_id=%s AND pos=ANY(%s) FOR UPDATE", (match_id, positions)
            )
            pixels = {row["pos"]: row for row in await cursor.fetchall()}
            results, changes = [], {}
            for pos, action in zip(positions, actions):
                if action["event_id"] in seen:
                    continue
                seen.add(action["event_id"])
                old = pixels.get(pos, {})
                result = resolve(action, old.get("team"), old.get("pixel_version", 0))
                # Deux coups d'un même lot sur la même case doivent se voir.
                pixels[pos] = changes[pos] = {
                    "pos": pos, "team": result["team"], "pixel_version": result["pixel_version"]
                }
                results.append(result)
            if results:
                await con.execute(INSERT_MOVES, (Jsonb(results),))
                await con.execute(UPDATE_PIXELS, (match_id, Jsonb(list(changes.values()))))
        return len(results)

    async def pending(self):
        return await self.query(f"SELECT {FIELDS} FROM moves WHERE NOT sent ORDER BY seq LIMIT 500")

    async def sent(self, ids):
        async with self.pool.connection() as con:
            # Un nouvel accusé du même lot ne doit pas déplacer la première confirmation.
            await con.execute("UPDATE moves SET sent=true, sent_ms=%s WHERE seq=ANY(%s) AND NOT sent",
                              (now_ms(), ids))

    async def history(self):
        return await self.query("""
            SELECT h.match_id, h.started_at, h.ends_at, h.challenge_team, h.challenge_interrupted,
                   (SELECT COUNT(*) FROM moves m WHERE m.match_id=h.match_id) AS actions
            FROM matches h ORDER BY h.id DESC LIMIT 50
        """)

    async def summary(self, match_id):
        """Bilan consulté à la demande dans Replays, jamais sur le flux WebSocket."""
        rows = await self.query(SUMMARY, {"match": match_id})
        return rows[0] if rows else None

    async def events(self, match_id, after=0):
        return await self.query(
            f"SELECT {FIELDS} FROM moves WHERE match_id=%s AND seq>%s ORDER BY seq", (match_id, after)
        )

    async def batches(self, match_id, after=0):
        """Lire un instantané ordonné sans charger toute la partie en mémoire."""
        async with self.pool.connection() as con:
            async with con.cursor(name="event_batches") as cursor:
                await cursor.execute(
                    f"SELECT {FIELDS} FROM moves WHERE match_id=%s AND seq>%s ORDER BY seq",
                    (match_id, after),
                )
                while batch := await cursor.fetchmany(2000):
                    yield batch

    async def spark_status(self):
        rows = await self.query("SELECT heartbeat_ms, details FROM spark_status WHERE id=1")
        return rows[0] if rows else {}

    async def zones(self, match_id, last_ms, now):
        # Figer la première fenêtre échue incluant le dernier coup s'il n'y a plus
        # d'activité. Pour la toute première fenêtre, accepter un aperçu partiel.
        desired_end = min((now // 5000) * 5000, (last_ms // 5000 + 1) * 5000)
        rows = await self.query("""
            SELECT window_end, zx, zy, actions, captures, reciprocal, flows, updated_ms
            FROM zone_metrics
            WHERE match_id=%(match)s AND window_end = COALESCE(
                (SELECT max(window_end) FROM zone_metrics
                 WHERE match_id=%(match)s AND window_end <= %(end)s),
                (SELECT min(window_end) FROM zone_metrics WHERE match_id=%(match)s)
            ) ORDER BY zx, zy
        """, {"match": match_id, "end": desired_end})
        return rows

    async def metrics(self, match_id):
        rows = await self.query("""
            SELECT match_id, window_end, zx, zy, actions, captures, reciprocal, flows,
                   round(100.0 * captures / NULLIF(actions, 0), 2) AS conflict_pct, updated_ms
            FROM zone_metrics WHERE match_id=%s ORDER BY window_end, zx, zy
        """, (match_id,))
        for row in rows:
            hit = decide(row["actions"], row["captures"], row["reciprocal"])
            pair = rivals(row.pop("flows"))
            row.update(volume_alert=hit["A"], conflict_alert=hit["B"], duel_alert=hit["C"],
                       rivals="-".join(pair["teams"]) if pair else "")
        return rows

    async def alerts(self, match_id, limit=60):
        a, b, c = RULES["A"], RULES["B"], RULES["C"]
        rows = await self.query(ALERTS, {
            "match": match_id, "a": a["min_actions"], "ba": b["min_actions"],
            "br": b["min_rate"], "c": c["min_reciprocal"], "limit": limit,
        })
        for row in rows:
            row["rivals"] = rivals(row.pop("flows"))
        return rows

    async def federation(self, match_id):
        """État de l'apprentissage fédéré et prévisions de la manche, en lecture seule."""
        now = now_ms()
        model = await self.query("SELECT round, version, threshold, updated_ms FROM fl_model WHERE id = 1")
        nodes = await self.query("SELECT * FROM fl_nodes ORDER BY node")
        rounds = await self.query("SELECT * FROM (SELECT * FROM fl_rounds ORDER BY round DESC LIMIT 60) r ORDER BY round")
        totals = await self.query("SELECT count(*) AS rounds, coalesce(sum(bytes), 0)::bigint AS bytes FROM fl_rounds")
        forecasts, score = await self.forecasts("fl_forecasts", match_id, now)
        spark = await self.query("SELECT heartbeat_ms, modele, seuil, delai_ms, coups FROM ml_status WHERE id = 1")
        ml_forecasts, ml_score = await self.forecasts("ml_forecasts", match_id, now)
        for node in nodes:
            node["alive"] = now - node["seen_ms"] < 45_000
        return {"now": now, "model": model[0] if model else None, "nodes": nodes, "rounds": rounds,
                "totals": totals[0], "forecasts": forecasts, "score": score,
                "mllib": {**(spark[0] if spark else {}), "alive": bool(spark) and now - spark[0]["heartbeat_ms"] < 30_000,
                          "forecasts": ml_forecasts, "score": ml_score}}

    async def forecasts(self, table, match_id, now):
        """Dernière carte de prévisions d'un modèle et son score sur la manche."""
        assert table in ("fl_forecasts", "ml_forecasts")
        latest = await self.query(f"""
            SELECT t, zx, zy, p, alert FROM {table}
            WHERE match_id = %(match)s AND t = (SELECT max(t) FROM {table} WHERE match_id = %(match)s)
            ORDER BY p DESC
        """, {"match": match_id})
        score = await self.query(FORECAST_SCORE.format(table=table), {
            "match": match_id, "now": now, "c": RULES["C"]["min_reciprocal"]})
        return latest, score[0]

    async def latency_sample(self, match_id, recent, through=None):
        """Associer les percentiles à la séquence effectivement visible sur la grille."""
        row = (await self.query(LATENCY, (match_id, through, recent)))[0]
        complete = row.pop("confirmed") == row["moves"]
        for stage in ("arbiter", "resolved"):
            values = row.pop(stage) or [None] * 3
            for p, value in zip((50, 95, 99), values):
                row[f"{stage}_p{p}"] = round(value, 1) if value is not None else None
        return row, complete

    async def latency(self, match_id, recent=None):
        row, _ = await self.latency_sample(match_id, recent or None)
        return row
