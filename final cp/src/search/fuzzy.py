"""Levenshtein Dynamic Programming edit distance and BK-tree fuzzy matching.

Implements:
1. Space-optimized DP Levenshtein edit distance (insertion, deletion, substitution).
2. Direct DP-based fuzzy matching with length-difference pruning.
3. Genuine Burkhard-Keller (BK) metric tree over the vocabulary for efficient
   typo-tolerant lookup using the triangle inequality.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Tuple


def levenshtein_distance(
    source: str,
    target: str,
    case_sensitive: bool = False,
) -> int:
    """Compute Levenshtein edit distance using dynamic programming.

    Supports insertion, deletion, and substitution (unit cost each).
    Handles empty strings, differing lengths, and optional case folding.
    """
    if not case_sensitive:
        source = source.lower()
        target = target.lower()

    if source == target:
        return 0
    if not source:
        return len(target)
    if not target:
        return len(source)

    # Keep the shorter string as columns to minimize O(min(m, n)) DP memory.
    if len(source) < len(target):
        source, target = target, source

    previous = list(range(len(target) + 1))
    for i, ch_s in enumerate(source, start=1):
        current = [i]
        for j, ch_t in enumerate(target, start=1):
            substitution_cost = 0 if ch_s == ch_t else 1
            current.append(
                min(
                    current[j - 1] + 1,          # insertion
                    previous[j] + 1,             # deletion
                    previous[j - 1] + substitution_cost,  # substitution
                )
            )
        previous = current

    return previous[-1]


@dataclass(frozen=True)
class FuzzyMatch:
    """Single spelling correction candidate."""

    word: str
    distance: int
    frequency: int = 1


def fuzzy_match_dp(
    query_word: str,
    vocabulary: Iterable[str],
    max_distance: int = 2,
    limit: int = 5,
    frequencies: Optional[Dict[str, int]] = None,
) -> List[FuzzyMatch]:
    """Find similar vocabulary terms using Levenshtein DP with length pruning."""
    cleaned = (query_word or "").strip().lower()
    if not cleaned or max_distance < 0 or limit <= 0:
        return []

    freq_map = frequencies or {}
    q_len = len(cleaned)
    seen = set()
    candidates: List[FuzzyMatch] = []

    for raw_word in vocabulary:
        word = (raw_word or "").strip().lower()
        if not word or word in seen:
            continue
        seen.add(word)

        # Lower-bound pruning: edit distance is at least |len(a) - len(b)|.
        if abs(len(word) - q_len) > max_distance:
            continue

        dist = levenshtein_distance(cleaned, word, case_sensitive=True)
        if dist <= max_distance:
            candidates.append(
                FuzzyMatch(
                    word=word,
                    distance=dist,
                    frequency=int(freq_map.get(word, 1)),
                )
            )

    candidates.sort(key=lambda m: (m.distance, -m.frequency, m.word))
    return candidates[:limit]


class BKTreeNode:
    """Node in a Burkhard-Keller tree keyed by exact edit distance."""

    __slots__ = ("word", "frequency", "children")

    def __init__(self, word: str, frequency: int = 1) -> None:
        self.word: str = word
        self.frequency: int = max(1, int(frequency))
        self.children: Dict[int, BKTreeNode] = {}


class BKTree:
    """Metric space tree using Levenshtein distance for typo-tolerant lookup."""

    def __init__(self) -> None:
        self.root: Optional[BKTreeNode] = None
        self._size: int = 0

    def __len__(self) -> int:
        return self._size

    def insert(self, word: str, frequency: int = 1) -> None:
        """Insert a word into the BK-tree, ignoring empty strings and duplicates."""
        if not isinstance(word, str):
            return
        cleaned = word.strip().lower()
        if not cleaned:
            return

        freq = max(1, int(frequency))
        if self.root is None:
            self.root = BKTreeNode(cleaned, freq)
            self._size = 1
            return

        current = self.root
        while True:
            dist = levenshtein_distance(cleaned, current.word, case_sensitive=True)
            if dist == 0:
                if freq > current.frequency:
                    current.frequency = freq
                return
            child = current.children.get(dist)
            if child is None:
                current.children[dist] = BKTreeNode(cleaned, freq)
                self._size += 1
                return
            current = child

    def insert_many(self, terms: Iterable[str] | Dict[str, int]) -> None:
        """Populate the BK-tree from an iterable or {term: frequency} dictionary."""
        if isinstance(terms, dict):
            for word, freq in terms.items():
                self.insert(word, freq)
        else:
            for word in terms:
                self.insert(word, 1)

    def search(
        self,
        query: str,
        max_distance: int = 2,
        limit: int = 5,
    ) -> List[FuzzyMatch]:
        """Return unique words within `max_distance` sorted by similarity."""
        if self.root is None or max_distance < 0 or limit <= 0:
            return []

        cleaned = (query or "").strip().lower()
        if not cleaned:
            return []

        matches: List[FuzzyMatch] = []
        seen = set()
        stack: List[BKTreeNode] = [self.root]

        while stack:
            node = stack.pop()
            dist = levenshtein_distance(cleaned, node.word, case_sensitive=True)
            if dist <= max_distance and node.word not in seen:
                seen.add(node.word)
                matches.append(
                    FuzzyMatch(
                        word=node.word,
                        distance=dist,
                        frequency=node.frequency,
                    )
                )

            # Triangle inequality: only child edges within [d - tol, d + tol] can match.
            low = dist - max_distance
            high = dist + max_distance
            for edge_dist, child in node.children.items():
                if low <= edge_dist <= high:
                    stack.append(child)

        matches.sort(key=lambda m: (m.distance, -m.frequency, m.word))
        return matches[:limit]
