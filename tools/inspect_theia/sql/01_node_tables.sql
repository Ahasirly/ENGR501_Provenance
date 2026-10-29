-- Row / UUID / hash uniqueness per node table (one row per UUID => static attributes).
SELECT 'subject' AS node_type, count(*) AS n_rows, count(DISTINCT node_uuid) AS n_uuid, count(DISTINCT hash_id) AS n_hash FROM subject_node_table
UNION ALL
SELECT 'file', count(*), count(DISTINCT node_uuid), count(DISTINCT hash_id) FROM file_node_table
UNION ALL
SELECT 'netflow', count(*), count(DISTINCT node_uuid), count(DISTINCT hash_id) FROM netflow_node_table;
