"""Build the shared arrival-time index online, once, on an explicit database.

Invoke via `mise run migrate:received-at` after pointing DATABASE_URL at the
intended database. No boot path calls this module.
"""

from __future__ import annotations

import os
from pathlib import Path

import psycopg2

INDEX = "idx_events_received_at"
DEFINITION = "CREATE INDEX idx_events_received_at ON public.events USING btree (received_at, id)"
MIGRATION = Path(__file__).resolve().parent.parent / "migrations/012_received_at_index.sql"


def run() -> str:
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        raise ValueError("DATABASE_URL must explicitly name the target database")
    # A session lock serializes two runners, including the catalog check,
    # interrupted-build cleanup and concurrent build. Autocommit is mandatory.
    conn = psycopg2.connect(dsn, connect_timeout=5)
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            # A blocking lock SELECT owns a virtual transaction while waiting;
            # the concurrent index builder can wait on it and deadlock. Refuse
            # overlap in a completed autocommit statement instead.
            cur.execute("SELECT pg_try_advisory_lock(583624, 55)")
            if cur.fetchone() != (True,):
                raise RuntimeError(
                    "another migrate:received-at runner is active; retry after it exits"
                )
            try:
                cur.execute("SET lock_timeout = '5s'")
                cur.execute("SET statement_timeout = 0")
                cur.execute(
                    "SELECT i.indisvalid, pg_get_indexdef(c.oid) "
                    "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "JOIN pg_index i ON i.indexrelid = c.oid "
                    "WHERE n.nspname = 'public' AND c.relname = %s",
                    (INDEX,),
                )
                existing = cur.fetchone()
                if existing and existing[1] != DEFINITION:
                    raise RuntimeError(f"{INDEX} has unexpected definition: {existing[1]}")
                if existing and existing[0]:
                    return "already valid"
                if existing:
                    cur.execute(f"DROP INDEX CONCURRENTLY public.{INDEX}")
                cur.execute(MIGRATION.read_text(encoding="utf-8"))
                cur.execute(
                    "SELECT i.indisvalid, pg_get_indexdef(c.oid) "
                    "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "JOIN pg_index i ON i.indexrelid = c.oid "
                    "WHERE n.nspname = 'public' AND c.relname = %s",
                    (INDEX,),
                )
                if cur.fetchone() != (True, DEFINITION):
                    raise RuntimeError(f"{INDEX} was not built valid with the expected keys")
                return "created (recovered invalid build)" if existing else "created"
            finally:
                cur.execute("SELECT pg_advisory_unlock(583624, 55)")
    finally:
        conn.close()


def main() -> None:
    print(f"{INDEX}: {run()}")


if __name__ == "__main__":
    main()
