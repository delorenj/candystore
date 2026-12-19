"""Pure tests for the LLM spend model: attribution helpers, cost derivation,
fact derivation, the root ladder, the Plane walk and value validation. No
database (tests/test_spend_db.py covers the sweep and the reports)."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from candystore import spend
from candystore import spend_attribution as attr

NOW = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)
PREFIXES = {"AAI", "CANDYS", "HOLOC", "33GOD"}


# --- attribution (the vendored atom) ---------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "refs"),
    [
        ("work on AAI-123 and CANDYS-87 please", ["AAI-123", "CANDYS-87"]),
        ("33GOD-167 starts with a digit", ["33GOD-167"]),
        ("AAI-123 AAI-123 again", ["AAI-123"]),
        ("encode as UTF-8 please", ["UTF-8"]),  # shaped like one; the prefix check gates it
        ("no ticket here, just utf-8 and 2026-12", []),
        ("", []),
        (None, []),
    ],
)
def test_prompt_refs(text, refs):
    assert attr.prompt_refs(text) == refs


def test_unknown_prefixes_are_not_tickets():
    # UTF-8 and SHA-256 look like keys; only a registered prefix makes one real.
    refs = attr.prompt_refs("encode as UTF-8, hash SHA-256, fix AAI-9")
    assert attr.first_known(refs, PREFIXES) == "AAI-9"
    assert attr.first_known(attr.prompt_refs("UTF-8 only"), PREFIXES) is None


@pytest.mark.parametrize(
    ("branch", "refs"),
    [
        ("holoc-102-genesis-provisioning-replies", ["HOLOC-102"]),
        ("feat/AAI-12-thing", ["AAI-12"]),
        ("main", []),
        (None, []),
        ("claude/utf-8-fix", ["UTF-8"]),
    ],
)
def test_branch_refs(branch, refs):
    assert attr.branch_refs(branch) == refs


@pytest.mark.parametrize(
    ("prompt", "ref"),
    [
        ("AAI-123 - Fix the thing", "AAI-123"),
        ("AAI-123 — Fix the thing", "AAI-123"),
        ("Triage the ticket AAI-7 at size M (policy x)", "AAI-7"),
        ("Triage the ticket that just entered Todo on the AAI board: AAI-8 now", "AAI-8"),
        ("please look at AAI-123", None),  # anchored heads only
        (None, None),
    ],
)
def test_ticket_ref_is_anchored(prompt, ref):
    assert attr.ticket_ref(prompt) == ref


def test_normalize_ticket():
    assert attr.normalize_ticket(" aai-123 ") == "AAI-123"
    assert attr.normalize_ticket("a-slug-not-ticket") is None
    assert attr.normalize_ticket("AAI-123 and more") is None
    assert attr.normalize_ticket(None) is None
    assert attr.normalize_ticket(5) is None


def test_session_roots_follow_parents_with_cycle_and_depth_guards():
    parents = {"c": "b", "b": "a", "a": None, "x": "y", "y": "x", "orphan": "missing"}
    roots = attr.session_roots(parents)
    assert roots["c"] == roots["b"] == roots["a"] == "a"
    assert roots["orphan"] == "orphan"  # a parent we never saw is not followed
    assert roots["x"] in ("x", "y") and roots["y"] == roots["x"]  # cycle terminates
    deep = {f"s{i}": f"s{i + 1}" for i in range(100)}
    chain = attr.walk_parents("s0", deep.get)
    assert len(chain) == attr.MAX_DEPTH + 1


def test_vendored_ticket_pattern_matches_candybar_when_present():
    """token_collect.py in candybar was the first home of this pattern. While it
    keeps its own copy the two must agree."""
    path = Path.home() / "code/33GOD/candybar/src/candybar/token_collect.py"
    if not path.is_file():
        pytest.skip("candybar checkout not present")
    spec = importlib.util.spec_from_file_location("candybar_token_collect", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # its dataclasses resolve their module by name
    try:
        spec.loader.exec_module(module)
    except Exception as exc:  # noqa: BLE001 - an import-time dependency of candybar's
        pytest.skip(f"token_collect not importable here: {exc}")
    finally:
        sys.modules.pop(spec.name, None)
    assert module.TICKET.pattern == attr.TICKET.pattern
    for prompt in ("AAI-1 - x", "Triage the ticket AAI-2 at size XL (p)", "see AAI-3", None):
        assert module.ticket_ref(prompt) == attr.ticket_ref(prompt)
    assert attr.PLANE_SIZE_POINTS == {"XS": 1, "S": 2, "M": 3, "L": 5, "XL": 8, "XXL": 13}


# --- cost ------------------------------------------------------------------------------------


def test_cost_upstream_reported_wins():
    usd, basis = spend.derive_cost(
        "metered", {"upstream_cost_usd": 0.0123, "billed_quota": 999, "group_ratio": 1}
    )
    assert (usd, basis) == (Decimal("0.0123"), "upstream_reported")


def test_cost_derived_from_quota_and_group_ratio():
    usd, basis = spend.derive_cost("metered", {"billed_quota": 500_000, "group_ratio": 2})
    assert basis == "derived_quota"
    assert usd == Decimal("0.50000000")  # 500000 / 500000 / 2
    usd, _ = spend.derive_cost("metered", {"billed_quota": 4_042_892, "group_ratio": 1})
    assert usd == Decimal("8.08578400")


@pytest.mark.parametrize(
    "attribution",
    [{"billed_quota": 500_000, "group_ratio": 0}, {"billed_quota": 500_000}, {"group_ratio": 1}],
)
def test_metered_without_a_usable_ratio_or_quota_has_no_cost(attribution):
    assert spend.derive_cost("metered", attribution) == (None, None)


def test_subscription_is_null_not_zero_and_free_is_zero():
    assert spend.derive_cost("subscription", {"billed_quota": 0, "group_ratio": 1}) == (
        None, "subscription",
    )
    assert spend.derive_cost("free", {}) == (Decimal(0), "free")
    assert spend.derive_cost("client", {"billed_quota": 9437, "group_ratio": 1}) == (None, None)


def test_a_cost_object_on_the_event_is_believed():
    assert spend.derive_cost(
        "subscription", {"upstream_cost_usd": 5}, {"usd": 0.5, "basis": "upstream_reported"}
    ) == (Decimal("0.5"), "upstream_reported")
    assert spend.derive_cost("metered", {}, {"usd": None, "basis": "subscription"}) == (
        None, "subscription",
    )


# --- facts -----------------------------------------------------------------------------------


def usage(**overrides):
    data = {
        "schema_version": 1,
        "usage_id": "newapi-log:1",
        "gateway_log_id": 1,
        "request_id": "req-1",
        "occurred_at": "2026-12-19T11:00:00Z",
        "provider": "anthropic",
        "account_id": "claude-personal",
        "billing_class": "subscription",
        "route": "automaticai/personal/claude-opus-5.5",
        "requested_model": "automaticai/auto",
        "session_id": "3ce5037e-f633-4eca-ab61-43bb6a8fb405",
        "outcome": "completed",
        "status_code": 200,
        "latency_ms": 3000,
        "effective_effort": "high",
        "usage": {
            "input_tokens": 100, "output_tokens": 7, "uncached_input_tokens": 2,
            "cache_read_input_tokens": 90, "cache_write_input_tokens": 8,
            "reasoning_output_tokens": 3,
        },
        "attribution": {
            "group": "aai-personal", "family": "automaticai/auto", "upstream_cost_usd": None,
            "billed_quota": 0, "group_ratio": 1,
        },
    }
    data.update(overrides)
    return data


def fact(data):
    return spend.fact_from_event("11111111-1111-4111-8111-111111111111", NOW, NOW, data)


def test_old_row_derives_strategy_from_family_and_has_no_hash():
    f = fact(usage())
    assert f["strategy"] == "auto"
    assert f["strategy_hash"] is None
    assert f["mode"] == "auto"
    assert f["role"] is None
    assert (f["cost_usd"], f["cost_basis"]) == (None, "subscription")
    assert f["input_tokens"] == 100 and f["cache_read"] == 90 and f["cache_write"] == 8
    assert f["reasoning_tokens"] == 3 and f["effort"] == "high"
    assert f["time"] == datetime(2026, 12, 19, 11, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("family", "strategy"),
    [
        ("automaticai/auto", "auto"),
        ("automaticai/ipm-auto", "ipm-auto"),
        ("automaticai/genesis/auto", "genesis/auto"),
        (None, None),
    ],
)
def test_family_to_strategy(family, strategy):
    data = usage()
    data["attribution"]["family"] = family
    assert fact(data)["strategy"] == strategy


def test_explicit_and_free_rows_are_not_auto():
    data = usage(billing_class="free")
    data["attribution"]["family"] = None
    f = fact(data)
    assert f["strategy"] is None and f["mode"] == "free"
    assert (f["cost_usd"], f["cost_basis"]) == (Decimal(0), "free")
    data = usage(billing_class="client")
    data["attribution"]["family"] = None
    assert fact(data)["mode"] == "explicit"


def test_routing_task_and_cost_objects_override_derivation():
    data = usage(
        routing={
            "requested_model": "automaticai/metered/auto", "mode": "auto", "strategy": "metered",
            "strategy_hash": "a1b2c3d4e5f6", "role": "coder", "role_source": "header",
            "rung": 2, "tier": "mid", "effort": "xhigh", "policy_version": "v3",
            "decision_id": "dec-9",
        },
        task={
            "ref": "aai-123", "agent_id": "abdb81d1ce44aa035", "parent_session_id": "parent-0001",
        },
        cost={"usd": 0.01, "basis": "upstream_reported"},
    )
    f = fact(data)
    assert f["strategy"] == "metered" and f["strategy_hash"] == "a1b2c3d4e5f6"
    assert f["role"] == "coder" and f["role_source"] == "header"
    assert f["rung"] == "2" and f["tier"] == "mid" and f["effort"] == "xhigh"
    assert f["requested_model"] == "automaticai/metered/auto"
    assert f["task_ref"] == "AAI-123" and f["agent_id"] == "abdb81d1ce44aa035"
    assert f["parent_session_id"] == "parent-0001"
    assert (f["cost_usd"], f["cost_basis"]) == (Decimal("0.01"), "upstream_reported")


def test_a_slug_task_ref_is_not_a_root_and_a_self_parent_is_dropped():
    data = usage(task={"ref": "some-short-slug", "parent_session_id": usage()["session_id"]})
    f = fact(data)
    assert f["task_ref"] is None and f["parent_session_id"] is None


def test_row_without_usage_id_is_skipped():
    assert fact(usage(usage_id=None)) is None


# --- ladder ----------------------------------------------------------------------------------


class Stub(spend.Sources):
    def __init__(self, infos=None, turns=None, invocations=None):
        self.infos = infos or {}
        self.turns = turns or {}
        self.invocations = invocations or {}

    def session_info(self, session_id):
        return self.infos.get(session_id, spend.SessionInfo())

    def turn1(self, session_id):
        return self.turns.get(session_id)

    def invocation_parent(self, invocation_id):
        return self.invocations.get(invocation_id)


def test_rung1_task_ref_beats_everything():
    stub = Stub(
        infos={"s1": spend.SessionInfo(task_ref="AAI-1")},
        turns={"s1": spend.Turn("AAI-2 - something", "holoc-3-x")},
    )
    res = spend.resolve_session("s1", stub, PREFIXES)
    assert (res.leaf_ref, res.resolved_by) == ("AAI-1", "task_ref")


def test_rung2_orders_anchored_prompt_then_branch_then_prompt_token():
    anchored = Stub(turns={"s": spend.Turn("AAI-2 - do it", "holoc-3-x")})
    assert spend.resolve_session("s", anchored, PREFIXES).leaf_ref == "AAI-2"
    branch = Stub(turns={"s": spend.Turn("fix CANDYS-9 please", "holoc-3-x")})
    res = spend.resolve_session("s", branch, PREFIXES)
    assert (res.leaf_ref, res.resolved_by) == ("HOLOC-3", "turn1:branch")
    token = Stub(turns={"s": spend.Turn("fix CANDYS-9 please", "main")})
    res = spend.resolve_session("s", token, PREFIXES)
    assert (res.leaf_ref, res.resolved_by) == ("CANDYS-9", "turn1:prompt")


def test_rung2_ignores_unregistered_prefixes():
    stub = Stub(turns={"s": spend.Turn("encode as UTF-8 and SHA-256", "claude/utf-8-fix")})
    res = spend.resolve_session("s", stub, PREFIXES)
    assert res.leaf_ref is None and res.root_session == "s" and res.resolved_by == "session"


def test_rung3_lineage_through_parent_session_and_invocations():
    stub = Stub(
        infos={"child": spend.SessionInfo(parent_session_id="parent")},
        turns={"parent": spend.Turn("AAI-5 - parent task", None)},
    )
    res = spend.resolve_session("child", stub, PREFIXES)
    assert (res.leaf_ref, res.resolved_by, res.parent_session_id) == (
        "AAI-5", "lineage:turn1:prompt", "parent",
    )
    # A Claude subagent: its own session id or its agent id is an invocation id.
    by_invocation = Stub(
        infos={"sub": spend.SessionInfo(agent_ids=("agent-a",))},
        invocations={"agent-a": "top"},
        turns={"top": spend.Turn(None, "feat/aai-6-x")},
    )
    res = spend.resolve_session("sub", by_invocation, PREFIXES)
    assert (res.leaf_ref, res.resolved_by) == ("AAI-6", "lineage:turn1:branch")
    direct = Stub(invocations={"sub": "top"}, turns={"top": spend.Turn("AAI-7 - x", None)})
    assert spend.resolve_session("sub", direct, PREFIXES).leaf_ref == "AAI-7"


def test_lineage_cycle_and_depth_terminate_in_a_session_root():
    cyc = Stub(invocations={"a": "b", "b": "a"})
    res = spend.resolve_session("a", cyc, PREFIXES)
    assert res.leaf_ref is None and res.root_session == "b"
    deep = Stub(invocations={f"s{i}": f"s{i + 1}" for i in range(200)})
    res = spend.resolve_session("s0", deep, PREFIXES)
    assert res.leaf_ref is None and res.root_session == f"s{attr.MAX_DEPTH}"


def test_rung5_fallback_is_the_root_conversation_with_a_one_line_title():
    long_prompt = "Please\n  refactor   the   whole thing " + "x" * 300
    stub = Stub(
        infos={"child": spend.SessionInfo(parent_session_id="top")},
        turns={"top": spend.Turn(long_prompt, "main")},
    )
    res = spend.resolve_session("child", stub, PREFIXES)
    assert res.leaf_ref is None and res.root_session == "top" and res.resolved_by == "session"
    assert res.title.startswith("Please refactor the whole thing")
    assert len(res.title) <= spend.TITLE_CHARS and "\n" not in res.title


# --- Plane walk ------------------------------------------------------------------------------


def ticket(ref, parent=None, size=None, found=True, age=timedelta(0)):
    return spend.Ticket(ref, found, f"title {ref}", parent, size, NOW - age)


def test_top_of_walks_to_the_topmost_known_ancestor():
    tickets = {"C-1": ticket("C-1", "B-1"), "B-1": ticket("B-1", "A-1"), "A-1": ticket("A-1")}
    assert spend.top_of("C-1", tickets) == "A-1"
    assert spend.top_of("A-1", tickets) == "A-1"
    assert spend.top_of("Z-9", tickets) == "Z-9"  # unknown stays itself
    # An unfetched parent is the best known top until it is fetched.
    assert spend.top_of("C-1", {"C-1": ticket("C-1", "B-1")}) == "B-1"
    loop = {"A-1": ticket("A-1", "B-1"), "B-1": ticket("B-1", "A-1")}
    assert spend.top_of("A-1", loop) in ("A-1", "B-1")


def test_ensure_tickets_fetches_the_parent_chain_within_budget():
    chain = {"C-1": "B-1", "B-1": "A-1", "A-1": None}
    calls = []

    def fetch(ref):
        calls.append(ref)
        return ticket(ref, chain[ref], size="M" if ref == "A-1" else None)

    tickets = {}
    written, stats = spend.ensure_tickets(
        ["C-1"], tickets, fetch, now=NOW, max_lookups=10, budget_s=60
    )
    assert calls == ["C-1", "B-1", "A-1"] and stats["fetched"] == 3 and stats["deferred"] == 0
    assert spend.top_of("C-1", tickets) == "A-1" and len(written) == 3
    # Fresh cache: nothing to do.
    calls.clear()
    spend.ensure_tickets(["C-1"], tickets, fetch, now=NOW, max_lookups=10, budget_s=60)
    assert calls == []


def test_ensure_tickets_caps_lookups_and_defers_the_rest():
    fetch = lambda ref: ticket(ref)  # noqa: E731
    tickets = {}
    _, stats = spend.ensure_tickets(
        [f"T-{i}" for i in range(10)], tickets, fetch, now=NOW, max_lookups=4, budget_s=60
    )
    assert stats["fetched"] == 4 and stats["deferred"] == 6


def test_ensure_tickets_skips_failures_and_aborts_when_plane_is_down():
    def down(ref):
        raise spend.PlaneError("down")

    tickets = {}
    written, stats = spend.ensure_tickets(
        [f"T-{i}" for i in range(20)], tickets, down, now=NOW, max_lookups=100, budget_s=60
    )
    assert written == [] and tickets == {}
    assert stats["errors"] <= spend.PLANE_ABORT_AFTER + 2 * spend.PLANE_WORKERS


def test_stale_entries_are_refetched_by_ttl():
    old_found = ticket("A-1", age=spend.TICKET_FOUND_TTL + timedelta(hours=1))
    old_missing = ticket("B-1", found=False, age=spend.TICKET_MISSING_TTL + timedelta(hours=1))
    fresh_missing = ticket("C-1", found=False, age=timedelta(hours=1))
    tickets = {"A-1": old_found, "B-1": old_missing, "C-1": fresh_missing}
    skip = set()
    assert spend.next_unfetched("A-1", tickets, NOW, skip) == "A-1"
    assert spend.next_unfetched("B-1", tickets, NOW, skip) == "B-1"
    assert spend.next_unfetched("C-1", tickets, NOW, skip) is None


class _Done:
    def __init__(self, stdout, returncode=0):
        self.stdout, self.returncode = stdout, returncode


def test_px_get_parses_found_missing_and_transport_failures(monkeypatch):
    warn = "px: the Agent Session Plane user is not on this board\n"
    body = {"ok": True, "ticket": {"name": "T", "parent_ref": "A-1", "size": "m"}}
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: _Done(warn + json.dumps(body)))
    got = spend.px_get("C-1")
    assert (got.found, got.parent_ref, got.size, got.title) == (True, "A-1", "M", "T")
    missing = {"ok": False, "error": "no ticket C-9 in workspace 33god"}
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: _Done(json.dumps(missing), 1))
    assert spend.px_get("C-9").found is False
    boom = {"ok": False, "error": "plane is on fire"}
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: _Done(json.dumps(boom), 1))
    with pytest.raises(spend.PlaneError):
        spend.px_get("C-1")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: _Done("not json", 1))
    with pytest.raises(spend.PlaneError):
        spend.px_get("C-1")

    def timeout(*a, **k):
        raise subprocess.TimeoutExpired("px", 1)

    monkeypatch.setattr(subprocess, "run", timeout)
    with pytest.raises(spend.PlaneError):
        spend.px_get("C-1")


# --- values ----------------------------------------------------------------------------------


@pytest.mark.parametrize("value", [1, 2, 3, 5, 8, 13, 21, "5", 5.0])
def test_fib_accepts_fibonacci_numbers(value):
    assert spend.validate_value("fib", value) == Decimal(str(value))


@pytest.mark.parametrize("value", [0, -3, 4, 7, 100, "x", None, True, float("nan")])
def test_fib_rejects_everything_else(value):
    with pytest.raises(ValueError):
        spend.validate_value("fib", value)


def test_points_and_complexity_take_any_positive_number():
    assert spend.validate_value("points", 4) == Decimal(4)
    assert spend.validate_value("complexity", "7.5") == Decimal("7.5")
    with pytest.raises(ValueError):
        spend.validate_value("complexity", 0)
    with pytest.raises(ValueError):
        spend.validate_value("t-shirt", 3)


def test_parse_by_maps_to_source():
    assert spend.parse_by("jarad") == ("human", "jarad")
    assert spend.parse_by("human:carrie") == ("human", "human:carrie")
    assert spend.parse_by("agent:claude-code:abc") == ("agent", "agent:claude-code:abc")
    for bad in ("", "agent:", "human:", "robot", "Jarad"):
        with pytest.raises(ValueError):
            spend.parse_by(bad)


def test_normalize_root():
    assert spend.normalize_root("aai-12") == "AAI-12"
    sid = "session:3ce5037e-f633-4eca-ab61-43bb6a8fb405"
    assert spend.normalize_root(sid) == sid
    for bad in ("", "session:short", "nope", None, "AAI-12; DROP"):
        with pytest.raises(ValueError):
            spend.normalize_root(bad)


def test_set_value_emits_before_projecting_and_validates_first(monkeypatch):
    emitted = []
    monkeypatch.setattr(spend.db, "cursor", lambda: pytest.fail("must not project here"))

    with pytest.raises(ValueError):
        spend.set_value("AAI-1", 4, by="jarad", emit=lambda *a: emitted.append(a))
    assert emitted == []

    def boom(*a):
        raise spend.EmitError("nats down")

    with pytest.raises(spend.EmitError):
        spend.set_value("AAI-1", 5, by="jarad", emit=boom)
