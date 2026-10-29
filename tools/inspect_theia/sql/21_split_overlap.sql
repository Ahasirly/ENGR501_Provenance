-- Nodes shared across PIDSMaker's date splits (leakage check). Unknown dates -> 'other'.
WITH e AS (
    SELECT CASE
             WHEN to_timestamp(timestamp_rec / 1e9)::date BETWEEN '2018-04-02' AND '2018-04-08' THEN 'train'
             WHEN to_timestamp(timestamp_rec / 1e9)::date = '2018-04-09' THEN 'val'
             WHEN to_timestamp(timestamp_rec / 1e9)::date IN ('2018-04-10', '2018-04-12', '2018-04-13') THEN 'test'
             WHEN to_timestamp(timestamp_rec / 1e9)::date = '2018-04-11' THEN 'unused'
             ELSE 'other' END AS s,
           src_node, dst_node
    FROM event_table
), nodes AS (
    SELECT DISTINCT s, h FROM (SELECT s, src_node AS h FROM e UNION ALL SELECT s, dst_node FROM e) x
)
SELECT combo, count(*) AS n_nodes
FROM (SELECT h, string_agg(s, '+' ORDER BY s) AS combo FROM nodes GROUP BY h) y
GROUP BY combo ORDER BY n_nodes DESC;
