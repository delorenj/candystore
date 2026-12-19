"""CandyStore's HTTP client. Context commands need only the Python stdlib."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from candystore.handoff import render_context

DEFAULT_URL = "http://127.0.0.1:8683"
MAX_RESPONSE_BYTES = 256 * 1024
SESSION_ENV = (
    "CODEX_THREAD_ID",
    "CODEX_SESSION_ID",
    "CLAUDE_SESSION_ID",
    "KIMI_SESSION_ID",
    "GEMINI_SESSION_ID",
    "HERMES_SESSION_ID",
)


class ClientError(RuntimeError):
    pass


class NoProjectError(ClientError):
    """The API's existing cwd resolver found no registered project."""


def hook_outcome(response: dict) -> dict:
    """Private startup contract; fail closed on responses that cannot prove emptiness."""
    if (not isinstance(response.get("project"), str) or not response["project"]
            or any(not isinstance(response.get(key), str) or not response[key]
                   for key in ("since", "as_of"))
            or not isinstance(response.get("sessions"), list)
            or not isinstance(response.get("decisions"), list)):
        raise ClientError("CandyStore returned an unsupported context response")
    if not response["sessions"] and not response["decisions"]:
        return {"status": "skipped", "reason": "no_history"}
    try:
        context = render_context(response)
    except (KeyError, TypeError, AttributeError, ValueError) as exc:
        raise ClientError("CandyStore returned an unsupported context response") from exc
    return {"status": "succeeded", "context": context}


def project_directory(cwd: str) -> str:
    """Use a worktree's main checkout, retaining submodule repository identity."""
    path = str(Path(cwd).expanduser().resolve())
    try:
        result = subprocess.run(
            [
                "git",
                "-C",
                path,
                "rev-parse",
                "--path-format=absolute",
                "--show-toplevel",
                "--git-common-dir",
            ],
            capture_output=True,
            text=True,
            timeout=1,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return path
    parts = result.stdout.splitlines()
    if result.returncode or len(parts) != 2:
        return path
    root, common = parts
    # A submodule has .git/modules/<name>, not <main-checkout>/.git. Returning
    # its parent here would misattribute CandyStore to the 33GOD parent.
    return str(Path(common).parent) if Path(common).name == ".git" else root


def fetch_context(
    base_url: str,
    *,
    project: str | None,
    cwd: str,
    since: str | None,
    sessions: int,
    exclude_session: str | None,
    timeout: float,
) -> dict:
    url = urlsplit(base_url)
    if url.scheme not in {"http", "https"} or not url.netloc or url.username or url.password:
        raise ClientError("base URL must be an HTTP(S) URL without embedded credentials")
    params = {"sessions": str(sessions)}
    if project:
        params["project"] = project
    else:
        params["cwd"] = project_directory(cwd)
    if since:
        params["since"] = since
    if exclude_session:
        params["exclude_session"] = exclude_session
    request = Request(
        base_url.rstrip("/") + "/context/latest?" + urlencode(params),
        headers={"Accept": "application/json"},
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            body = response.read(MAX_RESPONSE_BYTES + 1)
    except HTTPError as exc:
        if exc.code == 400:
            try:
                error = json.loads(exc.read(4096)).get("error", "invalid context request")
            except (ValueError, AttributeError):
                error = "invalid context request"
            if (not project and error ==
                    "working directory is not a registered project; specify --project"):
                raise NoProjectError(str(error)) from exc
            raise ClientError(str(error)) from exc
        raise ClientError(f"CandyStore returned HTTP {exc.code}") from exc
    except (URLError, OSError, TimeoutError) as exc:
        raise ClientError("CandyStore is unavailable or timed out") from exc
    if len(body) > MAX_RESPONSE_BYTES:
        raise ClientError("CandyStore context response exceeded the size limit")
    try:
        result = json.loads(body)
    except (ValueError, UnicodeDecodeError) as exc:
        raise ClientError("CandyStore returned invalid JSON") from exc
    if (not isinstance(result, dict)
            or type(result.get("schema_version")) is not int
            or result["schema_version"] != 1):
        raise ClientError("CandyStore returned an unsupported context response")
    return result


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="candystore", description="CandyStore event history and session handoffs"
    )
    commands = root.add_subparsers(dest="command", required=True)
    commands.add_parser("serve", help="start the ingest/query HTTP server")
    context = commands.add_parser("context", help="recover work across agent CLIs")
    subcommands = context.add_subparsers(dest="context_command", required=True)
    latest = subcommands.add_parser("latest", help="recent sessions in the current project")
    latest.add_argument(
        "--project", help="registry slug or project alias; otherwise detect from cwd"
    )
    latest.add_argument("--cwd", default=os.getcwd(), help="directory for project detection")
    latest.add_argument("--since", help="ISO date/time or duration (24h, 7d); defaults to 30d")
    latest.add_argument("--sessions", type=int, default=3, help="number of sessions (1–10)")
    latest.add_argument(
        "--exclude-session",
        default=next((os.environ[name] for name in SESSION_ENV if os.environ.get(name)), None),
        help="omit this native/correlation ID; defaults to the current agent session",
    )
    latest.add_argument(
        "--json", action="store_true", help="structured evidence instead of Markdown"
    )
    latest.add_argument(
        "--hook-outcome", action="store_true", help=argparse.SUPPRESS
    )
    latest.add_argument(
        "--base-url",
        default=os.environ.get("CANDYSTORE_URL") or DEFAULT_URL,
        help="Candystore API base; defaults to $CANDYSTORE_URL, then the 8683 port contract",
    )
    latest.add_argument("--timeout", type=float, default=5, help="HTTP deadline in seconds")
    prune = commands.add_parser(
        "prune", help="archive then delete events of given types older than N days"
    )
    prune.add_argument(
        "--type", dest="types", action="append", required=True,
        help="event type or entity family to prune (repeatable), e.g."
        " bloodbank.agent.tool.requested or bloodbank.agent.tool.*",
    )
    prune.add_argument(
        "--older-than", type=int, required=True, metavar="DAYS", help="arrival age in days"
    )
    prune.add_argument("--archive-dir", type=Path, help="gzip JSONL archive directory")
    prune.add_argument("--batch", type=int, default=5000, help="rows per transaction")
    prune.add_argument("--limit", type=int, help="stop after this many rows (drills)")
    prune.add_argument("--dry-run", action="store_true", help="count eligible rows only")
    restore = commands.add_parser("restore", help="re-insert events from a prune archive")
    restore.add_argument("archive", type=Path, help="events-*.jsonl.gz written by prune")
    _spend_parser(commands)
    return root


def _spend_parser(commands) -> None:
    """`candystore spend`: LLM spend per root task, value and routing strategy."""
    spend = commands.add_parser(
        "spend", help="LLM spend per root task, story-point value and routing strategy"
    )
    sub = spend.add_subparsers(dest="spend_command", required=True)

    def reads(p) -> None:
        p.add_argument("--json", action="store_true", help="JSON instead of a table")
        p.add_argument(
            "--direct", action="store_true",
            help="query the database instead of the API (needs DATABASE_URL reach)",
        )
        p.add_argument(
            "--base-url",
            default=os.environ.get("CANDYSTORE_URL") or DEFAULT_URL,
            help="Candystore API base; defaults to $CANDYSTORE_URL, then the 8683 port contract",
        )

    sweep = sub.add_parser(
        "sweep", help="fold new bloodbank.llm.usage.recorded events into the spend tables"
    )
    sweep.add_argument(
        "--since", help="re-read from this time (ISO or 7d) instead of the watermark"
    )
    sweep.add_argument("--max-plane-lookups", type=int, default=300, help="Plane lookups per run")
    sweep.add_argument(
        "--reresolve", action="store_true",
        help="re-run the root ladder for sessions already rooted",
    )
    root = sub.add_parser(
        "root", help="one root task's subtree: roles, routes, strategies, sessions"
    )
    root.add_argument("ref", help="ticket key (AAI-123) or session:<id>; any ticket in the tree")
    reads(root)
    top = sub.add_parser("top", help="top spenders in a window")
    top.add_argument("--since", default="7d", help="ISO date/time or duration (default 7d)")
    top.add_argument("--by", choices=("root", "strategy", "route", "role"), default="root")
    top.add_argument("--limit", type=int, default=20)
    top.add_argument("--sort", choices=("cost", "tokens", "requests"), default="cost")
    reads(top)
    strategy = sub.add_parser(
        "strategy", help="per routing-strategy stats (the gateway strategy sweep's input)"
    )
    strategy.add_argument("--since", default="7d", help="ISO date/time or duration (default 7d)")
    reads(strategy)
    value = sub.add_parser("value", help="story-point value of a root task")
    value_sub = value.add_subparsers(dest="value_command", required=True)
    vset = value_sub.add_parser(
        "set", help="record a value as an immutable bloodbank.llm.task.annotated fact"
    )
    vset.add_argument("root_ref", help="ticket key (AAI-123) or session:<id>")
    vset.add_argument("value", help="the number; fib values must be 1 2 3 5 8 13 21 34 55 89")
    vset.add_argument("--kind", choices=("fib", "points", "complexity"), default="fib")
    vset.add_argument("--by", required=True, help="jarad | human:<name> | agent:<id>")
    vset.add_argument("-m", "--basis", help="why this value")


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--usage-spec" in argv and "--" not in argv[:argv.index("--usage-spec")]:
        sys.stdout.write(Path(__file__).with_name("candystore.usage.kdl").read_text())
        return 0
    command_parser = parser()
    # Bare `candystore` prints help. It used to start the server, but the server
    # runs in the platform container (python -m candystore.main, never this
    # parser), so on the host a bare call only crashed against the wrong DB.
    if not argv:
        command_parser.print_help()
        return 0
    if argv == ["serve"]:
        from candystore.main import main as serve

        return serve()
    args = command_parser.parse_args(argv)
    if args.command == "spend":
        return _spend(args)
    if args.command in ("prune", "restore"):
        from candystore import retention

        try:
            if args.command == "prune":
                report = retention.prune(
                    args.types,
                    args.older_than,
                    args.archive_dir or retention.DEFAULT_ARCHIVE_DIR,
                    batch=args.batch,
                    limit=args.limit,
                    dry_run=args.dry_run,
                )
            else:
                report = retention.restore(args.archive)
        except (ValueError, RuntimeError, OSError) as exc:
            print(f"candystore: {exc}", file=sys.stderr)
            return 1
        print(json.dumps(report, indent=2, default=str))
        return 0
    if not 1 <= args.sessions <= 10:
        command_parser.error("--sessions must be between 1 and 10")
    if not 0 < args.timeout <= 30:
        command_parser.error("--timeout must be greater than 0 and at most 30")
    try:
        response = fetch_context(
            args.base_url,
            project=args.project,
            cwd=args.cwd,
            since=args.since,
            sessions=args.sessions,
            exclude_session=args.exclude_session,
            timeout=args.timeout,
        )
    except NoProjectError as exc:
        if args.hook_outcome:
            print(json.dumps({"status": "skipped", "reason": "no_project"}))
            return 0
        print(f"candystore: {exc}", file=sys.stderr)
        return 1
    except ClientError as exc:
        print(f"candystore: {exc}", file=sys.stderr)
        return 1
    if args.hook_outcome:
        try:
            print(json.dumps(hook_outcome(response), ensure_ascii=False))
        except ClientError as exc:
            print(f"candystore: {exc}", file=sys.stderr)
            return 1
        return 0
    print(json.dumps(response, ensure_ascii=False) if args.json else render_context(response))
    return 0


def _spend(args) -> int:
    import psycopg2

    from candystore import spend, spend_report

    try:
        if args.spend_command == "sweep":
            report = spend.sweep(
                args.since, max_plane_lookups=args.max_plane_lookups, reresolve=args.reresolve
            )
            print(json.dumps(report, indent=2, default=str))
            return 0
        if args.spend_command == "value":
            result = spend.set_value(
                args.root_ref, args.value, kind=args.kind, by=args.by, basis=args.basis
            )
            print(json.dumps(result, indent=2, default=str))
            return 0
        if args.spend_command == "root":
            if args.direct:
                with spend_report.read_cursor() as cur:
                    report = spend_report.root_report(cur, args.ref.strip())
            else:
                report = spend_report.fetch(
                    args.base_url, spend_report.root_path(args.ref.strip()), {}
                )
            if report is None:
                print(f"candystore: no spend recorded for {args.ref}", file=sys.stderr)
                return 1
            render = spend_report.render_root
        elif args.spend_command == "top":
            if args.direct:
                with spend_report.read_cursor() as cur:
                    report = spend_report.top_report(
                        cur, args.since, args.by, limit=args.limit, sort=args.sort
                    )
            else:
                report = spend_report.fetch(args.base_url, "/spend/top", {
                    "since": args.since, "by": args.by, "limit": str(args.limit),
                    "sort": args.sort,
                })
            render = spend_report.render_top
        else:
            if args.direct:
                with spend_report.read_cursor() as cur:
                    report = spend_report.strategy_report(cur, args.since)
            else:
                report = spend_report.fetch(
                    args.base_url, "/spend/strategy", {"since": args.since}
                )
            render = spend_report.render_strategy
    except (ValueError, RuntimeError, OSError, psycopg2.Error) as exc:
        print(f"candystore: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2, default=str) if args.json else render(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
