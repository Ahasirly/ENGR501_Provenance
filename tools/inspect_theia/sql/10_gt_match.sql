-- Appended to the generated `WITH gt(...)` CTE: how many GT UUIDs exist in each node table.
, n AS (
    SELECT node_uuid, 'subject' AS t FROM subject_node_table
    UNION ALL SELECT node_uuid, 'file' FROM file_node_table
    UNION ALL SELECT node_uuid, 'netflow' FROM netflow_node_table
)
SELECT gt.version, gt.attack, coalesce(n.t, 'not_in_db') AS node_type, count(*) AS n_uuid
FROM gt LEFT JOIN n ON n.node_uuid = gt.uuid
GROUP BY 1, 2, 3 ORDER BY 1, 2, 3;
