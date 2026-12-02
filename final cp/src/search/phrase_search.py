"""Knuth-Morris-Pratt (KMP) exact phrase search over paper abstracts.

Normalizes case, punctuation, and whitespace consistently while preserving
exact word order (including stopwords) and enforcing whole-word boundaries.
"""

from __future__ import annotations

import re
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

_WORD_RE = re.compile(r"[a-z0-9]+")


def normalize_phrase_text(text: Optional[str]) -> str:
    """Normalize text into space-separated lowercase alphanumeric tokens."""
    if not isinstance(text, str) or not text:
        return ""
    return " ".join(_WORD_RE.findall(text.lower()))


def compute_lps(pattern: str) -> List[int]:
    """Build the KMP Longest Proper Prefix-Suffix (LPS) failure array."""
    m = len(pattern)
    if m == 0:
        return []

    lps = [0] * m
    length = 0
    i = 1

    while i < m:
        if pattern[i] == pattern[length]:
            length += 1
            lps[i] = length
            i += 1
        elif length != 0:
            length = lps[length - 1]
        else:
            lps[i] = 0
            i += 1

    return lps


def kmp_search(
    text: str,
    pattern: str,
    whole_word: bool = True,
    lps: Optional[List[int]] = None,
) -> List[int]:
    """Find all start positions of `pattern` in `text` using KMP.

    When `whole_word` is True, matches must be bounded by non-alphanumeric
    characters or string boundaries so substrings inside larger words are skipped.
    """
    n = len(text)
    m = len(pattern)
    if m == 0 or n == 0 or m > n:
        return []

    if lps is None:
        lps = compute_lps(pattern)

    positions: List[int] = []
    i = 0
    j = 0

    while i < n:
        if text[i] == pattern[j]:
            i += 1
            j += 1
            if j == m:
                start = i - j
                end = i
                if not whole_word or _is_word_boundary(text, start, end):
                    positions.append(start)
                j = lps[j - 1]
        elif j != 0:
            j = lps[j - 1]
        else:
            i += 1

    return positions


def kmp_contains(
    text: str,
    pattern: str,
    whole_word: bool = True,
    lps: Optional[List[int]] = None,
) -> bool:
    """Return True as soon as `pattern` occurs in `text` via KMP."""
    n = len(text)
    m = len(pattern)
    if m == 0 or n == 0 or m > n:
        return False

    if lps is None:
        lps = compute_lps(pattern)

    i = 0
    j = 0

    while i < n:
        if text[i] == pattern[j]:
            i += 1
            j += 1
            if j == m:
                start = i - j
                end = i
                if not whole_word or _is_word_boundary(text, start, end):
                    return True
                j = lps[j - 1]
        elif j != 0:
            j = lps[j - 1]
        else:
            i += 1

    return False


def _is_word_boundary(text: str, start: int, end: int) -> bool:
    left_ok = start == 0 or not text[start - 1].isalnum()
    right_ok = end == len(text) or not text[end].isalnum()
    return left_ok and right_ok


class PhraseSearcher:
    """Exact consecutive phrase searcher over cached normalized abstracts."""

    def __init__(self, paper_abstracts: Sequence[Tuple[str, Optional[str]]]) -> None:
        """Initialize with sequence of (paper_id, raw_abstract) pairs."""
        self.paper_ids: List[str] = []
        self.normalized_abstracts: List[str] = []
        for paper_id, abstract in paper_abstracts:
            self.paper_ids.append(paper_id)
            self.normalized_abstracts.append(normalize_phrase_text(abstract))

    @classmethod
    def from_papers_dict(cls, papers: Dict[str, dict], ordered_ids: Optional[Sequence[str]] = None) -> "PhraseSearcher":
        """Build from a {paper_id: paper_dict} mapping."""
        ids = list(ordered_ids) if ordered_ids is not None else list(papers.keys())
        return cls((pid, (papers.get(pid) or {}).get("abstract", "")) for pid in ids)

    def search_doc_indices(
        self,
        phrase: str,
        candidate_indices: Optional[Iterable[int]] = None,
    ) -> List[int]:
        """Return matching document indices (ascending) whose abstract contains `phrase`."""
        norm_pattern = normalize_phrase_text(phrase)
        if not norm_pattern:
            return []

        lps = compute_lps(norm_pattern)
        indices = (
            candidate_indices
            if candidate_indices is not None
            else range(len(self.normalized_abstracts))
        )

        matches: List[int] = []
        for idx in indices:
            if 0 <= idx < len(self.normalized_abstracts):
                if kmp_contains(
                    self.normalized_abstracts[idx],
                    norm_pattern,
                    whole_word=True,
                    lps=lps,
                ):
                    matches.append(idx)
        return matches

    def search_paper_ids(
        self,
        phrase: str,
        candidate_indices: Optional[Iterable[int]] = None,
    ) -> List[str]:
        """Return matching paper_ids whose abstract contains the exact phrase."""
        return [
            self.paper_ids[idx]
            for idx in self.search_doc_indices(phrase, candidate_indices=candidate_indices)
        ]
