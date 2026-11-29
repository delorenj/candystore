"""Retention guards that need no database: bad input never reaches a connection."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from candystore import cli, retention


def _no_connect(monkeypatch):
    def refuse():
        raise AssertionError("validation must fail before any connection")
    monkeypatch.setattr(retention.db, "_connect", refuse)


@pytest.mark.parametrize(
    ("types", "days", "batch"),
    [
        ([], 30, 100),
        (["bloodbank.agent.tool.requested'; --"], 30, 100),
        (["bloodbank.agent.tool.requested"], 0, 100),
        (["bloodbank.agent.tool.requested"], 30, 0),
        (["bloodbank.agent.tool.requested"], 30, 50_001),
        # A family must stay inside one entity: never a whole domain or source.
        (["*"], 30, 100),
        (["bloodbank.*"], 30, 100),
        (["bloodbank.agent.*"], 30, 100),
        (["bloodbank.agent.tool*"], 30, 100),
        (["bloodbank.*.tool.completed"], 30, 100),
        (["bloodbank.agent.tool.*.x"], 30, 100),
    ],
)
def test_invalid_prune_input_is_rejected_before_connecting(monkeypatch, types, days, batch):
    _no_connect(monkeypatch)
    with pytest.raises(ValueError):
        retention.prune(types, days, Path("/nonexistent"), batch=batch)


@pytest.mark.parametrize(
    "selector", ["bloodbank.agent.tool.*", "bloodbank.agent.hook.*", "bloodbank.system.hook.*"]
)
def test_entity_families_are_valid_selectors(selector):
    assert retention._valid_selector(selector)


PRESENT = [
    "bloodbank.agent.hook.updated",
    "bloodbank.agent.tool.completed",
    "bloodbank.agent.tool.failed",
    "bloodbank.agent.tool.requested",
    "bloodbank.agent.toolkit.loaded",
    "bloodbank.llm.allowance.observed",
    "bloodbank.llm.usage.recorded",
    "bloodbank.system.hook.updated",
]


def test_family_resolves_every_present_sibling_and_nothing_else():
    assert retention.resolve_types(["bloodbank.agent.tool.*"], PRESENT) == [
        "bloodbank.agent.tool.completed",
        "bloodbank.agent.tool.failed",
        "bloodbank.agent.tool.requested",
    ]


def test_exact_types_pass_through_and_merge_with_families():
    assert retention.resolve_types(
        ["bloodbank.llm.allowance.observed", "bloodbank.agent.hook.*", "bloodbank.system.hook.*"],
        PRESENT,
    ) == [
        "bloodbank.agent.hook.updated",
        "bloodbank.llm.allowance.observed",
        "bloodbank.system.hook.updated",
    ]


def test_family_never_reaches_durable_usage_facts():
    resolved = retention.resolve_types(
        ["bloodbank.agent.tool.*", "bloodbank.agent.hook.*", "bloodbank.system.hook.*"], PRESENT
    )
    assert "bloodbank.llm.usage.recorded" not in resolved
    assert "bloodbank.llm.allowance.observed" not in resolved


class _FakeCursor:
    """Answers the three statements a dry run issues; records what it was asked."""

    def __init__(self, log):
        self.log = log
        self.result = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.log.append((sql, params))
        if "make_interval" in sql:
            now = datetime(2026, 11, 29, tzinfo=UTC)
            self.result = [(now - timedelta(days=params[0]), now)]
        elif sql == retention._DISTINCT_TYPES:
            self.result = [(t,) for t in PRESENT]
        elif "count(*)" in sql:
            self.result = [(t, 7) for t in params[0]]
        else:
            self.result = []

    def fetchone(self):
        return self.result[0]

    def fetchall(self):
        return self.result


class _FakeConn:
    def __init__(self):
        self.log = []

    def cursor(self):
        return _FakeCursor(self.log)

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


def test_dry_run_counts_the_resolved_family_not_the_raw_selector(monkeypatch):
    conn = _FakeConn()
    monkeypatch.setattr(retention.db, "_connect", lambda: conn)
    report = retention.prune(["bloodbank.agent.tool.*"], 30, Path("/nonexistent"), dry_run=True)
    assert report["eligible"] == {
        "bloodbank.agent.tool.completed": 7,
        "bloodbank.agent.tool.failed": 7,
        "bloodbank.agent.tool.requested": 7,
    }
    assert report["selectors"] == ["bloodbank.agent.tool.*"]
    counted = [params for sql, params in conn.log if "count(*)" in sql]
    assert counted and all("*" not in t for t in counted[0][0])


def test_exact_types_skip_the_type_scan(monkeypatch):
    conn = _FakeConn()
    monkeypatch.setattr(retention.db, "_connect", lambda: conn)
    report = retention.prune(["bloodbank.agent.tool.requested"], 30, Path("/x"), dry_run=True)
    assert report["types"] == ["bloodbank.agent.tool.requested"] and "selectors" not in report
    assert all(sql != retention._DISTINCT_TYPES for sql, _ in conn.log)


def test_rules_file_selectors_are_all_valid():
    rules = Path(__file__).resolve().parents[1] / ".candybars/candystore-event-retention/rules.txt"
    selectors = [
        line.split()[0]
        for line in rules.read_text().splitlines()
        if line.strip() and not line.startswith("#")
    ]
    assert selectors and all(retention._valid_selector(s) for s in selectors)
    assert not any(s.startswith("bloodbank.llm.usage") for s in selectors)


def test_cli_prune_parses_repeatable_types():
    args = cli.parser().parse_args(
        ["prune", "--type", "a.b.tool.requested", "--type", "a.b.tool.completed",
         "--older-than", "30", "--dry-run"]
    )
    assert args.types == ["a.b.tool.requested", "a.b.tool.completed"]
    assert args.older_than == 30 and args.dry_run and args.batch == 5000


def test_cli_prune_reports_validation_errors(monkeypatch, capsys):
    _no_connect(monkeypatch)
    assert cli.main(["prune", "--type", "x y", "--older-than", "30"]) == 1
    assert "event type" in capsys.readouterr().err
