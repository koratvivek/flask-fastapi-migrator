from pathlib import Path

from migrator.validator import compile_file, validate_app

ROOT = Path(__file__).resolve().parent.parent


def test_compile_migrated_app():
    result = compile_file(ROOT / "migrated" / "app.py")
    assert result.ok, result.errors


def test_validator_rejects_broken_syntax(tmp_path):
    broken = tmp_path / "app.py"
    broken.write_text("def nope(:\n", encoding="utf-8")
    result = compile_file(broken)
    assert not result.ok
    assert "py_compile" in result.checks


def test_validator_has_no_model_dependency():
    import migrator.validator as validator

    source = Path(validator.__file__).read_text(encoding="utf-8")
    assert "openai" not in source.lower()
    assert "langchain" not in source.lower()
    assert "llm" not in source.lower()


def test_flask_sample_still_passes_original_suite():
    # Sanity: the source app is green before anyone migrates it.
    import subprocess
    import sys

    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "tests", "-q"],
        cwd=ROOT / "sample_app",
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
