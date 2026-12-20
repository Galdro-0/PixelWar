"""Stockage transactionnel de la grille et du journal de coups."""
import time
import uuid
from pathlib import Path

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from game import resolve

FIELDS = "seq, event_id, match_id, ts, player_id, team, x, y, previous_team, pixel_version, outcome"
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
        rows = await self.query("SELECT match_id, started_at, ends_at FROM matches ORDER BY id DESC LIMIT 1")
        return rows[0] if rows else await self.new_match(300)

    async def new_match(self, duration):
        start = now_ms()
        key = uuid.uuid4().hex[:12]
        async with self.pool.connection() as con:
            await con.execute("UPDATE matches SET ends_at=%s WHERE ends_at>%s", (start, start))
            await con.execute(
                "INSERT INTO matches(match_id, started_at, ends_at) VALUES (%s,%s,%s)",
                (key, start, start + duration * 1000),
            )
        return {"match_id": key, "started_at": start, "ends_at": start + duration * 1000}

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
            await con.execute("UPDATE moves SET sent=true WHERE seq=ANY(%s)", (ids,))

    async def history(self):
        return await self.query("""
            SELECT h.match_id, h.started_at, h.ends_at,
                   (SELECT COUNT(*) FROM moves m WHERE m.match_id=h.match_id) AS actions
            FROM matches h ORDER BY h.id DESC LIMIT 50
        """)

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
            SELECT window_end, zx, zy, actions, captures, updated_ms FROM zone_metrics
            WHERE match_id=%s AND window_end = (
                SELECT COALESCE(
                    MAX(window_end) FILTER (WHERE window_end <= %s),
                    MIN(window_end)
                ) FROM zone_metrics WHERE match_id=%s
            ) ORDER BY zx, zy
        """, (match_id, desired_end, match_id))
        return rows

    async def metrics(self, match_id):
        return await self.query("""
            SELECT match_id, window_end, zx, zy, actions, captures,
                   round(100.0 * captures / NULLIF(actions, 0), 2) AS conflict_pct,
                   actions >= 40 AS volume_alert,
                   actions >= 40 AND 2 * captures >= actions AS conflict_alert, updated_ms
            FROM zone_metrics WHERE match_id=%s ORDER BY window_end, zx, zy
        """, (match_id,))
