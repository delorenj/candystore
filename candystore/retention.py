"""Archive-then-delete retention for CandyStore events.

Every batch runs in one transaction:

1. lock a bounded set of eligible rows (`type`, arrival older than the cutoff),
2. append them, with any embedding, to a gzip JSONL archive and fsync it,
3. delete exactly those IDs (embeddings cascade) and commit.

A crash after the fsync but before the commit leaves rows both archived and
still present; the next run archives them again, and `restore` skips IDs that
already exist. Nothing is deleted that is not already durable in an archive.

Eligibility is by arrival (`received_at`), with one cutoff fixed per run from
the database clock, so late-arriving or future-dated events are never early
candidates. PostgreSQL DELETE makes space reusable inside the table; it does
not shrink the files on disk. Pruning caps growth, it does not reclaim disk.

A type may name a whole family with a trailing wildcard segment, e.g.
`bloodbank.agent.tool.*`. The family is resolved against the types actually
present when the run starts, so a sibling a producer adds later
(`agent.tool.failed`) falls under the rule without anyone editing it. Only a
family of one entity is allowed: at least three literal segments before the
wildcard, so `bloodbank.agent.*` or `*` (which would sweep durable business
facts such as `llm.usage.recorded`) is refused before connecting.
"""
from __future__ import annotations

import fnmatch
import gzip
import hashlib
import json
import os
import re
from collections.abc import Iterable, Iterator, Sequence
from datetime import UTC
from pathlib import Path
from typing import Any

from candystore import db

DEFAULT_ARCHIVE_DIR = Path(
    os.environ.get("CANDYSTORE_ARCHIVE_DIR", Path.home() / "backups/candystore/event-archive")
)
BATCH_STATEMENT_TIMEOUT = "300s"
_TYPE = re.compile(r"[A-Za-z0-9_.:-]+")
# A family: >= 3 literal segments, then exactly one trailing `*` segment.
_FAMILY = re.compile(r"[A-Za-z0-9_:-]+(?:\.[A-Za-z0-9_:-]+){2,}\.\*")
# Loose index scan over idx_events_type: one probe per distinct type (~100),
# not a pass over millions of rows.
_DISTINCT_TYPES = (
    "WITH RECURSIVE t(type) AS ("
    " (SELECT type FROM events ORDER BY type LIMIT 1)"
    " UNION ALL"
    " SELECT (SELECT e.type FROM events e WHERE e.type > t.type ORDER BY e.type LIMIT 1)"
    " FROM t WHERE t.type IS NOT NULL"
    ") SELECT type FROM t WHERE type IS NOT NULL"
)


def _valid_selector(selector: str) -> bool:
    return bool(_TYPE.fullmatch(selector) or _FAMILY.fullmatch(selector))


def resolve_types(selectors: Iterable[str], present: Iterable[str]) -> list[str]:
    """Exact types as given, plus every present type a family selector matches."""
    present = list(present)
    resolved: set[str] = set()
    for selector in selectors:
        if "*" in selector:
            resolved.update(t for t in present if fnmatch.fnmatchcase(t, selector))
        else:
            resolved.add(selector)
    return sorted(resolved)


def _columns(cur) -> list[str]:
    cur.execute(
        "SELECT column_name FROM information_schema.columns"
        " WHERE table_schema = current_schema() AND table_name = 'events'"
        " AND is_generated = 'NEVER' ORDER BY ordinal_position"
    )
    return [row[0] for row in cur.fetchall()]


def _fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def prune(
    types: Sequence[str],
    older_than_days: int,
    archive_dir: Path = DEFAULT_ARCHIVE_DIR,
    *,
    batch: int = 5000,
    limit: int | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Archive then delete events of `types` that arrived over N days ago.

    `types` holds exact types and/or entity families (`bloodbank.agent.tool.*`).
    """
    if not types or any(not _valid_selector(t) for t in types):
        raise ValueError(
            "at least one event type or entity family is required, e.g."
            " bloodbank.agent.tool.requested or bloodbank.agent.tool.*"
            " (a family needs 3 literal segments before the trailing .*)"
        )
    if not 1 <= older_than_days <= 3650:
        raise ValueError("--older-than must be between 1 and 3650 days")
    if not 1 <= batch <= 50_000:
        raise ValueError("--batch must be between 1 and 50000")
    conn = db._connect()
    try:
        with conn.cursor() as cur:
            cur.execute("SET statement_timeout = %s", (BATCH_STATEMENT_TIMEOUT,))
            cur.execute("SELECT now() - make_interval(days => %s), now()", (older_than_days,))
            cutoff, started = cur.fetchone()
            present: list[str] = []
            if any("*" in t for t in types):
                cur.execute(_DISTINCT_TYPES)
                present = [row[0] for row in cur.fetchall()]
        conn.commit()
        resolved = resolve_types(types, present)
        report: dict[str, Any] = {
            "types": resolved,
            "older_than_days": older_than_days,
            "cutoff": cutoff.astimezone(UTC).isoformat(),
            "dry_run": dry_run,
            "deleted": {},
        }
        if any("*" in t for t in types):
            report["selectors"] = sorted(set(types))
        if not resolved:
            if not dry_run:
                report["archive"] = None
            return report
        if dry_run:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT type, count(*) FROM events WHERE type = ANY(%s) AND received_at < %s"
                    " GROUP BY type ORDER BY type",
                    (resolved, cutoff),
                )
                report["eligible"] = dict(cur.fetchall())
            conn.rollback()
            return report

        archive_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        stamp = started.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
        slug = "+".join(t.rsplit(".", 2)[-2] + "." + t.rsplit(".", 1)[-1] for t in report["types"])
        archive = archive_dir / f"events-{slug}-before-{cutoff:%Y%m%d}-{stamp}.jsonl.gz"
        report["archive"] = str(archive)
        remaining = limit
        for event_type in report["types"]:
            deleted = 0
            while remaining is None or remaining > 0:
                size = batch if remaining is None else min(batch, remaining)
                with conn.cursor() as cur:
                    cur.execute("SET LOCAL statement_timeout = %s", (BATCH_STATEMENT_TIMEOUT,))
                    # (type, time) index walks oldest-first; eligible rows come first.
                    cur.execute(
                        "SELECT id FROM events WHERE type = %s AND received_at < %s"
                        " ORDER BY time, id LIMIT %s FOR UPDATE SKIP LOCKED",
                        (event_type, cutoff, size),
                    )
                    ids = [row[0] for row in cur.fetchall()]
                    if not ids:
                        conn.rollback()
                        break
                    cur.execute(
                        "SELECT jsonb_build_object('event', to_jsonb(e) - 'search_text',"
                        " 'embedding', m.embedding::text)::text"
                        " FROM events e LEFT JOIN event_embeddings m ON m.event_id = e.id"
                        " WHERE e.id = ANY(%s::uuid[]) ORDER BY e.time, e.id",
                        (ids,),
                    )
                    lines = [row[0] for row in cur.fetchall()]
                    if len(lines) != len(ids):
                        raise RuntimeError(f"archived {len(lines)} rows for {len(ids)} locked IDs")
                    # One complete gzip member per batch; multi-member gzip reads as one stream.
                    with archive.open("ab") as raw, gzip.GzipFile(fileobj=raw, mode="wb") as out:
                        for line in lines:
                            out.write(line.encode("utf-8") + b"\n")
                    with archive.open("rb") as raw:
                        os.fsync(raw.fileno())
                    _fsync_dir(archive_dir)
                    cur.execute("DELETE FROM events WHERE id = ANY(%s::uuid[])", (ids,))
                    if cur.rowcount != len(ids):
                        raise RuntimeError(
                            f"deleted {cur.rowcount} rows for {len(ids)} archived IDs"
                        )
                conn.commit()
                deleted += len(ids)
                if remaining is not None:
                    remaining -= len(ids)
            report["deleted"][event_type] = deleted
        if archive.exists():
            report["archive_sha256"] = _sha256(archive)
            report["archive_bytes"] = archive.stat().st_size
            manifest = archive.with_suffix("").with_suffix(".manifest.json")
            manifest.write_text(json.dumps(report, indent=2) + "\n")
            report["manifest"] = str(manifest)
        else:
            report["archive"] = None
        return report
    finally:
        conn.close()


def _records(path: Path) -> Iterator[dict[str, Any]]:
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def restore(path: Path, *, batch: int = 1000) -> dict[str, int]:
    """Re-insert archived events (and embeddings); IDs already present are skipped."""
    conn = db._connect()
    seen = inserted = embeddings = 0
    try:
        with conn.cursor() as cur:
            cur.execute("SET statement_timeout = %s", (BATCH_STATEMENT_TIMEOUT,))
            columns = _columns(cur)
        conn.commit()
        cols = ", ".join(f'"{c}"' for c in columns)
        pending: list[dict[str, Any]] = []

        def flush() -> None:
            nonlocal inserted, embeddings
            with conn.cursor() as cur:
                for record in pending:
                    cur.execute(
                        f"INSERT INTO events ({cols}) SELECT {cols}"
                        " FROM jsonb_populate_record(NULL::events, %s::jsonb)"
                        " ON CONFLICT (id) DO NOTHING",
                        (json.dumps(record["event"]),),
                    )
                    inserted += cur.rowcount
                    if record.get("embedding"):
                        cur.execute(
                            "INSERT INTO event_embeddings (event_id, embedding)"
                            " VALUES (%s, %s::vector) ON CONFLICT (event_id) DO NOTHING",
                            (record["event"]["id"], record["embedding"]),
                        )
                        embeddings += cur.rowcount
            conn.commit()
            pending.clear()

        for record in _records(path):
            seen += 1
            pending.append(record)
            if len(pending) >= batch:
                flush()
        if pending:
            flush()
        return {"archived": seen, "inserted": inserted, "embeddings": embeddings}
    finally:
        conn.close()
