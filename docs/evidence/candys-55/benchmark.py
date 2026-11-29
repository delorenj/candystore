#!/usr/bin/env python3
"""Reproduce CANDYS-55 plans using generated events; never reads a live archive.

Run through `mise run verify:received-at` (heavy wrapper + disposable Docker).
The caller owns container cleanup. This script refuses a nonempty events table.
"""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg2
from psycopg2.extensions import parse_dsn

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from candystore import db, migrate_received_at  # noqa: E402
from candystore.query import PROJECT_EXPR, PROVENANCE_EXPR  # noqa: E402

OUT = Path(__file__).resolve().parent
ROWS = 1_000_000
EPOCH = datetime(2026, 11, 20, tzinfo=UTC)
# ~2 arrivals/s, groups of four share received_at; 5% carry event-time eight
# days earlier (backfill mixed into arrival order). 96% are tool calls.
INSERT = """
WITH source AS (
    SELECT i, md5('candys55:' || i)::uuid AS id,
        %s::timestamptz + ((i / 4) * interval '2 seconds') AS received_at,
        '/fixture/candys55/project-' || (i %% 1000) AS wd,
        CASE WHEN i %% 100 < 96 THEN 'bloodbank.agent.tool.requested'
             ELSE 'bloodbank.conversation.turn.started' END AS type,
        (SELECT string_agg(md5(i::text || ':' || j), '')
         FROM generate_series(1, CASE WHEN i %% 20 = 0 THEN 112 ELSE 24 END) j) AS body
    FROM generate_series(%s, %s) i
), payloads AS (
    SELECT *, received_at - CASE WHEN i %% 20 = 0 THEN interval '8 days'
                WHEN i %% 238 = 0 THEN interval '213 seconds'
                ELSE interval '10 milliseconds' END AS event_time,
        jsonb_build_object('working_directory', wd, 'session_id', md5((i / 100)::text),
            'tool_name', 'terminal', 'arguments', 'mise run test',
            'git_branch', 'candys-55-fixture', 'model', 'fixture-model',
            'status', 'success', 'output', body) AS data,
        jsonb_build_object('type', 'agent_cli', 'cli',
            CASE WHEN i %% 3 = 0 THEN 'hermes' ELSE 'claude-code' END,
            'provider', 'fixture') AS actor
    FROM source
)
INSERT INTO events (id, source, type, time, producer, service, domain, kind,
                    actor, data, correlationid, raw, received_at)
SELECT id, 'urn:33god:agent:fixture', type, event_time, 'fixture-agent',
       'fixture-service', 'agent', 'event', actor, data, md5((i / 100)::text)::uuid,
       jsonb_build_object('id', id, 'specversion', '1.0', 'source', 'urn:33god:agent:fixture',
           'type', type, 'time', event_time, 'producer', 'fixture-agent',
           'service', 'fixture-service', 'domain', 'agent', 'kind', 'event',
           'actor', actor, 'data', data), received_at
FROM payloads
"""


def main():
    url = os.environ['CANDYSTORE_TEST_DATABASE_URL']
    params = parse_dsn(url)
    assert params['dbname'] == 'candystore_test' and params['host'] == '127.0.0.1'
    assert params['port'] == os.environ['CANDYS55_PROBE_PORT'] and params['port'] != '5434'
    os.environ['DATABASE_URL'] = url
    db.init_schema()
    conn = psycopg2.connect(url)
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute('SELECT count(*) FROM events')
            assert cur.fetchone() == (0,), 'refuse nonempty fixture'
            cur.execute('DROP INDEX CONCURRENTLY IF EXISTS public.idx_events_received_at')
            for project in range(1000):
                cur.execute(
                    "INSERT INTO project_dir_map (work_dir, slug, rule) VALUES (%s, %s, 'fixture') "
                    "ON CONFLICT (work_dir) DO NOTHING",
                    (f'/fixture/candys55/project-{project}', f'fixture-{project}'),
                )
            started = time.monotonic()
            for first in range(1, ROWS + 1, 25_000):
                cur.execute(INSERT, (EPOCH, first, first + 24_999))
                print(
                    f'inserted {first + 24_999} rows in {time.monotonic() - started:.1f}s',
                    flush=True,
                )
            cur.execute('ANALYZE events')
            upper = EPOCH + timedelta(seconds=ROWS // 2 + 1)
            recent_floor = upper - timedelta(minutes=5)
            export_floor = EPOCH + timedelta(days=2)
            cur.execute(
                'SELECT id FROM events WHERE received_at = %s ORDER BY id LIMIT 1',
                (export_floor,),
            )
            row = cur.fetchone()
            assert row is not None
            export_id = row[0]
            recent = f'''SELECT id, type, time, producer, service, domain, actor, data,
                correlationid, raw, {PROJECT_EXPR} AS project, {PROVENANCE_EXPR} AS class,
                received_at FROM events WHERE received_at > %s
                ORDER BY received_at LIMIT 200'''
            export = '''SELECT id, received_at, raw FROM events
                WHERE (received_at, id) > (%s, %s) AND received_at < %s
                ORDER BY received_at, id LIMIT 1000'''
            queries = [('reconnect', recent, (recent_floor,)),
                       ('export', export, (export_floor, export_id, upper))]
            summary = {'rows': ROWS, 'epoch': str(EPOCH), 'queries': {}, 'fixture': {}}
            for stage in ('before', 'after'):
                if stage == 'after':
                    print(migrate_received_at.run(), flush=True)
                for name, sql, bind in queries:
                    prefix = OUT / f'{stage}-{name}'
                    bound_sql = cur.mogrify(sql, bind).decode()
                    cur.execute('EXPLAIN (ANALYZE, BUFFERS) ' + sql, bind)
                    prefix.with_suffix('.txt').write_text(
                        bound_sql + ';\n\n' + '\n'.join(row[0] for row in cur.fetchall()) + '\n'
                    )
                    cur.execute('EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) ' + sql, bind)
                    row = cur.fetchone()
                    assert row is not None
                    plan = row[0]
                    prefix.with_suffix('.json').write_text(json.dumps(plan, indent=2) + '\n')
                    root = plan[0]['Plan']
                    # Materialize all wide columns, including raw: EXPLAIN alone
                    # need not detoast output values that its destination discards.
                    fetch_started = time.monotonic()
                    cur.execute(sql, bind)
                    records = cur.fetchall()
                    fetch_ms = (time.monotonic() - fetch_started) * 1000
                    summary['queries'][f'{stage}-{name}'] = {
                        'execution_ms': plan[0]['Execution Time'],
                        'hit_buffers': root['Shared Hit Blocks'],
                        'read_buffers': root['Shared Read Blocks'],
                        'returned_rows': len(records), 'fetch_decode_ms': round(fetch_ms, 3),
                        'fetch_decoded_json_bytes': sum(
                            len(json.dumps(row, default=str).encode()) for row in records
                        ),
                    }
                    if stage == 'after':
                        def event_scans(node):
                            if node.get('Relation Name') == 'events':
                                yield node
                            for child in node.get('Plans', []):
                                yield from event_scans(child)
                        scans = list(event_scans(root))
                        assert scans and all(
                            scan.get('Index Name') == 'idx_events_received_at'
                            and scan['Node Type'] == 'Index Scan' for scan in scans
                        ), scans
                    print(f'{stage}-{name}: {summary["queries"][f"{stage}-{name}"]}', flush=True)
            cur.execute('''SELECT count(*), avg(pg_column_size(data)), avg(pg_column_size(raw)),
                avg(octet_length(data::text)), avg(octet_length(raw::text)),
                min(received_at), max(received_at), min(time),
                count(*) FILTER (WHERE received_at - time >= interval '8 days'),
                count(DISTINCT received_at), pg_relation_size('events'),
                pg_total_relation_size('events'), pg_relation_size('idx_events_received_at')
                FROM events''')
            keys = ['rows', 'data_stored_avg_bytes', 'raw_stored_avg_bytes',
                    'data_json_avg_bytes', 'raw_json_avg_bytes', 'min_received_at',
                    'max_received_at', 'min_event_time', 'backfill_rows',
                    'distinct_received_at', 'heap_bytes', 'total_relation_bytes', 'index_bytes']
            row = cur.fetchone()
            assert row is not None
            summary['fixture'] = dict(zip(keys, row, strict=True))
            cur.execute('SELECT version()')
            row = cur.fetchone()
            assert row is not None
            summary['postgres'] = row[0]
            summary['fixture_seconds'] = round(time.monotonic() - started, 3)
            (OUT / 'summary.json').write_text(json.dumps(summary, indent=2, default=str) + '\n')
            print(json.dumps(summary, indent=2, default=str), flush=True)
    finally:
        conn.close()


if __name__ == '__main__':
    main()
