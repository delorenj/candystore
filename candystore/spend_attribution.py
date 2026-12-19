"""Task attribution for LLM spend: the one owner is candystore (features.toml
atom `llm.spend.attribution`).

Pure functions, no I/O, stdlib only, so the candystore container, the host CLI
and any consumer share one definition of "which ticket is this request for".

Provenance: the ticket pattern and `ticket_ref` were first written for the
daily token report in ``candybar/src/candybar/token_collect.py`` (TICKET,
ticket_ref, _roots). The candystore container cannot import candybar, so the
definitions are vendored here and ``tests/test_spend_attribution.py`` asserts
they still agree with candybar's when its checkout is present. Candybar remains
the provisional provider for its own report until it calls this module; do not
add a third copy.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping

# A Plane project identifier may start with a digit (33GOD-167); it needs at
# least one letter. Identical to token_collect._KEY.
_KEY = r"(?=[A-Z0-9]*[A-Z])[A-Z0-9]{2,12}-\d{1,6}"
TICKET = re.compile(rf"\b({_KEY})\b")
_TICKET_FULL = re.compile(rf"({_KEY})")

# "Triage the ticket <KEY> at size <S> ..." and the older forms, and the
# dispatch head "<KEY> - <title>". Identical to token_collect.
SIZES = ("XS", "S", "M", "L", "XL", "XXL")
TRIAGE_HEAD = re.compile(
    rf"^(?:Triage the ticket that just entered \S+|Groom the ticket that was just created) "
    rf"on the \S+ board: ({_KEY})"
)
SIZED_TRIAGE_HEAD = re.compile(
    rf"^Triage the ticket ({_KEY}) at size ({'|'.join(sorted(SIZES, key=len, reverse=True))})\b"
)
DISPATCH_HEAD = re.compile(rf"^({_KEY}) [—-]")

# A branch is conventionally lower-case and prefixed: `holoc-102-genesis-x`,
# `feat/AAI-12-thing`. Matched case-insensitively and upper-cased by the caller.
_BRANCH_KEY = re.compile(r"(?<![A-Za-z0-9])([A-Za-z][A-Za-z0-9]{1,11}-\d{1,6})(?![A-Za-z0-9])")

# Plane t-shirt size -> fibonacci story points (mirrored into task_value as
# source plane_size).
PLANE_SIZE_POINTS = {"XS": 1, "S": 2, "M": 3, "L": 5, "XL": 8, "XXL": 13}

FIBONACCI = (1, 2, 3, 5, 8, 13, 21, 34, 55, 89)
MAX_DEPTH = 32  # same guard as token_collect._roots


def normalize_ticket(value: object) -> str | None:
    """A ticket key from a task ref / header, or None when it is not one."""
    if not isinstance(value, str):
        return None
    candidate = value.strip().upper()
    return candidate if _TICKET_FULL.fullmatch(candidate) else None


def ticket_ref(first_user: str | None) -> str | None:
    """The ticket a triage or dispatch session is about, from an anchored
    first-message signature only. Same rule as token_collect.ticket_ref."""
    head = (first_user or "")[:300]
    m = SIZED_TRIAGE_HEAD.match(head) or TRIAGE_HEAD.match(head) or DISPATCH_HEAD.match(head)
    return m.group(1) if m else None


def prefix_of(ref: str) -> str:
    return ref.rsplit("-", 1)[0]


def branch_refs(branch: str | None) -> list[str]:
    """Ticket-shaped tokens in a git branch name, upper-cased, in order."""
    if not branch:
        return []
    return [m.group(1).upper() for m in _BRANCH_KEY.finditer(branch)]


def prompt_refs(prompt: str | None, limit: int = 4000) -> list[str]:
    """Every ticket-shaped token in the first prompt, in order, deduplicated.
    Unanchored, so the caller must validate each against the known prefixes."""
    seen: dict[str, None] = {}
    for m in TICKET.finditer((prompt or "")[:limit]):
        seen.setdefault(m.group(1), None)
    return list(seen)


def first_known(candidates: Iterable[str], prefixes: set[str]) -> str | None:
    """First candidate whose project prefix is a registered ticket prefix."""
    for ref in candidates:
        if prefix_of(ref) in prefixes:
            return ref
    return None


def walk_parents(start: str, parent_of: Callable[[str], str | None]) -> list[str]:
    """`start` then its ancestors, with depth and cycle guards. The last item
    is the root of the lineage."""
    chain = [start]
    cur = start
    while len(chain) <= MAX_DEPTH:
        parent = parent_of(cur)
        if not parent or parent in chain:
            break
        chain.append(parent)
        cur = parent
    return chain


def session_roots(parents: Mapping[str, str | None]) -> dict[str, str]:
    """session id -> root session id, following parent_session_id with depth
    and cycle guards (token_collect._roots over a plain parent map)."""
    root: dict[str, str] = {}
    for sid in parents:
        chain = walk_parents(sid, lambda s: parents.get(s) if parents.get(s) in parents else None)
        for s in chain:
            root.setdefault(s, chain[-1])
    return root


def valid_fib(value: float) -> bool:
    return value in FIBONACCI


def title_of(prompt: str | None, limit: int = 120) -> str | None:
    """One line, whitespace-collapsed, first `limit` characters of a prompt."""
    text = " ".join((prompt or "").split())
    return text[:limit] or None
