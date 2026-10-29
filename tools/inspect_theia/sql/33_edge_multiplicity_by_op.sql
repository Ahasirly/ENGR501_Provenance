-- Repeated edges by operation for one day. Vars: win_min, t0, t1 (ns).
-- m: events per (window, src, dst, operation).
WITH t AS (
    SELECT timestamp_rec / (:win_min::bigint * 60000000000) AS b, src_node, dst_node, operation, count(*) AS m
    FROM event_table WHERE timestamp_rec >= :t0 AND timestamp_rec < :t1
    GROUP BY 1, 2, 3, 4
)
SELECT :win_min AS win_min, operation, sum(m) AS n_events, count(*) AS n_triples,
       round(sum(m)::numeric / count(*), 2) AS mean_mult, max(m) AS max_mult,
       percentile_cont(ARRAY[0.5, 0.9, 0.99]) WITHIN GROUP (ORDER BY m) AS mult_p50_90_99
FROM t GROUP BY operation ORDER BY n_events DESC;
