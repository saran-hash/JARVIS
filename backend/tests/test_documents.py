from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.services.documents import DocumentKnowledgeService


def make_session():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine, expire_on_commit=False)()


class FakeStore:
    def __init__(self):
        self.added = None
        self.deleted = []
        self.results = []

    def add_texts(self, **kwargs):
        self.added = kwargs

    def similarity_search_with_relevance_scores(self, query, k):
        return self.results[:k]

    def delete(self, ids):
        self.deleted.extend(ids)


def test_chunking_preserves_page_metadata_and_overlap():
    chunks = DocumentKnowledgeService._chunks([
        (1, "This is the first page. " * 100),
        (2, "This is the second page."),
    ], size=100, overlap=20)

    assert chunks
    assert chunks[0][0] == 1
    assert any(page == 2 for page, _ in chunks)
    assert all(text for _, text in chunks)


def test_ingest_indexes_txt_and_records_document(tmp_path, monkeypatch):
    db = make_session()
    try:
        service = DocumentKnowledgeService(db)
        service.upload_dir = tmp_path
        store = FakeStore()
        service.store = store

        document = service.ingest("notes.txt", b"Python and FastAPI are used in this project.")

        assert document.filename == "notes.txt"
        assert document.file_type == "txt"
        assert document.chunk_count == 1
        assert store.added["metadatas"][0]["document_id"] == document.id
        assert Path(document.file_path).exists()
    finally:
        db.close()


def test_duplicate_upload_does_not_create_duplicate_document(tmp_path):
    db = make_session()
    try:
        service = DocumentKnowledgeService(db)
        service.upload_dir = tmp_path
        service.store = FakeStore()
        first = service.ingest("notes.txt", b"same content")
        second = service.ingest("renamed.txt", b"same content")

        assert first.id == second.id
        assert len(service.list_documents()) == 1
    finally:
        db.close()


def test_search_is_global_by_default_and_returns_source_metadata(tmp_path):
    db = make_session()
    try:
        service = DocumentKnowledgeService(db)
        service.upload_dir = tmp_path
        store = FakeStore()
        service.store = store
        first = service.ingest("one.txt", b"Python backend notes.")
        second = service.ingest("two.txt", b"FastAPI API notes.")
        store.results = [
            (SimpleNamespace(
                page_content="Python backend notes.",
                metadata={"document_id": first.id, "filename": first.filename, "page": 0, "chunk_index": 0},
            ), 0.91),
            (SimpleNamespace(
                page_content="FastAPI API notes.",
                metadata={"document_id": second.id, "filename": second.filename, "page": 0, "chunk_index": 0},
            ), 0.82),
        ]

        results = service.search("backend technology", limit=5)

        assert {hit.document_id for hit in results} == {first.id, second.id}
        assert results[0].filename == "one.txt"
        assert results[0].relevance_score == 0.91
    finally:
        db.close()


def test_search_can_filter_to_one_document(tmp_path):
    db = make_session()
    try:
        service = DocumentKnowledgeService(db)
        service.upload_dir = tmp_path
        store = FakeStore()
        service.store = store
        first = service.ingest("one.txt", b"Python backend notes.")
        second = service.ingest("two.txt", b"FastAPI API notes.")
        store.results = [
            (SimpleNamespace(page_content="one", metadata={"document_id": first.id}), 0.9),
            (SimpleNamespace(page_content="two", metadata={"document_id": second.id}), 0.8),
        ]

        results = service.search("backend", document_id=second.id)

        assert [hit.document_id for hit in results] == [second.id]
    finally:
        db.close()


def test_unsupported_file_type_is_rejected(tmp_path):
    db = make_session()
    try:
        service = DocumentKnowledgeService(db)
        service.upload_dir = tmp_path
        with pytest.raises(ValueError, match="Unsupported file type"):
            service.ingest("script.py", b"print('no')")
    finally:
        db.close()


def test_document_list_endpoint_starts_empty(client):
    response = client.get("/api/v1/documents")
    assert response.status_code == 200
    assert response.json() == []


def test_document_delete_returns_404_for_unknown_id(client):
    response = client.delete("/api/v1/documents/missing-document")
    assert response.status_code == 404
