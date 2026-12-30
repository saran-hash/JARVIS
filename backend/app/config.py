import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
GEMINI_EMBEDDING_MODEL = os.getenv("GEMINI_EMBEDDING_MODEL", "models/gemini-embedding-001").strip()
CHROMA_PERSIST_DIRECTORY = os.getenv("CHROMA_PERSIST_DIRECTORY", "./data/chroma").strip()
CHROMA_COLLECTION_NAME = os.getenv("CHROMA_COLLECTION_NAME", "jarvis_memories").strip()
MEMORY_MIN_RELEVANCE_SCORE = float(os.getenv("MEMORY_MIN_RELEVANCE_SCORE", "0.60"))
DOCUMENT_COLLECTION_NAME = os.getenv("DOCUMENT_COLLECTION_NAME", "jarvis_documents").strip()
DOCUMENT_UPLOAD_DIRECTORY = os.getenv("DOCUMENT_UPLOAD_DIRECTORY", "./data/uploads").strip()
DOCUMENT_MAX_UPLOAD_BYTES = int(os.getenv("DOCUMENT_MAX_UPLOAD_MB", "10")) * 1024 * 1024
DOCUMENT_RETRIEVAL_LIMIT = int(os.getenv("DOCUMENT_RETRIEVAL_LIMIT", "5"))
