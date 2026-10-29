-- How much of each node's daily activity one window captures. Vars: win_min, t0, t1 (ns).
-- n_windows: windows a node appears in; max_share: share of its daily events in its busiest window.
WITH e AS (
    SELECT timestamp_rec / (:win_min::bigint * 60000000000) AS b, src_node, dst_node
    FROM event_table WHERE timestamp_rec >= :t0 AND timestamp_rec < :t1
), deg AS (
    SELECT h, b, count(*) AS d
    FROM (SELECT src_node AS h, b FROM e UNION ALL SELECT dst_node, b FROM e) x
    GROUP BY h, b
), per_node AS (
    SELECT h, count(*) AS n_windows, max(d)::float / sum(d) AS max_share FROM deg GROUP BY h
)
SELECT :win_min AS win_min, count(*) AS n_nodes,
       percentile_cont(ARRAY[0.1, 0.25, 0.5, 0.75, 0.9]) WITHIN GROUP (ORDER BY n_windows) AS n_windows_p10_25_50_75_90,
       percentile_cont(ARRAY[0.1, 0.25, 0.5, 0.75, 0.9]) WITHIN GROUP (ORDER BY max_share) AS max_share_p10_25_50_75_90
FROM per_node;
