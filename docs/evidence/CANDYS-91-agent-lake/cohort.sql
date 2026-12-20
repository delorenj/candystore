-- CANDYS-91 historical, metadata-only candidate audit, v1. No raw envelope leaves Postgres.
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL statement_timeout = '20s';
SET LOCAL lock_timeout = '1s';
SET LOCAL timezone = 'UTC';
WITH starts AS MATERIALIZED (
  SELECT id, time, correlationid, data ? 'prompt_text' AS prompt_present,
         CASE WHEN data->>'turn_id' ~ '^[A-Za-z0-9:_.-]{1,128}$' THEN data->>'turn_id' END AS turn_id
  FROM events
  WHERE type='bloodbank.conversation.turn.started'
    AND time >= '2026-12-20 16:00Z' AND time < '2026-12-20 22:40Z'
    AND received_at < '2026-12-20 22:40Z' AND correlationid IS NOT NULL
  ORDER BY time DESC, id DESC LIMIT 500
), ranked AS (
  SELECT *, row_number() OVER (PARTITION BY correlationid ORDER BY time DESC,id DESC) rn FROM starts
), cohort AS MATERIALIZED (
  SELECT * FROM ranked WHERE rn=1 ORDER BY time DESC,id DESC LIMIT 25
), per_run AS (
 SELECT c.*, e.rows AS event_rows, u.rows AS usage_rows
 FROM cohort c
 CROSS JOIN LATERAL (
  SELECT coalesce(jsonb_agg(to_jsonb(x) ORDER BY x.time,x.id),'[]'::jsonb) rows FROM (
   SELECT id,time,type,
     CASE WHEN type='bloodbank.conversation.turn.completed' THEN data ? 'reply_text' END AS reply_present,
     CASE WHEN type IN ('bloodbank.agent.tool.requested','bloodbank.agent.tool.completed') THEN data ? 'tool_call_id' END AS tool_id_present,
     CASE WHEN type IN ('bloodbank.agent.tool.requested','bloodbank.agent.tool.completed') AND data->>'tool_call_id' ~ '^[A-Za-z0-9:_-]{1,128}$' THEN data->>'tool_call_id' END AS tool_id,
     CASE WHEN type='bloodbank.agent.tool.requested' THEN data ? 'arguments' END AS arguments_present,
     CASE WHEN type='bloodbank.agent.tool.completed' THEN data ? 'result' END AS result_present,
     CASE WHEN type='bloodbank.agent.tool.completed' AND data->>'outcome' IN ('success','succeeded','ok','failure','failed','error') THEN data->>'outcome' END AS tool_outcome,
     CASE WHEN type='bloodbank.conversation.turn.completed' AND data->>'turn_id' ~ '^[A-Za-z0-9:_.-]{1,128}$' THEN data->>'turn_id' END AS turn_id
   FROM events WHERE correlationid=c.correlationid
     AND time>=c.time AND time<c.time+interval '10 minutes' AND time<'2026-12-20 22:40Z'
     AND received_at<'2026-12-20 22:40Z'
     AND type IN ('bloodbank.conversation.turn.completed','bloodbank.agent.tool.requested','bloodbank.agent.tool.completed')
   ORDER BY time,id LIMIT 201
  ) x
 ) e
 CROSS JOIN LATERAL (
  SELECT coalesce(jsonb_agg(to_jsonb(x) ORDER BY x.time,x.id),'[]'::jsonb) rows FROM (
   SELECT id,time, data ? 'request_id' AS request_id_present, data ? 'usage' AS usage_present
   FROM events WHERE type='bloodbank.llm.usage.recorded'
     AND data @> jsonb_build_object('session_id',c.correlationid::text)
     AND time>=c.time AND time<c.time+interval '10 minutes' AND time<'2026-12-20 22:40Z'
     AND received_at<'2026-12-20 22:40Z'
   ORDER BY time,id LIMIT 201
  ) x
 ) u
)
SELECT jsonb_build_object(
 'version','candys-91-metadata-v1','snapshot',pg_current_snapshot()::text,
 'snapshot_transaction_started_at',now(),'as_of','2026-12-20T22:40:00Z',
 'candidate_start_scan_cap',500,'event_cap_sentinel',201,
 'cohort',coalesce(jsonb_agg(jsonb_build_object('start_event_id',id,'start_time',time,
   'session_correlation_id',correlationid,'turn_id',turn_id,'prompt_field_present',prompt_present,
   'window_events',event_rows,'usage_events',usage_rows) ORDER BY time DESC,id DESC),'[]'::jsonb))
FROM per_run;
COMMIT;
