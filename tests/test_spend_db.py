"""The spend sweep and reports against a real (disposable) database.

Events are written to `events` the way the trail receives them, then
`spend.sweep` folds them in. Plane is a stub: no test reaches the network.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from candystore import spend, spend_report
from candystore.db import cursor, insert_event
from tests.test_events_reliability import json_response, raw_get, wire_server

PREFIXES = {"AAI", "CANDYS"}
S1 = "11111111-aaaa-4aaa-8aaa-111111111111"  # works AAI-10, whose parent is AAI-1
S2 = "22222222-bbbb-4bbb-8bbb-222222222222"  # no ticket anywhere
S3 = "33333333-cccc-4ccc-8ccc-333333333333"  # a child of S1
S4 = "44444444-dddd-4ddd-8ddd-444444444444"  # its first turn arrives late


def ago(**kw) -> datetime:
    return datetime.now(UTC).replace(microsecond=0) - timedelta(**kw)


def put(sample_event, event_type, data, when, domain="llm"):
    event = sample_event(
        id=str(uuid.uuid4()), type=event_type, domain=domain, time=when.isoformat(),
        data=data, actor={},
    )
    event["data"] = data  # sample_event merges defaults into data; the trail does not
    assert insert_event(event)
    return event["id"]


def usage(sample_event, n, session, when, *, route="automaticai/personal/claude-opus-5.5",
          billing="subscription", family="automaticai/auto", quota=0, ratio=1, outcome="completed",
          latency=1000, extra=None):
    data = {
        "schema_version": 1, "usage_id": f"newapi-log:{n}", "gateway_log_id": n,
        "request_id": f"req-{n}", "occurred_at": when.isoformat().replace("+00:00", "Z"),
        "provider": "anthropic", "account_id": "claude-personal", "billing_class": billing,
        "route": route, "requested_model": "automaticai/auto", "session_id": session,
        "outcome": outcome, "status_code": 200 if outcome == "completed" else 500,
        "latency_ms": latency,
        "usage": {
            "input_tokens": 1000, "uncached_input_tokens": 10, "cache_read_input_tokens": 900,
            "cache_write_input_tokens": 90, "output_tokens": 100, "reasoning_output_tokens": 0,
        },
        "attribution": {
            "group": "aai-personal", "family": family, "upstream_cost_usd": None,
            "billed_quota": quota, "group_ratio": ratio,
        },
    }
    data.update(extra or {})
    return put(sample_event, spend.USAGE_TYPE, data, when)


def turn(sample_event, session, prompt, when, branch="main", n=1):
    return put(
        sample_event, spend.TURN_STARTED_TYPE,
        {"thread_id": session, "turn_id": f"{session}:turn:{n}", "prompt_text": prompt,
         "git_branch": branch},
        when, domain="conversation",
    )


class FakePlane:
    """AAI-10 is a sub-issue of AAI-1 (size M); CANDYS-5 is a top-level ticket."""

    tickets = {
        "AAI-10": spend.Ticket("AAI-10", True, "Build feature", "AAI-1", None),
        "AAI-1": spend.Ticket("AAI-1", True, "Feature epic", None, "M"),
        "CANDYS-5": spend.Ticket("CANDYS-5", True, "Candy ticket", None, None),
    }

    def __init__(self):
        self.calls = []

    def __call__(self, ref):
        self.calls.append(ref)
        return self.tickets.get(ref) or spend.Ticket(ref, False)


def run_sweep(plane=None, **kw):
    return spend.sweep(fetch=plane or FakePlane(), prefixes=PREFIXES, page=2, **kw)


@pytest.fixture
def trail(db, sample_event):
    """Four sessions: a ticket sub-issue, a conversation with no ticket, a
    child of the first, and one whose first turn is not on the trail yet."""
    turn(sample_event, S1, "AAI-10 - build the feature", ago(hours=5))
    usage(sample_event, 1, S1, ago(hours=4), billing="metered", quota=1_000_000, ratio=1,
          extra={"routing": {"strategy": "metered", "strategy_hash": "aabbccddeeff",
                             "role": "coder", "mode": "auto"}})
    usage(sample_event, 2, S1, ago(hours=4, minutes=-1), billing="metered", quota=500_000,
          ratio=1, latency=3000, outcome="failed",
          extra={"routing": {"strategy": "metered", "strategy_hash": "aabbccddeeff",
                             "role": "coder", "mode": "auto"}})
    usage(sample_event, 3, S1, ago(hours=3), latency=2000)
    turn(sample_event, S2, "just chatting about nothing in particular", ago(hours=5))
    usage(sample_event, 4, S2, ago(hours=3), route="automaticai/personal/claude-sonnet-5.5")
    usage(sample_event, 5, S3, ago(hours=2), billing="metered", quota=250_000, ratio=1,
          extra={"task": {"parent_session_id": S1, "agent_id": "agent-xyz"}})
    usage(sample_event, 6, S4, ago(hours=2))
    usage(sample_event, 7, None, ago(hours=1), billing="free", family=None,
          route="openrouter/x:free")
    return sample_event


def facts(cur, *cols, where="TRUE"):
    cur.execute(f"SELECT {', '.join(cols)} FROM llm_spend_fact WHERE {where} ORDER BY usage_id")
    return cur.fetchall()


def test_sweep_builds_facts_roots_and_values(trail):
    plane = FakePlane()
    report = run_sweep(plane)
    assert report["facts_upserted"] == 7 and report["events_scanned"] == 7
    with cursor() as cur:
        rows = {r[0]: r[1:] for r in facts(cur, "usage_id", "root_ref", "strategy", "cost_usd",
                                          "cost_basis", "strategy_hash", "role")}
        # S1 works AAI-10, which Plane says is a sub-issue of AAI-1: the root is AAI-1.
        s1_roots = {rows[f"newapi-log:{n}"][0] for n in (1, 2, 3)}
        assert s1_roots == {"AAI-1"}
        # S3 is a child of S1: same root through lineage.
        assert rows["newapi-log:5"][0] == "AAI-1"
        # A conversation with no ticket roots at itself; so does one whose turn is missing.
        assert rows["newapi-log:4"][0] == f"session:{S2}"
        assert rows["newapi-log:6"][0] == f"session:{S4}"
        assert rows["newapi-log:7"][0] is None  # no session, no root
        # Cost: derived from quota (metered), null (subscription), zero (free).
        assert rows["newapi-log:1"][2:4] == (Decimal2("2.00000000"), "derived_quota")
        assert rows["newapi-log:3"][2:4] == (None, "subscription")
        assert rows["newapi-log:7"][2:4] == (Decimal2("0"), "free")
        # Strategy: from the routing object when present, else the family.
        assert rows["newapi-log:1"][1] == "metered" and rows["newapi-log:1"][4] == "aabbccddeeff"
        assert rows["newapi-log:3"][1] == "auto" and rows["newapi-log:3"][4] is None
        assert rows["newapi-log:7"][1] is None

        cur.execute("SELECT root_ref, kind, title FROM llm_root ORDER BY root_ref")
        roots = {r[0]: r[1:] for r in cur.fetchall()}
        assert roots["AAI-1"] == ("ticket", "Feature epic")
        assert roots[f"session:{S2}"][0] == "session"
        assert roots[f"session:{S2}"][1].startswith("just chatting")
        assert "AAI-10" not in roots  # rolled up, not a root

        cur.execute("SELECT root_ref, kind, value, source FROM task_value ORDER BY root_ref")
        assert cur.fetchall() == [("AAI-1", "fib", 3, "plane_size")]
    assert set(plane.calls) == {"AAI-10", "AAI-1"}


def Decimal2(text):  # noqa: N802 - reads as a literal in the asserts above
    from decimal import Decimal

    return Decimal(text)


def test_a_second_sweep_changes_nothing_and_asks_plane_nothing(trail):
    run_sweep()
    with cursor() as cur:
        before = (facts(cur, "usage_id", "root_ref", "cost_usd"),)
        cur.execute("SELECT count(*) FROM llm_root")
        roots = cur.fetchone()[0]
    plane = FakePlane()
    again = run_sweep(plane)
    assert plane.calls == []  # the ticket cache is fresh
    with cursor() as cur:
        assert (facts(cur, "usage_id", "root_ref", "cost_usd"),) == before
        cur.execute("SELECT count(*) FROM llm_root")
        assert cur.fetchone()[0] == roots
    assert again["facts_upserted"] <= 7


def test_incremental_sweep_picks_up_only_new_events_and_late_turns(trail):
    run_sweep()
    # S4's first turn arrives after its first request, and one request is new.
    turn(trail, S4, "CANDYS-5 - the late ticket", ago(hours=3))
    usage(trail, 8, S1, ago(minutes=1))
    report = run_sweep()
    assert report["events_scanned"] <= 8
    with cursor() as cur:
        assert facts(cur, "root_ref", where="usage_id = 'newapi-log:8'") == [("AAI-1",)]
        assert facts(cur, "root_ref", where="usage_id = 'newapi-log:6'") == [("CANDYS-5",)]
        cur.execute("SELECT root_ref FROM llm_root WHERE root_ref = %s", (f"session:{S4}",))
        assert cur.fetchall() == []  # the abandoned conversation root is gone
        cur.execute("SELECT root_ref FROM llm_root WHERE root_ref = 'CANDYS-5'")
        assert cur.fetchall() == [("CANDYS-5",)]


def test_plane_outage_leaves_leaf_roots_that_the_next_sweep_walks_up(trail):
    def down(ref):
        raise spend.PlaneError("down")

    report = spend.sweep(fetch=down, prefixes=PREFIXES)
    assert report["plane_fetched"] == 0 and report["plane_errors"] >= 1
    with cursor() as cur:
        assert facts(cur, "root_ref", where="usage_id = 'newapi-log:1'") == [("AAI-10",)]
    run_sweep()
    with cursor() as cur:
        assert facts(cur, "root_ref", where="usage_id = 'newapi-log:1'") == [("AAI-1",)]
        cur.execute("SELECT 1 FROM llm_root WHERE root_ref = 'AAI-10'")
        assert cur.fetchall() == []


def test_a_tagged_request_keeps_its_own_ticket_and_the_session_follows_the_tags(db, sample_event):
    # The session's turn names AAI-10, but its requests are tagged: the tag outranks the prompt
    # (ladder rung 1), the most common tag speaks for untagged requests, and a request tagged
    # with a different ticket keeps that one.
    turn(sample_event, S1, "AAI-10 - the session's own ticket", ago(hours=5))
    usage(sample_event, 1, S1, ago(hours=4))
    usage(sample_event, 2, S1, ago(hours=3), extra={"task": {"ref": "CANDYS-5"}})
    usage(sample_event, 3, S1, ago(hours=2), extra={"task": {"ref": "CANDYS-5"}})
    usage(sample_event, 4, S1, ago(hours=1), extra={"task": {"ref": "AAI-10"}})
    usage(sample_event, 5, None, ago(hours=1), extra={"task": {"ref": "caNDYS-5"}})
    run_sweep()
    with cursor() as cur:
        got = dict(facts(cur, "usage_id", "root_ref"))
        cur.execute("SELECT resolved_by FROM llm_session_root WHERE session_id = %s", (S1,))
        resolved_by = cur.fetchone()[0]
    assert resolved_by == "task_ref"
    assert got == {
        "newapi-log:1": "CANDYS-5", "newapi-log:2": "CANDYS-5", "newapi-log:3": "CANDYS-5",
        "newapi-log:4": "AAI-1", "newapi-log:5": "CANDYS-5",
    }


def test_since_rereads_old_events_the_watermark_would_skip(db, sample_event):
    usage(sample_event, 1, S2, ago(days=3))
    run_sweep()
    with cursor() as cur:
        cur.execute("UPDATE llm_sweep_state SET watermark_received_at = now() + interval '1 hour'")
    usage(sample_event, 2, S2, ago(days=5))  # old by event time, newly received
    run_sweep()
    with cursor() as cur:
        assert facts(cur, "usage_id") == [("newapi-log:1",)]
    run_sweep(since="30d")
    with cursor() as cur:
        assert facts(cur, "usage_id") == [("newapi-log:1",), ("newapi-log:2",)]


def test_sweep_holds_an_advisory_lock(db):
    import psycopg2

    from candystore import db as dbmod

    conn = psycopg2.connect(dbmod.database_url())
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_lock(hashtext(%s))", (spend.SWEEP_LOCK,))
        assert run_sweep() == {"skipped": "another sweep holds the lock"}
    finally:
        conn.close()


# --- values ----------------------------------------------------------------------------------


def test_value_precedence_human_over_agent_over_plane_and_newest_within_a_source(db):
    def put_value(i, source, value, when, kind="fib"):
        with cursor() as cur:
            cur.execute(
                "INSERT INTO task_value (id, root_ref, kind, value, source, set_by, set_at)"
                " VALUES (%s, 'AAI-1', %s, %s, %s, 'x', %s)",
                (str(uuid.UUID(int=i)), kind, value, source, when),
            )

    def latest(kind="fib"):
        with cursor() as cur:
            cur.execute(
                "SELECT value, source FROM task_value_latest"
                " WHERE root_ref = 'AAI-1' AND kind = %s",
                (kind,),
            )
            return cur.fetchall()

    put_value(1, "plane_size", 3, ago(days=3))
    assert latest() == [(3, "plane_size")]
    put_value(2, "agent", 5, ago(days=2))
    assert latest() == [(5, "agent")]
    put_value(3, "agent", 8, ago(days=1))  # newest agent wins within its source
    assert latest() == [(8, "agent")]
    put_value(4, "human", 2, ago(days=9))  # an old human value still beats a newer agent
    assert latest() == [(2, "human")]
    put_value(5, "human", 13, ago(days=1))
    assert latest() == [(13, "human")]
    put_value(6, "plane_size", 8, ago(minutes=1), kind="points")  # kinds are independent
    assert latest("points") == [(8, "plane_size")] and latest() == [(13, "human")]


def test_set_value_emits_the_fact_then_projects_it_once(db):
    emitted = []
    result = spend.set_value(
        "aai-1", 5, kind="fib", by="jarad", basis="two services and a migration",
        emit=lambda data, event_id, source, by: emitted.append((data, event_id, source, by)),
    )
    (data, event_id, source, by), = emitted
    assert data == {
        "schema_version": 1, "root_ref": "AAI-1", "kind": "fib", "value": 5, "source": "human",
        "by": "jarad", "basis": "two services and a migration",
    }
    assert (source, by) == ("human", "jarad")
    assert (result["event_id"], result["projected"]) == (event_id, True)
    with cursor() as cur:
        cur.execute("SELECT id::text, root_ref, kind, value, source, set_by, note FROM task_value")
        assert cur.fetchall() == [
            (event_id, "AAI-1", "fib", 5, "human", "jarad", "two services and a migration")
        ]


def test_the_sweep_projects_annotations_from_the_trail_exactly_once(db, sample_event):
    when = ago(hours=1)
    event_id = put(
        sample_event, spend.ANNOTATED_TYPE,
        {"schema_version": 1, "root_ref": "CANDYS-5", "kind": "points", "value": 4,
         "source": "agent", "by": "agent:claude-code:abc", "basis": None},
        when,
    )
    bad = put(  # off-contract facts are not projected
        sample_event, spend.ANNOTATED_TYPE,
        {"schema_version": 1, "root_ref": "CANDYS-5", "kind": "fib", "value": 4,
         "source": "agent", "by": "agent:x", "basis": None},
        when,
    )
    assert bad != event_id
    first = run_sweep()
    second = run_sweep()
    assert first["annotations_projected"] == 1 and second["annotations_projected"] == 0
    with cursor() as cur:
        cur.execute("SELECT id::text, root_ref, kind, value, source FROM task_value")
        assert cur.fetchall() == [(event_id, "CANDYS-5", "points", 4, "agent")]


# --- reports ---------------------------------------------------------------------------------


def test_strategy_report_has_the_contract_shape_and_apportions_value(trail):
    run_sweep()
    spend.set_value("AAI-1", 8, by="jarad", emit=lambda *a: None)
    with spend_report.read_cursor() as cur:
        report = spend_report.strategy_report(cur, "7d")
    assert set(report) == {"since", "until", "rows"}
    keys = {
        "strategy", "strategy_hash", "role", "route", "requests", "ok", "errors", "cost_usd",
        "input_tokens", "cache_read_tokens", "output_tokens", "p50_latency_ms", "roots",
        "value_points", "usd_per_point",
    }
    assert all(set(r) == keys for r in report["rows"])
    # Explicit and free traffic has no strategy and is not a routing arm.
    assert {r["strategy"] for r in report["rows"]} == {"auto", "metered"}
    rows = {(r["strategy"], r["strategy_hash"], r["role"], r["route"]): r for r in report["rows"]}
    metered = rows[("metered", "aabbccddeeff", "coder", "automaticai/personal/claude-opus-5.5")]
    assert (metered["requests"], metered["ok"], metered["errors"]) == (2, 1, 1)
    assert metered["cost_usd"] == 3.0  # 1_000_000 + 500_000 quota at ratio 1
    assert metered["input_tokens"] == 2000 and metered["cache_read_tokens"] == 1800
    assert metered["output_tokens"] == 200 and metered["p50_latency_ms"] == 1000
    assert metered["roots"] == 1
    # AAI-1 (8 points) is shared out by cost across the groups that worked on it.
    arm_points = sum(r["value_points"] or 0 for r in report["rows"])
    assert arm_points == pytest.approx(8.0)
    assert metered["value_points"] is not None and metered["usd_per_point"] is not None
    # No value on the S2 conversation: its group reports null points, not zero.
    sonnet = next(r for r in report["rows"] if r["route"].endswith("sonnet-5.5"))
    assert sonnet["value_points"] is None and sonnet["usd_per_point"] is None


def test_top_by_each_dimension_and_root_report(trail):
    run_sweep()
    spend.set_value("AAI-1", 5, by="jarad", emit=lambda *a: None)
    with spend_report.read_cursor() as cur:
        by_root = spend_report.top_report(cur, "7d", "root")
        by_strategy = spend_report.top_report(cur, "7d", "strategy", sort="requests")
        by_route = spend_report.top_report(cur, "7d", "route", limit=1)
        by_role = spend_report.top_report(cur, "7d", "role")
        report = spend_report.root_report(cur, "AAI-1")
        via_child = spend_report.root_report(cur, "AAI-10")
        missing = spend_report.root_report(cur, "NOPE-1")
    first = by_root["rows"][0]
    assert first["key"] == "AAI-1" and first["kind"] == "ticket"
    assert first["title"] == "Feature epic" and first["value_points"] == 5.0
    assert first["cost_usd"] == 3.5 and first["usd_per_point"] == pytest.approx(0.7)
    assert {r["key"] for r in by_root["rows"]} >= {"AAI-1", f"session:{S2}", None}
    assert by_strategy["rows"][0]["key"] == "auto"
    assert len(by_route["rows"]) == 1
    assert {r["key"] for r in by_role["rows"]} == {"coder", None}
    for bad in ({"by": "color"}, {"sort": "vibes"}, {"limit": 0}):
        with pytest.raises(ValueError), spend_report.read_cursor() as cur:
            spend_report.top_report(cur, "7d", **{"by": "root", **bad})

    assert report["root_ref"] == "AAI-1" and report["totals"]["requests"] == 4
    assert report["totals"]["value_points"] == 5.0
    assert {r["key"] for r in report["by_session"]} == {S1, S3}
    assert {r["key"] for r in report["by_strategy"]} == {"auto", "metered"}
    assert report["values"][0]["source"] == "human"
    assert via_child["root_ref"] == "AAI-1" and via_child["queried_ref"] == "AAI-10"
    assert missing is None


def test_the_http_surface_is_read_only_json_with_bounded_errors(trail):
    run_sweep()
    with wire_server() as server:
        ok = json_response(raw_get(server, "/spend/strategy?since=7d"), 200)
        assert ok["rows"] and set(ok) == {"since", "until", "rows"}
        top = json_response(raw_get(server, "/spend/top?since=7d&by=route&limit=2"), 200)
        assert top["by"] == "route" and len(top["rows"]) == 2
        root = json_response(raw_get(server, "/spend/root/AAI-1"), 200)
        assert root["totals"]["requests"] == 4
        encoded = json_response(raw_get(server, f"/spend/root/session%3A{S2}"), 200)
        assert encoded["kind"] == "session"
        assert json_response(raw_get(server, "/spend/root/NOPE-1"), 404)["error"]
        assert json_response(raw_get(server, "/spend/top?by=color"), 400)["error"]
        assert json_response(raw_get(server, "/spend/top?limit=abc"), 400)["error"]
        assert json_response(raw_get(server, "/spend/strategy?since=whenever"), 400)["error"]


def test_report_json_round_trips(trail):
    run_sweep()
    with spend_report.read_cursor() as cur:
        json.dumps(spend_report.root_report(cur, "AAI-1"), default=str)
        json.dumps(spend_report.strategy_report(cur, "24h"))
