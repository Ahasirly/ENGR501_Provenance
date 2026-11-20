SET default_transaction_read_only=on; SET statement_timeout='40min'; SET work_mem='128MB';
COPY (WITH chosen(t0,t1) AS (VALUES (1522728000000000000::bigint,1522987200000000000::bigint),(1523246400000000000::bigint,1523332800000000000::bigint),(1523332800000000000::bigint,1523419200000000000::bigint),(1523505600000000000::bigint,1523678400000000000::bigint)), n AS (
 SELECT hash_id, node_uuid::text, 'subject'::text AS node_type, path::text, cmd::text,
        NULL::text AS src_addr, NULL::text AS src_port, NULL::text AS dst_addr, NULL::text AS dst_port
 FROM subject_node_table
 UNION ALL SELECT hash_id, node_uuid::text, 'file', path::text, NULL, NULL, NULL, NULL, NULL FROM file_node_table
 UNION ALL SELECT hash_id, node_uuid::text, 'netflow', NULL, NULL, src_addr::text, src_port::text, dst_addr::text, dst_port::text FROM netflow_node_table
), touched AS (
 SELECT src_node AS h FROM event_table JOIN chosen ON timestamp_rec >= t0 AND timestamp_rec < t1
 UNION SELECT dst_node AS h FROM event_table JOIN chosen ON timestamp_rec >= t0 AND timestamp_rec < t1
)
SELECT node_uuid, node_type, path, cmd, src_addr, src_port, dst_addr, dst_port
FROM n JOIN touched ON touched.h = n.hash_id ORDER BY node_uuid
) TO STDOUT WITH (FORMAT CSV, HEADER TRUE);
