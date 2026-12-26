"""Run the graph with a stub translator so the loop is tested without an API key."""

from pathlib import Path

from migrator.graph import build_graph
from migrator import llm

ROOT = Path(__file__).resolve().parent.parent


def test_graph_migrates_sample_app_with_stub_model(tmp_path, monkeypatch):
    monkeypatch.setenv("MIGRATOR_CHROMA_DIR", str(tmp_path / "chroma"))

    def fake_analyze(source, filepath):
        return [{"kind": "route", "name": "@app.route", "detail": filepath, "lineno": 1}]

    def fake_translate(source, filepath, rules):
        migrated = ROOT / "migrated" / filepath
        if migrated.exists():
            return migrated.read_text(encoding="utf-8")
        return source

    def fake_repair(current, filepath, errors, rules, original):
        return fake_translate(original, filepath, rules)

    monkeypatch.setattr(llm, "analyze_constructs", fake_analyze)
    monkeypatch.setattr(llm, "translate_file", fake_translate)
    monkeypatch.setattr(llm, "repair_file", fake_repair)

    graph = build_graph()
    output = tmp_path / "out"
    result = graph.invoke(
        {
            "repo_path": str(ROOT / "sample_app"),
            "output_path": str(output),
            "tests_path": str(ROOT / "sample_app" / "tests"),
            "auto_approve": True,
            "max_attempts": 3,
            "started_at": 0.0,
            "results": [],
            "status": "starting",
            "staging_dir": str(tmp_path / "staging"),
        },
        config={"configurable": {"thread_id": "smoke"}},
    )

    report = result["report"]
    assert report["final_validator_rate"] == 1.0
    assert (output / "app.py").exists()
    assert (output / "migration_report.json").exists()
    assert set(report["files_migrated"]) == {"app.py", "export.py", "store.py"}
