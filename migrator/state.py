"""Typed graph state.

The per-file fields match the migrator spec: filepath, source, constructs,
retrievedrules, target, attempt, errors, status, started_at, report.
Repo-level fields keep the plan/report loop moving across files.
"""

from __future__ import annotations

from typing import Any, TypedDict


class RetrievedRule(TypedDict):
    id: str
    text: str
    score: float
    source: str


class FileResult(TypedDict, total=False):
    filepath: str
    status: str
    attempts: int
    first_pass_ok: bool
    final_ok: bool
    rules: list[RetrievedRule]
    errors: str
    decision: str


class MigrationState(TypedDict, total=False):
    filepath: str
    source: str
    constructs: list[dict[str, Any]]
    retrievedrules: list[RetrievedRule]
    target: str
    attempt: int
    errors: str
    status: str
    started_at: float
    report: dict[str, Any]

    repo_path: str
    output_path: str
    tests_path: str
    staging_dir: str
    files: list[str]
    file_index: int
    results: list[FileResult]
    auto_approve: bool
    max_attempts: int
    first_pass_ok: bool
    needs_migration: bool
