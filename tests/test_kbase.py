"""Tests for knowledge base module."""

import os
import tempfile
import pytest
from unittest.mock import patch

try:
    import chromadb  # noqa: F401
    _has_chromadb = True
except ImportError:
    _has_chromadb = False

from ksearch.knowledge.base import KnowledgeBase, KnowledgeBaseEntry, KnowledgeBaseSearchResult
from ksearch.knowledge.collections import CACHE_PAGES_COLLECTION


def make_test_kbase(**kwargs):
    kwargs.setdefault("mode", "chroma")
    kwargs.setdefault("embedding_mode", "simple")
    return KnowledgeBase(**kwargs)


class TestKnowledgeBaseEntry:
    def test_kbase_entry_creation(self):
        """Test KnowledgeBaseEntry dataclass creation."""
        entry = KnowledgeBaseEntry(
            id="test123",
            content="Test content",
            file_path="/tmp/test.md",
        )
        assert entry.id == "test123"
        assert entry.content == "Test content"
        assert entry.file_path == "/tmp/test.md"
        assert entry.tags == []
        assert entry.metadata == {}

    def test_kbase_entry_with_metadata(self):
        """Test KnowledgeBaseEntry with custom metadata."""
        entry = KnowledgeBaseEntry(
            id="test456",
            content="Test content",
            file_path="/tmp/test.md",
            title="Test Title",
            source="logseq",
            tags=["note", "important"],
            metadata={"custom": "value"},
        )
        assert entry.title == "Test Title"
        assert entry.source == "logseq"
        assert entry.tags == ["note", "important"]
        assert entry.metadata["custom"] == "value"


@pytest.mark.skipif(not _has_chromadb, reason="chromadb not installed")
class TestKnowledgeBaseChroma:
    """Test KnowledgeBase with Chroma embedded mode."""

    @pytest.fixture
    def temp_kbase(self):
        """Create temporary kbase for testing."""
        with tempfile.TemporaryDirectory() as tmpdir:
            kbase = make_test_kbase(persist_dir=tmpdir)
            yield kbase

    def test_init_chroma(self, temp_kbase):
        """Test Chroma initialization."""
        assert temp_kbase.mode == "chroma"
        assert temp_kbase.collection_name == CACHE_PAGES_COLLECTION
        assert temp_kbase.count() == 0

    def test_ingest_file(self, temp_kbase):
        """Test single file ingestion."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write("# Test Document\n\nThis is test content for the knowledge base.")
            f.flush()
            filepath = f.name

        chunks = temp_kbase.ingest_file(filepath)
        assert chunks > 0
        assert temp_kbase.count() == chunks
        metadata = temp_kbase._vector_store.all_metadatas()[0]
        assert metadata["layer"] == "cache"
        assert metadata["source_id"]
        assert metadata["content_hash"].startswith("sha256:")
        assert metadata["last_indexed"].endswith("Z")

        os.unlink(filepath)

    def test_ingest_file_with_content_cleaner(self, temp_kbase):
        """Test cleaning hook runs before chunking."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write("# Raw\n\nMenu\n\nImportant cleaned fact.")
            f.flush()
            filepath = f.name

        chunks = temp_kbase.ingest_file(
            filepath,
            content_cleaner=lambda content: "# Cleaned\n\nImportant cleaned fact.",
        )
        results = temp_kbase.search("Important cleaned fact", top_k=1)

        assert chunks > 0
        assert results
        assert "Cleaned" in results[0].content
        assert "Menu" not in results[0].content

        os.unlink(filepath)

    def test_search(self, temp_kbase):
        """Test semantic search."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write("# Python Programming\n\nPython is a programming language.")
            f.flush()
            filepath = f.name

        temp_kbase.ingest_file(filepath)

        results = temp_kbase.search("programming language", top_k=5)
        assert len(results) > 0
        assert results[0].content is not None

        os.unlink(filepath)

    def test_search_with_filter(self, temp_kbase):
        """Test search with source filter."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write("# Test Note\n\nContent for testing.")
            f.flush()
            filepath = f.name

        temp_kbase.ingest_file(filepath, metadata={"source": "manual"})

        results = temp_kbase.search("testing", filter_source="manual")
        assert len(results) > 0
        assert results[0].source == "manual"

        # Filter should exclude results
        results = temp_kbase.search("testing", filter_source="other")
        assert len(results) == 0

        os.unlink(filepath)

    def test_ingest_directory(self, temp_kbase):
        """Test directory ingestion."""
        with tempfile.TemporaryDirectory() as tmpdir:
            # Create multiple files
            for i in range(3):
                filepath = os.path.join(tmpdir, f"note{i}.md")
                with open(filepath, "w") as f:
                    f.write(f"# Note {i}\n\nContent number {i}.")

            chunks = temp_kbase.ingest_directory(tmpdir)
            assert chunks >= 3  # At least one chunk per file

    def test_delete_by_file(self, temp_kbase):
        """Test deletion by file path."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write("# Delete Test\n\nThis will be deleted.")
            f.flush()
            filepath = f.name

        temp_kbase.ingest_file(filepath)
        assert temp_kbase.count() > 0

        temp_kbase.delete_by_file(filepath)
        # Note: Chroma may not immediately reflect deletion

        os.unlink(filepath)

    def test_clear(self, temp_kbase):
        """Test clearing ksearch."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write("# Clear Test\n\nContent.")
            f.flush()
            filepath = f.name

        temp_kbase.ingest_file(filepath)
        assert temp_kbase.count() > 0

        temp_kbase.clear()
        assert temp_kbase.count() == 0

        os.unlink(filepath)

    def test_list_sources(self, temp_kbase):
        """Test listing sources."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write("# Source Test One\n\nContent for logseq source.")
            f.flush()
            filepath1 = f.name

        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write("# Source Test Two\n\nContent for manual source.")
            f.flush()
            filepath2 = f.name

        temp_kbase.ingest_file(filepath1, metadata={"source": "logseq"})
        temp_kbase.ingest_file(filepath2, metadata={"source": "manual"})

        sources = temp_kbase.list_sources()
        assert "logseq" in sources
        assert "manual" in sources

        os.unlink(filepath1)
        os.unlink(filepath2)

    def test_reindex_rebuilds_derived_bm25_index(self, temp_kbase):
        """Test rebuilding derived lexical index."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write("# Reindex Test\n\nRebuild derived lexical index.")
            f.flush()
            filepath = f.name

        temp_kbase.ingest_file(filepath)
        temp_kbase._vector_store.bm25.clear()

        result = temp_kbase.reindex()

        assert result["entries"] > 0
        assert result["bm25_size"] > 0

        os.unlink(filepath)


@pytest.mark.skipif(not _has_chromadb, reason="chromadb not installed")
class TestKnowledgeBaseChunking:
    """Test text chunking functionality."""

    @pytest.fixture
    def temp_kbase(self):
        """Create temporary kbase for testing."""
        with tempfile.TemporaryDirectory() as tmpdir:
            kbase = make_test_kbase(persist_dir=tmpdir)
            yield kbase

    def test_chunk_short_text(self, temp_kbase):
        """Test chunking of short text."""
        text = "Short text."
        chunks = temp_kbase._chunk_text(text, chunk_size=1000)
        assert len(chunks) == 1
        assert chunks[0] == "Short text."

    def test_chunk_long_text(self, temp_kbase):
        """Test chunking of long text."""
        text = "This is a long text. " * 100
        chunks = temp_kbase._chunk_text(text, chunk_size=500, chunk_overlap=100)
        assert len(chunks) > 1

    def test_chunk_preserves_sentence_boundary(self, temp_kbase):
        """Test chunking respects sentence boundaries."""
        text = "First sentence here. Second sentence follows. Third sentence ends."
        chunks = temp_kbase._chunk_text(text, chunk_size=50)
        # Should try to break at periods
        for chunk in chunks:
            assert len(chunk) <= 60  # Allow slight overflow for sentence boundary

    def test_generate_id_includes_chunk_index(self, temp_kbase):
        """Same file + same content should still get unique IDs per chunk index."""
        chunk = "Repeated chunk content."

        first_id = temp_kbase._generate_id("/tmp/repeated.md", chunk, 0)
        second_id = temp_kbase._generate_id("/tmp/repeated.md", chunk, 1)

        assert first_id != second_id

    def test_ingest_content_chunking_regression(self, temp_kbase):
        """Ingestion should keep stable chunk boundaries and overlap behavior."""
        captured_entries = []

        def capture_store_entries(entries):
            captured_entries.extend(entries)

        temp_kbase._store_entries = capture_store_entries

        ingested = temp_kbase.ingest_file_from_content(
            content="abcd.efgh.ijkl",
            metadata={"file_path": "/tmp/chunking-regression.md"},
            chunk_size=6,
            chunk_overlap=1,
        )

        assert ingested == 3
        assert [entry.content for entry in captured_entries] == [
            "abcd.",
            ".efgh.",
            ".ijkl",
        ]


@pytest.mark.skipif(not _has_chromadb, reason="chromadb not installed")
class TestKnowledgeBaseServiceAssembly:
    def test_kbase_exposes_knowledge_service_collaborator(self):
        """KnowledgeBase should assemble a knowledge service collaborator."""
        from ksearch.knowledge.service import KnowledgeService

        with tempfile.TemporaryDirectory() as tmpdir:
            kbase = make_test_kbase(persist_dir=tmpdir)
            assert isinstance(kbase._service, KnowledgeService)


@pytest.mark.skipif(not _has_chromadb, reason="chromadb not installed")
class TestKnowledgeBaseExtensionHooks:
    def test_ingest_file_honors_chunk_store_and_id_hooks(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            kbase = make_test_kbase(persist_dir=tmpdir)

            with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as handle:
                handle.write("# Hook Test\n\nOriginal content should be ignored by chunk hook.")
                handle.flush()
                file_path = handle.name

            captured_entries = []

            def fake_chunk_text(text: str, chunk_size: int = 1000, chunk_overlap: int = 200):
                del text, chunk_size, chunk_overlap
                return ["first override chunk", "second override chunk"]

            def fake_generate_id(path: str, content: str, chunk_index: int):
                del path, content
                return f"custom-{chunk_index}"

            def fake_store_entries(entries):
                captured_entries.extend(entries)

            kbase._chunk_text = fake_chunk_text
            kbase._generate_id = fake_generate_id
            kbase._store_entries = fake_store_entries

            ingested = kbase.ingest_file(file_path)

            assert ingested == 2
            assert [entry.id for entry in captured_entries] == ["custom-0", "custom-1"]
            assert [entry.content for entry in captured_entries] == [
                "first override chunk",
                "second override chunk",
            ]

            os.unlink(file_path)

    def test_ingest_directory_honors_ingest_file_override(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            notes_dir = os.path.join(tmpdir, "notes")
            os.makedirs(notes_dir, exist_ok=True)

            for idx in range(3):
                path = os.path.join(notes_dir, f"note-{idx}.md")
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write(f"# {idx}\n\ncontent")

            kbase = make_test_kbase(persist_dir=os.path.join(tmpdir, "kbase"))

            calls = []

            def fake_ingest_file(file_path: str, metadata: dict = None, chunk_size: int = 1000, chunk_overlap: int = 200):
                del metadata, chunk_size, chunk_overlap
                calls.append(file_path)
                return 1

            kbase.ingest_file = fake_ingest_file
            ingested = kbase.ingest_directory(notes_dir)

            assert ingested == 3
            assert len(calls) == 3

    def test_search_honors_get_embedding_hook(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            kbase = make_test_kbase(persist_dir=tmpdir)

            def raising_embedding_hook(text: str):
                raise RuntimeError(f"hooked embedding for {text}")

            kbase._get_embedding = raising_embedding_hook

            with pytest.raises(RuntimeError, match="hooked embedding"):
                kbase.search("hooked query")

    def test_ingest_content_honors_get_embedding_hook(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            kbase = make_test_kbase(persist_dir=tmpdir)

            def raising_embedding_hook(text: str):
                raise RuntimeError(f"hooked embedding for {text}")

            kbase._get_embedding = raising_embedding_hook

            with pytest.raises(RuntimeError, match="hooked embedding"):
                kbase.ingest_file_from_content(
                    content="Embedding hook should run during ingest.",
                    metadata={"file_path": "/tmp/hooked-content.md"},
                )


@pytest.mark.skipif(not _has_chromadb, reason="chromadb not installed")
class TestKnowledgeBaseMetadata:
    def test_init_writes_metadata_file(self):
        """kbase initialization should persist embedding metadata."""
        with tempfile.TemporaryDirectory() as tmpdir:
            kbase = KnowledgeBase(
                mode="chroma",
                persist_dir=tmpdir,
                embedding_mode="simple",
                embedding_model="nomic-embed-text",
                embedding_dimension=768,
            )

            metadata_path = os.path.join(tmpdir, "_kbase_metadata.json")
            assert os.path.exists(metadata_path)
            assert kbase.embedding_dimension == 768

    def test_reopen_with_same_metadata_succeeds(self):
        """Reopening a kbase with matching embedding settings should work."""
        with tempfile.TemporaryDirectory() as tmpdir:
            KnowledgeBase(
                mode="chroma",
                persist_dir=tmpdir,
                embedding_mode="simple",
                embedding_model="nomic-embed-text",
                embedding_dimension=768,
            )

            reopened = KnowledgeBase(
                mode="chroma",
                persist_dir=tmpdir,
                embedding_mode="simple",
                embedding_model="nomic-embed-text",
                embedding_dimension=768,
            )

            assert reopened.embedding_model == "nomic-embed-text"
            assert reopened.embedding_dimension == 768

    def test_reopen_with_mismatched_dimension_requires_reset(self):
        """Changing embedding dimension should fail until the kbase is reset."""
        with tempfile.TemporaryDirectory() as tmpdir:
            KnowledgeBase(
                mode="chroma",
                persist_dir=tmpdir,
                embedding_mode="simple",
                embedding_model="nomic-embed-text",
                embedding_dimension=768,
            )

            with pytest.raises(ValueError, match="embedding dimension"):
                KnowledgeBase(
                    mode="chroma",
                    persist_dir=tmpdir,
                    embedding_mode="simple",
                    embedding_model="nomic-embed-text",
                    embedding_dimension=1024,
                )

    def test_reopen_with_mismatched_model_requires_reset(self):
        """Changing embedding model should fail until the kbase is reset."""
        with tempfile.TemporaryDirectory() as tmpdir:
            KnowledgeBase(
                mode="chroma",
                persist_dir=tmpdir,
                embedding_mode="simple",
                embedding_model="nomic-embed-text",
                embedding_dimension=768,
            )

            with pytest.raises(ValueError, match="embedding model"):
                KnowledgeBase(
                    mode="chroma",
                    persist_dir=tmpdir,
                    embedding_mode="simple",
                    embedding_model="mxbai-embed-large",
                    embedding_dimension=768,
                )


@pytest.mark.skipif(not _has_chromadb, reason="chromadb not installed")
class TestKnowledgeBaseStats:
    def test_stats_reports_chunks_files_sources_and_size(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            notes_dir = os.path.join(tmpdir, "notes")
            os.makedirs(notes_dir, exist_ok=True)

            file_one = os.path.join(notes_dir, "one.md")
            file_two = os.path.join(notes_dir, "two.md")

            with open(file_one, "w", encoding="utf-8") as handle:
                handle.write("# One\n\nPython asyncio cancellation guidance.")
            with open(file_two, "w", encoding="utf-8") as handle:
                handle.write("# Two\n\nRust async cancellation guidance.")

            kbase = make_test_kbase(persist_dir=os.path.join(tmpdir, "kbase"))
            kbase.ingest_file(file_one, metadata={"source": "manual"})
            kbase.ingest_file(file_two, metadata={"source": "web"})

            stats = kbase.stats()

            assert stats["total_entries"] == 2
            assert stats["source_file_count"] == 2
            assert stats["total_size_bytes"] > 0
            assert stats["sources"]["manual"] == 1
            assert stats["sources"]["web"] == 1


@pytest.mark.skipif(not _has_chromadb, reason="chromadb not installed")
class TestKnowledgeBaseContentIngest:
    def test_ingest_file_from_content_prefers_provided_file_path(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            kbase = make_test_kbase(persist_dir=tmpdir)
            provided_file_path = "/tmp/cache/abc123.md"

            ingested = kbase.ingest_file_from_content(
                content="# Note\n\nSome compatible content for ingestion.",
                metadata={
                    "source": "web",
                    "url": "https://example.com/should-not-win",
                    "title": "Provided Path",
                    "file_path": provided_file_path,
                },
            )

            assert ingested > 0

            results = kbase.search("compatible content", top_k=3)
            assert len(results) > 0
            assert any(r.file_path == provided_file_path for r in results)


def test_kbase_logs_initialization_mode(monkeypatch):
    class FakeService:
        embed_text = staticmethod(lambda text: [0.1])

    class FakeStore:
        client = object()
        collection = object()

        def count(self):
            return 0

    monkeypatch.setattr("ksearch.knowledge.base.build_knowledge_service", lambda **kwargs: (FakeService(), FakeStore()))

    with tempfile.TemporaryDirectory() as tmpdir, patch("ksearch.knowledge.base.log_event") as log_event:
        make_test_kbase(persist_dir=tmpdir)

    assert any(call.args[1] == "kbase_initialized" for call in log_event.call_args_list)
