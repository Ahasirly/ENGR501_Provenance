-- Per-window and pooled split distributions, both unique-node and activity weighted.
, activity AS (
    SELECT split, b, h, sum(m) AS m FROM oriented GROUP BY split, b, h
), units AS (
    SELECT split, b, h, m FROM activity
    UNION ALL
    SELECT split, NULL::bigint, h, sum(m) FROM activity GROUP BY split, h
), attributes AS (
    SELECT u.*, a.family, a.value
    FROM units u JOIN nodes n ON n.hash_id = u.h
    CROSS JOIN LATERAL (VALUES
        ('node_type', to_jsonb(n.kind)::text),
        ('process_path', CASE WHEN kind = 'subject' THEN jsonb_build_array(path)::text END),
        ('process_command', CASE WHEN kind = 'subject' THEN jsonb_build_array(cmd)::text END),
        ('process_path_command', CASE WHEN kind = 'subject' THEN jsonb_build_array(path, cmd)::text END),
        ('file_path', CASE WHEN kind = 'file' THEN jsonb_build_array(path)::text END),
        ('remote_address', CASE WHEN kind = 'netflow' THEN jsonb_build_array(remote_addr)::text END),
        ('remote_port', CASE WHEN kind = 'netflow' THEN jsonb_build_array(remote_port)::text END)
    ) a(family, value)
    WHERE a.value IS NOT NULL
), freq AS (
    SELECT split, b, family, w.weighting, value, sum(w.n) AS n
    FROM attributes CROSS JOIN LATERAL (VALUES
        ('unique_node'::text, 1::numeric), ('endpoint_activity', m)
    ) w(weighting, n)
    GROUP BY split, b, family, w.weighting, value
)
