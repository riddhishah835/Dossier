"""
ingest.py

WHY this file exists: this is the "pipeline" script - it doesn't do any
new logic itself, it just calls the pieces we already built, in order:

  PDF file -> extract text -> split into chunks -> store as vectors

This is intentional. Notice this file is SHORT. All the real logic lives in
pdf_utils.py, chunking.py, and embeddings.py. This file just wires them
together. That's good design: if you need to debug "why is text extraction
wrong," you go to pdf_utils.py, not hunt through one giant script.
"""

import chromadb
from pdf_utils import extract_text_from_pdf
from chunking import chunk_text
from embeddings import get_embedding_function


def ingest_pdf(file_path: str, collection_name: str = "pdf_docs"):
    # Step 1: get raw text out of the PDF.
    print(f"Reading {file_path}...")
    text = extract_text_from_pdf(file_path)

    # Step 2: split it into overlapping chunks.
    print("Chunking text...")
    chunks = chunk_text(text, chunk_size=100, overlap=20)
    print(f"Created {len(chunks)} chunks.")

    # Step 3: connect to our vector database.
    # PersistentClient means the data is saved to disk in ./chroma_db and
    # will still be there next time you run the script - not just kept in
    # memory and lost when the program exits. This matters because a real
    # app needs to remember documents across many separate user sessions.
    client = chromadb.PersistentClient(path="./chroma_db")

    # get_or_create_collection: a "collection" in chromadb is like a table
    # in a normal database - a named bucket of related vectors. We pass our
    # embedding_function here so chromadb automatically converts any text
    # we add (or query with) into vectors using OUR function, without us
    # having to call it manually every time.
    collection = client.get_or_create_collection(
        name=collection_name,
        embedding_function=get_embedding_function(),
    )

    # Step 4: store each chunk.
    # chromadb needs a unique "id" string for every item, and optionally
    # "metadata" - extra structured facts about each chunk that AREN'T part
    # of the searchable text itself, but that we can filter/display later.
    # Here we store which source file and which chunk number this came from,
    # so later we can tell the user "this answer came from sample.pdf,
    # section 3" instead of just showing a wall of raw text.
    ids = [f"{file_path}-chunk-{i}" for i in range(len(chunks))]
    metadatas = [{"source": file_path, "chunk_index": i} for i in range(len(chunks))]

    collection.add(
        documents=chunks,
        ids=ids,
        metadatas=metadatas,
    )

    print(f"Stored {len(chunks)} chunks in collection '{collection_name}'.")
    return collection


if __name__ == "__main__":
    ingest_pdf("data/sample.pdf")