#!/usr/bin/env bash
# Disposable-only full checks and million-row benchmark. No production services.
set -euo pipefail
root=$(git rev-parse --show-toplevel)
cd "$root"
out="$root/docs/evidence/candys-55"
export DATABASE_URL='postgresql://candystore@received-at-tests.invalid:5432/unconfigured'
# Bound Docker's server-side fixture workload as well as the heavy client scope.
cid=$(docker run -d --rm --cpus=2 --memory=8g \
  -e POSTGRES_USER=candystore -e POSTGRES_PASSWORD=disposable-only \
  -e POSTGRES_DB=candystore_test -p 127.0.0.1::5432 pgvector/pgvector:pg16)
trap 'docker rm -f -v "$cid" >/dev/null 2>&1 || true' EXIT
export CANDYS55_PROBE_PORT
CANDYS55_PROBE_PORT=$(docker port "$cid" 5432/tcp | cut -d: -f2)
export CANDYSTORE_TEST_DATABASE_URL="postgresql://candystore:disposable-only@127.0.0.1:${CANDYS55_PROBE_PORT}/candystore_test"
export CANDYS31_TEST_DATABASE_URL="$CANDYSTORE_TEST_DATABASE_URL"
export CANDYSTORE_REQUIRE_DB=1
# A TCP connection proves the final server is reachable (the initdb server
# listens only on its Unix socket). Require vector and a second ready probe.
mise exec -- python -c '
import os, time, psycopg2
for attempt in range(90):
    try:
        conn = psycopg2.connect(os.environ["CANDYSTORE_TEST_DATABASE_URL"], connect_timeout=2)
        with conn.cursor() as cur:
            cur.execute("SELECT name FROM pg_available_extensions WHERE name = '\''vector'\''")
            assert cur.fetchone() == ("vector",)
        conn.close()
        time.sleep(1)
        conn = psycopg2.connect(os.environ["CANDYSTORE_TEST_DATABASE_URL"], connect_timeout=2)
        conn.close()
        break
    except psycopg2.OperationalError:
        time.sleep(1)
else:
    raise SystemExit("disposable PostgreSQL did not become ready")
'
printf 'Disposable pgvector/pgvector:pg16; container=%s loopback_port=%s\n' "$cid" "$CANDYS55_PROBE_PORT"
mise exec -- python -m pytest tests/ -v >"$out/pytest.txt" 2>&1
mise exec -- python -m pytest tests/test_received_at_index.py -v -s >"$out/concurrency.txt" 2>&1
mise run lint >"$out/lint.txt" 2>&1
DATABASE_URL="$CANDYSTORE_TEST_DATABASE_URL" mise run test:schema >"$out/schema.txt" 2>&1
mise run build:ui >"$out/web.txt" 2>&1
mise exec -- python "$out/benchmark.py" >"$out/benchmark.txt" 2>&1
printf 'All checks and benchmark passed; evidence in %s\n' "$out"
