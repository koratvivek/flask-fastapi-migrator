"""Deterministic checks for a migrated tree. No model calls."""

from __future__ import annotations

import os
import py_compile
import shutil
import subprocess
import sys
import tempfile
import textwrap
import traceback
from dataclasses import dataclass, field
from pathlib import Path


FLASK_COMPAT_CONFTEST = '''
"""FastAPI TestClient adapter that speaks the original Flask test-client API."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import app

try:
    from store import store
except ImportError:  # pragma: no cover - apps without a store module
    store = None


class CompatResponse:
    def __init__(self, response):
        self._response = response
        self.status_code = response.status_code
        self.data = response.content
        self.headers = response.headers
        self.content_type = response.headers.get("content-type", "")

    def get_json(self, silent=False):
        try:
            return self._response.json()
        except Exception:
            if silent:
                return None
            raise

    @property
    def json(self):
        return self.get_json()

    def get_data(self, as_text=False):
        if as_text:
            return self.data.decode("utf-8")
        return self.data


class CompatClient:
    def __init__(self, app):
        self._client = TestClient(app)

    def _request(self, method, path, query_string=None, json=None, data=None, headers=None, **kwargs):
        params = query_string if query_string is not None else kwargs.pop("params", None)
        response = self._client.request(
            method,
            path,
            params=params,
            json=json,
            data=data,
            headers=headers,
            **kwargs,
        )
        return CompatResponse(response)

    def get(self, path, **kwargs):
        return self._request("GET", path, **kwargs)

    def post(self, path, **kwargs):
        return self._request("POST", path, **kwargs)

    def put(self, path, **kwargs):
        return self._request("PUT", path, **kwargs)

    def patch(self, path, **kwargs):
        return self._request("PATCH", path, **kwargs)

    def delete(self, path, **kwargs):
        return self._request("DELETE", path, **kwargs)


@pytest.fixture
def client():
    if store is not None and hasattr(store, "reset"):
        store.reset()
    compat = CompatClient(app)
    with compat._client:
        yield compat
'''


@dataclass
class CheckResult:
    ok: bool
    errors: str = ""
    checks: list[str] = field(default_factory=list)


def compile_file(path: Path | str) -> CheckResult:
    target = Path(path)
    try:
        py_compile.compile(str(target), doraise=True)
    except py_compile.PyCompileError as exc:
        return CheckResult(ok=False, errors=str(exc), checks=["py_compile"])
    except Exception:
        return CheckResult(ok=False, errors=traceback.format_exc(), checks=["py_compile"])
    return CheckResult(ok=True, checks=["py_compile"])


def compile_tree(root: Path | str) -> CheckResult:
    errors: list[str] = []
    compiled = 0
    for path in sorted(Path(root).rglob("*.py")):
        if _skip_path(path):
            continue
        result = compile_file(path)
        compiled += 1
        if not result.ok:
            errors.append(f"{path}: {result.errors}")
    if errors:
        return CheckResult(ok=False, errors="\n".join(errors), checks=["py_compile"])
    if compiled == 0:
        return CheckResult(ok=False, errors=f"No Python files to compile in {root}", checks=["py_compile"])
    return CheckResult(ok=True, checks=["py_compile"])


def import_app(app_dir: Path | str, module_name: str = "app") -> CheckResult:
    app_path = Path(app_dir).resolve()
    probe = textwrap.dedent(
        f"""
        import sys
        sys.path.insert(0, {str(app_path)!r})
        module = __import__({module_name!r})
        application = getattr(module, "app", None)
        if application is None:
            raise RuntimeError("migrated module has no attribute 'app'")
        print(type(application).__name__)
        """
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe],
        capture_output=True,
        text=True,
        cwd=str(app_path),
        env=_clean_env(),
    )
    if proc.returncode != 0:
        output = (proc.stderr or proc.stdout or "import failed").strip()
        return CheckResult(ok=False, errors=output, checks=["import"])
    return CheckResult(ok=True, checks=["import"])


def run_original_suite(
    app_dir: Path | str,
    tests_path: Path | str,
    timeout: int = 60,
) -> CheckResult:
    """Run the original pytest suite against the migrated app via TestClient."""
    app_path = Path(app_dir).resolve()
    tests = Path(tests_path).resolve()
    if not tests.exists():
        return CheckResult(ok=False, errors=f"Tests not found: {tests}", checks=["pytest"])

    with tempfile.TemporaryDirectory(prefix="migrator-pytest-") as tmp:
        tmp_path = Path(tmp)
        staged_tests = tmp_path / "tests"
        if tests.is_dir():
            shutil.copytree(tests, staged_tests)
        else:
            staged_tests.mkdir()
            shutil.copy2(tests, staged_tests / tests.name)

        # Replace the Flask client fixture with the FastAPI adapter.
        (staged_tests / "conftest.py").write_text(FLASK_COMPAT_CONFTEST, encoding="utf-8")

        env = _clean_env()
        env["PYTHONPATH"] = str(app_path)
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                str(staged_tests),
                "-q",
                "--tb=short",
                "-p",
                "no:cacheprovider",
            ],
            capture_output=True,
            text=True,
            cwd=str(app_path),
            env=env,
            timeout=timeout,
        )
        output = "\n".join(part for part in (proc.stdout, proc.stderr) if part).strip()
        if proc.returncode != 0:
            return CheckResult(ok=False, errors=output or "pytest failed", checks=["pytest"])
        return CheckResult(ok=True, errors="", checks=["pytest"])


def validate_file(path: Path | str) -> CheckResult:
    return compile_file(path)


def validate_app(app_dir: Path | str, tests_path: Path | str | None = None) -> CheckResult:
    checks: list[str] = []
    compiled = compile_tree(app_dir)
    checks.extend(compiled.checks)
    if not compiled.ok:
        return compiled

    imported = import_app(app_dir)
    checks.extend(imported.checks)
    if not imported.ok:
        imported.checks = checks
        return imported

    if tests_path is None:
        return CheckResult(ok=True, checks=checks)

    suite = run_original_suite(app_dir, tests_path)
    checks.extend(suite.checks)
    if not suite.ok:
        suite.checks = checks
        return suite
    return CheckResult(ok=True, checks=checks)


def validate_staging_file(
    staging_dir: Path | str,
    relative_path: str,
    tests_path: Path | str | None,
    entry_module: str = "app.py",
) -> CheckResult:
    """Compile the current file; run the suite once the entry module exists."""
    staging = Path(staging_dir)
    current = staging / relative_path
    compiled = compile_file(current)
    if not compiled.ok:
        return compiled

    # Shared modules only need to compile and import.
    if Path(relative_path).name != Path(entry_module).name:
        module = Path(relative_path).with_suffix("").as_posix().replace("/", ".")
        imported = _import_module(staging, module)
        imported.checks = compiled.checks + imported.checks
        return imported

    return validate_app(staging, tests_path)


def parse_errors(output: str) -> str:
    """Keep the traceback / pytest failure text; drop empty noise."""
    text = (output or "").strip()
    return text if text else "validation failed with no output"


def _import_module(app_dir: Path, module_name: str) -> CheckResult:
    probe = (
        "import sys\n"
        f"sys.path.insert(0, {str(app_dir.resolve())!r})\n"
        f"__import__({module_name!r})\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe],
        capture_output=True,
        text=True,
        cwd=str(app_dir),
        env=_clean_env(),
    )
    if proc.returncode != 0:
        return CheckResult(
            ok=False,
            errors=(proc.stderr or proc.stdout or "import failed").strip(),
            checks=["import"],
        )
    return CheckResult(ok=True, checks=["import"])


def _skip_path(path: Path) -> bool:
    parts = set(path.parts)
    return bool(parts & {"tests", "__pycache__", ".venv", ".migrator"})


def _clean_env() -> dict[str, str]:
    env = os.environ.copy()
    env.pop("PYTHONHOME", None)
    return env
