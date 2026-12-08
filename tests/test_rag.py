"""Unit tests for documentation chunking, embedding, caching, and retrieval (all mocked, zero network)."""

from pathlib import Path
from unittest.mock import MagicMock
import numpy as np
import pytest
from insightflow.rag import (
    DocChunk,
    build_or_load_index,
    chunk_markdown_file,
    compute_docs_hash,
    embed_texts,
    load_all_chunks,
    retrieve_top_k,
)


@pytest.fixture
def sample_docs_dir(tmp_path):
    """Create a temporary docs directory with markdown files."""
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()

    doc1 = docs_dir / "dataset_overview.md"
    doc1.write_text(
        "# Dataset Overview\n\n"
        "This dataset contains 100k Brazilian e-commerce orders from Olist.\n\n"
        "## Order Statuses\n\n"
        "An order can be delivered, shipped, or canceled.\n\n"
        "## Payment Types\n\n"
        "Customers can pay using credit card, boleto, voucher, or debit card.\n",
        encoding="utf-8",
    )

    doc2 = docs_dir / "metrics.md"
    doc2.write_text(
        "# Business Metrics\n\n"
        "Average Order Value (AOV) is the total revenue divided by order count.\n",
        encoding="utf-8",
    )

    return docs_dir


class TestChunking:
    def test_chunk_markdown_sections_and_ids(self, sample_docs_dir):
        doc1 = sample_docs_dir / "dataset_overview.md"
        chunks = chunk_markdown_file(doc1)
        assert len(chunks) == 3

        assert chunks[0].chunk_id == "dataset_overview_c001"
        assert chunks[0].section_title == "Dataset Overview"
        assert "100k Brazilian e-commerce" in chunks[0].content

        assert chunks[1].chunk_id == "dataset_overview_c002"
        assert chunks[1].section_title == "Order Statuses"
        assert "delivered, shipped" in chunks[1].content

        assert chunks[2].chunk_id == "dataset_overview_c003"
        assert chunks[2].section_title == "Payment Types"
        assert "credit card" in chunks[2].content

    def test_load_all_chunks(self, sample_docs_dir):
        chunks = load_all_chunks(sample_docs_dir)
        # 3 chunks from dataset_overview + 1 from metrics = 4 chunks
        assert len(chunks) == 4
        doc_names = {c.doc_name for c in chunks}
        assert doc_names == {"dataset_overview.md", "metrics.md"}


class TestDocsHashing:
    def test_hash_consistency_and_invalidation(self, sample_docs_dir):
        hash1 = compute_docs_hash(sample_docs_dir)
        hash2 = compute_docs_hash(sample_docs_dir)
        assert hash1 == hash2

        # Modify a document
        (sample_docs_dir / "metrics.md").write_text("# Metrics Updated", encoding="utf-8")
        hash3 = compute_docs_hash(sample_docs_dir)
        assert hash1 != hash3


class TestEmbeddingsAndCaching:
    def test_embed_texts_normalization(self):
        mock_client = MagicMock()
        mock_resp = MagicMock()

        e1 = MagicMock()
        e1.values = [3.0, 4.0]  # norm = 5.0 -> [0.6, 0.8]
        mock_resp.embeddings = [e1]
        mock_client.models.embed_content.return_value = mock_resp

        vecs = embed_texts(["sample text"], client=mock_client)
        assert vecs.shape == (1, 2)
        np.testing.assert_allclose(vecs[0], [0.6, 0.8], atol=1e-5)
        np.testing.assert_allclose(np.linalg.norm(vecs[0]), 1.0, atol=1e-5)

    def test_disk_cache_hit_avoids_api_calls(self, sample_docs_dir, tmp_path):
        cache_file = tmp_path / "cache.npz"
        mock_client = MagicMock()

        # Mock embedding return for 4 chunks
        mock_resp = MagicMock()
        mock_resp.embeddings = [MagicMock(values=[1.0, 0.0]) for _ in range(4)]
        mock_client.models.embed_content.return_value = mock_resp

        # First call: cache miss, calls API
        vecs1, chunks1 = build_or_load_index(
            docs_dir=sample_docs_dir,
            cache_file=cache_file,
            client=mock_client,
        )
        assert mock_client.models.embed_content.call_count == 1
        assert cache_file.exists()
        assert len(chunks1) == 4

        # Second call: cache hit, zero API calls
        vecs2, chunks2 = build_or_load_index(
            docs_dir=sample_docs_dir,
            cache_file=cache_file,
            client=mock_client,
        )
        assert mock_client.models.embed_content.call_count == 1  # Still 1!
        np.testing.assert_array_equal(vecs1, vecs2)
        assert [c.chunk_id for c in chunks1] == [c.chunk_id for c in chunks2]


class TestRetrieval:
    def test_retrieve_top_k_ranks_correctly(self, sample_docs_dir, tmp_path):
        cache_file = tmp_path / "cache.npz"
        mock_client = MagicMock()

        # We have 4 chunks. Let's assign distinct 2D orthogonal/directional vectors
        # Chunk 0: [1, 0]
        # Chunk 1: [0, 1]
        # Chunk 2: [-1, 0]
        # Chunk 3: [0, -1]
        chunk_embeddings = [
            MagicMock(values=[1.0, 0.0]),
            MagicMock(values=[0.0, 1.0]),
            MagicMock(values=[-1.0, 0.0]),
            MagicMock(values=[0.0, -1.0]),
        ]
        # Query will match Chunk 1: [0, 1]
        query_embedding = [MagicMock(values=[0.0, 1.0])]

        call_idx = 0

        def embed_side_effect(*args, **kwargs):
            nonlocal call_idx
            resp = MagicMock()
            if call_idx == 0:
                resp.embeddings = chunk_embeddings
            else:
                resp.embeddings = query_embedding
            call_idx += 1
            return resp

        mock_client.models.embed_content.side_effect = embed_side_effect

        results = retrieve_top_k(
            query="What are the order statuses?",
            top_k=2,
            docs_dir=sample_docs_dir,
            cache_file=cache_file,
            client=mock_client,
        )

        assert len(results) == 2
        # Top match must be Chunk 1 (Order Statuses) with score 1.0
        assert results[0]["chunk_id"] == "dataset_overview_c002"
        assert results[0]["section"] == "Order Statuses"
        assert results[0]["score"] == 1.0
        assert results[0]["doc"] == "dataset_overview.md"

    def test_retrieve_empty_dir(self, tmp_path):
        empty_dir = tmp_path / "empty_docs"
        empty_dir.mkdir()
        results = retrieve_top_k("anything", top_k=3, docs_dir=empty_dir)
        assert results == []
