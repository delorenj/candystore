"""CANDYS-87: /summary/* must answer a busy day, and must fail with a response.

The 2026-11-29 heatmap (441,562 events) took 72 s row-by-row and then closed the
connection when the 5 s statement_timeout fired inside the handler.
"""
from __future__ import annotations

import json
import os
import socket

import psycopg2
import pytest

from candystore import main
from candystore.db import cursor, insert_event
from candystore.query import PROJECT_LABEL_EXPR, _iso, by_project, heatmap
from candystore.summarize import UNRESOLVED_PROJECT
from tests.test_events_reliability import json_response, raw_get, statuses, wire_server

DAY = ("2026-05-24T00:00:00Z", "2026-05-25T00:00:00Z")


def _raw_insert(event_id: str, time: str, data_sql: str) -> None:
    with cursor() as cur:
        cur.execute(
            "INSERT INTO events (id, source, type, time, producer, service, domain, kind, "
            "data, raw) "
            f"VALUES (%s, 'urn:t', 'x.y', %s, 'p', 's', 'cli', 'event', {data_sql}, '{{}}'::jsonb)",
            (event_id, time),
        )


def _seed(sample_event):
    """Every key-shape PROJECT_EXPR can read, plus shapes it must survive."""
    shapes = [
        {},  # sample defaults: project + working_directory resolve to candystore
        {"project": "other", "working_directory": "/tmp/scratch-clone-99"},  # unassigned
        {"working_directory": "", "payload": {"cwd": "/home/delorenj/code/33GOD/bloodbank"}},
        {"working_directory": None, "project": "", "repo": "BloodBank"},  # alias, case-folded
        {"working_directory": None, "project": None, "slug": "James-Brennan"},
        {"working_directory": None, "project": {"name": "James Brennan"}},  # object-as-text
        {"working_directory": None, "project": None, "payload": "not-an-object"},
    ]
    for index, data in enumerate(shapes):
        event = sample_event(
            id=f"550e8400-e29b-41d4-a716-4466554400{index:02d}",
            time=f"2026-05-24T{10 + index % 3:02d}:30:00Z",
            data=data,
        )
        # sample_event.update() cannot remove a default key; null it explicitly.
        for key, value in data.items():
            event["data"][key] = value
        if "project" not in data:
            event["data"].pop("project", None)
        assert insert_event(event)
    _raw_insert("550e8400-e29b-41d4-a716-4466554499a0", "2026-05-24T12:00:00Z", "NULL")
    _raw_insert("550e8400-e29b-41d4-a716-4466554499a1", "2026-05-24T12:05:00Z", "'[1, 2]'::jsonb")
    _raw_insert("550e8400-e29b-41d4-a716-4466554499a2", "2026-05-24T12:06:00Z", "'\"str\"'::jsonb")


def test_project_buckets_match_row_level_resolution(db, project_map, sample_event):
    """The grouped-then-resolved query is the same answer as PROJECT_EXPR per row,
    for every shape of `data` -- including NULL, array and scalar documents."""
    _seed(sample_event)
    with cursor() as cur:
        cur.execute(
            f"SELECT DATE_TRUNC('hour', time), {PROJECT_LABEL_EXPR}, COUNT(*) FROM events "
            "WHERE time >= %s AND time <= %s GROUP BY 1, 2",
            DAY,
        )
        expected = {(_iso(row[0]), row[1]): row[2] for row in cur.fetchall()}
        cur.execute(
            f"SELECT {PROJECT_LABEL_EXPR}, COUNT(*) FROM events "
            "WHERE time >= %s AND time <= %s GROUP BY 1",
            DAY,
        )
        expected_total = dict(cur.fetchall())

    assert sum(expected.values()) == 10
    rows = heatmap(group_by="project", from_time=DAY[0], to_time=DAY[1])
    got = {}
    for row in rows:
        got[(row["hour"], row["bucket"])] = row["count"]
        assert row["project"] == row["bucket"]
    assert got == expected
    # Ordered newest hour first, biggest bucket first within an hour.
    assert [r["hour"] for r in rows] == sorted((r["hour"] for r in rows), reverse=True)

    totals = {row["project"]: row["count"] for row in by_project(*DAY)}
    assert totals == expected_total
    assert {"candystore", "bb", "james-brennan", UNRESOLVED_PROJECT} <= set(totals)
    assert list(totals.values()) == sorted(totals.values(), reverse=True)


SUMMARY_PATHS = [
    "/summary/heatmap?group=project",
    "/summary/heatmap?group=cli",
    "/summary/daily",
    "/summary/by-cli",
    "/summary/by-project",
]


def test_summary_routes_answer_json(db, project_map, sample_event):
    _seed(sample_event)
    with wire_server() as server:
        for path in SUMMARY_PATHS:
            body = json_response(
                raw_get(server, f"{path}{'&' if '?' in path else '?'}from={DAY[0]}&to={DAY[1]}"),
                200,
            )
            assert body, path
        heat = json_response(
            raw_get(server, f"/summary/heatmap?group=project&from={DAY[0]}&to={DAY[1]}"), 200
        )
        assert heat["group_by"] == "project" and sum(b["count"] for b in heat["buckets"]) == 10


@pytest.mark.parametrize("path", SUMMARY_PATHS)
def test_summary_statement_timeout_is_a_503_not_a_dropped_connection(
    path, db, project_map, sample_event, monkeypatch
):
    """A REAL canceled statement (an events lock against a 100 ms cap), on every route."""
    assert insert_event(sample_event())
    lock = psycopg2.connect(os.environ["DATABASE_URL"], connect_timeout=2)
    try:
        with lock.cursor() as cur:
            cur.execute("SET statement_timeout = '1s'")
            cur.execute("LOCK TABLE events IN ACCESS EXCLUSIVE MODE")
        monkeypatch.setenv("CANDYSTORE_STATEMENT_TIMEOUT_MS", "100")
        with wire_server() as server:
            raw = raw_get(server, path)
    finally:
        lock.rollback()
        lock.close()
    assert statuses(raw) == [503]
    body = json_response(raw, 503)
    assert body == {"error": "summary query unavailable; retry later"}
    for marker in (b"SELECT ", b"postgresql://", b"events"):
        assert marker not in raw


def test_summary_refused_connection_is_a_503(monkeypatch):
    with socket.socket() as refused:
        refused.bind(("127.0.0.1", 0))
        port = refused.getsockname()[1]
        monkeypatch.setenv(
            "DATABASE_URL",
            f"postgresql://fixture@127.0.0.1:{port}/candystore_test?connect_timeout=2",
        )
        with wire_server() as server:
            assert json_response(raw_get(server, "/summary/heatmap"), 503) == {
                "error": "summary query unavailable; retry later"
            }


def test_summary_bad_window_is_a_400(db):
    with wire_server() as server:
        for path in SUMMARY_PATHS:
            sep = "&" if "?" in path else "?"
            body = json_response(raw_get(server, f"{path}{sep}from=not-a-time"), 400)
            assert body == {"error": "invalid summary window"}


def test_summary_unexpected_fault_is_a_500(monkeypatch):
    def boom(_qs):
        raise RuntimeError("secret internal detail")

    monkeypatch.setitem(main.SUMMARY_ROUTES, "/summary/daily", boom)
    with wire_server() as server:
        raw = raw_get(server, "/summary/daily")
    assert json.loads(raw.partition(b"\r\n\r\n")[2]) == {"error": "summary response failed"}
    assert statuses(raw) == [500] and b"secret" not in raw


def test_non_uuid_event_id_is_a_404_not_a_dropped_connection(db):
    """/events/<id>[/raw|/summary] with an id that is not a UUID answered by
    dropping the connection (InvalidTextRepresentation escaped the handler)."""
    with wire_server() as server:
        for suffix in ("", "/raw", "/summary"):
            raw = raw_get(server, f"/events/local-2f77aa3f{suffix}")
            assert statuses(raw) == [404], suffix
