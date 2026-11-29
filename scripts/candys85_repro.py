"""Disposable CANDYS-85 characterization and opt-in future repair assertions.

Run: mise exec -- python scripts/candys85_repro.py
Future repair gate: append --require-http-errors (expected RED on the baseline).
Owns a fresh Docker PostgreSQL instance, random loopback DB/HTTP ports and all
synthetic data. Never accepts a DSN or invokes application startup; creates
schema only in the owned disposable database, without running the migration runner.
No live API, collector, schedule, notification or production database access.
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import socket
import subprocess
import sys
import threading
import time
import traceback
import uuid
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import psycopg2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

FAULT_CANARIES = {
    "dsn": "postgresql://candys85:***@127.0.0.1/candys85_sensitive_dsn",
    "sql": "SELECT candys85_sensitive_sql FROM synthetic_events",
    "payload": "candys85_sensitive_payload",
}
FAULT_DETAIL = "; ".join(FAULT_CANARIES.values())
SENSITIVE_ERROR_MARKERS = (
    "postgresql://", "postgres://", "select ", "synthetic_payload",
    "candys85_sensitive_dsn", "candys85_sensitive_sql", *FAULT_CANARIES.values(),
)


def assert_healthy_page(body, day, offset):
    assert isinstance(body, dict), "healthy page must be a JSON object"
    assert body.get("window") == {
        "from": f"2026-11-{day}T00:00:00Z", "to": f"2026-11-{day+1}T00:00:00Z",
    }, "healthy page window mismatch"
    assert body["limit"] == 1000 and body["offset"] == offset
    assert body["total"] is None
    assert isinstance(body.get("events"), list) and len(body["events"]) == 1000
    ids = [e["id"] for e in body["events"]]
    assert len(set(ids)) == 1000
    # Strictly increasing fixture times give exact IDs without walking pages.
    highest = (day - 25) * 40000 - offset
    expected = [str(uuid.UUID(hashlib.md5(str(i).encode()).hexdigest()))
                for i in range(highest, highest-1000, -1)]
    assert ids == expected, "healthy page identity/order mismatch"


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True, timeout=35).strip()


@contextmanager
def disposable_db():
    name = f"candys85-repro-{uuid.uuid4().hex[:10]}"
    env_names = [key for key in os.environ if key.startswith("PG")]
    env_names += ["DATABASE_URL", "CANDYSTORE_STATEMENT_TIMEOUT_MS"]
    saved = {key: os.environ.get(key) for key in env_names}
    try:
        for key in env_names:
            os.environ.pop(key, None)
        os.environ["DATABASE_URL"] = "postgresql://refused.invalid/candys85_unconfigured_test"
        docker("run", "-d", "--name", name, "--label", "purpose=candys85-disposable",
               "--cpus=1", "--memory=1536m", "--pids-limit=100",
               "--tmpfs", "/var/lib/postgresql/data:rw,size=1g",
               "--publish", "127.0.0.1::5432",
               "-e", "POSTGRES_HOST_AUTH_METHOD=trust", "-e", "POSTGRES_USER=candys85",
               "-e", "POSTGRES_DB=candys85_test", "pgvector/pgvector:pg16")
        port = int(docker("port", name, "5432/tcp").rsplit(":", 1)[1])
        if port in (5432, 5434):
            raise RuntimeError("Refusing known non-disposable database port")
        dsn = f"postgresql://candys85@127.0.0.1:{port}/candys85_test?connect_timeout=2"
        deadline = time.monotonic() + 30
        while True:
            try:
                conn = psycopg2.connect(dsn)
                conn.close()
                break
            except psycopg2.OperationalError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.25)
        os.environ["DATABASE_URL"] = dsn
        print(json.dumps({"fixture_container": name, "db_port": port,
                          "database": "candys85_test", "row_source": "synthetic only"}), flush=True)
        yield dsn
    finally:
        docker("rm", "-f", "-v", name)
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        print(json.dumps({"fixture_removed": name}), flush=True)


def seed(dsn):
    with psycopg2.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute((ROOT / "migrations/001_events.sql").read_text())
        cur.execute("""
            CREATE TABLE projects (slug text PRIMARY KEY);
            CREATE TABLE project_dir_map (work_dir text PRIMARY KEY, slug text);
            CREATE TABLE project_alias (alias text PRIMARY KEY, slug text);
            INSERT INTO projects VALUES ('candys85');
            INSERT INTO project_dir_map VALUES ('/synthetic/candys85', 'candys85');
            INSERT INTO events (id, source, type, time, producer, service, domain,
                                kind, actor, data, raw)
            SELECT md5(i::text)::uuid, 'urn:synthetic:candys85',
                   'bloodbank.agent.tool.invoked',
                   '2026-11-26T00:00:00Z'::timestamptz
                     + ((i-1) / 40000) * interval '1 day'
                     + (((i-1) %% 40000) * 2 + 1) * interval '1 second',
                   'synthetic', 'candys85', 'agent', 'event',
                   '{"type":"agent_cli","cli":"synthetic"}'::jsonb,
                   jsonb_build_object('working_directory', '/synthetic/candys85',
                                      'tool_name', 'Read', 'arguments', repeat(md5(i::text), 32)),
                   jsonb_build_object('type', 'bloodbank.agent.tool.invoked',
                                      'data', jsonb_build_object('tool_name', 'Read'))
            FROM generate_series(1,80000) i;
            ANALYZE events;
        """.replace("%%", "%"))
    print(json.dumps({"fixture_rows": 80000, "rows_per_utc_day": 40000,
                      "payload_arguments_bytes": 1024}), flush=True)


class WireServer(ThreadingHTTPServer):
    def __init__(self, handler):
        super().__init__(("127.0.0.1", 0), handler)
        self.errors = []

    def handle_error(self, request, client_address):
        typ, exc, tb = sys.exc_info()
        assert typ is not None
        self.errors.append({"type": typ.__name__, "pgcode": getattr(exc, "pgcode", None),
                            "frames": [f"{Path(f.filename).name}:{f.name}"
                                       for f in traceback.extract_tb(tb)]})


def wire(server, day, offset, extra=""):
    path = (f"/events?from=2026-11-{day:02}T00:00:00Z"
            f"&to=2026-11-{day+1:02}T00:00:00Z&limit=1000&offset={offset}{extra}")
    conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=8)
    start = time.monotonic()
    result = {"day": day, "offset": offset}
    body = None
    before = len(server.errors)
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        payload = response.read(8 * 1024 * 1024 + 1)
        assert len(payload) <= 8 * 1024 * 1024, "fixture HTTP body exceeded cap"
        length = response.getheader("Content-Length")
        assert length is not None and len(payload) == int(length)
        body = json.loads(payload)
        result.update(status=response.status, bytes=len(payload))
        if response.status == 200:
            result["event_count"] = len(body["events"])
    except http.client.RemoteDisconnected as exc:
        result.update(status=None, error=type(exc).__name__)
    finally:
        conn.close()
    # getresponse() may observe FIN just before server's error callback completes.
    deadline = time.monotonic() + 1
    while result.get("status") is None and len(server.errors) == before:
        if time.monotonic() >= deadline:
            break
        time.sleep(0.001)
    result.update(seconds=round(time.monotonic() - start, 4),
                  server_errors=server.errors[before:])
    return result, body


def explain_plans(dsn, query, db):
    statements = []

    @contextmanager
    def capture():
        with db.cursor() as cur:
            yield cur
            statements.append(cur.query.decode())

    for day, offset in ((26, 0), (26, 35000), (27, 0), (27, 33000)):
        with patch.object(query, "cursor", capture):
            query.list_events(from_time=f"2026-11-{day}T00:00:00Z",
                              to_time=f"2026-11-{day+1}T00:00:00Z",
                              limit=1000, offset=offset, total=False)
        with psycopg2.connect(dsn) as conn, conn.cursor() as cur:
            cur.execute("SET statement_timeout = '8s'")
            cur.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + statements[-1])
            found = cur.fetchone()
            assert found is not None
            plan = found[0][0]
        loops = []

        def walk(node, out):
            if "Subplan Name" in node:
                out.append({"subplan": node["Subplan Name"], "loops": node["Actual Loops"]})
            for child in node.get("Plans", []):
                walk(child, out)

        walk(plan["Plan"], loops)
        print(json.dumps({"isolated_plan": {"day": day, "offset": offset,
                          "execution_ms": plan["Execution Time"], "subplans": loops,
                          "shared_hits": plan["Plan"].get("Shared Hit Blocks"),
                          "shared_reads": plan["Plan"].get("Shared Read Blocks")}}), flush=True)


def exercise(dsn, require_http_errors):
    # Imports only after the live DSN fallback has been quarantined.
    from candystore import db, main, query

    failures = []
    observed = []
    server = WireServer(main.Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def check(label, day, offset, expected, extra=""):
        result, body = wire(server, day, offset, extra)
        result["case"] = label
        print(json.dumps(result), flush=True)
        observed.append(result)
        if expected < 500:
            assert result["status"] == expected, result
            if expected == 200:
                assert_healthy_page(body, day, offset)
        elif require_http_errors:
            public_body = json.dumps(body)
            leaked = any(marker.lower() in public_body.lower()
                         for marker in SENSITIVE_ERROR_MARKERS)
            if not (result["status"] == expected and isinstance(body, dict)
                    and isinstance(body.get("error"), str) and body["error"]
                    and len(public_body) < 2048 and not leaked):
                failures.append({"case": label, "expected_http_json_error": expected,
                                 "actual_status": result["status"],
                                 "sensitive_error_content": leaked})
        else:
            assert result["status"] is None and result["error"] == "RemoteDisconnected", result
        return result, body

    try:
        for day, offset in ((26, 0), (26, 35000), (27, 0), (27, 33000)):
            check("healthy-page", day, offset, 200)
        check("short-search-stays-400", 26, 0, 400, "&q=ab")
        explain_plans(dsn, query, db)

        os.environ["CANDYSTORE_STATEMENT_TIMEOUT_MS"] = "100"
        lock = psycopg2.connect(dsn)
        try:
            with lock.cursor() as cur:
                cur.execute("LOCK TABLE events IN ACCESS EXCLUSIVE MODE")
            for day, offset in ((26, 0), (26, 35000), (27, 0), (27, 33000)):
                result, _ = check("real-db-cancellation", day, offset, 503)
                if not require_http_errors:
                    assert result["server_errors"][-1]["pgcode"] == "57014"
        finally:
            lock.rollback()
            lock.close()
        # A canceled request must not poison the next request/transaction.
        os.environ["CANDYSTORE_STATEMENT_TIMEOUT_MS"] = "5000"
        check("healthy-after-cancel", 26, 0, 200)

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            closed_port = sock.getsockname()[1]
        with patch.dict(os.environ, {"DATABASE_URL":
                            f"postgresql://candys85@127.0.0.1:{closed_port}/candys85_test"}):
            check("db-connect-refusal", 26, 35000, 503)
        with patch.object(query, "_preview_from_row", side_effect=ValueError(FAULT_DETAIL)):
            check("preview-exception", 26, 35000, 500)
        with (
            patch.object(main, "list_feed", return_value={"events": [object()]}),
            patch.object(main, "_json_default", side_effect=ValueError(FAULT_DETAIL)),
        ):
            check("serialization-exception", 26, 35000, 500)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
    print(json.dumps({"mode": "repair-contract" if require_http_errors else "characterization",
                      "requests": len(observed), "contract_failures": failures}), flush=True)
    return 1 if failures else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-http-errors", action="store_true")
    args = parser.parse_args()
    with disposable_db() as dsn:
        seed(dsn)
        return exercise(dsn, args.require_http_errors)


if __name__ == "__main__":
    raise SystemExit(main())
