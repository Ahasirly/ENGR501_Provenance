-- Repetition and one-hop context; signatures are diagnostics, never base MLP inputs.
, channels AS (
    SELECT o.split, o.b, o.h, n.kind, o.direction, o.operation, nb.kind AS neighbor_type,
           sum(o.m) AS events, count(DISTINCT o.neighbor) AS neighbors
    FROM oriented o JOIN nodes n ON n.hash_id = o.h JOIN nodes nb ON nb.hash_id = o.neighbor
    GROUP BY 1, 2, 3, 4, 5, 6, 7
), contexts AS (
    SELECT split, b, h, kind,
           jsonb_build_array(kind, jsonb_agg(jsonb_build_array(direction, operation, neighbor_type,
               events, neighbors) ORDER BY direction, operation, neighbor_type))::text AS exact_context,
           jsonb_build_array(kind, jsonb_agg(jsonb_build_array(direction, operation, neighbor_type,
               floor(ln(1 + neighbors) / ln(2))) ORDER BY direction, operation, neighbor_type))::text AS coarse_context
    FROM channels GROUP BY split, b, h, kind
), entity_changes AS (
    SELECT split, h, count(DISTINCT exact_context) AS variants, count(*) AS appearances
    FROM contexts WHERE kind = 'subject' GROUP BY split, h
), static_changes AS (
    SELECT c.split, n.path, n.cmd, count(DISTINCT c.exact_context) AS variants,
           count(*) AS appearances
    FROM contexts c JOIN nodes n ON n.hash_id = c.h
    WHERE c.kind = 'subject' GROUP BY c.split, n.path, n.cmd
), raw AS (
    SELECT split, b, 'event_type'::text AS family, 'event'::text AS weighting,
           to_jsonb(operation)::text AS value, m::numeric AS n FROM e
    UNION ALL
    SELECT split, b, 'directed_pair_operation', 'event',
           jsonb_build_array(src_node, dst_node, operation)::text, m FROM e
    UNION ALL
    SELECT o.split, o.b, a.family, 'process_endpoint_activity', a.value, o.m
    FROM oriented o JOIN nodes n ON n.hash_id = o.h
    CROSS JOIN LATERAL (VALUES
        ('process_entity', jsonb_build_array(o.h)::text),
        ('process_executable', jsonb_build_array(n.path)::text),
        ('process_workload', jsonb_build_array(n.path, n.cmd)::text)
    ) a(family, value) WHERE n.kind = 'subject'
    UNION ALL
    SELECT split, b, 'neighborhood_exact', 'node_window', exact_context, 1 FROM contexts
    UNION ALL
    SELECT split, b, 'neighborhood_coarse', 'node_window', coarse_context, 1 FROM contexts
), pooled AS (
    SELECT * FROM raw
    UNION ALL
    SELECT split, NULL::bigint, family, weighting, value, sum(n)
    FROM raw GROUP BY split, family, weighting, value
    UNION ALL
    SELECT split, NULL::bigint, 'entity_context_variation', 'eligible_process_entity',
           CASE WHEN variants > 1 THEN 'multiple' ELSE 'single' END, 1
    FROM entity_changes WHERE appearances >= 2
    UNION ALL
    SELECT split, NULL::bigint, 'static_context_variation', 'eligible_path_command',
           CASE WHEN variants > 1 THEN 'multiple' ELSE 'single' END, 1
    FROM static_changes WHERE appearances >= 2
), freq AS (
    SELECT split, b, family, weighting, value, sum(n) AS n
    FROM pooled GROUP BY split, b, family, weighting, value
)
