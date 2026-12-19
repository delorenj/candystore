"""Read side of the LLM spend model: per-strategy stats, top-N and one root's
subtree. Read-only; every query is bounded by a time window on
`llm_spend_fact` (never `events`).

A root's value (its story point) is shared out across the groups that spent on
it in the window, in proportion to each group's cost on that root (by request
count when the root cost nothing), so `value_points` sums to the value of the
roots exactly once however many strategies, routes or roles worked on them, and
`usd_per_point` is comparable across groups.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlencode
from urllib.request import Request, urlopen

from candystore import db
from candystore.context import ContextError, since_time
from candystore.spend import Ticket, normalize_root, top_of

DEFAULT_SINCE = "7d"
TOP_LIMIT = 20
MAX_LIMIT = 500
# Request dimension -> fact column. The only strings ever interpolated into SQL.
DIMENSIONS = {"root": "root_ref", "strategy": "strategy", "route": "route", "role": "role"}
SORTS = {
    "cost": "cost_usd DESC, input_tokens + output_tokens DESC, requests DESC",
    "tokens": "input_tokens + output_tokens DESC, cost_usd DESC",
    "requests": "requests DESC, cost_usd DESC",
}

_STATS = (
    "count(*) AS requests,"
    " count(*) FILTER (WHERE outcome = 'completed') AS ok,"
    " count(*) FILTER (WHERE outcome IS DISTINCT FROM 'completed') AS errors,"
    " COALESCE(sum(cost_usd), 0) AS cost_usd,"
    " COALESCE(sum(input_tokens), 0) AS input_tokens,"
    " COALESCE(sum(cache_read), 0) AS cache_read_tokens,"
    " COALESCE(sum(output_tokens), 0) AS output_tokens,"
    " percentile_disc(0.5) WITHIN GROUP (ORDER BY latency_ms) AS p50_latency_ms,"
    " count(DISTINCT root_ref) AS roots,"
    " count(DISTINCT session_id) AS sessions"
)


READ_STATEMENT_TIMEOUT_MS = 20_000


@contextmanager
def read_cursor() -> Iterator[Any]:
    """A read-only cursor with a report-sized statement budget (the interactive
    5 s default is for single-row lookups; a 30-day window aggregate needs more)."""
    conn = db._connect(statement_timeout_ms=READ_STATEMENT_TIMEOUT_MS)
    try:
        conn.set_session(readonly=True)
        with conn.cursor() as cur:
            yield cur
    finally:
        conn.rollback()
        conn.close()


def window(since: str | None, until: str | None, now: datetime | None = None) -> tuple[str, str]:
    now = now or datetime.now(UTC)
    try:
        start = since_time(since or DEFAULT_SINCE, now)
        end = since_time(until, now) if until else now.isoformat()
    except ContextError as exc:
        raise ValueError(str(exc)) from exc
    return start, end


def _round(value: Any, digits: int) -> float | None:
    return None if value is None else round(float(value), digits)


def aggregate(
    cur, since: str, until: str, dims: list[str], *, where: str = "TRUE", order: str = "cost",
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """Group the window's facts by `dims` (fact column names) with stats and
    the apportioned value of the roots involved."""
    if any(d not in DIMENSIONS.values() and d != "strategy_hash" for d in dims):
        raise ValueError("unknown dimension")
    cols = ", ".join(dims)
    others = ", ".join(["root_ref", *(d for d in dims if d != "root_ref")])
    rc_cols = ", ".join("rc." + d for d in dims)
    g_cols = ", ".join("g." + d for d in dims)
    limit_sql = "LIMIT %(limit)s" if limit else ""
    join = " AND ".join(f"g.{d} IS NOT DISTINCT FROM p.{d}" for d in dims)
    sql = f"""
    WITH f AS (
        SELECT * FROM llm_spend_fact WHERE time >= %(since)s AND time < %(until)s AND ({where})
    ),
    g AS (SELECT {cols}, {_STATS} FROM f GROUP BY {cols}),
    rc AS (
        SELECT {others}, COALESCE(sum(cost_usd), 0) AS c, count(*) AS n
        FROM f WHERE root_ref IS NOT NULL GROUP BY {others}
    ),
    rt AS (SELECT root_ref, sum(c) AS tc, sum(n) AS tn FROM rc GROUP BY root_ref),
    rv AS (
        SELECT DISTINCT ON (root_ref) root_ref, value FROM task_value_latest
        WHERE kind IN ('fib', 'points')
        ORDER BY root_ref, CASE kind WHEN 'fib' THEN 0 ELSE 1 END
    ),
    p AS (
        SELECT {rc_cols},
               sum(rv.value * CASE WHEN rt.tc > 0 THEN rc.c / rt.tc
                                   ELSE rc.n::numeric / rt.tn END) AS points
        FROM rc JOIN rt USING (root_ref) JOIN rv USING (root_ref)
        GROUP BY {rc_cols}
    )
    SELECT {g_cols},
           g.requests, g.ok, g.errors, g.cost_usd, g.input_tokens, g.cache_read_tokens,
           g.output_tokens, g.p50_latency_ms, g.roots, g.sessions, p.points
    FROM g LEFT JOIN p ON {join}
    ORDER BY {SORTS[order]}, {cols}
    {limit_sql}
    """
    cur.execute(sql, {"since": since, "until": until, "limit": limit})
    names = [d[0] for d in cur.description]
    rows = []
    for raw in cur.fetchall():
        row = dict(zip(names, raw, strict=True))
        cost = float(row["cost_usd"])
        points = None if row["points"] is None else float(row["points"])
        row["cost_usd"] = round(cost, 6)
        row["value_points"] = _round(points, 3)
        row["usd_per_point"] = round(cost / points, 6) if points else None
        row["input_tokens"] = int(row["input_tokens"])
        row["cache_read_tokens"] = int(row["cache_read_tokens"])
        row["output_tokens"] = int(row["output_tokens"])
        row.pop("points")
        rows.append(row)
    return rows


def strategy_report(cur, since: str | None = None, until: str | None = None) -> dict[str, Any]:
    """The contract the gateway's strategy sweep consumes."""
    start, end = window(since, until)
    rows = aggregate(
        cur, start, end, ["strategy", "strategy_hash", "role", "route"],
        where="strategy IS NOT NULL",
    )
    keep = (
        "strategy", "strategy_hash", "role", "route", "requests", "ok", "errors", "cost_usd",
        "input_tokens", "cache_read_tokens", "output_tokens", "p50_latency_ms", "roots",
        "value_points", "usd_per_point",
    )
    return {"since": start, "until": end, "rows": [{k: r[k] for k in keep} for r in rows]}


def top_report(
    cur, since: str | None = None, by: str = "root", *, limit: int = TOP_LIMIT,
    sort: str = "cost", until: str | None = None,
) -> dict[str, Any]:
    if by not in DIMENSIONS:
        raise ValueError(f"by must be one of {', '.join(DIMENSIONS)}")
    if sort not in SORTS:
        raise ValueError(f"sort must be one of {', '.join(SORTS)}")
    if not 1 <= limit <= MAX_LIMIT:
        raise ValueError(f"limit must be between 1 and {MAX_LIMIT}")
    start, end = window(since, until)
    column = DIMENSIONS[by]
    rows = aggregate(cur, start, end, [column], order=sort, limit=limit)
    out = []
    for row in rows:
        item = {"key": row.pop(column), **row}
        out.append(item)
    if by == "root":
        refs = [r["key"] for r in out if r["key"]]
        cur.execute(
            "SELECT root_ref, kind, title, resolved_by FROM llm_root WHERE root_ref = ANY(%s)",
            (refs,),
        )
        meta = {r[0]: r[1:] for r in cur.fetchall()}
        for item in out:
            kind, title, resolved_by = meta.get(item["key"], (None, None, None))
            item.update(kind=kind, title=title, resolved_by=resolved_by)
    return {"since": start, "until": end, "by": by, "sort": sort, "rows": out}


def _group(cur, root: str, column: str, limit: int | None = None) -> list[dict[str, Any]]:
    limit_sql = "LIMIT %s" if limit else ""
    cur.execute(
        f"SELECT * FROM (SELECT {column}, {_STATS} FROM llm_spend_fact WHERE root_ref = %s"
        f" GROUP BY {column}) g ORDER BY {SORTS['cost']} {limit_sql}",
        (root, limit) if limit else (root,),
    )
    names = [d[0] for d in cur.description]
    rows = []
    for raw in cur.fetchall():
        row = dict(zip(names, raw, strict=True))
        row["key"] = row.pop(column)
        row["cost_usd"] = round(float(row["cost_usd"]), 6)
        for k in ("input_tokens", "cache_read_tokens", "output_tokens"):
            row[k] = int(row[k])
        rows.append(row)
    return rows


def root_report(cur, ref: str, queried: str | None = None) -> dict[str, Any] | None:
    """One root's whole subtree: totals and the split by role, route, strategy
    and session. `ref` may be any ticket in the tree; it resolves to its top."""
    cur.execute(
        "SELECT root_ref, kind, title, resolved_by, first_seen, last_seen FROM llm_root"
        " WHERE root_ref = %s",
        (ref,),
    )
    row = cur.fetchone()
    if row is None:
        cur.execute("SELECT ref, found, title, parent_ref, size, fetched_at FROM llm_ticket_cache")
        top = top_of(ref, {r[0]: Ticket(*r) for r in cur.fetchall()})
        if top != ref:
            return root_report(cur, top, queried or ref)
        return None
    root, kind, title, resolved_by, first_seen, last_seen = row
    cur.execute(
        f"SELECT {_STATS} FROM llm_spend_fact WHERE root_ref = %s", (root,)
    )
    names = [d[0] for d in cur.description]
    totals = dict(zip(names, cur.fetchone(), strict=True))
    totals["cost_usd"] = round(float(totals["cost_usd"]), 6)
    for k in ("input_tokens", "cache_read_tokens", "output_tokens"):
        totals[k] = int(totals[k])
    cur.execute(
        "SELECT kind, value, source, set_by, set_at, note FROM task_value_latest"
        " WHERE root_ref = %s ORDER BY kind",
        (root,),
    )
    values = [
        {"kind": k, "value": float(v), "source": s, "by": b, "set_at": at, "note": n}
        for k, v, s, b, at, n in cur.fetchall()
    ]
    points = next((v["value"] for v in values if v["kind"] in ("fib", "points")), None)
    totals["value_points"] = points
    totals["usd_per_point"] = round(totals["cost_usd"] / points, 6) if points else None
    return {
        "root_ref": root,
        "queried_ref": queried or ref,
        "kind": kind,
        "title": title,
        "resolved_by": resolved_by,
        "first_seen": first_seen,
        "last_seen": last_seen,
        "values": values,
        "totals": totals,
        "by_role": _group(cur, root, "role"),
        "by_route": _group(cur, root, "route"),
        "by_strategy": _group(cur, root, "strategy"),
        "by_session": _group(cur, root, "session_id", 50),
    }


def _is_root(ref: str) -> bool:
    try:
        normalize_root(ref)
    except ValueError:
        return False
    return True


def route(path: str, qs: dict[str, list[str]]) -> tuple[int, Any]:
    """The read-only /spend/* API: (status, body). ValueError is the caller's 400."""

    def first(key: str) -> str | None:
        values = qs.get(key)
        return values[0] if values else None

    if path == "/spend/strategy":
        with read_cursor() as cur:
            return 200, strategy_report(cur, first("since"), first("until"))
    if path == "/spend/top":
        try:
            limit = int(first("limit") or TOP_LIMIT)
        except ValueError as exc:
            raise ValueError("limit must be an integer") from exc
        with read_cursor() as cur:
            return 200, top_report(
                cur, first("since"), first("by") or "root", limit=limit,
                sort=first("sort") or "cost", until=first("until"),
            )
    prefix = "/spend/root/"
    if path.startswith(prefix) and len(path) > len(prefix):
        ref = unquote(path[len(prefix):]).strip()
        ref = normalize_root(ref) if _is_root(ref) else ref
        with read_cursor() as cur:
            report = root_report(cur, ref)
        if report is None:
            return 404, {"error": f"no spend recorded for {ref}"}
        return 200, report
    return 404, {"error": "not found"}


# --- HTTP client (the CLI's default read path) --------------------------------------------------


class ReportError(RuntimeError):
    pass


def fetch(base_url: str, path: str, params: dict[str, str], timeout: float = 30) -> Any:
    query = urlencode({k: v for k, v in params.items() if v not in (None, "")})
    request = Request(
        base_url.rstrip("/") + path + (f"?{query}" if query else ""),
        headers={"Accept": "application/json"},
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            return json.loads(response.read(8 * 1024 * 1024))
    except HTTPError as exc:
        try:
            message = json.loads(exc.read(4096)).get("error", f"HTTP {exc.code}")
        except (ValueError, AttributeError):
            message = f"HTTP {exc.code}"
        raise ReportError(str(message)) from exc
    except (URLError, OSError, TimeoutError, ValueError) as exc:
        raise ReportError("CandyStore is unavailable or returned invalid JSON") from exc


def root_path(ref: str) -> str:
    return "/spend/root/" + quote(ref, safe="")


# --- text rendering ----------------------------------------------------------------------------


def _usd(value: Any) -> str:
    return "-" if value is None else f"${float(value):,.2f}"


def _tok(value: Any) -> str:
    n = int(value or 0)
    for unit, size in (("B", 10**9), ("M", 10**6), ("k", 10**3)):
        if n >= size:
            return f"{n / size:.1f}{unit}"
    return str(n)


def _table(headers: list[str], rows: list[list[str]]) -> str:
    widths = [max(len(str(c)) for c in col) for col in zip(headers, *rows, strict=False)]
    lines = ["  ".join(h.ljust(w) for h, w in zip(headers, widths, strict=True))]
    for row in rows:
        lines.append("  ".join(str(c).ljust(w) for c, w in zip(row, widths, strict=True)).rstrip())
    return "\n".join(lines)


def render_top(report: dict[str, Any]) -> str:
    by = report["by"]
    headers = [by, "reqs", "err", "cost", "in", "out", "pts", "$/pt"]
    rows = []
    for r in report["rows"]:
        key = r["key"] if r["key"] is not None else "-"
        if by == "root" and r.get("title"):
            key = f"{key}  {r['title'][:60]}"
        rows.append([
            key, r["requests"], r["errors"], _usd(r["cost_usd"]), _tok(r["input_tokens"]),
            _tok(r["output_tokens"]), "-" if r["value_points"] is None else r["value_points"],
            _usd(r["usd_per_point"]),
        ])
    return f"{report['since']} .. {report['until']}\n" + _table(headers, rows)


def render_strategy(report: dict[str, Any]) -> str:
    headers = ["strategy", "hash", "role", "route", "reqs", "ok", "err", "cost", "p50ms", "pts"]
    rows = [
        [r["strategy"], r["strategy_hash"] or "-", r["role"] or "-", r["route"], r["requests"],
         r["ok"], r["errors"], _usd(r["cost_usd"]), r["p50_latency_ms"] or "-",
         "-" if r["value_points"] is None else r["value_points"]]
        for r in report["rows"]
    ]
    return f"{report['since']} .. {report['until']}\n" + _table(headers, rows)


def render_root(report: dict[str, Any]) -> str:
    t = report["totals"]
    lines = [
        f"{report['root_ref']}  ({report['kind']}, resolved by {report['resolved_by']})",
        f"title: {report['title'] or '-'}",
        f"seen {report['first_seen']} .. {report['last_seen']}",
        f"requests {t['requests']} (ok {t['ok']}, err {t['errors']})  cost {_usd(t['cost_usd'])}"
        f"  in {_tok(t['input_tokens'])}  out {_tok(t['output_tokens'])}"
        f"  sessions {t['sessions']}",
        "value: " + (
            ", ".join(f"{v['kind']} {v['value']:g} ({v['source']})" for v in report["values"])
            or "none"
        ),
    ]
    for name in ("by_role", "by_route", "by_strategy", "by_session"):
        rows = [
            [r["key"] or "-", r["requests"], _usd(r["cost_usd"]), _tok(r["input_tokens"]),
             _tok(r["output_tokens"])]
            for r in report[name]
        ]
        if rows:
            lines += ["", name[3:], _table(["", "reqs", "cost", "in", "out"], rows)]
    return "\n".join(lines)
