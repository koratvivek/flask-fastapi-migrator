"""Run the original Flask pytest suite against the committed FastAPI app."""

from pathlib import Path

from migrator.validator import validate_app

ROOT = Path(__file__).resolve().parent.parent


def test_migrated_app_passes_original_suite():
    result = validate_app(ROOT / "migrated", ROOT / "sample_app" / "tests")
    assert result.ok, result.errors
