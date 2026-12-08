"""Documentation retrieval (RAG) module: chunking, disk caching, and vector search."""

import hashlib
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any
import numpy as np
from google import genai
from insightflow.config import (
    DOCS_CORPUS_DIR,
    EMBEDDINGS_CACHE_FILE,
    GEMINI_API_KEY,
    GEMINI_EMBEDDING_MODEL,
    retry_with_backoff,
)


@dataclass
class DocChunk:
    """A semantic chunk of a documentation markdown file."""
    chunk_id: str
    doc_name: str
    section_title: str
    content: str


def compute_docs_hash(docs_dir: Path) -> str:
    """Compute SHA256 hash of all markdown files in docs_dir to detect content updates."""
    hasher = hashlib.sha256()
    for md_file in sorted(docs_dir.glob("*.md")):
        hasher.update(md_file.name.encode("utf-8"))
        hasher.update(md_file.read_bytes())
    return hasher.hexdigest()


def chunk_markdown_file(file_path: Path, max_chars: int = 800) -> list[DocChunk]:
    """Split markdown file into chunks by headers and paragraphs with stable IDs."""
    text = file_path.read_text(encoding="utf-8")
    doc_name, doc_stem = file_path.name, file_path.stem
    sections = re.split(r"(^#{1,4}\s+.+$)", text, flags=re.MULTILINE)
    chunks: list[DocChunk] = []
    current_title = "General"
    chunk_idx = 1
    i = 0
    while i < len(sections):
        part = sections[i].strip()
        if not part:
            i += 1
            continue
        if re.match(r"^#{1,4}\s+", part):
            current_title = re.sub(r"^#{1,4}\s+", "", part).strip()
            body = sections[i + 1].strip() if i + 1 < len(sections) else ""
            i += 2
        else:
            body = part
            i += 1
        if not body:
            continue
        for para in [p.strip() for p in body.split("\n\n") if p.strip()]:
            chunks.append(DocChunk(
                chunk_id=f"{doc_stem}_c{chunk_idx:03d}",
                doc_name=doc_name,
                section_title=current_title,
                content=para,
            ))
            chunk_idx += 1
    return chunks


def load_all_chunks(docs_dir: Path = DOCS_CORPUS_DIR) -> list[DocChunk]:
    """Scan docs_dir and extract chunks from all markdown files."""
    if not docs_dir.exists():
        return []
    all_chunks: list[DocChunk] = []
    for md_file in sorted(docs_dir.glob("*.md")):
        all_chunks.extend(chunk_markdown_file(md_file))
    return all_chunks


def embed_texts(
    texts: list[str],
    client: genai.Client | None = None,
    model: str = GEMINI_EMBEDDING_MODEL,
) -> np.ndarray:
    """Generate normalized vector embeddings for texts using Gemini API."""
    if not texts:
        return np.empty((0, 768), dtype=np.float32)
    if client is None:
        client = genai.Client(api_key=GEMINI_API_KEY)
    response = retry_with_backoff(client.models.embed_content, model=model, contents=texts)
    arr = np.array([e.values for e in response.embeddings], dtype=np.float32)
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return arr / norms


def build_or_load_index(
    docs_dir: Path = DOCS_CORPUS_DIR,
    cache_file: Path = EMBEDDINGS_CACHE_FILE,
    client: genai.Client | None = None,
    force_rebuild: bool = False,
) -> tuple[np.ndarray, list[DocChunk]]:
    """Load cached embeddings from disk if docs unchanged, else compute and cache."""
    chunks = load_all_chunks(docs_dir)
    if not chunks:
        return np.empty((0, 768), dtype=np.float32), []
    current_hash = compute_docs_hash(docs_dir)
    if not force_rebuild and cache_file.exists():
        try:
            data = np.load(cache_file, allow_pickle=True)
            if str(data.get("docs_hash", "")) == current_hash:
                return data["vectors"], [DocChunk(**d) for d in data["chunks"]]
        except Exception:
            pass  # Rebuild on corrupt cache
    texts = [f"Title: {c.section_title}\n\n{c.content}" for c in chunks]
    vectors = embed_texts(texts, client=client)
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        cache_file,
        vectors=vectors,
        chunks=np.array([asdict(c) for c in chunks], dtype=object),
        docs_hash=current_hash,
    )
    return vectors, chunks


def retrieve_top_k(
    query: str,
    top_k: int = 3,
    docs_dir: Path = DOCS_CORPUS_DIR,
    cache_file: Path = EMBEDDINGS_CACHE_FILE,
    client: genai.Client | None = None,
) -> list[dict[str, Any]]:
    """Retrieve top-k relevant documentation chunks using cosine similarity."""
    vectors, chunks = build_or_load_index(docs_dir=docs_dir, cache_file=cache_file, client=client)
    if len(chunks) == 0 or vectors.shape[0] == 0:
        return []
    query_vec = embed_texts([query], client=client)[0]
    scores = np.dot(vectors, query_vec)
    top_indices = np.argsort(scores)[::-1][:top_k]
    return [
        {
            "doc": chunks[idx].doc_name,
            "chunk_id": chunks[idx].chunk_id,
            "section": chunks[idx].section_title,
            "snippet": chunks[idx].content,
            "score": round(float(scores[idx]), 4),
        }
        for idx in top_indices
    ]
