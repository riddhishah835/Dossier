"""
chunking.py

WHY this file exists: we can't embed a whole PDF as one vector - a single
vector can't represent "this document talks about 40 different things in
detail." Instead we split the text into small chunks, embed each chunk
separately, so retrieval can find the ONE or TWO chunks that actually
answer a specific question, instead of vaguely representing everything.

WHY overlapping chunks (not just cutting every N words with no overlap):
Imagine a sentence that explains an important idea gets cut exactly in half
by a chunk boundary. Neither chunk alone makes sense. Overlap means each
chunk shares a bit of text with its neighbor, so ideas near the boundary
still appear whole in at least one chunk.
"""


def chunk_text(text: str, chunk_size: int = 100, overlap: int = 20) -> list[str]:
    """
    Splits text into chunks of `chunk_size` words, each chunk overlapping
    the previous one by `overlap` words.

    WHY measure in words instead of characters?
    Words are a decent, simple proxy for "how much meaning is here" and are
    easy to reason about while learning. Production systems often chunk by
    TOKENS (the units the LLM actually counts) using a tokenizer, because
    that lines up exactly with the model's context limits. We're using
    words first because it's easier to understand - we'll mention the
    token-based upgrade at the end.
    """
    words = text.split()
    chunks = []

    start = 0
    while start < len(words):
        end = start + chunk_size
        chunk_words = words[start:end]
        chunk = " ".join(chunk_words)
        chunks.append(chunk)

        # Move the window forward, but not by the full chunk_size - we step
        # back by `overlap` words so the next chunk repeats the tail of this
        # one. This is what creates the overlap.
        start += chunk_size - overlap

    return chunks


if __name__ == "__main__":
    from pdf_utils import extract_text_from_pdf

    text = extract_text_from_pdf("data/sample.pdf")
    chunks = chunk_text(text, chunk_size=30, overlap=8)

    print(f"Split into {len(chunks)} chunks.\n")
    for i, c in enumerate(chunks):
        print(f"--- Chunk {i} ---")
        print(c)
        print()