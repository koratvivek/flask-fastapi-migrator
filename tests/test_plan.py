from pathlib import Path

from migrator.nodes import _ordered_python_files

ROOT = Path(__file__).resolve().parent.parent


def test_shared_modules_are_ordered_before_app():
    files = _ordered_python_files(ROOT / "sample_app")
    assert "store.py" in files
    assert "export.py" in files
    assert "app.py" in files
    assert files.index("store.py") < files.index("app.py")
    assert files.index("export.py") < files.index("app.py")
    assert all(not path.startswith("tests/") for path in files)
