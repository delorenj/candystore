from __future__ import annotations

import os
import subprocess
import sys
import time

import psycopg2
import pytest
from psycopg2.extensions import make_dsn

from candystore import db as db_module
from candystore import migrate_received_at


def test_online_index_and_boot_replay(db):
    dsn = os.environ["CANDYSTORE_TEST_DATABASE_URL"]
    assert migrate_received_at.run() in {"created", "already valid"}
    with psycopg2.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT indisvalid, pg_get_indexdef(indexrelid), oid "
            "FROM pg_index JOIN pg_class ON indexrelid = oid "
            "WHERE relname = 'idx_events_received_at'"
        )
        row = cur.fetchone()
        assert row is not None
        valid, definition, oid = row
        assert valid and definition == migrate_received_at.DEFINITION
    db_module.init_schema()
    assert migrate_received_at.run() == "already valid"
    with psycopg2.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute("SELECT oid FROM pg_class WHERE relname = 'idx_events_received_at'")
        row = cur.fetchone()
        assert row is not None and row[0] == oid


def test_online_index_repairs_invalid_interrupted_build(db):
    dsn = os.environ["CANDYSTORE_TEST_DATABASE_URL"]
    migrate_received_at.run()
    # Model PostgreSQL's catalog state following an interrupted concurrent
    # build. No test ever drops a production index: `db` validates the target.
    with psycopg2.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE pg_index SET indisvalid = false "
            "WHERE indexrelid = 'idx_events_received_at'::regclass"
        )
    assert migrate_received_at.run() == "created (recovered invalid build)"
    with psycopg2.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT indisvalid FROM pg_index "
            "WHERE indexrelid = 'idx_events_received_at'::regclass"
        )
        assert cur.fetchone() == (True,)


def test_overlapping_process_refuses_without_deadlock(db):
    """Synchronize on a real CIC wait, not a simulated advisory-lock holder."""
    dsn = os.environ["CANDYSTORE_TEST_DATABASE_URL"]
    admin = psycopg2.connect(dsn)
    admin.autocommit = True
    writer = psycopg2.connect(dsn)
    processes = []
    try:
        with admin.cursor() as cur:
            # `db` has verified the disposable target; only its test index is removed.
            cur.execute(
                "DROP INDEX CONCURRENTLY IF EXISTS "  # sql-guard: reviewed
                "public.idx_events_received_at"
            )
        with writer.cursor() as cur:
            cur.execute("UPDATE public.events SET received_at = received_at WHERE false")
        env = os.environ.copy()
        env["DATABASE_URL"] = make_dsn(dsn, application_name="candys55-first")
        first = subprocess.Popen(
            [sys.executable, "-m", "candystore.migrate_received_at"],
            env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        processes.append(first)
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            with admin.cursor() as cur:
                cur.execute(
                    "SELECT p.phase FROM pg_stat_progress_create_index p "
                    "JOIN pg_stat_activity a ON a.pid = p.pid "
                    "WHERE a.application_name = 'candys55-first'"
                )
                if cur.fetchone() == ("waiting for writers before build",):
                    break
            time.sleep(0.02)
        else:
            pytest.fail("first runner never reached waiting for writers before build")
        env["DATABASE_URL"] = make_dsn(dsn, application_name="candys55-second")
        second = subprocess.Popen(
            [sys.executable, "-m", "candystore.migrate_received_at"],
            env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        processes.append(second)
        out, err = second.communicate(timeout=3)
        assert second.returncode != 0 and "another migrate:received-at runner is active" in err
        assert "DeadlockDetected" not in err, (out, err)
        assert first.poll() is None
        # Ordinary writes must still work while the first CIC waits.
        with psycopg2.connect(dsn) as ingest, ingest.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout = '1s'")
            cur.execute("UPDATE public.events SET received_at = received_at WHERE false")
        writer.rollback()
        out, err = first.communicate(timeout=10)
        assert first.returncode == 0 and "created" in out, (out, err)
        assert migrate_received_at.run() == "already valid"
        print("real CIC writer-wait: overlap refused; first completed; replay valid")
    finally:
        writer.close()
        for proc in processes:
            if proc.poll() is None:
                proc.kill()
                proc.communicate(timeout=5)
        admin.close()


def test_online_index_requires_explicit_target(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    try:
        migrate_received_at.run()
    except ValueError as exc:
        assert "DATABASE_URL" in str(exc)
    else:
        raise AssertionError("implicit target accepted")
