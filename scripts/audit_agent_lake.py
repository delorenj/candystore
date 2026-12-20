"""Freeze the metadata-only result of cohort.sql; never reads raw event envelopes."""
from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

REQUEST = "bloodbank.agent.tool.requested"
RESULT = "bloodbank.agent.tool.completed"
REPLY = "bloodbank.conversation.turn.completed"


def summarize(doc):
    runs = []
    for run in doc["cohort"]:
        events = run["window_events"]
        usages = run["usage_events"]
        requests = [e for e in events if e["type"] == REQUEST]
        results = [e for e in events if e["type"] == RESULT]
        replies = [e for e in events if e["type"] == REPLY]
        rq = collections.Counter(e["tool_id"] for e in requests if e["tool_id"])
        rs = collections.Counter(e["tool_id"] for e in results if e["tool_id"])
        ids = rq.keys() | rs.keys()
        pairs = sum(rq[i] == 1 and rs[i] == 1 for i in ids)
        conflicts = sum(rq[i] > 1 or rs[i] > 1 for i in ids)
        errors = [e for e in results if e["tool_outcome"] in ("error", "failed", "failure")]
        successes = [e for e in results if e["tool_outcome"] in ("success", "succeeded", "ok")]
        # Same bounded session window is not proof that a later success fixed an error.
        recovery = any(
            (a["time"], a["id"]) < (b["time"], b["id"])
            for a in errors for b in successes
        )
        runs.append({
            "start_event_id": run["start_event_id"], "start_time": run["start_time"],
            "session_correlation_id": run["session_correlation_id"], "turn_id": run["turn_id"],
            "prompt_field_present": run["prompt_field_present"],
            "reply_field_present_window": sum(e["reply_present"] is True for e in replies),
            "reply_exact_turn_matches": sum(
                bool(run["turn_id"]) and e["turn_id"] == run["turn_id"] for e in replies
            ),
            "reply_events": len(replies), "tool_requests": len(requests),
            "tool_results": len(results),
            "tool_request_arguments_present": sum(e["arguments_present"] is True for e in requests),
            "tool_result_field_present": sum(e["result_present"] is True for e in results),
            "tool_pairs_unique_id": pairs, "tool_ids_conflicting": conflicts,
            "tool_requests_without_id": sum(not e["tool_id"] for e in requests),
            "tool_results_without_id": sum(not e["tool_id"] for e in results),
            "tool_request_ids_without_result": sum(rq[i] == 1 and not rs[i] for i in ids),
            "tool_result_ids_without_request": sum(rs[i] == 1 and not rq[i] for i in ids),
            "tool_success_results": len(successes), "tool_error_results": len(errors),
            "recovery_candidate_same_window": recovery,
            "usage_events": len(usages),
            "usage_field_present": sum(e["usage_present"] for e in usages),
            "usage_request_id_present": sum(e["request_id_present"] for e in usages),
            "child_session_coverage": "unavailable_not_queried",
            "independent_outcome": "unavailable_not_queried",
            "window_event_cap_reached": len(events) >= doc["event_cap_sentinel"],
            "usage_event_cap_reached": len(usages) >= doc["event_cap_sentinel"],
            "window_event_refs": [e["id"] for e in events],
            "usage_event_refs": [e["id"] for e in usages],
        })
    keys = ("version", "snapshot", "snapshot_transaction_started_at", "as_of",
            "candidate_start_scan_cap", "event_cap_sentinel")
    return {k: doc[k] for k in keys} | {"cohort": runs}


def main():
    if len(sys.argv) != 3:
        raise SystemExit("usage: audit_agent_lake.py METADATA_JSON OUTPUT_JSON")
    data = json.loads(Path(sys.argv[1]).read_text())
    output = summarize(data)
    Path(sys.argv[2]).write_text(json.dumps(output, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
