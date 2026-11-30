"""Regression proofs for CANDYS-86 review findings R1/R2."""
from __future__ import annotations

import json
import os
import re
import socket
import threading
from contextlib import contextmanager
from http.server import ThreadingHTTPServer

import psycopg2
import pytest

from candystore import main
from candystore.db import insert_event


@contextmanager
def wire_server(handler=main.Handler):
    class Server(ThreadingHTTPServer):
        def handle_error(self, request, client_address):
            # No traceback/payload in test receipts; any unhandled fault fails
            # the test after the server thread is joined.
            errors.append("unhandled handler exception")

    errors = []
    server = Server(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
        assert not thread.is_alive()
        assert errors == []


def raw_get(server, path):
    with socket.create_connection(("127.0.0.1", server.server_port), timeout=5) as sock:
        sock.sendall(f"GET {path} HTTP/1.0\r\nHost: fixture\r\n\r\n".encode())
        chunks = []
        size = 0
        while chunk := sock.recv(65536):
            size += len(chunk)
            assert size < 8 * 1024 * 1024
            chunks.append(chunk)
    return b"".join(chunks)


def statuses(raw):
    return [int(status) for status in re.findall(rb"HTTP/1\.0 (\d{3})", raw)]


def json_response(raw, expected_status):
    assert statuses(raw) == [expected_status]
    headers, separator, payload = raw.partition(b"\r\n\r\n")
    assert separator
    assert b"Content-Type: application/json" in headers
    length = re.search(rb"Content-Length: (\d+)", headers)
    assert length and len(payload) == int(length[1])
    return json.loads(payload)


def assert_unavailable(raw):
    body = json_response(raw, 503)
    assert body == {"error": "events query unavailable; retry later"}
    assert len(raw) < 2048
    for marker in (b"postgresql://", b"postgres://", b"SELECT ", b"127.0.0.1"):
        assert marker not in raw


def test_project_validation_database_failures(db, project_map, sample_event, monkeypatch):
    """Real refusal and real SQLSTATE 57014 at the registry lookup, plus recovery."""
    event = sample_event()
    assert insert_event(event)
    path = (
        "/events?from=2026-05-24T00:00:00Z&to=2026-05-25T00:00:00Z"
        "&project=candystore&limit=1000&total=1"
    )
    registry_errors = []
    original_registry = main.known_project_slugs

    def observed_registry():
        try:
            return original_registry()
        except psycopg2.Error as exc:
            registry_errors.append((type(exc).__name__, exc.pgcode))
            raise

    monkeypatch.setattr(main, "known_project_slugs", observed_registry)
    with wire_server() as server:
        healthy = json_response(raw_get(server, path), 200)
        assert [row["id"] for row in healthy["events"]] == [event["id"]]
        assert healthy["events"][0]["project"] == "candystore"
        assert healthy["total"] == 1 and not healthy["total_capped"]
        assert healthy["limit"] == 1000 and healthy["offset"] == 0
        assert healthy["window"] == {
            "from": "2026-05-24T00:00:00Z", "to": "2026-05-25T00:00:00Z",
        }

        # A bound, non-listening owned port refuses connections deterministically.
        with socket.socket() as refused:
            refused.bind(("127.0.0.1", 0))
            port = refused.getsockname()[1]
            with monkeypatch.context() as refusal:
                refusal.setenv(
                    "DATABASE_URL",
                    f"postgresql://fixture@127.0.0.1:{port}/candystore_test?connect_timeout=2",
                )
                for suffix in ("", "&project=candystore"):
                    assert_unavailable(raw_get(server, "/events?from=2026-05-24" + suffix))
        assert registry_errors == [("OperationalError", None)]

        # The db fixture supplies only its verified disposable DSN. Do not mock
        # QueryCanceled: an actual projects-table lock exhausts the 100ms cap.
        lock = psycopg2.connect(os.environ["DATABASE_URL"], connect_timeout=2)
        try:
            with lock.cursor() as cur:
                cur.execute("SET statement_timeout = '1s'")
                cur.execute("LOCK TABLE projects IN ACCESS EXCLUSIVE MODE")
            with monkeypatch.context() as cancellation:
                cancellation.setenv("CANDYSTORE_STATEMENT_TIMEOUT_MS", "100")
                assert_unavailable(raw_get(server, path))
        finally:
            lock.rollback()
            lock.close()
        assert registry_errors[-1] == ("QueryCanceled", "57014")

        # Exact full response comparison, not status-only or an empty-page pass.
        assert json_response(raw_get(server, path), 200) == healthy
        unknown = json_response(
            raw_get(server, path.replace("project=candystore", "project=missing")), 400,
        )
        assert unknown["error"] == "unknown project slug 'missing'"
        assert "hint" in unknown


@pytest.mark.parametrize(
    "mode,expected",
    [
        ("before-response", [500]),
        ("before-headers-flush", [500]),
        ("partial-headers-write", [200]),
        ("headers-written-then-raised", [200]),
        ("body-written-then-raised", [200]),
    ],
)
def test_events_send_faults_have_one_wire_status(mode, expected, monkeypatch):
    """Real handler/raw socket: retry only provably-unsent response buffers."""
    monkeypatch.setattr(main, "list_feed", lambda **_kwargs: {"events": []})
    calls = []
    completed = []
    injected = False

    class FaultHandler(main.Handler):
        def do_GET(self):
            original_write = self.wfile.write

            def write(data):
                nonlocal injected
                header = data.startswith(b"HTTP/")
                if not injected:
                    if header and mode == "partial-headers-write":
                        injected = True
                        original_write(data[:data.index(b"\r\n") + 2])
                        raise OSError("synthetic partial header write")
                    if (header and mode == "headers-written-then-raised") or (
                        not header and mode == "body-written-then-raised"
                    ):
                        injected = True
                        original_write(data)
                        raise OSError("synthetic completed write failure")
                return original_write(data)

            self.wfile.write = write
            try:
                super().do_GET()
            finally:
                completed.append({
                    "close": self.close_connection,
                    "buffer": b"".join(getattr(self, "_headers_buffer", [])),
                })

        def send_response(self, status, *args, **kwargs):
            nonlocal injected
            calls.append(status)
            if mode == "before-response" and not injected:
                injected = True
                raise OSError("synthetic before response creation")
            return super().send_response(status, *args, **kwargs)

        def end_headers(self):
            nonlocal injected
            if mode == "before-headers-flush" and not injected:
                injected = True
                raise OSError("synthetic buffered but unsent headers")
            return super().end_headers()

    with wire_server(FaultHandler) as server:
        raw = raw_get(server, "/events?from=2026-05-24&limit=1")
    assert injected
    assert statuses(raw) == expected
    assert len(completed) == 1 and completed[0]["close"]
    if expected == [500]:
        assert calls == [200, 500]
        assert completed[0]["buffer"] == b""
        assert json_response(raw, 500) == {"error": "events response failed"}
    else:
        assert calls == [200], "no second send_response after possible transmission"
        assert b"500" not in completed[0]["buffer"]
        if mode == "body-written-then-raised":
            assert json_response(raw, 200) == {"events": []}
