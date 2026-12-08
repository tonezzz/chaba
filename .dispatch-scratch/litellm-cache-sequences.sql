\pset footer off
\echo '== classify/summary cache-key sequences since enable =='
WITH rows AS (
  SELECT coalesce(metadata->>'original_model_group', model_group) AS alias,
         model_group,
         model,
         cache_key,
         "startTime",
         "request_duration_ms",
         lower(cache_hit) = 'true' AS hit
  FROM "LiteLLM_SpendLogs"
  WHERE "startTime" >= '2026-12-07 07:45:00'
    AND call_type = 'acompletion'
    AND coalesce(metadata->>'original_model_group', model_group) IN ('classify','summary')
    AND cache_key IS NOT NULL
), seq AS (
  SELECT *,
         row_number() OVER (PARTITION BY alias, model_group, cache_key ORDER BY "startTime") AS rn,
         lag("startTime") OVER (PARTITION BY alias, model_group, cache_key ORDER BY "startTime") AS prev_start,
         lag(hit) OVER (PARTITION BY alias, model_group, cache_key ORDER BY "startTime") AS prev_hit
  FROM rows
)
SELECT alias,
       model_group,
       model,
       left(cache_key, 12) AS key12,
       count(*) AS calls,
       count(*) FILTER (WHERE hit) AS hits,
       count(*) FILTER (WHERE NOT hit) AS misses,
       min("startTime") AS first,
       max("startTime") AS last,
       max("startTime" - prev_start) FILTER (WHERE prev_start IS NOT NULL) AS max_gap,
       count(*) FILTER (WHERE hit AND prev_start IS NOT NULL AND "startTime" - prev_start > interval '300 seconds') AS hits_after_300s_gap,
       count(*) FILTER (WHERE NOT hit AND rn > 1) AS misses_after_first
FROM seq
GROUP BY alias, model_group, model, cache_key
ORDER BY hits DESC, calls DESC
LIMIT 60;
