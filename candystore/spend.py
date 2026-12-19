"""LLM spend read model: one fact per settled gateway request, rolled up to the
root task that caused it, with a value (story point) attached.

`sweep` is the only writer of the fact tables. It reads
`bloodbank.llm.usage.recorded` by (type, time) with a received_at watermark,
never the whole 55 GB trail, and every write is an idempotent upsert, so a
rerun, an overlap and a crash are all safe. Reports live in spend_report.py.

Root ladder, per session (spend_attribution.py holds the pure parts):

1. the event's own ``task.ref`` when it is a ticket key;
2. the session's first ``bloodbank.conversation.turn.started`` (turn id ending
   ``:turn:1``): anchored dispatch/triage prompt head, then the git branch,
   then any ticket-shaped token in the prompt whose project prefix is a
   registered one;
3. lineage: ``task.parent_session_id``, or ``bloodbank.agent.invocation.started``
   ``invocation_id -> parent_invocation_id`` (Claude subagents), then the same
   rungs on the parent, to a depth of 32;
4. the Plane parent walk (``px task get <ref> --json``, cached) turns the found
   ticket into the top-most ancestor and mirrors its t-shirt size into
   ``task_value`` as source ``plane_size``;
5. otherwise the root conversation: ``session:<root session id>``.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
import time as _time
import uuid
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import psycopg2
from psycopg2.extras import execute_values

from candystore import db
from candystore import spend_attribution as attr
from candystore.context import since_time

logger = logging.getLogger("candystore.spend")

USAGE_TYPE = "bloodbank.llm.usage.recorded"
ANNOTATED_TYPE = "bloodbank.llm.task.annotated"
TURN_STARTED_TYPE = "bloodbank.conversation.turn.started"
INVOCATION_STARTED_TYPE = "bloodbank.agent.invocation.started"

# NewAPI quota units per USD (the gateway's constant; one USD is 500000 units
# at group ratio 1).
AAI_QUOTA_PER_USD = 500_000

DEFAULT_SINCE = "7d"
# An incremental sweep reads events whose arrival is after the watermark, from
# the (type, time) index no older than this before the watermark. A backfill
# older than that is folded in by `sweep --since`.
LOOKBACK = timedelta(hours=72)
OVERLAP = timedelta(minutes=2)
PAGE = 2000
SWEEP_STATEMENT_TIMEOUT_MS = 180_000
SWEEP_LOCK = "candystore.llm_spend_sweep"
SESSION_CHUNK = 300
FALLBACK_RETRY = timedelta(hours=6)
TITLE_CHARS = 120

TICKET_FOUND_TTL = timedelta(days=7)
TICKET_MISSING_TTL = timedelta(days=1)
PLANE_WORKERS = 4
PLANE_TIMEOUT_S = 30
PLANE_ABORT_AFTER = 5  # consecutive transport failures before the run stops asking

_SESSION_ROOT = re.compile(r"session:[A-Za-z0-9][A-Za-z0-9._:-]{7,127}")
_PLANE_NS = uuid.UUID("5d0b6d3e-7a3c-5c0e-9a52-0c5a3b6a4d11")

FACT_COLUMNS = (
    "usage_id", "event_id", "time", "received_at", "session_id", "agent_id",
    "strategy", "strategy_hash", "family", "role", "route", "account_id", "provider",
    "billing_class", "input_tokens", "cache_read", "cache_write", "output_tokens",
    "reasoning_tokens", "cost_usd", "cost_basis", "outcome", "status_code", "latency_ms",
    "mode", "requested_model", "role_source", "rung", "tier", "effort", "policy_version",
    "decision_id", "task_ref", "parent_session_id",
)


# --- fact derivation ---------------------------------------------------------------------------


def _text(value: Any) -> str | None:
    if value is None or isinstance(value, bool | dict | list):
        return None
    text = str(value).strip()
    return text or None


def _int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _num(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def _obj(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def derive_cost(
    billing_class: str | None, attribution: Mapping[str, Any], cost: Any = None
) -> tuple[Decimal | None, str | None]:
    """(usd, basis) for one request.

    An event that carries its own ``cost`` object is believed as given. Else:
    the upstream's reported figure; a metered row priced from the billed quota
    (quota / 500000 / group_ratio); a subscription row has no per-request cost
    (null, not zero); a free row costs 0.
    """
    if isinstance(cost, dict) and ("usd" in cost or "basis" in cost):
        return _num(cost.get("usd")), _text(cost.get("basis"))
    upstream = _num(attribution.get("upstream_cost_usd"))
    if upstream is not None:
        return upstream, "upstream_reported"
    quota = _num(attribution.get("billed_quota"))
    ratio = _num(attribution.get("group_ratio"))
    if billing_class == "metered" and quota is not None and ratio is not None and ratio > 0:
        usd = quota / AAI_QUOTA_PER_USD / ratio
        return usd.quantize(Decimal("0.00000001")), "derived_quota"
    if billing_class == "subscription":
        return None, "subscription"
    if billing_class == "free":
        return Decimal(0), "free"
    return None, None


def strategy_of_family(family: str | None) -> str | None:
    """`automaticai/auto` -> `auto`, `automaticai/genesis/auto` -> `genesis/auto`."""
    if not family:
        return None
    return family.removeprefix("automaticai/") or None


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def fact_from_event(
    event_id: str, received_at: datetime, event_time: datetime, data: Mapping[str, Any]
) -> dict[str, Any] | None:
    """One `llm_spend_fact` row (without root_ref) from a usage event's data.

    Uses the optional `routing` / `task` / `cost` objects when the event has
    them and derives the same facts from `attribution` and the old top-level
    fields when it does not, so a row from before the gateway shipped them is
    still attributed to its family.
    """
    usage_id = _text(data.get("usage_id"))
    if usage_id is None:
        return None
    attribution = _obj(data.get("attribution"))
    routing = _obj(data.get("routing"))
    task = _obj(data.get("task"))
    usage = _obj(data.get("usage"))
    billing_class = _text(data.get("billing_class"))
    family = _text(attribution.get("family"))

    strategy = _text(routing.get("strategy")) or strategy_of_family(family)
    mode = _text(routing.get("mode"))
    if mode is None:
        mode = "auto" if family else ("free" if billing_class == "free" else "explicit")
    usd, basis = derive_cost(billing_class, attribution, data.get("cost"))
    route = _text(data.get("route")) or _text(data.get("requested_model")) or "unknown"
    session_id = _text(data.get("session_id"))
    parent = _text(task.get("parent_session_id"))

    return {
        "usage_id": usage_id,
        "event_id": event_id,
        "time": _parse_time(data.get("occurred_at")) or event_time,
        "received_at": received_at,
        "session_id": session_id,
        "agent_id": _text(task.get("agent_id")),
        "strategy": strategy,
        "strategy_hash": _text(routing.get("strategy_hash")),
        "family": family,
        "role": _text(routing.get("role")),
        "route": route,
        "account_id": _text(data.get("account_id")),
        "provider": _text(data.get("provider")),
        "billing_class": billing_class,
        "input_tokens": _int(usage.get("input_tokens")),
        "cache_read": _int(usage.get("cache_read_input_tokens")),
        "cache_write": _int(usage.get("cache_write_input_tokens")),
        "output_tokens": _int(usage.get("output_tokens")),
        "reasoning_tokens": _int(usage.get("reasoning_output_tokens")),
        "cost_usd": usd,
        "cost_basis": basis,
        "outcome": _text(data.get("outcome")),
        "status_code": _int(data.get("status_code")),
        "latency_ms": _int(data.get("latency_ms")),
        "mode": mode,
        "requested_model": (
            _text(routing.get("requested_model")) or _text(data.get("requested_model"))
        ),
        "role_source": _text(routing.get("role_source")),
        "rung": _text(routing.get("rung")),
        "tier": _text(routing.get("tier")),
        "effort": _text(routing.get("effort")) or _text(data.get("effective_effort")),
        "policy_version": _text(routing.get("policy_version")),
        "decision_id": _text(routing.get("decision_id")),
        "task_ref": attr.normalize_ticket(task.get("ref")),
        "parent_session_id": parent if parent and parent != session_id else None,
    }


# --- root ladder -------------------------------------------------------------------------------


@dataclass(frozen=True)
class SessionInfo:
    """What the facts of one session say about its task."""

    task_ref: str | None = None  # the most frequent ticket key on its requests
    parent_session_id: str | None = None
    agent_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class Turn:
    prompt: str | None
    git_branch: str | None


@dataclass(frozen=True)
class Resolution:
    leaf_ref: str | None  # a ticket, before the Plane parent walk
    root_session: str  # top-most session reached; the root when no ticket is found
    resolved_by: str
    parent_session_id: str | None
    title: str | None = None  # title of a session root


class Sources:
    """Where the ladder reads. The sweep binds it to the database; tests bind a stub."""

    def session_info(self, session_id: str) -> SessionInfo:
        return SessionInfo()

    def turn1(self, session_id: str) -> Turn | None:
        return None

    def invocation_parent(self, invocation_id: str) -> str | None:
        return None


def ref_from_turn(turn: Turn, prefixes: set[str]) -> tuple[str, str] | None:
    """(ticket, how) from a session's first turn: the anchored dispatch/triage
    head, then the branch name, then any ticket-shaped token in the prompt. Every
    candidate must carry a registered project prefix (UTF-8 and SHA-256 are not
    tickets)."""
    anchored = attr.ticket_ref(turn.prompt)
    if anchored and (not prefixes or attr.prefix_of(anchored) in prefixes):
        return anchored, "turn1:prompt"
    from_branch = attr.first_known(attr.branch_refs(turn.git_branch), prefixes)
    if from_branch:
        return from_branch, "turn1:branch"
    from_prompt = attr.first_known(attr.prompt_refs(turn.prompt), prefixes)
    if from_prompt:
        return from_prompt, "turn1:prompt"
    return None


def resolve_session(session_id: str, sources: Sources, prefixes: set[str]) -> Resolution:
    chain = [session_id]
    direct_parent: str | None = None
    while True:
        cur = chain[-1]
        info = sources.session_info(cur)
        found: tuple[str, str] | None = None
        if info.task_ref:
            found = (info.task_ref, "task_ref")
        else:
            turn = sources.turn1(cur)
            if turn is not None:
                found = ref_from_turn(turn, prefixes)
        if found:
            ref, how = found
            label = how if cur == session_id else f"lineage:{how}"
            return Resolution(ref, cur, label, direct_parent)
        parent = info.parent_session_id
        if not parent:
            parent = sources.invocation_parent(cur)
        if not parent:
            for agent_id in info.agent_ids:
                parent = sources.invocation_parent(agent_id)
                if parent:
                    break
        if not parent or parent == cur or parent in chain or len(chain) > attr.MAX_DEPTH:
            break
        if direct_parent is None:
            direct_parent = parent
        chain.append(parent)
    root_session = chain[-1]
    turn = sources.turn1(root_session)
    return Resolution(
        None,
        root_session,
        "session",
        direct_parent,
        attr.title_of(turn.prompt, TITLE_CHARS) if turn else None,
    )


class DbSources(Sources):
    """Ladder sources over the database. Each answer is cached for the run."""

    def __init__(self, cur) -> None:
        self.cur = cur
        self._infos: dict[str, SessionInfo] = {}
        self._turns: dict[str, Turn | None] = {}
        self._invocations: dict[str, str | None] = {}

    def prefetch(self, session_ids: list[str]) -> None:
        missing = [s for s in session_ids if s not in self._infos]
        if not missing:
            return
        self.cur.execute(
            "SELECT session_id,"
            " mode() WITHIN GROUP (ORDER BY task_ref) FILTER (WHERE task_ref IS NOT NULL),"
            " mode() WITHIN GROUP (ORDER BY parent_session_id)"
            "   FILTER (WHERE parent_session_id IS NOT NULL),"
            " array_agg(DISTINCT agent_id) FILTER (WHERE agent_id IS NOT NULL)"
            " FROM llm_spend_fact WHERE session_id = ANY(%s) GROUP BY session_id",
            (missing,),
        )
        found = {
            sid: SessionInfo(task, parent, tuple(agents or ()))
            for sid, task, parent, agents in self.cur.fetchall()
        }
        for sid in missing:
            self._infos[sid] = found.get(sid, SessionInfo())

    def session_info(self, session_id: str) -> SessionInfo:
        if session_id not in self._infos:
            self.prefetch([session_id])
        return self._infos[session_id]

    def turn1(self, session_id: str) -> Turn | None:
        if session_id in self._turns:
            return self._turns[session_id]
        columns = "left(data->>'prompt_text', 4000), data->>'git_branch'"
        # `data @>` is served by the GIN index; both probes are a few ms.
        self.cur.execute(
            f"SELECT {columns} FROM events WHERE type = %s AND data @> %s::jsonb"
            " ORDER BY time LIMIT 1",
            (
                TURN_STARTED_TYPE,
                json.dumps({"thread_id": session_id, "turn_id": f"{session_id}:turn:1"}),
            ),
        )
        row = self.cur.fetchone()
        if row is None:
            # Codex and Hermes number turns differently: take the thread's first
            # turn, but only when its turns are not Claude-style `:turn:N` ones
            # whose turn 1 is simply missing.
            self.cur.execute(
                f"SELECT {columns} FROM events WHERE type = %s AND data @> %s::jsonb"
                " AND data->>'turn_id' !~ ':turn:[0-9]+$' ORDER BY time LIMIT 1",
                (TURN_STARTED_TYPE, json.dumps({"thread_id": session_id})),
            )
            row = self.cur.fetchone()
        self._turns[session_id] = Turn(row[0], row[1]) if row else None
        return self._turns[session_id]

    def invocation_parent(self, invocation_id: str) -> str | None:
        if invocation_id in self._invocations:
            return self._invocations[invocation_id]
        self.cur.execute(
            "SELECT data->>'parent_invocation_id' FROM events WHERE type = %s"
            " AND data @> %s::jsonb ORDER BY time LIMIT 1",
            (INVOCATION_STARTED_TYPE, json.dumps({"invocation_id": invocation_id})),
        )
        row = self.cur.fetchone()
        self._invocations[invocation_id] = _text(row[0]) if row else None
        return self._invocations[invocation_id]


# --- Plane parent walk -------------------------------------------------------------------------


class PlaneError(RuntimeError):
    """Plane could not be asked (not 'no such ticket')."""


@dataclass(frozen=True)
class Ticket:
    ref: str
    found: bool
    title: str | None = None
    parent_ref: str | None = None
    size: str | None = None
    fetched_at: datetime = field(default_factory=lambda: datetime.now(UTC))


def px_get(ref: str, *, timeout: float = PLANE_TIMEOUT_S) -> Ticket:
    """`px task get <ref> --json`, parsed. Raises PlaneError on transport failure."""
    px = shutil.which("px") or str(Path.home() / ".local/bin/px")
    try:
        done = subprocess.run(
            [px, "task", "get", ref, "--json"],
            capture_output=True, text=True, timeout=timeout, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise PlaneError(f"px unavailable: {type(exc).__name__}") from exc
    start = done.stdout.find("{")
    try:
        body = json.loads(done.stdout[start:]) if start >= 0 else None
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise PlaneError(f"px returned no JSON (exit {done.returncode})")
    if body.get("ok"):
        ticket = _obj(body.get("ticket"))
        size = _text(ticket.get("size"))
        return Ticket(
            ref,
            True,
            _text(ticket.get("name")),
            _text(ticket.get("parent_ref")),
            size.upper() if size else None,
        )
    if "no ticket" in str(body.get("error", "")).lower():
        return Ticket(ref, False)
    raise PlaneError("px reported an error")


def _stale(ticket: Ticket, now: datetime) -> bool:
    return now - ticket.fetched_at > (TICKET_FOUND_TTL if ticket.found else TICKET_MISSING_TTL)


def top_of(ref: str, tickets: Mapping[str, Ticket]) -> str:
    """The top-most known ancestor of `ref`; `ref` itself when nothing is known."""
    chain = [ref]
    cur = ref
    while len(chain) <= attr.MAX_DEPTH:
        ticket = tickets.get(cur)
        if ticket is None or not ticket.found or not ticket.parent_ref:
            return cur
        if ticket.parent_ref in chain:
            return cur
        chain.append(ticket.parent_ref)
        cur = ticket.parent_ref
    return cur


def next_unfetched(
    ref: str, tickets: Mapping[str, Ticket], now: datetime, skip: set[str]
) -> str | None:
    """The first ticket on `ref`'s parent chain that is missing or stale."""
    chain: list[str] = []
    cur: str | None = ref
    while cur and cur not in chain and len(chain) <= attr.MAX_DEPTH:
        chain.append(cur)
        ticket = tickets.get(cur)
        if (ticket is None or _stale(ticket, now)) and cur not in skip:
            return cur
        if ticket is None or not ticket.found:
            return None
        cur = ticket.parent_ref
    return None


def ensure_tickets(
    refs: Iterable[str],
    tickets: dict[str, Ticket],
    fetch: Callable[[str], Ticket],
    *,
    now: datetime,
    max_lookups: int,
    budget_s: float,
) -> tuple[list[Ticket], dict[str, int]]:
    """Fetch every missing or stale ticket on the chains of `refs`, within a
    lookup count and a wall-clock budget. Mutates `tickets`; returns the
    tickets written and counters."""
    refs = list(dict.fromkeys(refs))
    written: list[Ticket] = []
    stats = {"fetched": 0, "errors": 0, "deferred": 0}
    skip: set[str] = set()
    started = _time.monotonic()
    consecutive_errors = 0
    aborted = False

    def one(ref: str) -> Ticket | None:
        try:
            return fetch(ref)
        except PlaneError:
            return None

    while not aborted and stats["fetched"] + stats["errors"] < max_lookups:
        frontier = list(dict.fromkeys(
            r for r in (next_unfetched(ref, tickets, now, skip) for ref in refs) if r
        ))
        if not frontier or _time.monotonic() - started > budget_s:
            break
        frontier = frontier[: max_lookups - stats["fetched"] - stats["errors"]]
        step = PLANE_WORKERS * 2
        for i in range(0, len(frontier), step):
            group = frontier[i : i + step]
            with ThreadPoolExecutor(max_workers=PLANE_WORKERS) as pool:
                results = list(pool.map(one, group))
            for ref, result in zip(group, results, strict=True):
                if result is None:
                    stats["errors"] += 1
                    consecutive_errors += 1
                    skip.add(ref)
                    continue
                consecutive_errors = 0
                tickets[ref] = result
                written.append(result)
                stats["fetched"] += 1
            if consecutive_errors >= PLANE_ABORT_AFTER:
                aborted = True
                break
    stats["deferred"] = sum(
        1 for ref in refs if next_unfetched(ref, tickets, now, skip) is not None
    )
    return written, stats


# --- sweep -------------------------------------------------------------------------------------


def _fact_row(fact: Mapping[str, Any]) -> tuple:
    return tuple(fact[c] for c in FACT_COLUMNS)


_UPSERT_FACTS = (
    f"INSERT INTO llm_spend_fact ({', '.join(FACT_COLUMNS)}) VALUES %s"
    " ON CONFLICT (usage_id) DO UPDATE SET "
    + ", ".join(f"{c} = EXCLUDED.{c}" for c in FACT_COLUMNS if c != "usage_id")
)

_NIL_UUID = "00000000-0000-0000-0000-000000000000"
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def _pages(cur, event_type: str, time_floor: datetime, recv_floor: datetime | None, n: int):
    """Events of one type, oldest first, by keyset on (time, id): the
    (type, time) index serves the order, received_at is only a filter."""
    last_time, last_id = time_floor, _NIL_UUID
    while True:
        cur.execute(
            "SELECT id, time, received_at, data FROM events"
            " WHERE type = %s AND time >= %s AND (time, id) > (%s, %s::uuid)"
            "   AND received_at > %s"
            " ORDER BY time, id LIMIT %s",
            (event_type, time_floor, last_time, last_id, recv_floor or _EPOCH, n),
        )
        rows = cur.fetchall()
        if not rows:
            return
        yield rows
        last_id, last_time = str(rows[-1][0]), rows[-1][1]
        if len(rows) < n:
            return


def _get_watermark(cur, name: str) -> datetime | None:
    cur.execute("SELECT watermark_received_at FROM llm_sweep_state WHERE name = %s", (name,))
    row = cur.fetchone()
    return row[0] if row else None


def _set_watermark(cur, name: str, value: datetime) -> None:
    cur.execute(
        "INSERT INTO llm_sweep_state (name, watermark_received_at, updated_at)"
        " VALUES (%s, %s, now()) ON CONFLICT (name) DO UPDATE SET"
        " watermark_received_at = EXCLUDED.watermark_received_at, updated_at = now()",
        (name, value),
    )


def project_annotation(cur, event_id: str, event_time: datetime, data: Mapping[str, Any]) -> bool:
    """Fold one bloodbank.llm.task.annotated fact into task_value (idempotent)."""
    try:
        root = normalize_root(data.get("root_ref"))
        kind = str(data.get("kind"))
        value = validate_value(kind, data.get("value"))
    except ValueError:
        return False
    source = data.get("source")
    if source not in ("human", "agent"):
        return False
    cur.execute(
        "INSERT INTO task_value (id, root_ref, kind, value, source, set_by, set_at, note)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (id) DO NOTHING",
        (
            event_id, root, kind, value, source,
            _text(data.get("by")) or source, event_time, _text(data.get("basis")),
        ),
    )
    return cur.rowcount == 1


def _assign_roots(cur, session_ids: list[str]) -> None:
    for i in range(0, len(session_ids), SESSION_CHUNK):
        cur.execute(
            "UPDATE llm_spend_fact f SET root_ref = r.root_ref FROM llm_session_root r"
            " WHERE f.session_id = r.session_id AND r.session_id = ANY(%s)"
            "   AND f.task_ref IS NULL AND f.root_ref IS DISTINCT FROM r.root_ref",
            (session_ids[i : i + SESSION_CHUNK],),
        )


def _resolve_sessions(
    cur, sessions: list[str], prefixes: set[str], now: datetime, report: Counter, titles: dict
) -> None:
    """Run the ladder for sessions without a ticket root and record the result."""
    for i in range(0, len(sessions), SESSION_CHUNK):
        chunk = sessions[i : i + SESSION_CHUNK]
        sources = DbSources(cur)
        sources.prefetch(chunk)
        rows = []
        for sid in chunk:
            res = resolve_session(sid, sources, prefixes)
            if res.leaf_ref:
                root, leaf = res.leaf_ref, res.leaf_ref
            else:
                root, leaf = f"session:{res.root_session}", None
                if res.title:
                    titles[root] = res.title
            report[f"resolved_by:{res.resolved_by.split(':')[0]}"] += 1
            rows.append((sid, root, leaf, res.parent_session_id, res.resolved_by, now))
        execute_values(
            cur,
            "INSERT INTO llm_session_root"
            " (session_id, root_ref, leaf_ref, parent_session_id, resolved_by, resolved_at)"
            " VALUES %s ON CONFLICT (session_id) DO UPDATE SET root_ref = EXCLUDED.root_ref,"
            " leaf_ref = EXCLUDED.leaf_ref, parent_session_id = EXCLUDED.parent_session_id,"
            " resolved_by = EXCLUDED.resolved_by, resolved_at = EXCLUDED.resolved_at",
            rows,
        )


def _load_tickets(cur) -> dict[str, Ticket]:
    cur.execute("SELECT ref, found, title, parent_ref, size, fetched_at FROM llm_ticket_cache")
    return {r[0]: Ticket(*r) for r in cur.fetchall()}


def _save_tickets(cur, written: list[Ticket]) -> None:
    if not written:
        return
    execute_values(
        cur,
        "INSERT INTO llm_ticket_cache (ref, found, title, parent_ref, size, fetched_at) VALUES %s"
        " ON CONFLICT (ref) DO UPDATE SET found = EXCLUDED.found, title = EXCLUDED.title,"
        " parent_ref = EXCLUDED.parent_ref, size = EXCLUDED.size, fetched_at = EXCLUDED.fetched_at",
        [(t.ref, t.found, t.title, t.parent_ref, t.size, t.fetched_at) for t in written],
    )


def _roll_up(
    cur, fetch: Callable[[str], Ticket], now: datetime, max_lookups: int, budget_s: float,
    report: Counter,
) -> set[str]:
    """Plane parent walk: point every leaf ticket at its top-most ancestor.
    Returns the root refs whose facts moved (old and new)."""
    cur.execute(
        "SELECT leaf_ref, root_ref, count(*) FROM llm_session_root WHERE leaf_ref IS NOT NULL"
        " GROUP BY 1, 2"
    )
    session_pairs = cur.fetchall()
    cur.execute(
        "SELECT task_ref, root_ref FROM llm_spend_fact WHERE task_ref IS NOT NULL GROUP BY 1, 2"
    )
    fact_pairs = cur.fetchall()
    weight: Counter = Counter()
    for leaf, _root, n in session_pairs:
        weight[leaf] += n
    for leaf, _root in fact_pairs:
        weight[leaf] += 1
    tickets = _load_tickets(cur)
    leaves = [leaf for leaf, _ in weight.most_common()]
    written, stats = ensure_tickets(
        leaves, tickets, fetch, now=now, max_lookups=max_lookups, budget_s=budget_s
    )
    _save_tickets(cur, written)
    for key, value in stats.items():
        report[f"plane_{key}"] += value

    moved: set[str] = set()
    session_moves = {}
    for leaf, root, _n in session_pairs:
        top = top_of(leaf, tickets)
        if top != root:
            session_moves[(leaf, root)] = top
    for (leaf, old), top in session_moves.items():
        cur.execute(
            "UPDATE llm_session_root SET root_ref = %s WHERE leaf_ref = %s AND root_ref = %s",
            (top, leaf, old),
        )
        cur.execute(
            "UPDATE llm_spend_fact f SET root_ref = %s FROM llm_session_root r"
            " WHERE f.session_id = r.session_id AND r.leaf_ref = %s AND r.root_ref = %s"
            "   AND f.task_ref IS NULL AND f.root_ref IS DISTINCT FROM %s",
            (top, leaf, top, top),
        )
        moved.update((old, top))
    for leaf, old in fact_pairs:
        top = top_of(leaf, tickets)
        if top != old:
            cur.execute(
                "UPDATE llm_spend_fact SET root_ref = %s WHERE task_ref = %s"
                " AND root_ref IS DISTINCT FROM %s",
                (top, leaf, top),
            )
            moved.update(r for r in (old, top) if r)

    mirror_sizes(cur, {top_of(leaf, tickets) for leaf in leaves}, tickets, now, report)
    return moved


def mirror_sizes(
    cur, tops: Iterable[str], tickets: Mapping[str, Ticket], now: datetime, report: Counter
) -> None:
    """Plane's t-shirt size of a root, as one task_value row per root (source
    plane_size). Re-written only when the size changed."""
    for ref in sorted(set(tops)):
        ticket = tickets.get(ref)
        points = attr.PLANE_SIZE_POINTS.get(ticket.size or "") if ticket and ticket.found else None
        if points is None:
            continue
        cur.execute(
            "INSERT INTO task_value (id, root_ref, kind, value, source, set_by, set_at, note)"
            " VALUES (%s, %s, 'fib', %s, 'plane_size', 'plane', %s, %s)"
            " ON CONFLICT (id) DO UPDATE SET value = EXCLUDED.value, set_at = EXCLUDED.set_at,"
            " note = EXCLUDED.note WHERE task_value.value IS DISTINCT FROM EXCLUDED.value",
            (
                str(uuid.uuid5(_PLANE_NS, f"plane_size:{ref}")),
                ref, points, now, f"size {ticket.size}",
            ),
        )
        report["plane_sizes_mirrored"] += cur.rowcount


def refresh_roots(
    cur, refs: Iterable[str], tickets: Mapping[str, Ticket], titles: Mapping[str, str]
) -> int:
    """Recompute llm_root rows for `refs` from the facts; drop roots left empty."""
    refs = sorted({r for r in refs if r})
    if not refs:
        return 0
    cur.execute(
        "SELECT root_ref, min(time), max(time) FROM llm_spend_fact"
        " WHERE root_ref = ANY(%s) GROUP BY root_ref",
        (refs,),
    )
    live = {r: (first, last) for r, first, last in cur.fetchall()}
    rows = []
    for ref, (first, last) in live.items():
        if ref.startswith("session:"):
            kind, title, by = "session", titles.get(ref), "session"
        else:
            ticket = tickets.get(ref)
            kind, title, by = "ticket", ticket.title if ticket else None, "ladder"
        rows.append((ref, kind, title, by, first, last))
    if rows:
        execute_values(
            cur,
            "INSERT INTO llm_root (root_ref, kind, title, resolved_by, first_seen, last_seen)"
            " VALUES %s ON CONFLICT (root_ref) DO UPDATE SET kind = EXCLUDED.kind,"
            " title = COALESCE(EXCLUDED.title, llm_root.title),"
            " resolved_by = EXCLUDED.resolved_by,"
            " first_seen = EXCLUDED.first_seen, last_seen = EXCLUDED.last_seen",
            rows,
        )
    gone = [r for r in refs if r not in live]
    if gone:
        cur.execute("DELETE FROM llm_root WHERE root_ref = ANY(%s)", (gone,))
    return len(rows)


def sweep(
    since: str | None = None,
    *,
    fetch: Callable[[str], Ticket] = px_get,
    max_plane_lookups: int = 300,
    plane_budget_s: float = 420.0,
    reresolve: bool = False,
    now: datetime | None = None,
    page: int = PAGE,
    prefixes: set[str] | None = None,
) -> dict[str, Any]:
    """Fold new usage events into the spend tables. Returns a counter report.

    Incremental by default: events that arrived after the watermark (minus a
    two-minute overlap), no older by event time than 72h before it. `since`
    re-reads everything from that time regardless of the watermark.
    """
    started = _time.monotonic()
    report: Counter = Counter()
    conn = db._connect(statement_timeout_ms=SWEEP_STATEMENT_TIMEOUT_MS)
    try:
        cur = conn.cursor()
        cur.execute("SELECT pg_try_advisory_lock(hashtext(%s)), clock_timestamp()", (SWEEP_LOCK,))
        locked, db_now = cur.fetchone()
        if not locked:
            return {"skipped": "another sweep holds the lock"}
        now = now or db_now
        watermark = _get_watermark(cur, "usage")
        if since:
            time_floor = datetime.fromisoformat(since_time(since, now))
            recv_floor = None
        elif watermark is not None:
            time_floor = watermark - LOOKBACK
            recv_floor = watermark - OVERLAP
        else:
            time_floor = datetime.fromisoformat(since_time(DEFAULT_SINCE, now))
            recv_floor = None

        if prefixes is None:
            cur.execute("SELECT upper(ticket_prefix) FROM projects WHERE ticket_prefix <> ''")
            prefixes = {r[0] for r in cur.fetchall()}
        report["known_prefixes"] = len(prefixes)
        for key in (
            "events_scanned", "events_skipped", "facts_upserted", "annotations_seen",
            "annotations_projected",
        ):
            report[key] += 0  # a quiet pass still reports every count

        touched_sessions: dict[str, None] = {}
        touched_refs: set[str] = set()
        for rows in _pages(cur, USAGE_TYPE, time_floor, recv_floor, page):
            facts: dict[str, dict] = {}
            for event_id, event_time, received_at, data in rows:
                report["events_scanned"] += 1
                fact = fact_from_event(str(event_id), received_at, event_time, _obj(data))
                if fact is None:
                    report["events_skipped"] += 1
                    continue
                facts[fact["usage_id"]] = fact
                if fact["session_id"]:
                    touched_sessions.setdefault(fact["session_id"])
                if fact["task_ref"]:
                    touched_refs.add(fact["task_ref"])
            if facts:
                execute_values(cur, _UPSERT_FACTS, [_fact_row(f) for f in facts.values()])
                report["facts_upserted"] += len(facts)
            conn.commit()

        sessions = list(touched_sessions)
        titles: dict[str, str] = {}
        affected: set[str] = set()  # roots whose facts may have moved
        if sessions:
            # A session already rooted at a ticket keeps it; a conversation-root
            # fallback is retried because the first turn may have arrived after
            # the first request.
            cur.execute(
                "SELECT session_id FROM llm_session_root WHERE session_id = ANY(%s)"
                " AND resolved_by <> 'session'",
                (sessions,),
            )
            settled = {r[0] for r in cur.fetchall()}
            todo = [s for s in sessions if reresolve or s not in settled]
            queued = set(todo)
            cur.execute(
                "SELECT session_id FROM llm_session_root WHERE resolved_by = 'session'"
                " AND resolved_at > %s",
                (now - FALLBACK_RETRY,),
            )
            todo += [r[0] for r in cur.fetchall() if r[0] not in queued]
            cur.execute(
                "SELECT DISTINCT root_ref FROM llm_session_root WHERE session_id = ANY(%s)", (todo,)
            )
            affected.update(r[0] for r in cur.fetchall())
            _resolve_sessions(cur, todo, prefixes, now, report, titles)
            report["sessions_touched"] = len(sessions)
            conn.commit()
            everything = list(dict.fromkeys(sessions + todo))
            _assign_roots(cur, everything)
            cur.execute(
                "SELECT DISTINCT root_ref FROM llm_session_root WHERE session_id = ANY(%s)",
                (everything,),
            )
            affected.update(r[0] for r in cur.fetchall())
            conn.commit()

        moved = _roll_up(cur, fetch, now, max_plane_lookups, plane_budget_s, report)
        conn.commit()

        tickets = _load_tickets(cur)
        affected.update(top_of(ref, tickets) for ref in touched_refs)
        report["roots_refreshed"] = refresh_roots(cur, affected | moved, tickets, titles)
        conn.commit()

        # Annotations: the immutable facts that carry a story point.
        annotated_wm = _get_watermark(cur, "annotated")
        a_floor = (annotated_wm - LOOKBACK) if annotated_wm and not since else time_floor
        a_recv = (annotated_wm - OVERLAP) if annotated_wm and not since else None
        for rows in _pages(cur, ANNOTATED_TYPE, a_floor, a_recv, page):
            for event_id, event_time, _received, data in rows:
                report["annotations_seen"] += 1
                if project_annotation(cur, str(event_id), event_time, _obj(data)):
                    report["annotations_projected"] += 1
        conn.commit()

        _set_watermark(cur, "usage", db_now)
        _set_watermark(cur, "annotated", db_now)
        conn.commit()
        report["watermark"] = db_now.isoformat()  # type: ignore[assignment]
    finally:
        conn.close()
    out: dict[str, Any] = dict(report)
    out["elapsed_s"] = round(_time.monotonic() - started, 1)
    return out


# --- values ------------------------------------------------------------------------------------


class EmitError(RuntimeError):
    pass


def normalize_root(ref: Any) -> str:
    """A root ref: a ticket key (upper-cased) or `session:<id>`."""
    if isinstance(ref, str):
        ticket = attr.normalize_ticket(ref)
        if ticket:
            return ticket
        if _SESSION_ROOT.fullmatch(ref.strip()):
            return ref.strip()
    raise ValueError("root_ref must be a ticket key (AAI-123) or session:<session id>")


def validate_value(kind: str, value: Any) -> Decimal:
    if kind not in ("fib", "points", "complexity"):
        raise ValueError("kind must be fib, points or complexity")
    number = _num(value)
    if number is None or number <= 0 or number > 1000:
        raise ValueError("value must be a positive number")
    if kind == "fib" and not attr.valid_fib(float(number)):
        raise ValueError(f"fib value must be one of {', '.join(map(str, attr.FIBONACCI))}")
    return number


def parse_by(by: str) -> tuple[str, str]:
    """(source, set_by): `jarad` and `human:<name>` are human, `agent:<id>` an agent."""
    who = (by or "").strip()
    if who == "jarad" or (who.startswith("human:") and len(who) > 6):
        return "human", who
    if who.startswith("agent:") and len(who) > 6:
        return "agent", who
    raise ValueError("--by must be jarad, human:<name> or agent:<id>")


def emit_annotation(data: dict[str, Any], event_id: str, source: str, by: str) -> None:
    """Publish the fact through the bloodbank CLI (JetStream, acked)."""
    emit = shutil.which("bb-emit") or str(Path.home() / ".local/bin/bb-emit")
    if source == "human":
        actor_type, actor_id = "operator", by
    else:
        actor_type, actor_id = "agent_cli", by.split(":", 1)[1]
    cmd = [
        emit, "--type", ANNOTATED_TYPE, "--id", event_id, "--producer", "candystore",
        "--service", "candystore", "--source", "urn:33god:service:candystore",
        "--ordering-key", f"task:{data['root_ref']}",
        "--actor-type", actor_type, "--actor-id", actor_id,
        "--ack", "--strict", "--data", json.dumps(data, separators=(",", ":")),
    ]
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise EmitError(f"bb-emit unavailable: {type(exc).__name__}") from exc
    if done.returncode != 0:
        raise EmitError((done.stderr or done.stdout or "bb-emit failed").strip()[-400:])


def set_value(
    root_ref: str,
    value: Any,
    *,
    kind: str = "fib",
    by: str = "jarad",
    basis: str | None = None,
    emit: Callable[[dict[str, Any], str, str, str], None] = emit_annotation,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Record a root's value: emit the immutable fact, then project it."""
    root = normalize_root(root_ref)
    number = validate_value(kind, value)
    source, set_by = parse_by(by)
    event_id = str(uuid.uuid4())
    data = {
        "schema_version": 1,
        "root_ref": root,
        "kind": kind,
        "value": float(number) if number % 1 else int(number),
        "source": source,
        "by": set_by,
        "basis": _text(basis),
    }
    emit(data, event_id, source, set_by)
    at = now or datetime.now(UTC)
    result = {"event_id": event_id, **data, "projected": False}
    try:
        with db.cursor() as cur:
            result["projected"] = project_annotation(cur, event_id, at, data)
    except psycopg2.Error:
        # The fact is durable; the next sweep projects it from the trail.
        logger.exception("could not project annotation %s now", event_id)
    return result
