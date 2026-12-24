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

-- Version 2. Migrations idempotentes : une base de la version 1 est conservée.
-- Horloges de l'arbitrage et de la publication pour mesurer les latences.
-- Les anciennes lignes gardent NULL et sont exclues des percentiles.
ALTER TABLE moves ADD COLUMN IF NOT EXISTS applied_ms bigint;
ALTER TABLE moves ADD COLUMN IF NOT EXISTS sent_ms bigint;
ALTER TABLE moves ALTER COLUMN applied_ms
    SET DEFAULT (extract(epoch FROM clock_timestamp()) * 1000)::bigint;
-- Méthode C : reprises dans chaque sens, par paire d'équipes.
-- flows contient douze compteurs dans l'ordre de rules.FLOWS.
ALTER TABLE zone_metrics ADD COLUMN IF NOT EXISTS reciprocal int NOT NULL DEFAULT 0;
ALTER TABLE zone_metrics ADD COLUMN IF NOT EXISTS flows int[];

-- Une équipe d'indice 0 à 3 identifie le défi. NULL désigne une manche libre.
ALTER TABLE matches ADD COLUMN IF NOT EXISTS challenge_team smallint
    CHECK (challenge_team BETWEEN 0 AND 3);
ALTER TABLE matches ADD COLUMN IF NOT EXISTS challenge_interrupted boolean NOT NULL DEFAULT false;

-- Version 3, apprentissage fédéré. Seul l'agrégateur écrit dans ces tables :
-- les nœuds n'ont pas d'accès à PostgreSQL et n'envoient que des poids et des comptes.
CREATE TABLE IF NOT EXISTS fl_model (
    id int PRIMARY KEY, round bigint NOT NULL, version int NOT NULL, threshold real NOT NULL,
    served text NOT NULL, candidate text NOT NULL, updated_ms bigint NOT NULL
);
CREATE TABLE IF NOT EXISTS fl_nodes (
    node int PRIMARY KEY, seen_ms bigint NOT NULL, round bigint, events bigint,
    samples int, positives int, holdout int, trained boolean
);
CREATE TABLE IF NOT EXISTS fl_rounds (
    round bigint PRIMARY KEY, at_ms bigint NOT NULL, participants int, examples int, holdout int,
    loss_served double precision, loss_candidate double precision, promoted boolean,
    version int, threshold real, bytes int
);
-- Probabilité, à la fin de fenêtre t, que la méthode C se déclenche dans les 15 s.
CREATE TABLE IF NOT EXISTS fl_forecasts (
    match_id text, t bigint, zx int, zy int, p real, alert boolean, version int,
    PRIMARY KEY (match_id, t, zx, zy)
);
-- Même question, posée au modèle Spark MLlib (bigdata/prevision.py).
CREATE TABLE IF NOT EXISTS ml_forecasts (
    match_id text, t bigint, zx int, zy int, p real, alert boolean, version int,
    PRIMARY KEY (match_id, t, zx, zy)
);
CREATE TABLE IF NOT EXISTS ml_status (
    id int PRIMARY KEY, heartbeat_ms bigint, modele text, seuil real, delai_ms int, coups int
);
