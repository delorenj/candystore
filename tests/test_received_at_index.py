from __future__ import annotations

import os

import psycopg2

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


def test_online_index_requires_explicit_target(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    try:
        migrate_received_at.run()
    except ValueError as exc:
        assert "DATABASE_URL" in str(exc)
    else:
        raise AssertionError("implicit target accepted")
