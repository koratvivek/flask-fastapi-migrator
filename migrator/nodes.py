"""One function per graph node."""

from __future__ import annotations

import ast
import json
import shutil
import time
from pathlib import Path

from langgraph.types import interrupt

from migrator import llm, rag, validator
from migrator.state import FileResult, MigrationState

SKIP_DIRS = {"tests", "__pycache__", ".venv", ".migrator", ".git"}
FLASK_MARKERS = (
    "flask",
    "jsonify",
    "send_file",
    "request.args",
    "@app.route",
    "session",
)


def plan(state: MigrationState) -> dict:
    repo = Path(state["repo_path"]).resolve()
    files = _ordered_python_files(repo)
    staging = Path(state.get("staging_dir") or (repo.parent / ".migrator" / "staging"))
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True, exist_ok=True)
    _copy_tree(repo, staging)

    return {
        "files": files,
        "file_index": 0,
        "results": [],
        "staging_dir": str(staging),
        "started_at": state.get("started_at") or time.time(),
        "status": "planned",
        "errors": "",
        "attempt": 0,
        "max_attempts": state.get("max_attempts") or 3,
    }


def load_file(state: MigrationState) -> dict:
    files = state.get("files") or []
    index = int(state.get("file_index") or 0)
    if index >= len(files):
        return {"status": "done", "filepath": ""}

    repo = Path(state["repo_path"])
    relative = files[index]
    source = (repo / relative).read_text(encoding="utf-8")
    return {
        "filepath": relative,
        "source": source,
        "constructs": [],
        "retrievedrules": [],
        "target": "",
        "attempt": 1,
        "errors": "",
        "status": "loaded",
        "first_pass_ok": False,
        "needs_migration": _needs_migration(source),
    }


def analyze(state: MigrationState) -> dict:
    source = state["source"]
    filepath = state["filepath"]
    if not state.get("needs_migration"):
        constructs = _local_constructs(source)
    else:
        constructs = llm.analyze_constructs(source, filepath)
        if not constructs:
            constructs = _local_constructs(source)
    return {"constructs": constructs, "status": "analyzed"}


def retrieve(state: MigrationState) -> dict:
    constructs = state.get("constructs") or []
    rules = rag.retrieve(constructs)
    _log_attempt(state, event="retrieve", extra={"rules": rules})
    return {"retrievedrules": rules, "status": "retrieved"}


def translate(state: MigrationState) -> dict:
    source = state["source"]
    if not state.get("needs_migration"):
        target = source
    else:
        target = llm.translate_file(source, state["filepath"], state.get("retrievedrules") or [])
    _write_staging(state, target)
    _log_attempt(state, event="translate", extra={"attempt": state.get("attempt", 1)})
    return {"target": target, "status": "translated", "errors": ""}


def validate(state: MigrationState) -> dict:
    staging = Path(state["staging_dir"])
    relative = state["filepath"]
    tests_path = state.get("tests_path")
    result = validator.validate_staging_file(staging, relative, tests_path)
    attempt = int(state.get("attempt") or 1)
    first_pass_ok = bool(state.get("first_pass_ok"))
    if attempt == 1:
        first_pass_ok = result.ok

    status = "valid" if result.ok else "invalid"
    errors = "" if result.ok else validator.parse_errors(result.errors)
    _log_attempt(
        state,
        event="validate",
        extra={"attempt": attempt, "ok": result.ok, "errors": errors, "checks": result.checks},
    )
    return {
        "status": status,
        "errors": errors,
        "first_pass_ok": first_pass_ok,
    }


def repair(state: MigrationState) -> dict:
    attempt = int(state.get("attempt") or 1) + 1
    repaired = llm.repair_file(
        current=state.get("target") or "",
        filepath=state["filepath"],
        errors=state.get("errors") or "",
        rules=state.get("retrievedrules") or [],
        original=state.get("source") or "",
    )
    _write_staging(state, repaired)
    _log_attempt(state, event="repair", extra={"attempt": attempt, "errors": state.get("errors")})
    return {
        "target": repaired,
        "attempt": attempt,
        "status": "repaired",
        "errors": "",
    }


def approve(state: MigrationState) -> dict:
    """Pause before writing the approved file to the output directory."""
    decision_payload = {
        "filepath": state["filepath"],
        "status": state.get("status"),
        "attempt": state.get("attempt"),
        "errors": state.get("errors") or "",
        "diff": _unified_diff(state.get("source") or "", state.get("target") or "", state["filepath"]),
        "target": state.get("target") or "",
        "source": state.get("source") or "",
    }

    if state.get("auto_approve"):
        decision = {"action": "approve" if state.get("status") == "valid" else "reject"}
    else:
        decision = interrupt(decision_payload)

    action = str((decision or {}).get("action", "reject")).lower()
    target = state.get("target") or ""
    if action == "edit":
        edited = (decision or {}).get("target")
        if not edited:
            raise ValueError("edit decision requires a 'target' field with the full file")
        target = edited if edited.endswith("\n") else edited + "\n"
        _write_staging(state, target)
        return {
            "target": target,
            "status": "edited",
            "errors": "",
        }

    results = list(state.get("results") or [])
    file_status = state.get("status") or "invalid"
    written = False
    if action == "approve" and file_status == "valid":
        _write_output(state, target)
        written = True
        final_status = "migrated"
    elif action == "reject":
        final_status = "rejected"
    else:
        final_status = "failed" if file_status != "valid" else "rejected"

    record: FileResult = {
        "filepath": state["filepath"],
        "status": final_status,
        "attempts": int(state.get("attempt") or 1),
        "first_pass_ok": bool(state.get("first_pass_ok")),
        "final_ok": written,
        "rules": list(state.get("retrievedrules") or []),
        "errors": state.get("errors") or "",
        "decision": action,
    }
    results.append(record)
    _log_attempt(state, event="approve", extra=record)
    return {
        "results": results,
        "file_index": int(state.get("file_index") or 0) + 1,
        "status": final_status,
        "target": target,
    }


def report(state: MigrationState) -> dict:
    results = list(state.get("results") or [])
    started = float(state.get("started_at") or time.time())
    elapsed = round(time.time() - started, 3)
    files_migrated = [row["filepath"] for row in results if row.get("final_ok")]
    first_pass = [row for row in results if row.get("first_pass_ok")]
    final_ok = [row for row in results if row.get("final_ok")]
    total = len(results) or 1
    rules_per_file = {
        row["filepath"]: [
            {"id": rule.get("id"), "source": rule.get("source"), "score": rule.get("score")}
            for rule in row.get("rules") or []
        ]
        for row in results
    }
    payload = {
        "files_migrated": files_migrated,
        "attempts_per_file": {row["filepath"]: row.get("attempts", 0) for row in results},
        "first_pass_validator_rate": round(len(first_pass) / total, 3),
        "final_validator_rate": round(len(final_ok) / total, 3),
        "rules_retrieved_per_file": rules_per_file,
        "wall_clock_seconds": elapsed,
        "results": results,
    }

    output = Path(state.get("output_path") or "out")
    output.mkdir(parents=True, exist_ok=True)
    report_path = output / "migration_report.json"
    report_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    _print_table(payload)
    return {"report": payload, "status": "reported"}


def route_after_plan(state: MigrationState) -> str:
    return "load_file"


def route_after_load(state: MigrationState) -> str:
    if state.get("status") == "done" or not state.get("filepath"):
        return "report"
    return "analyze"


def route_after_validate(state: MigrationState) -> str:
    if state.get("status") == "valid":
        return "approve"
    attempt = int(state.get("attempt") or 1)
    max_attempts = int(state.get("max_attempts") or 3)
    if attempt < max_attempts:
        return "repair"
    return "approve"


def route_after_approve(state: MigrationState) -> str:
    if state.get("status") == "edited":
        return "validate"
    return "load_file"


def _ordered_python_files(repo: Path) -> list[str]:
    modules: dict[str, Path] = {}
    for path in repo.rglob("*.py"):
        if any(part in SKIP_DIRS for part in path.relative_to(repo).parts):
            continue
        relative = path.relative_to(repo).as_posix()
        modules[relative] = path

    graph: dict[str, set[str]] = {name: set() for name in modules}
    for name, path in modules.items():
        source = path.read_text(encoding="utf-8")
        for imported in _local_imports(source, modules):
            if imported != name:
                graph[name].add(imported)

    ordered: list[str] = []
    temporary: set[str] = set()
    permanent: set[str] = set()

    def visit(node: str) -> None:
        if node in permanent:
            return
        if node in temporary:
            return
        temporary.add(node)
        for dep in sorted(graph[node]):
            visit(dep)
        temporary.remove(node)
        permanent.add(node)
        ordered.append(node)

    for name in sorted(graph):
        visit(name)
    return ordered


def _local_imports(source: str, modules: dict[str, Path]) -> set[str]:
    found: set[str] = set()
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return found

    module_names = {Path(name).stem: name for name in modules if Path(name).parent == Path(".")}
    nested = {name[:-3].replace("/", "."): name for name in modules}

    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.append(node.module)
        for name in names:
            if name in nested:
                found.add(nested[name])
            elif name in module_names:
                found.add(module_names[name])
            else:
                top = name.split(".")[0]
                if top in module_names:
                    found.add(module_names[top])
    return found


def _needs_migration(source: str) -> bool:
    lowered = source.lower()
    return any(marker in lowered for marker in FLASK_MARKERS)


def _local_constructs(source: str) -> list[dict]:
    constructs = []
    for marker in FLASK_MARKERS:
        if marker in source.lower() or marker in source:
            constructs.append(
                {
                    "kind": "marker",
                    "name": marker,
                    "detail": f"found {marker}",
                    "lineno": None,
                }
            )
    if not constructs:
        constructs.append(
            {
                "kind": "module",
                "name": "shared",
                "detail": "shared module with no Flask constructs",
                "lineno": None,
            }
        )
    return constructs


def _copy_tree(repo: Path, staging: Path) -> None:
    for path in repo.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(repo)
        if any(part in SKIP_DIRS for part in relative.parts):
            continue
        dest = staging / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, dest)


def _write_staging(state: MigrationState, target: str) -> None:
    dest = Path(state["staging_dir"]) / state["filepath"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(target, encoding="utf-8")


def _write_output(state: MigrationState, target: str) -> None:
    dest = Path(state["output_path"]) / state["filepath"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(target, encoding="utf-8")


def _unified_diff(source: str, target: str, filepath: str) -> str:
    import difflib

    return "".join(
        difflib.unified_diff(
            source.splitlines(keepends=True),
            target.splitlines(keepends=True),
            fromfile=f"a/{filepath}",
            tofile=f"b/{filepath}",
        )
    )


def _log_attempt(state: MigrationState, event: str, extra: dict | None = None) -> None:
    log_dir = Path(state.get("output_path") or "out")
    # Log beside the run, not into the approved tree until report time.
    run_dir = Path(".migrator") / "runs"
    run_dir.mkdir(parents=True, exist_ok=True)
    record = {
        "event": event,
        "filepath": state.get("filepath"),
        "attempt": state.get("attempt"),
        "status": state.get("status"),
        "ts": time.time(),
    }
    if extra:
        record.update(extra)
    with (run_dir / "attempts.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, default=str) + "\n")


def _print_table(report: dict) -> None:
    print()
    print(f"{'file':<24} {'attempts':>8} {'first':>8} {'final':>8} {'status':<10}")
    print("-" * 64)
    for row in report.get("results") or []:
        print(
            f"{row.get('filepath', ''):<24} "
            f"{row.get('attempts', 0):>8} "
            f"{'ok' if row.get('first_pass_ok') else 'fail':>8} "
            f"{'ok' if row.get('final_ok') else 'fail':>8} "
            f"{row.get('status', ''):<10}"
        )
    print("-" * 64)
    print(
        f"first-pass rate: {report['first_pass_validator_rate']:.0%}   "
        f"final rate: {report['final_validator_rate']:.0%}   "
        f"wall clock: {report['wall_clock_seconds']}s"
    )
    print()
