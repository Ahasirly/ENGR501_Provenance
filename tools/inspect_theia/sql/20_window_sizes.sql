-- Per-window event and node counts for one day. Vars: win_min, t0, t1 (ns).
WITH e AS (
    SELECT timestamp_rec / (:win_min::bigint * 60000000000) AS b, src_node, dst_node
    FROM event_table WHERE timestamp_rec >= :t0 AND timestamp_rec < :t1
)
SELECT :win_min AS win_min, b, to_timestamp(b * :win_min::bigint * 60) AS window_start_et,
       count(*) / 2 AS n_events, count(DISTINCT h) AS n_nodes
FROM (SELECT b, src_node AS h FROM e UNION ALL SELECT b, dst_node FROM e) x
GROUP BY b ORDER BY b;
