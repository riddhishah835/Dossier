"""
ingest.py

Standalone ingestion script for CLI use.
Uses shared collection with session_id metadata for consistency with API.
"""

import chromadb
import json
import uuid
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.services.pdf_utils import extract_pages
from app.services.chunking_tokens import chunk_pages
from app.services.embeddings import get_embedding_function
from app.core.config import settings


COLLECTION_NAME = settings.collection_name


def ingest_pdf(file_path: str, session_id: str | None = None):
    """Ingest a PDF into the shared collection with session metadata."""
    if session_id is None:
        session_id = uuid.uuid4().hex

    print(f"Reading {file_path}...")
    pages = extract_pages(file_path)

    print("Chunking text...")
    chunks = chunk_pages(pages, chunk_size=settings.chunk_size, overlap=settings.chunk_overlap)
    print(f"Created {len(chunks)} chunks.")

    client = chromadb.PersistentClient(path=settings.chroma_path)

    collection = client.get_or_create_collection(
        name=COLLECTION_NAME,
        embedding_function=get_embedding_function(),
    )

    ids = [f"{session_id}-chunk-{i}" for i in range(len(chunks))]
    metadatas = [
        {
            "source": file_path, "chunk_index": i, "session_id": session_id,
            "page": chunk["page"], "page_end": chunk["page_end"],
            "page_offsets": json.dumps(chunk["page_offsets"]),
        }
        for i, chunk in enumerate(chunks)
    ]

    collection.add(documents=[chunk["text"] for chunk in chunks], ids=ids, metadatas=metadatas)

    print(f"Stored {len(chunks)} chunks in collection '{COLLECTION_NAME}' (session: {session_id}).")
    return collection, session_id


if __name__ == "__main__":
    import sys
    file_path = sys.argv[1] if len(sys.argv) > 1 else "data/sample.pdf"
    ingest_pdf(file_path)