"""CLI for ingest, migrate, verify, and report."""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import uuid
from pathlib import Path

from langgraph.types import Command

from migrator import rag, validator
from migrator.graph import build_graph

ROOT = Path(__file__).resolve().parent.parent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="migrator", description="Flask to FastAPI migrator")
    sub = parser.add_subparsers(dest="command", required=True)

    ingest_p = sub.add_parser("ingest", help="Chunk and embed rules/ into Chroma")
    ingest_p.add_argument("--rules", default=str(ROOT / "rules"))

    migrate_p = sub.add_parser("migrate", help="Run the LangGraph migration loop")
    migrate_p.add_argument("repo", help="Path to the Flask app")
    migrate_p.add_argument("--out", default="out", help="Directory for approved files")
    migrate_p.add_argument("--tests", default=None, help="Original pytest suite")
    migrate_p.add_argument("--yes", action="store_true", help="Auto-approve files that validate")
    migrate_p.add_argument("--max-attempts", type=int, default=3)

    verify_p = sub.add_parser("verify", help="Run deterministic checks on a migrated app")
    verify_p.add_argument("--app", default="migrated")
    verify_p.add_argument("--tests", default="sample_app/tests")

    args = parser.parse_args(argv)
    if args.command == "ingest":
        count = rag.ingest(rules_dir=args.rules)
        print(f"ingested {count} rule chunks")
        return 0
    if args.command == "verify":
        return _verify(args.app, args.tests)
    if args.command == "migrate":
        return _migrate(args)
    return 1


def _verify(app_dir: str, tests_path: str) -> int:
    result = validator.validate_app(app_dir, tests_path)
    if result.ok:
        print(f"verify ok: {', '.join(result.checks)}")
        return 0
    print(result.errors, file=sys.stderr)
    return 1


def _migrate(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve()
    if not repo.is_dir():
        print(f"repo not found: {repo}", file=sys.stderr)
        return 1

    tests = Path(args.tests).resolve() if args.tests else (repo / "tests")
    output = Path(args.out).resolve()
    output.mkdir(parents=True, exist_ok=True)

    rag.ingest()
    graph = build_graph()
    thread_id = str(uuid.uuid4())
    config = {"configurable": {"thread_id": thread_id}}
    initial = {
        "repo_path": str(repo),
        "output_path": str(output),
        "tests_path": str(tests) if tests.exists() else "",
        "auto_approve": bool(args.yes),
        "max_attempts": args.max_attempts,
        "started_at": 0.0,
        "results": [],
        "status": "starting",
    }

    try:
        result = graph.invoke(initial, config=config)
        result = _drain_interrupts(graph, config, result)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    report = (result or {}).get("report")
    if report:
        print(f"wrote {output / 'migration_report.json'}")
        failed = [row for row in report.get("results") or [] if not row.get("final_ok")]
        return 1 if failed else 0
    return 0


def _drain_interrupts(graph, config, result):
    while True:
        payload = _interrupt_payload(result)
        if payload is None:
            snapshot = graph.get_state(config)
            interrupts = []
            for task in snapshot.tasks or []:
                interrupts.extend(getattr(task, "interrupts", []) or [])
            if not interrupts:
                return result if isinstance(result, dict) else snapshot.values
            payload = interrupts[0].value
        decision = _prompt_human(payload)
        result = graph.invoke(Command(resume=decision), config=config)


def _interrupt_payload(result):
    if result is None:
        return None
    interrupts = None
    if isinstance(result, dict):
        interrupts = result.get("__interrupt__")
    else:
        interrupts = getattr(result, "interrupts", None)
    if not interrupts:
        return None
    first = interrupts[0]
    return getattr(first, "value", first)


def _prompt_human(payload: dict) -> dict:
    filepath = payload.get("filepath")
    print()
    print(f"=== review {filepath}  status={payload.get('status')}  attempt={payload.get('attempt')} ===")
    diff = payload.get("diff") or "(no diff)"
    print(diff)
    if payload.get("errors"):
        print("validator errors:")
        print(payload["errors"])
    while True:
        raw = input("approve / edit / reject? ").strip().lower()
        if raw in {"a", "approve"}:
            return {"action": "approve"}
        if raw in {"r", "reject"}:
            return {"action": "reject"}
        if raw in {"e", "edit"}:
            edited = _edit_in_tempfile(filepath or "file.py", payload.get("target") or "")
            return {"action": "edit", "target": edited}
        print("please type approve, edit, or reject")


def _edit_in_tempfile(filepath: str, target: str) -> str:
    suffix = Path(filepath).suffix or ".py"
    with tempfile.NamedTemporaryFile("w+", suffix=suffix, delete=False, encoding="utf-8") as handle:
        handle.write(target)
        temp_name = handle.name
    editor = os.environ.get("EDITOR", "nano")
    os.system(f'{editor} "{temp_name}"')
    edited = Path(temp_name).read_text(encoding="utf-8")
    Path(temp_name).unlink(missing_ok=True)
    return edited


if __name__ == "__main__":
    raise SystemExit(main())
