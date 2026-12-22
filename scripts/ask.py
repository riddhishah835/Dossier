"""
ask.py

WHY this file exists: this is the "retrieval" half of RAG (the R in RAG).
Given a question, find the chunks most likely to contain the answer.

WHAT THIS FILE DELIBERATELY DOES NOT DO YET: call an actual LLM to generate
a natural-language answer. That's the "Generation" half (the G in RAG), and
it needs an API key (OpenAI or Anthropic) which you'll add on your own
machine. Right now we're proving that RETRIEVAL - the part that makes RAG
different from just chatting with an LLM - actually works.
"""

import chromadb
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.core.config import settings
from app.services.embeddings import get_embedding_function
from app.services.generate import generate_answer


def ask(question: str, collection_name: str = settings.collection_name, n_results: int = 2):
    # Connect to the SAME persistent database and the SAME embedding
    # function we used in ingest.py. This has to match - if you embedded
    # documents with one function and query with a different one, the
    # vectors live in different, incomparable "spaces" and results are
    # meaningless. This is exactly what the name() check we fixed earlier
    # guards against.
    client = chromadb.PersistentClient(path=settings.chroma_path)
    collection = client.get_or_create_collection(
        name=collection_name,
        embedding_function=get_embedding_function(),
    )

    # This is the actual retrieval step. Under the hood, chromadb:
    #   1. embeds `question` into a vector using our embedding function
    #   2. compares that vector against every stored chunk's vector
    #   3. returns the `n_results` closest matches
    results = collection.query(
        query_texts=[question],
        n_results=n_results,
    )

    # results is a dict of parallel lists (one list of lists per field,
    # because chromadb supports asking multiple questions in one call -
    # we only asked one, so we look at index [0] of each list).
    documents = results["documents"][0]
    metadatas = results["metadatas"][0]
    distances = results["distances"][0]

    print(f"\nQuestion: {question}\n")
    for doc, meta, dist in zip(documents, metadatas, distances):
        print(f"[distance={dist:.3f}] from {meta['source']} (chunk {meta['chunk_index']})")
        print(doc)
        print()
    print("--- Generating answer from retrieved chunks ---")
    answer = generate_answer(question, documents)
    print(f"\nAnswer: {answer}\n")

    # WHERE THE LLM CALL WOULD GO:
    # In the next milestone, instead of just printing these chunks, we'd
    # stuff them into a prompt like:
    #
    #   context = "\n\n".join(documents)
    #   prompt = f"Answer the question using ONLY this context:\n{context}\n\nQuestion: {question}"
    #   send `prompt` to Claude/OpenAI, print the model's answer
    #
    # We're holding off on that intentionally so you first SEE that
    # retrieval alone is already doing real work - narrowing a whole
    # document down to just the 1-2 relevant pieces.
    return documents


if __name__ == "__main__":
    ask("What pigment makes plants look green?")