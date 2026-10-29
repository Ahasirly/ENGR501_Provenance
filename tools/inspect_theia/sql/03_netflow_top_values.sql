-- Top-20 values per netflow column (aggregates only).
SELECT col, v AS value, n FROM (
    SELECT col, v, count(*) AS n, row_number() OVER (PARTITION BY col ORDER BY count(*) DESC) AS r
    FROM (
        SELECT 'src_addr' AS col, src_addr AS v FROM netflow_node_table
        UNION ALL SELECT 'src_port', src_port FROM netflow_node_table
        UNION ALL SELECT 'dst_addr', dst_addr FROM netflow_node_table
        UNION ALL SELECT 'dst_port', dst_port FROM netflow_node_table
    ) t GROUP BY col, v
) s WHERE r <= 20 ORDER BY col, n DESC;
