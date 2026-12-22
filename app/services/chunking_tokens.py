"""
chunking_tokens.py

Token-based chunking using tiktoken - aligns with LLM context windows.
Replaces word-based chunking for production-quality RAG.
"""

import tiktoken


def get_encoding(model_name: str = "gpt-4o") -> tiktoken.Encoding:
    """Get tiktoken encoding for a model. Falls back to cl100k_base."""
    try:
        return tiktoken.encoding_for_model(model_name)
    except KeyError:
        return tiktoken.get_encoding("cl100k_base")


def count_tokens(text: str, encoding: tiktoken.Encoding | None = None) -> int:
    """Count tokens in text using tiktoken."""
    if encoding is None:
        encoding = get_encoding()
    return len(encoding.encode(text))


def chunk_text_by_tokens(
    text: str,
    chunk_size: int = 512,
    overlap: int = 50,
    model_name: str = "gpt-4o",
) -> list[str]:
    """
    Split text into chunks of ~chunk_size tokens with overlap tokens.

    Args:
        text: Input text to chunk
        chunk_size: Target tokens per chunk (default 512 - fits in embedding models)
        overlap: Token overlap between chunks (default 50)
        model_name: Model name for tiktoken encoding

    Returns:
        List of text chunks
    """
    encoding = get_encoding(model_name)
    tokens = encoding.encode(text)

    if len(tokens) <= chunk_size:
        return [text]

    chunks = []
    start = 0

    while start < len(tokens):
        end = min(start + chunk_size, len(tokens))
        chunk_tokens = tokens[start:end]
        chunk_text = encoding.decode(chunk_tokens)
        chunks.append(chunk_text)

        if end == len(tokens):
            break

        start += chunk_size - overlap

    return chunks


def chunk_pages(
    pages: list[str],
    chunk_size: int = 512,
    overlap: int = 50,
    model_name: str = "gpt-4o",
) -> list[dict]:
    """
    Chunk a document like chunk_text_by_tokens, remembering the pages.

    Blank pages are skipped and the rest joined by a blank line. Each chunk is
    {"text", "page", "page_end", "page_offsets"}, where page_offsets lists
    [offset in the chunk's text, page number] for every page the chunk touches.
    Chunks may cross pages.
    """
    starts: list[tuple[int, int]] = []  # (where the page starts in text, page number)
    kept, position = [], 0
    for number, page in enumerate(pages, start=1):
        if not page.strip():
            continue
        if kept:
            position += 2
        starts.append((position, number))
        kept.append(page)
        position += len(page)
    text = "\n\n".join(kept)
    if not text:
        return []

    encoding = get_encoding(model_name)
    tokens = encoding.encode(text)
    _, offsets = encoding.decode_with_offsets(tokens)

    def page_at(char: int) -> int:
        return next(number for at, number in reversed(starts) if at <= char)

    chunks = []
    start = 0
    while True:
        end = min(start + chunk_size, len(tokens))
        begin, finish = offsets[start], offsets[end] if end < len(tokens) else len(text)
        page_offsets = [[0, page_at(begin)]] + [
            [at - begin, number] for at, number in starts if begin < at < finish
        ]
        chunks.append({
            "text": text[begin:finish],
            "page": page_at(begin),
            "page_end": page_at(max(begin, finish - 1)),
            "page_offsets": page_offsets,
        })
        if end == len(tokens):
            return chunks
        start += chunk_size - overlap


def chunk_text(
    text: str,
    chunk_size: int = 100,
    overlap: int = 20,
) -> list[str]:
    """
    Backward-compatible wrapper. Converts word-based params to token-based.
    ~1 token ~= 0.75 words, so we approximate.
    """
    token_chunk_size = max(128, int(chunk_size * 1.3))
    token_overlap = max(20, int(overlap * 1.3))
    return chunk_text_by_tokens(text, token_chunk_size, token_overlap)


if __name__ == "__main__":
    from app.services.pdf_utils import extract_text_from_pdf

    text = extract_text_from_pdf("data/sample.pdf")
    chunks = chunk_text_by_tokens(text, chunk_size=256, overlap=32)

    print(f"Split into {len(chunks)} chunks.\n")
    for i, c in enumerate(chunks[:3]):
        print(f"--- Chunk {i} ({count_tokens(c)} tokens) ---")
        print(c[:200])
        print()