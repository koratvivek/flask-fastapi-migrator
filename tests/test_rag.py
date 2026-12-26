from pathlib import Path

from migrator.rag import chunk_markdown, ingest, load_rule_chunks, retrieve

ROOT = Path(__file__).resolve().parent.parent


def test_rule_files_chunk_on_headings():
    chunks = load_rule_chunks(ROOT / "rules")
    assert len(chunks) >= 5
    headings = {chunk["heading"] for chunk in chunks}
    assert any("jsonify" in chunk["text"].lower() or "returned dict" in chunk["text"].lower() for chunk in chunks)
    assert headings


def test_chunk_markdown_splits_sections():
    text = "# Title\n\nintro\n\n## One\n\nalpha\n\n## Two\n\nbeta\n"
    chunks = chunk_markdown(text, "demo.md")
    assert len(chunks) == 3
    assert chunks[1]["heading"] == "One"
    assert "alpha" in chunks[1]["text"]


def test_retrieve_returns_scores(tmp_path):
    persist = tmp_path / "chroma"
    count = ingest(rules_dir=ROOT / "rules", persist_dir=persist)
    assert count >= 5
    hits = retrieve(
        [{"kind": "session", "name": "session", "detail": "Flask session cookie login"}],
        persist_dir=persist,
        rules_dir=ROOT / "rules",
    )
    assert 1 <= len(hits) <= 5
    assert all("score" in hit and "text" in hit for hit in hits)
    assert hits[0]["score"] >= hits[-1]["score"]
