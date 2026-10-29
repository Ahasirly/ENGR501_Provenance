-- Missing-value rate and cardinality of the netflow 4-tuple.
SELECT col, count(*) AS n_rows,
       sum((v IS NULL OR v IN ('', 'null', 'NULL', 'N/A'))::int) AS n_missing,
       count(DISTINCT v) AS n_distinct
FROM (
    SELECT 'src_addr' AS col, src_addr AS v FROM netflow_node_table
    UNION ALL SELECT 'src_port', src_port FROM netflow_node_table
    UNION ALL SELECT 'dst_addr', dst_addr FROM netflow_node_table
    UNION ALL SELECT 'dst_port', dst_port FROM netflow_node_table
) t
GROUP BY col ORDER BY col;
