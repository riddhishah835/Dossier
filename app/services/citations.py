"""
citations.py

Checks quotes a model says it took from the document, and finds their pages.
A quote that isn't really in the document is dropped, so the reader only ever
sees the document's own wording. Used by chat answers, the brief and deadlines.
"""

import json
import unicodedata
from bisect import bisect_right

# Shorter quotes ("the tenant") would match somewhere by chance
MIN_QUOTE_CHARS = 12

_IGNORED = "-\u2010\u2011\u2012\u2013\u2014\u00ad'\"\u2018\u2019\u201c\u201d`"


def _squash(text: str) -> tuple[str, list[int]]:
    """
    Drop what differs between a PDF's text and a faithful copy of it: spacing,
    line-break hyphens, quote styles and case. Also returns where each
    remaining character came from.
    """
    chars, positions = [], []
    for i, original in enumerate(text):
        for char in unicodedata.normalize("NFKC", original).casefold():
            if char.isspace() or char in _IGNORED:
                continue
            chars.append(char)
            positions.append(i)
    return "".join(chars), positions


class QuoteFinder:
    """Finds where a quote really is in a text whose page breaks are known."""

    def __init__(self, pages: list[str], page_numbers: list[int] | None = None):
        """
        pages: consecutive pieces of text, one per page. page_numbers: the page
        each piece is on, by default 1, 2, 3...; None entries mean unknown.
        """
        self.text = "\n".join(pages)
        self.page_numbers = page_numbers or list(range(1, len(pages) + 1))
        self.page_starts = []
        start = 0
        for page in pages:
            self.page_starts.append(start)
            start += len(page) + 1
        self.squashed, self.positions = _squash(self.text)

    @classmethod
    def for_chunk(cls, text: str, metadata: dict) -> "QuoteFinder":
        """A stored chunk; chunks saved before page numbers existed have no pages."""
        offsets = json.loads(metadata.get("page_offsets") or "[]")
        if not offsets:
            return cls([text], [None])
        bounds = [at for at, _ in offsets] + [len(text)]
        pieces = [text[bounds[i]:bounds[i + 1]] for i in range(len(offsets))]
        return cls(pieces, [page for _, page in offsets])

    def _page_at(self, position: int) -> int | None:
        return self.page_numbers[bisect_right(self.page_starts, position) - 1]

    def find(self, quote: str, claimed_page: int | None = None) -> dict | None:
        """
        The document's own wording and pages ({quote, page, page_end}), or None
        if the quote isn't there. Prefers a match on the claimed page.
        """
        needle, _ = _squash(quote)
        if len(needle) < MIN_QUOTE_CHARS:
            return None

        found = None
        at = self.squashed.find(needle)
        while at != -1:
            start = self.positions[at]
            end = self.positions[at + len(needle) - 1] + 1
            match = {
                "quote": " ".join(self.text[start:end].split()),
                "page": self._page_at(start),
                "page_end": self._page_at(end - 1),
            }
            if claimed_page is None or match["page"] == claimed_page:
                return match
            found = found or match
            at = self.squashed.find(needle, at + 1)
        return found


def check_quotes(quotes: list[dict], chunks: list[str], metadatas: list[dict]) -> list[dict]:
    """
    Turn the model's quotes ({excerpt, quote}, excerpts counted from 1) into
    citations found in the retrieved chunks, in order and without repeats.
    """
    finders = [QuoteFinder.for_chunk(text, meta or {}) for text, meta in zip(chunks, metadatas)]
    citations = []
    for item in quotes:
        claimed = item.get("excerpt")
        order = list(range(len(finders)))
        if isinstance(claimed, int) and 1 <= claimed <= len(finders):
            order.insert(0, order.pop(claimed - 1))
        for i in order:
            match = finders[i].find(item.get("quote", ""))
            if match:
                if match not in citations:
                    citations.append(match)
                break
    return citations
