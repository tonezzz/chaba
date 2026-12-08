\pset footer off
\echo '== cache hits by requested alias since enable =='
SELECT coalesce(metadata->>'original_model_group', model_group) AS alias,
       count(*) AS hits
FROM "LiteLLM_SpendLogs"
WHERE "startTime" >= '2026-12-07 07:45:00'
  AND call_type = 'acompletion'
  AND lower(cache_hit) = 'true'
GROUP BY 1
ORDER BY hits DESC;

\echo '== alias metrics since enable (2026-12-07 07:45 UTC) =='
SELECT coalesce(metadata->>'original_model_group', model_group) AS alias,
       call_type,
       count(*) AS calls,
       count(*) FILTER (WHERE lower(cache_hit) = 'true') AS hits,
       count(DISTINCT cache_key) AS keys,
       round(avg("request_duration_ms") FILTER (WHERE lower(cache_hit) = 'true'), 1) AS hit_avg_ms,
       round(avg("request_duration_ms") FILTER (WHERE lower(cache_hit) IS DISTINCT FROM 'true'), 1) AS miss_avg_ms,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY "request_duration_ms")
         FILTER (WHERE lower(cache_hit) IS DISTINCT FROM 'true') AS miss_p50_ms,
       min("startTime") AS first,
       max("startTime") AS last
FROM "LiteLLM_SpendLogs"
WHERE "startTime" >= '2026-12-07 07:45:00'
  AND call_type = 'acompletion'
  AND coalesce(metadata->>'original_model_group', model_group) IN
      ('classify','summary','cache-pilot','bench','chat-local','chat','tool-call','agent-local','eval-judge','voice-aux')
GROUP BY 1,2
ORDER BY calls DESC;

\echo '== alias metrics since card window (2026-12-08 07:00 UTC = 14:00 +07) =='
SELECT coalesce(metadata->>'original_model_group', model_group) AS alias,
       call_type,
       count(*) AS calls,
       count(*) FILTER (WHERE lower(cache_hit) = 'true') AS hits,
       count(DISTINCT cache_key) AS keys,
       round(avg("request_duration_ms") FILTER (WHERE lower(cache_hit) = 'true'), 1) AS hit_avg_ms,
       round(avg("request_duration_ms") FILTER (WHERE lower(cache_hit) IS DISTINCT FROM 'true'), 1) AS miss_avg_ms,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY "request_duration_ms")
         FILTER (WHERE lower(cache_hit) IS DISTINCT FROM 'true') AS miss_p50_ms,
       min("startTime") AS first,
       max("startTime") AS last
FROM "LiteLLM_SpendLogs"
WHERE "startTime" >= '2026-12-08 07:00:00'
  AND call_type = 'acompletion'
  AND coalesce(metadata->>'original_model_group', model_group) IN
      ('classify','summary','cache-pilot','bench','chat-local','chat','tool-call','agent-local','eval-judge','voice-aux')
GROUP BY 1,2
ORDER BY calls DESC;

\echo '== classify/summary/cache-pilot by served model_group+model since enable =='
SELECT coalesce(metadata->>'original_model_group', model_group) AS alias,
       model_group,
       model,
       count(*) AS calls,
       count(*) FILTER (WHERE lower(cache_hit) = 'true') AS hits,
       count(DISTINCT cache_key) AS keys,
       round(avg("request_duration_ms") FILTER (WHERE lower(cache_hit) = 'true'), 1) AS hit_avg_ms,
       round(avg("request_duration_ms") FILTER (WHERE lower(cache_hit) IS DISTINCT FROM 'true'), 1) AS miss_avg_ms,
       min("startTime") AS first,
       max("startTime") AS last
FROM "LiteLLM_SpendLogs"
WHERE "startTime" >= '2026-12-07 07:45:00'
  AND call_type = 'acompletion'
  AND coalesce(metadata->>'original_model_group', model_group) IN ('classify','summary','cache-pilot')
GROUP BY 1,2,3
ORDER BY alias, calls DESC;

\echo '== potential 300s hits for bench/chat-local since enable =='
WITH rows AS (
  SELECT coalesce(metadata->>'original_model_group', model_group) AS alias,
         model_group,
         cache_key,
         "startTime",
         "request_duration_ms",
         lower(cache_hit) = 'true' AS hit
  FROM "LiteLLM_SpendLogs"
  WHERE "startTime" >= '2026-12-07 07:45:00'
    AND call_type = 'acompletion'
    AND coalesce(metadata->>'original_model_group', model_group) IN ('bench','chat-local')
    AND cache_key IS NOT NULL
), seq AS (
  SELECT *,
         lag("startTime") OVER (PARTITION BY alias, model_group, cache_key ORDER BY "startTime") AS prev_start
  FROM rows
)
SELECT alias,
       count(*) AS calls,
       count(DISTINCT cache_key) AS keys,
       count(*) FILTER (WHERE hit) AS actual_hits,
       count(*) FILTER (WHERE NOT hit AND prev_start IS NOT NULL AND "startTime" - prev_start <= interval '300 seconds') AS would_hit_300s,
       count(*) FILTER (WHERE NOT hit AND prev_start IS NOT NULL) AS repeats_after_prev,
       round(avg("request_duration_ms") FILTER (WHERE hit), 1) AS hit_avg_ms,
       round(avg("request_duration_ms") FILTER (WHERE NOT hit), 1) AS miss_avg_ms
FROM seq
GROUP BY alias
ORDER BY calls DESC;
