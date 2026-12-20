import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.audit_agent_lake import sanitize, summarize

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/evidence/CANDYS-91-agent-lake"


def event(kind, eid, time, **values):
    return {"id": eid, "time": time, "type": kind, "tool_group": None,
            "arguments_present": None, "result_present": None,
            "reply_present": None, "turn_id": None, "tool_outcome": None} | values


def document(events, usages=()):
    return {"version": "v", "snapshot": "s", "snapshot_transaction_started_at": "t",
            "as_of": "t", "candidate_start_scan_cap": 500, "event_cap_sentinel": 201,
            "cohort": [{"start_event_id": "start", "start_time": "0",
                        "session_correlation_id": "session", "turn_id": "turn1",
                        "prompt_field_present": False, "window_events": events,
                        "usage_events": list(usages)}]}


def test_duplicates_remain_conflicts_and_missing_id_is_not_pair():
    req = "bloodbank.agent.tool.requested"
    res = "bloodbank.agent.tool.completed"
    data = document([event(req, "1", "1", tool_group="x"), event(req, "2", "2", tool_group="x"),
                     event(res, "3", "3", tool_group="x"), event(req, "4", "4"),
                     event(res, "5", "5")])
    row = summarize(data)["cohort"][0]
    assert row["tool_pairs_unique_id"] == 0
    assert row["tool_ids_conflicting"] == 1
    assert row["tool_requests_without_id"] == row["tool_results_without_id"] == 1
    assert row["independent_outcome"] == "unavailable_not_queried"


def test_recovery_is_candidate_and_exact_turn_is_distinct_from_window():
    req = "bloodbank.agent.tool.requested"
    res = "bloodbank.agent.tool.completed"
    reply = "bloodbank.conversation.turn.completed"
    data = document([event(req, "1", "1", tool_group="a", arguments_present=True),
                     event(res, "2", "2", tool_group="a", tool_outcome="error"),
                     event(res, "3", "3", tool_group="b", tool_outcome="success"),
                     event(reply, "4", "4", turn_id="turn2", reply_present=True)])
    row = summarize(data)["cohort"][0]
    assert row["recovery_candidate_same_window"]
    assert row["reply_field_present_window"] == 1 and row["reply_exact_turn_matches"] == 0
    assert row["tool_pairs_unique_id"] == 1 and row["tool_result_ids_without_request"] == 1
    assert row["child_session_coverage"] == "unavailable_not_queried"


def test_limit_markers_and_unknown_are_not_empty_success():
    doc = document([event("other", str(i), str(i)) for i in range(201)])
    doc["cohort"][0]["usage_events"] = [{"id": str(i), "usage_present": False,
                                           "request_id_present": False} for i in range(201)]
    row = summarize(doc)["cohort"][0]
    assert row["window_event_cap_reached"] and row["usage_event_cap_reached"]
    assert not row["prompt_field_present"]
    assert row["independent_outcome"] == "unavailable_not_queried"


def test_sanitizer_preserves_equivalence_and_rejects_extra_payload():
    raw = document([event("bloodbank.agent.tool.requested", "1", "1"),
                    event("bloodbank.agent.tool.completed", "2", "2")])
    for e in raw["cohort"][0]["window_events"]:
        e.pop("tool_group")
        e["tool_id"] = "private-tool-id"
        e["tool_id_present"] = True
    clean = sanitize(raw)
    events = clean["cohort"][0]["window_events"]
    assert events[0]["tool_group"] == events[1]["tool_group"] == "g0001"
    assert "private-tool-id" not in json.dumps(clean)
    raw["cohort"][0]["window_events"][0]["payload"] = "private"
    with pytest.raises(ValueError):
        sanitize(raw)


def test_offline_entrypoint_reproduces_original_summary(tmp_path):
    out = tmp_path / "summary.json"
    subprocess.run([sys.executable, str(ROOT / "scripts/audit_agent_lake.py"),
                    str(EVIDENCE / "input.json"), str(out)], check=True, cwd=ROOT)
    assert out.read_bytes() == (EVIDENCE / "cohort.json").read_bytes()
    rows = json.loads(out.read_text())["cohort"]
    assert len(rows) == 25
    totals = {k: sum(r[k] for r in rows) for k in (
        "tool_requests", "tool_results", "tool_pairs_unique_id", "tool_ids_conflicting",
        "tool_success_results", "tool_error_results", "reply_events", "reply_exact_turn_matches",
        "usage_events", "recovery_candidate_same_window",
    )}
    assert totals == {"tool_requests": 317, "tool_results": 314, "tool_pairs_unique_id": 312,
                      "tool_ids_conflicting": 0, "tool_success_results": 299,
                      "tool_error_results": 15, "reply_events": 18,
                      "reply_exact_turn_matches": 9, "usage_events": 9,
                      "recovery_candidate_same_window": 7}


def test_supplemental_source_evidence_is_bounded_and_metadata_only():
    doc = json.loads((EVIDENCE / "sources.json").read_text())
    runs = doc["cohort"]
    assert len(runs) == 25
    assert {r["start_event_id"] for r in runs} == {
        r["start_event_id"] for r in json.loads((EVIDENCE / "input.json").read_text())["cohort"]
    }
    assert sum(len(r["events"]) for r in runs) == 14
    assert sum(len(r["parent_matches"]) for r in runs) == 0
    assert sum(len(r["spend"]) for r in runs) == 9
    assert sum(any(e["parent_invocation_nonempty"] for e in r["events"]) for r in runs) == 3
    for run in runs:
        assert set(run) == {"start_event_id", "events", "parent_matches", "spend"}
        assert all(len(run[k]) < doc["sentinel"] for k in ("events", "parent_matches", "spend"))
        for e in run["events"]:
            assert set(e) == {"id", "time", "type", "parent_invocation_key",
                              "parent_invocation_nonempty", "self_parent", "agent_id_present",
                              "subagent_hook"}
        for e in run["spend"]:
            assert set(e) == {"event_id", "time", "parent_present", "self_parent", "agent_present"}


def test_frozen_event_schema_is_strictly_metadata_only():
    data = json.loads((EVIDENCE / "input.json").read_text())
    assert set(data) == {"as_of", "candidate_start_scan_cap", "cohort", "event_cap_sentinel",
                         "snapshot", "snapshot_transaction_started_at", "version"}
    assert len(data["cohort"]) == 25
    for run in data["cohort"]:
        assert set(run) == {"prompt_field_present", "session_correlation_id", "start_event_id",
                            "start_time", "turn_id", "usage_events", "window_events"}
        assert re.fullmatch(r"[0-9a-f-]{36}", run["start_event_id"])
        for e in run["window_events"]:
            assert set(e) == {"arguments_present", "id", "reply_present", "result_present",
                              "time", "tool_group", "tool_id_present", "tool_outcome",
                              "turn_id", "type"}
            assert re.fullmatch(r"[0-9a-f-]{36}", e["id"])
            assert e["tool_group"] is None or re.fullmatch(r"g[0-9]{4}", e["tool_group"])
            assert e["tool_outcome"] in (None, "success", "succeeded", "ok", "failure",
                                          "failed", "error")
            assert e["type"] in ("bloodbank.agent.tool.requested",
                                 "bloodbank.agent.tool.completed",
                                 "bloodbank.conversation.turn.completed")
            for key in ("arguments_present", "reply_present", "result_present", "tool_id_present"):
                assert e[key] is None or isinstance(e[key], bool)
        for e in run["usage_events"]:
            assert set(e) == {"id", "request_id_present", "time", "type", "usage_present"}
            assert e["type"] == "bloodbank.llm.usage.recorded"
            assert isinstance(e["request_id_present"], bool)
            assert isinstance(e["usage_present"], bool)
