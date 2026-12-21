-- Contrôle indépendant des indicateurs Spark sur le journal de l'arbitre.
-- À lancer après le rattrapage des dernières actions. Chaque ligne de moves
-- appartient à six fenêtres dont les bornes sont des multiples de cinq secondes.
-- La méthode C est recalculée ici à partir des flux orientés de reprises.
WITH expanded AS (
    SELECT match_id, (ts / 5000 + k) * 5000 AS window_end, x / 10 AS zx, y / 10 AS zy,
           team, previous_team, outcome
    FROM moves
    CROSS JOIN generate_series(1, 6) AS k
), expected AS (
    SELECT match_id, window_end, zx, zy,
           count(*) AS moves, sum((outcome = 'capture')::int) AS changes
    FROM expanded
    GROUP BY 1, 2, 3, 4
), flows AS (
    SELECT match_id, window_end, zx, zy, team, previous_team, count(*) AS n
    FROM expanded WHERE outcome = 'capture'
    GROUP BY 1, 2, 3, 4, 5, 6
), mutual AS (
    -- Chaque paire apparaît dans les deux sens : diviser la somme par deux.
    SELECT a.match_id, a.window_end, a.zx, a.zy, sum(least(a.n, b.n)) / 2 AS mutual
    FROM flows a
    JOIN flows b ON a.match_id = b.match_id AND a.window_end = b.window_end
                AND a.zx = b.zx AND a.zy = b.zy
                AND a.team = b.previous_team AND a.previous_team = b.team
    GROUP BY 1, 2, 3, 4
), comparisons AS (
    SELECT match_id, moves, changes, COALESCE(mutual, 0) AS mutual, actions, captures, reciprocal
    FROM expected
    LEFT JOIN mutual USING (match_id, window_end, zx, zy)
    FULL JOIN zone_metrics USING (match_id, window_end, zx, zy)
)
SELECT match_id, count(*) AS zone_fenetres,
       sum(moves)::bigint / 6 AS coups_journal,
       sum(actions) / 6 AS coups_spark,
       sum(captures) / 6 AS reprises_spark,
       sum(reciprocal) AS reciproques_spark,
       count(*) FILTER (WHERE actions IS DISTINCT FROM moves
                           OR captures IS DISTINCT FROM changes
                           OR reciprocal IS DISTINCT FROM mutual) AS ecarts
FROM comparisons
GROUP BY match_id
ORDER BY match_id;
