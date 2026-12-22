"""
ingest.py

Standalone ingestion script for CLI use.
Uses shared collection with session_id metadata for consistency with API.
"""

import chromadb
import uuid
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.services.pdf_utils import extract_text_from_pdf
from app.services.chunking_tokens import chunk_text_by_tokens
from app.services.embeddings import get_embedding_function
from app.core.config import settings


COLLECTION_NAME = settings.collection_name


def ingest_pdf(file_path: str, session_id: str | None = None):
    """Ingest a PDF into the shared collection with session metadata."""
    if session_id is None:
        session_id = uuid.uuid4().hex

    print(f"Reading {file_path}...")
    text = extract_text_from_pdf(file_path)

    print("Chunking text...")
    chunks = chunk_text_by_tokens(text, chunk_size=settings.chunk_size, overlap=settings.chunk_overlap)
    print(f"Created {len(chunks)} chunks.")

    client = chromadb.PersistentClient(path=settings.chroma_path)

    collection = client.get_or_create_collection(
        name=COLLECTION_NAME,
        embedding_function=get_embedding_function(),
    )

    ids = [f"{session_id}-chunk-{i}" for i in range(len(chunks))]
    metadatas = [
        {"source": file_path, "chunk_index": i, "session_id": session_id}
        for i in range(len(chunks))
    ]

    collection.add(documents=chunks, ids=ids, metadatas=metadatas)

    print(f"Stored {len(chunks)} chunks in collection '{COLLECTION_NAME}' (session: {session_id}).")
    return collection, session_id


if __name__ == "__main__":
    import sys
    file_path = sys.argv[1] if len(sys.argv) > 1 else "data/sample.pdf"
    ingest_pdf(file_path)