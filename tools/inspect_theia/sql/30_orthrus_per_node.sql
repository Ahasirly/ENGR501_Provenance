-- Appended to the generated `WITH gt(...)` CTE: activity of each orthrus (attack, UUID) by period.
-- n_*: events touching the node as src or dst (a self-loop counts once). The attack windows are
-- the documented PIDSMaker windows; they say when the attack is documented, and the GT says which
-- entities are attributed to it. Neither says which of an entity's events are malicious.
, w(attack, w0, w1) AS (VALUES
    ('Firefox_Backdoor_Drakon_In_Memory', timestamptz '2018-04-10 14:30', timestamptz '2018-04-10 15:00'),
    ('Browser_Extension_Drakon_Dropper',  timestamptz '2018-04-12 12:40', timestamptz '2018-04-12 13:30')
), n AS (
    SELECT node_uuid, hash_id, 'subject' AS node_type, left(path, 80) AS attr1, left(cmd, 120) AS attr2
    FROM subject_node_table
    UNION ALL SELECT node_uuid, hash_id, 'file', left(path, 120), NULL FROM file_node_table
    UNION ALL SELECT node_uuid, hash_id, 'netflow', dst_addr || ':' || dst_port, src_addr || ':' || src_port
    FROM netflow_node_table
), g AS (
    SELECT gt.attack, gt.uuid, n.hash_id, n.node_type, n.attr1, n.attr2, w.w0::date AS wday,
           (extract(epoch FROM w.w0) * 1e9)::bigint AS w0, (extract(epoch FROM w.w1) * 1e9)::bigint AS w1
    FROM gt JOIN n ON n.node_uuid = gt.uuid JOIN w USING (attack)
    WHERE gt.version = 'orthrus'
), h AS (
    SELECT DISTINCT hash_id FROM g
), hits AS (
    SELECT h.hash_id, e._id, e.timestamp_rec AS ts FROM event_table e JOIN h ON h.hash_id = e.src_node
    UNION
    SELECT h.hash_id, e._id, e.timestamp_rec FROM event_table e JOIN h ON h.hash_id = e.dst_node
), hd AS (
    SELECT hash_id, ts, ts / 900000000000 AS b15, to_timestamp(ts / 1000000000)::date AS d FROM hits
)
SELECT g.attack, g.uuid, g.node_type, g.attr1, g.attr2,
       count(hd.ts) AS n_total,
       to_timestamp(min(hd.ts) / 1000000000) AS first_seen_et,
       to_timestamp(max(hd.ts) / 1000000000) AS last_seen_et,
       count(*) FILTER (WHERE d BETWEEN '2018-04-02' AND '2018-04-08') AS n_train,
       count(*) FILTER (WHERE d = '2018-04-09') AS n_val,
       count(*) FILTER (WHERE d = '2018-04-10') AS n_test_0410,
       count(*) FILTER (WHERE d = '2018-04-11') AS n_unused_0411,
       count(*) FILTER (WHERE d = '2018-04-12') AS n_test_0412,
       count(*) FILTER (WHERE d = '2018-04-13') AS n_test_0413,
       count(*) FILTER (WHERE ts < g.w0) AS n_before_win,
       count(*) FILTER (WHERE ts < g.w0 AND d = g.wday) AS n_attackday_before_win,
       count(*) FILTER (WHERE ts >= g.w0 - 900000000000 AND ts < g.w0) AS n_15min_before_win,
       count(*) FILTER (WHERE ts >= g.w0 AND ts < g.w1) AS n_in_win,
       count(*) FILTER (WHERE ts >= g.w1) AS n_after_win,
       count(DISTINCT b15) FILTER (WHERE d BETWEEN '2018-04-02' AND '2018-04-08') AS nwin15_train,
       count(DISTINCT b15) FILTER (WHERE d IN ('2018-04-10', '2018-04-12', '2018-04-13')) AS nwin15_test,
       count(DISTINCT b15) FILTER (WHERE ts >= g.w0 AND ts < g.w1) AS nwin15_in_win
FROM g LEFT JOIN hd USING (hash_id)
GROUP BY g.attack, g.uuid, g.node_type, g.attr1, g.attr2
ORDER BY g.attack, g.node_type, g.uuid;
