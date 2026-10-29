-- Shared SELECT-only prefix for 40/41 + 49. No test data or labels are read.
-- PIDSMaker calendar split, ET; actual training data exists only on April 3--5.
WITH bounds AS (
    SELECT (extract(epoch FROM timestamptz '2018-04-02 00:00 America/New_York') * 1e9)::bigint AS lo,
           (extract(epoch FROM timestamptz '2018-04-09 00:00 America/New_York') * 1e9)::bigint AS vs,
           (extract(epoch FROM timestamptz '2018-04-10 00:00 America/New_York') * 1e9)::bigint AS hi
), e AS (
    SELECT CASE WHEN timestamp_rec < vs THEN 'train' ELSE 'val' END AS split,
           timestamp_rec / 900000000000::bigint AS b,
           src_node, dst_node, operation, count(*) AS m
    FROM event_table CROSS JOIN bounds
    WHERE timestamp_rec >= lo AND timestamp_rec < hi
    GROUP BY 1, 2, 3, 4, 5
), nodes AS (
    SELECT hash_id, 'subject'::text AS kind, path::text AS path, cmd::text AS cmd,
           NULL::text AS remote_addr, NULL::text AS remote_port FROM subject_node_table
    UNION ALL
    SELECT hash_id, 'file', path::text, NULL, NULL, NULL FROM file_node_table
    UNION ALL
    SELECT hash_id, 'netflow', NULL, NULL, dst_addr::text, dst_port::text FROM netflow_node_table
), oriented AS (
    -- Endpoint incidences: a subject--subject event counts once for each endpoint.
    SELECT split, b, src_node AS h, dst_node AS neighbor, 'out'::text AS direction, operation, m FROM e
    UNION ALL
    SELECT split, b, dst_node, src_node, 'in', operation, m FROM e
)
