"""Ingest markdown rules and retrieve the top chunks for a file's constructs."""

from __future__ import annotations

import hashlib
import math
import os
import re
from pathlib import Path
from typing import Iterable

from migrator.state import RetrievedRule

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RULES_DIR = ROOT / "rules"
DEFAULT_PERSIST_DIR = ROOT / ".migrator" / "chroma"
COLLECTION_NAME = "flask_fastapi_rules"
TOP_K = 5


def chunk_markdown(text: str, source: str) -> list[dict[str, str]]:
    """Split a rule file on ## headings so retrieval returns usable sections."""
    parts = re.split(r"(?m)^## ", text)
    chunks: list[dict[str, str]] = []
    preamble = parts[0].strip()
    title_match = re.search(r"(?m)^# (.+)$", preamble)
    title = title_match.group(1).strip() if title_match else Path(source).stem

    if preamble:
        chunks.append(
            {
                "id": _chunk_id(source, "preamble"),
                "text": preamble,
                "source": source,
                "heading": title,
            }
        )

    for part in parts[1:]:
        body = part.strip()
        if not body:
            continue
        heading, _, rest = body.partition("\n")
        heading = heading.strip()
        chunk_text = f"# {title}\n## {heading}\n{rest.strip()}".strip()
        chunks.append(
            {
                "id": _chunk_id(source, heading),
                "text": chunk_text,
                "source": source,
                "heading": heading,
            }
        )
    return chunks


def load_rule_chunks(rules_dir: Path | str = DEFAULT_RULES_DIR) -> list[dict[str, str]]:
    rules_path = Path(rules_dir)
    chunks: list[dict[str, str]] = []
    for path in sorted(rules_path.glob("*.md")):
        chunks.extend(chunk_markdown(path.read_text(encoding="utf-8"), path.name))
    return chunks


def ingest(
    rules_dir: Path | str = DEFAULT_RULES_DIR,
    persist_dir: Path | str | None = None,
) -> int:
    """Embed every rule chunk into Chroma. Returns the chunk count."""
    collection = _collection(persist_dir or persist_dir_from_env())
    chunks = load_rule_chunks(rules_dir)
    if not chunks:
        raise FileNotFoundError(f"No markdown rules found in {rules_dir}")

    existing = collection.get()
    if existing and existing.get("ids"):
        collection.delete(ids=existing["ids"])

    collection.add(
        ids=[chunk["id"] for chunk in chunks],
        documents=[chunk["text"] for chunk in chunks],
        metadatas=[
            {"source": chunk["source"], "heading": chunk["heading"]} for chunk in chunks
        ],
    )
    return len(chunks)


def retrieve(
    constructs: Iterable[dict] | Iterable[str],
    k: int = TOP_K,
    persist_dir: Path | str | None = None,
    rules_dir: Path | str = DEFAULT_RULES_DIR,
) -> list[RetrievedRule]:
    """Embed the construct list and return the top-k rule chunks with scores."""
    persist_path = Path(persist_dir) if persist_dir is not None else persist_dir_from_env()
    collection = _collection(persist_path)
    if collection.count() == 0:
        ingest(rules_dir=rules_dir, persist_dir=persist_path)

    query = _query_from_constructs(constructs)
    if not query.strip():
        query = "Flask to FastAPI migration routes request jsonify session"

    result = collection.query(query_texts=[query], n_results=min(k, max(collection.count(), 1)))
    documents = (result.get("documents") or [[]])[0]
    metadatas = (result.get("metadatas") or [[]])[0]
    distances = (result.get("distances") or [[]])[0]
    ids = (result.get("ids") or [[]])[0]

    retrieved: list[RetrievedRule] = []
    for idx, text in enumerate(documents):
        distance = float(distances[idx]) if idx < len(distances) else 1.0
        metadata = metadatas[idx] if idx < len(metadatas) else {}
        retrieved.append(
            {
                "id": ids[idx] if idx < len(ids) else f"rule-{idx}",
                "text": text,
                "score": _distance_to_score(distance),
                "source": str(metadata.get("source", "")),
            }
        )
    return retrieved


def _query_from_constructs(constructs: Iterable[dict] | Iterable[str]) -> str:
    parts: list[str] = []
    for item in constructs:
        if isinstance(item, str):
            parts.append(item)
            continue
        kind = str(item.get("kind", "")).strip()
        name = str(item.get("name", "")).strip()
        detail = str(item.get("detail", "")).strip()
        parts.append(" ".join(piece for piece in (kind, name, detail) if piece))
    return "\n".join(parts)


def _collection(persist_dir: Path | str):
    import chromadb

    persist_path = Path(persist_dir)
    persist_path.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(persist_path))
    return client.get_or_create_collection(
        name=COLLECTION_NAME,
        embedding_function=HashingEmbeddingFunction(),
        metadata={"hnsw:space": "cosine"},
    )


class HashingEmbeddingFunction:
    """Local embedding that does not depend on Chroma's ONNX MiniLM runtime.

    Chroma 1.5's DefaultEmbeddingFunction currently crashes with tokenizers 1.x
    (`Tokenizer` has no `enable_truncation`). Hashing keeps ingest/retrieve
    working offline and still stores vectors in Chroma with similarity scores.
    """

    def __init__(self, dim: int = 384) -> None:
        self.dim = dim

    def __call__(self, input: list[str]) -> list[list[float]]:
        return [self._embed(text) for text in input]

    def embed_query(self, input: list[str]) -> list[list[float]]:
        return self.__call__(input)

    @staticmethod
    def name() -> str:
        return "migrator-hashing"

    def get_config(self) -> dict:
        return {"dim": self.dim}

    @staticmethod
    def build_from_config(config: dict) -> "HashingEmbeddingFunction":
        return HashingEmbeddingFunction(dim=int(config.get("dim", 384)))

    def default_space(self) -> str:
        return "cosine"

    def supported_spaces(self) -> list[str]:
        return ["cosine", "l2", "ip"]

    def is_legacy(self) -> bool:
        return False

    def _embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        tokens = re.findall(r"[a-z0-9_@./-]+", text.lower())
        grams = tokens + [text.lower()[i : i + 3] for i in range(max(len(text) - 2, 0))]
        for gram in grams:
            digest = hashlib.sha256(gram.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "little") % self.dim
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vec[index] += sign
        norm = math.sqrt(sum(value * value for value in vec)) or 1.0
        return [value / norm for value in vec]


def _chunk_id(source: str, heading: str) -> str:
    digest = hashlib.sha1(f"{source}:{heading}".encode("utf-8")).hexdigest()[:12]
    slug = re.sub(r"[^a-z0-9]+", "-", heading.lower()).strip("-") or "chunk"
    return f"{Path(source).stem}-{slug}-{digest}"


def _distance_to_score(distance: float) -> float:
    # Chroma cosine distance is 1 - cosine similarity when space is cosine.
    score = 1.0 - distance
    if score < 0:
        return 0.0
    if score > 1:
        return 1.0
    return round(score, 4)


def persist_dir_from_env() -> Path:
    override = os.environ.get("MIGRATOR_CHROMA_DIR")
    return Path(override) if override else DEFAULT_PERSIST_DIR
