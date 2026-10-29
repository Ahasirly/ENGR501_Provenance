-- Appended to the generated `WITH gt(...)` CTE: events touching GT nodes per 15-min bucket.
-- bucket15 = floor(timestamp_rec / 15 min); containment for any window >= 15 min is derived offline.
, n AS (
    SELECT node_uuid, hash_id FROM subject_node_table
    UNION ALL SELECT node_uuid, hash_id FROM file_node_table
    UNION ALL SELECT node_uuid, hash_id FROM netflow_node_table
), g AS (
    SELECT DISTINCT gt.version, gt.attack, n.hash_id FROM gt JOIN n ON n.node_uuid = gt.uuid
), hits AS (
    SELECT g.version, g.attack, e._id, e.timestamp_rec FROM event_table e JOIN g ON g.hash_id = e.src_node
    UNION
    SELECT g.version, g.attack, e._id, e.timestamp_rec FROM event_table e JOIN g ON g.hash_id = e.dst_node
)
SELECT version, attack, timestamp_rec / 900000000000 AS bucket15,
       to_timestamp((timestamp_rec / 900000000000) * 900) AS bucket_start_et,
       count(*) AS n_events
FROM hits GROUP BY 1, 2, 3, 4 ORDER BY 1, 2, 3;
