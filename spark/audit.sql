-- Contrôle indépendant des indicateurs Spark sur le journal de l'arbitre.
-- À lancer après le rattrapage des dernières actions. Chaque ligne de moves
-- appartient à six fenêtres dont les bornes sont des multiples de cinq secondes.
WITH expected AS (
    SELECT match_id, (ts / 5000 + k) * 5000 AS window_end, x / 10 AS zx, y / 10 AS zy,
           count(*) AS moves, sum((outcome = 'capture')::int) AS changes
    FROM moves
    CROSS JOIN generate_series(1, 6) AS k
    GROUP BY 1, 2, 3, 4
), comparisons AS (
    SELECT match_id, moves, changes, actions, captures
    FROM expected FULL JOIN zone_metrics USING (match_id, window_end, zx, zy)
)
SELECT match_id, count(*) AS zone_fenetres,
       sum(moves)::bigint / 6 AS coups_journal,
       sum(actions) / 6 AS coups_spark,
       sum(captures) / 6 AS reprises_spark,
       count(*) FILTER (WHERE actions IS DISTINCT FROM moves
                           OR captures IS DISTINCT FROM changes) AS ecarts
FROM comparisons
GROUP BY match_id
ORDER BY match_id;
