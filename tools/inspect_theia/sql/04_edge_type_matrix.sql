-- operation x (src node type, dst node type) as stored (PIDSMaker reverses some types).
-- A NULL type means the endpoint hash is in no node table (dangling).
WITH n AS (
    SELECT hash_id, 'subject' AS t FROM subject_node_table
    UNION ALL SELECT hash_id, 'file' FROM file_node_table
    UNION ALL SELECT hash_id, 'netflow' FROM netflow_node_table
)
SELECT e.operation, s.t AS src_type, d.t AS dst_type, count(*) AS n
FROM event_table e
LEFT JOIN n s ON s.hash_id = e.src_node
LEFT JOIN n d ON d.hash_id = e.dst_node
GROUP BY 1, 2, 3 ORDER BY n DESC;
