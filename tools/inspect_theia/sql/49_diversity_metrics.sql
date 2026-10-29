-- Shared suffix. Values stay inside the DB; only aggregate statistics leave it.
, ranked AS (
    SELECT f.*, sum(n) OVER (PARTITION BY split, b, family, weighting) AS total,
           row_number() OVER (PARTITION BY split, b, family, weighting ORDER BY n DESC, value) AS rank,
           EXISTS (SELECT 1 FROM freq t WHERE t.split = 'train' AND t.b IS NULL
                   AND t.family = f.family AND t.weighting = f.weighting AND t.value = f.value) AS seen_train
    FROM freq f
)
SELECT split, CASE WHEN b IS NULL THEN 'split' ELSE 'window' END AS scope,
       to_timestamp(b * 900) AS window_start_et, family, weighting,
       count(*) AS unique_values, max(total) AS observations,
       -sum((n / total)::double precision * ln((n / total)::double precision) / ln(2)) AS entropy_bits,
       exp(-sum((n / total)::double precision * ln((n / total)::double precision))) AS effective_values,
       CASE WHEN count(*) > 1 THEN
         -sum((n / total)::double precision * ln((n / total)::double precision)) / ln(count(*))
         ELSE 0 END AS normalized_entropy,
       sum(n) FILTER (WHERE rank = 1) / max(total) AS top1_share,
       sum(n) FILTER (WHERE rank <= 10) / max(total) AS top10_share,
       sum(n) FILTER (WHERE rank <= 100) / max(total) AS top100_share,
       CASE WHEN family IN ('process_path', 'process_command', 'file_path', 'remote_address', 'remote_port') THEN
         coalesce(sum(n) FILTER (WHERE value IN ('[null]', '[""]', '["NA"]', '["N/A"]', '["null"]')
           OR (family = 'remote_port' AND value = '["0"]')), 0) / max(total) END AS missing_observation_share,
       CASE WHEN family = 'directed_pair_operation' THEN
         1 - count(*)::numeric / max(total) END AS duplicate_excess_share,
       CASE WHEN family = 'directed_pair_operation' THEN
         coalesce(sum(n) FILTER (WHERE n > 1), 0) / max(total) END AS repeated_group_event_share,
       CASE WHEN split = 'val' THEN
         coalesce(sum(n) FILTER (WHERE NOT seen_train), 0) / max(total) END AS unseen_observation_share,
       CASE WHEN split = 'val' THEN
         count(*) FILTER (WHERE NOT seen_train)::numeric / count(*) END AS unseen_unique_share,
       CASE WHEN family IN ('entity_context_variation', 'static_context_variation') THEN
         coalesce(sum(n) FILTER (WHERE value = 'multiple'), 0) / max(total) END AS multiple_context_share
FROM ranked GROUP BY split, b, family, weighting ORDER BY family, weighting, split, b NULLS FIRST;
