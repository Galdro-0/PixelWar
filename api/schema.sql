-- Temps en millisecondes UTC. Une manche est isolée de toutes les autres.
CREATE TABLE IF NOT EXISTS matches (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    match_id text NOT NULL UNIQUE,
    started_at bigint NOT NULL,
    ends_at bigint NOT NULL
);
CREATE TABLE IF NOT EXISTS moves (
    seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event_id text NOT NULL,
    match_id text REFERENCES matches(match_id),
    ts bigint NOT NULL,
    player_id text NOT NULL,
    team text NOT NULL,
    x integer NOT NULL CHECK (x BETWEEN 0 AND 99),
    y integer NOT NULL CHECK (y BETWEEN 0 AND 99),
    previous_team text,
    pixel_version integer NOT NULL,
    outcome text NOT NULL,
    sent boolean NOT NULL DEFAULT false,
    UNIQUE (match_id, event_id)
);
CREATE INDEX IF NOT EXISTS replay_order ON moves(match_id, seq);
CREATE INDEX IF NOT EXISTS pending_queue ON moves(seq) WHERE NOT sent;
CREATE TABLE IF NOT EXISTS pixels (
    match_id text REFERENCES matches(match_id),
    pos integer CHECK (pos BETWEEN 0 AND 9999),
    team text NOT NULL,
    pixel_version integer NOT NULL,
    PRIMARY KEY (match_id, pos)
);
CREATE TABLE IF NOT EXISTS zone_metrics (
    match_id text, window_end bigint, zx int, zy int,
    actions int, captures int, updated_ms bigint,
    PRIMARY KEY (match_id, window_end, zx, zy)
);
CREATE TABLE IF NOT EXISTS spark_status (
    id int PRIMARY KEY, heartbeat_ms bigint, details text
);
