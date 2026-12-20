from scripts.audit_agent_lake import summarize


def event(kind, eid, time, **values):
    return {"id": eid, "time": time, "type": kind, "tool_id": None,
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
    data = document([event(req, "1", "1", tool_id="x"), event(req, "2", "2", tool_id="x"),
                     event(res, "3", "3", tool_id="x"), event(req, "4", "4"),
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
    data = document([event(req, "1", "1", tool_id="a", arguments_present=True),
                     event(res, "2", "2", tool_id="a", tool_outcome="error"),
                     event(res, "3", "3", tool_id="b", tool_outcome="success"),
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
