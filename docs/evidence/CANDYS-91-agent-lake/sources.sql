-- Supplemental CANDYS-91 source availability, same frozen anchors, later snapshot.
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL statement_timeout='15s'; SET LOCAL lock_timeout='1s'; SET LOCAL timezone='UTC';
WITH cohort(start_id,sid,t) AS (VALUES
('743b9c3d-b8f2-5e75-8457-9b54a9aa237a'::uuid,'eedad89e-bbb2-50c0-a3fb-a018b191a1b3'::uuid,'2026-12-20T22:39:11.755+00:00'::timestamptz),
('2e4a19c6-952c-5075-8a51-7864ddf74821'::uuid,'62039477-5f88-5d89-aabb-ca827c59ec92'::uuid,'2026-12-20T22:38:53.173+00:00'::timestamptz),
('4a75bd27-58d8-5a5e-9340-ec2d1669ae49'::uuid,'815e50a5-b137-5c0d-a169-2bca908be12e'::uuid,'2026-12-20T22:37:26.884+00:00'::timestamptz),
('ec403f4d-4e19-517f-af95-5d00fb469878'::uuid,'19236ffa-b327-5c15-9be2-3cf96f546317'::uuid,'2026-12-20T22:31:16.569+00:00'::timestamptz),
('fe3b5e61-ffdc-503b-a661-8274589701de'::uuid,'90612306-8341-516d-964e-5c8aaaaac789'::uuid,'2026-12-20T22:21:15.507+00:00'::timestamptz),
('d144624d-37e7-5b5d-ba62-4f4dabe65d0a'::uuid,'395b97b1-cbe4-5f3a-9798-639ea5313305'::uuid,'2026-12-20T22:02:59.733+00:00'::timestamptz),
('9dddc312-76a4-5986-b687-c2206aef9c7c'::uuid,'75ba9527-c731-57e7-b58a-9acad93794fa'::uuid,'2026-12-20T21:46:25.366+00:00'::timestamptz),
('097667a8-dab6-5ea6-8901-1e7782114b20'::uuid,'79d0383e-96d3-59ed-abe0-5edd6f651691'::uuid,'2026-12-20T21:46:17.524+00:00'::timestamptz),
('7907815f-1679-57c3-ba88-44673302f3a2'::uuid,'43887b64-807d-5470-b50a-ebd273e7b5de'::uuid,'2026-12-20T21:38:34.02+00:00'::timestamptz),
('625219a9-357a-590c-9fdb-c6cdeed871a4'::uuid,'d67ead87-87c7-549e-92b4-095f6dd95693'::uuid,'2026-12-20T21:30:27.07+00:00'::timestamptz),
('f7f513bf-735d-51d4-8038-ab60781ca028'::uuid,'3a3643d4-9bf1-5f86-94c9-1c3ab34adfce'::uuid,'2026-12-20T21:27:19.951+00:00'::timestamptz),
('80851062-76c5-52c7-b941-b5c19572a0aa'::uuid,'6d5e780a-b234-5597-b8ba-d4287cca1156'::uuid,'2026-12-20T21:26:16.24+00:00'::timestamptz),
('819fe8d1-9cd3-5829-af2a-343db4be6bec'::uuid,'076510cd-ae14-5f83-94e4-6b7842a9cc99'::uuid,'2026-12-20T21:22:22.422+00:00'::timestamptz),
('f7d35ef0-d6c1-5453-828f-f404e40ac629'::uuid,'606e6665-7055-53aa-b826-e32d9f294462'::uuid,'2026-12-20T21:21:02.688+00:00'::timestamptz),
('eb7419d8-ae8a-598a-a87c-0dad2056025b'::uuid,'bfdc2893-f1bd-574e-9d6b-3d592012fc01'::uuid,'2026-12-20T21:16:18.295+00:00'::timestamptz),
('ca489a67-b6c3-5b77-83bd-b64273e74015'::uuid,'b1202348-b9b4-5dbc-b853-0f7025e54357'::uuid,'2026-12-20T21:14:12.898+00:00'::timestamptz),
('7826b617-1369-51d3-b18b-ee71c718674d'::uuid,'bcd4d789-ce2f-5739-91aa-22b75d57236d'::uuid,'2026-12-20T21:10:23.439+00:00'::timestamptz),
('c6f84014-31c2-5c07-87f8-aa854cdbabda'::uuid,'62c87bf1-7732-51dd-87aa-00ff40945324'::uuid,'2026-12-20T21:10:20.490545+00:00'::timestamptz),
('c9861cfe-1f95-5f84-9137-efd389535d66'::uuid,'3ce5037e-f633-4eca-ab61-43bb6a8fb405'::uuid,'2026-12-20T20:59:36.557+00:00'::timestamptz),
('65e19612-fdae-584b-91e1-cecf01900eaf'::uuid,'f23b2ec7-fa20-5294-b78e-9ca09e009224'::uuid,'2026-12-20T20:53:26.866+00:00'::timestamptz),
('94fc1d2e-b52a-59f2-81f5-908cb220b12c'::uuid,'ab95fdce-941e-5d76-aac3-436680e3d2b5'::uuid,'2026-12-20T20:53:25.107225+00:00'::timestamptz),
('356b6516-6524-50aa-9f39-10ee26f844da'::uuid,'27d80a27-24a5-5735-b256-1bd2d8d8c51c'::uuid,'2026-12-20T20:52:07.083+00:00'::timestamptz),
('18d00cb3-b687-55f5-98af-9d20702aae01'::uuid,'37b114b1-af50-5bff-8254-b89223e7db8a'::uuid,'2026-12-20T20:51:40.711+00:00'::timestamptz),
('674abfd3-ab8c-55b1-b9bb-94e23679dfe2'::uuid,'270ac9a8-3c37-593a-a86d-875969e8d65d'::uuid,'2026-12-20T20:46:26.485+00:00'::timestamptz),
('8a7c442f-2126-5a2a-995c-a0089c0e4468'::uuid,'9f89918e-2401-59a3-8154-cfc46335a6c3'::uuid,'2026-12-20T20:46:15.387+00:00'::timestamptz)
), data AS (
SELECT c.*, ev.rows event_rows, child.rows child_rows, spend.rows spend_rows
FROM cohort c
CROSS JOIN LATERAL (
 SELECT coalesce(jsonb_agg(to_jsonb(x) ORDER BY x.time,x.id),'[]'::jsonb) rows FROM (
 SELECT id,time,type,
   (data ? 'parent_invocation_id' OR data->'payload' ? 'parent_invocation_id') AS parent_invocation_key,
   (nullif(data->>'parent_invocation_id','') IS NOT NULL OR nullif(data->'payload'->>'parent_invocation_id','') IS NOT NULL) AS parent_invocation_nonempty,
   (nullif(data->>'parent_invocation_id','') IS NOT NULL AND data->>'parent_invocation_id'=data->>'invocation_id') AS self_parent,
   (nullif(data->'payload'->>'agent_id','') IS NOT NULL) AS agent_id_present,
   (coalesce(data->>'hook',data->'payload'->>'hook_event_name','') IN ('SubagentStart','SubagentStop')) AS subagent_hook
 FROM events WHERE correlationid=c.sid AND time>=c.t AND time<least(c.t+interval '10 minutes','2026-12-20 22:40Z'::timestamptz)
 AND received_at<'2026-12-20 22:40Z' AND type IN ('bloodbank.agent.invocation.started','bloodbank.agent.invocation.completed','bloodbank.agent.invocation.failed','bloodbank.agent.session.started','bloodbank.agent.session.ended','bloodbank.agent.hook.updated') ORDER BY time,id LIMIT 201
 ) x
) ev
CROSS JOIN LATERAL (
 SELECT coalesce(jsonb_agg(to_jsonb(x) ORDER BY x.time,x.id),'[]'::jsonb) rows FROM (
 SELECT id,time,type, correlationid IS NULL AS child_correlation_missing,
   correlationid=c.sid AS child_self,
   (data @> jsonb_build_object('parent_session_id',c.sid::text)) AS top_parent_match,
   (data @> jsonb_build_object('payload',jsonb_build_object('parent_session_id',c.sid::text))) AS payload_parent_match
 FROM events WHERE time>=c.t AND time<least(c.t+interval '10 minutes','2026-12-20 22:40Z'::timestamptz)
 AND received_at<'2026-12-20 22:40Z' AND type IN ('bloodbank.agent.session.started','bloodbank.agent.invocation.started','bloodbank.llm.usage.recorded')
 AND (data @> jsonb_build_object('parent_session_id',c.sid::text) OR data @> jsonb_build_object('payload',jsonb_build_object('parent_session_id',c.sid::text)))
 ORDER BY time,id LIMIT 201
 ) x
) child
CROSS JOIN LATERAL (
 SELECT coalesce(jsonb_agg(to_jsonb(x) ORDER BY x.time,x.event_id),'[]'::jsonb) rows FROM (
 SELECT event_id,time, parent_session_id IS NOT NULL AS parent_present,
   parent_session_id=session_id AS self_parent, agent_id IS NOT NULL AS agent_present
 FROM llm_spend_fact WHERE session_id=c.sid::text AND time>=c.t AND time<least(c.t+interval '10 minutes','2026-12-20 22:40Z'::timestamptz)
 AND received_at<'2026-12-20 22:40Z' ORDER BY time,event_id LIMIT 201
 ) x
) spend
)
SELECT jsonb_build_object('snapshot',pg_current_snapshot()::text,'snapshot_started_at',now(),'as_of','2026-12-20T22:40:00Z','sentinel',201,
 'cohort',jsonb_agg(jsonb_build_object('start_event_id',start_id,'events',event_rows,'parent_matches',child_rows,'spend',spend_rows) ORDER BY t DESC,start_id DESC)) FROM data;
COMMIT;
