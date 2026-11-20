SET default_transaction_read_only=on; SET statement_timeout='40min'; SET work_mem='128MB';
COPY (WITH n AS (
 SELECT hash_id, node_uuid::text, 'subject'::text AS node_type, path::text, cmd::text,
        NULL::text AS src_addr, NULL::text AS src_port, NULL::text AS dst_addr, NULL::text AS dst_port
 FROM subject_node_table
 UNION ALL SELECT hash_id, node_uuid::text, 'file', path::text, NULL, NULL, NULL, NULL, NULL FROM file_node_table
 UNION ALL SELECT hash_id, node_uuid::text, 'netflow', NULL, NULL, src_addr::text, src_port::text, dst_addr::text, dst_port::text FROM netflow_node_table
), e AS (
 SELECT timestamp_rec / 900000000000::bigint AS window_id, src_node, dst_node, operation,
        min(timestamp_rec) AS timestamp, count(*) AS count
 FROM event_table WHERE timestamp_rec >= 1523332800000000000 AND timestamp_rec < 1523419200000000000
 GROUP BY 1, src_node, dst_node, operation
)
SELECT e.window_id, s.node_uuid AS src_uuid, d.node_uuid AS dst_uuid, operation AS event_type, timestamp, count
FROM e JOIN n s ON s.hash_id=e.src_node JOIN n d ON d.hash_id=e.dst_node
ORDER BY e.window_id, s.node_uuid, d.node_uuid, operation
) TO STDOUT WITH (FORMAT CSV, HEADER TRUE);
