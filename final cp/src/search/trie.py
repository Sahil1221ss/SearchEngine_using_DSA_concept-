"""Trie (prefix tree) data structure for vocabulary autocomplete.

Provides case-insensitive prefix lookup over the academic search engine's
vocabulary, ranking suggestions by corpus/document frequency without
rebuilding the Trie on every keystroke.
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Tuple


class TrieNode:
    """Single node in a character-level Trie."""

    __slots__ = ("children", "is_end", "word", "frequency")

    def __init__(self) -> None:
        self.children: Dict[str, TrieNode] = {}
        self.is_end: bool = False
        self.word: Optional[str] = None
        self.frequency: int = 0


class Trie:
    """Case-insensitive Trie for fast prefix autocomplete."""

    def __init__(self) -> None:
        self.root = TrieNode()
        self._size = 0

    def __len__(self) -> int:
        return self._size

    def insert(self, word: str, frequency: int = 1) -> None:
        """Insert a term into the Trie with an optional relevance frequency."""
        if not isinstance(word, str):
            return
        cleaned = word.strip().lower()
        if not cleaned:
            return

        node = self.root
        for ch in cleaned:
            child = node.children.get(ch)
            if child is None:
                child = TrieNode()
                node.children[ch] = child
            node = child

        if not node.is_end:
            node.is_end = True
            node.word = cleaned
            node.frequency = max(1, int(frequency))
            self._size += 1
        else:
            # Keep the highest known frequency if inserted multiple times.
            if frequency > node.frequency:
                node.frequency = int(frequency)

    def insert_many(self, terms: Iterable[str] | Dict[str, int]) -> None:
        """Bulk-insert terms from an iterable or {term: frequency} mapping."""
        if isinstance(terms, dict):
            for word, freq in terms.items():
                self.insert(word, freq)
        else:
            for word in terms:
                self.insert(word, 1)

    def contains(self, word: str) -> bool:
        """Return True if the exact word exists in the Trie (case-insensitive)."""
        node = self._find_node(word)
        return bool(node and node.is_end)

    def _find_node(self, prefix: str) -> Optional[TrieNode]:
        if not isinstance(prefix, str):
            return None
        cleaned = prefix.strip().lower()
        if not cleaned:
            return None

        node = self.root
        for ch in cleaned:
            node = node.children.get(ch)
            if node is None:
                return None
        return node

    def search_prefix(self, prefix: str, limit: int = 8) -> List[str]:
        """Return up to `limit` unique vocabulary suggestions matching `prefix`.

        Returns an empty list for empty or non-matching prefixes, or limit <= 0.
        Suggestions are ordered by descending frequency, then alphabetically.
        """
        if limit <= 0:
            return []

        start_node = self._find_node(prefix)
        if start_node is None:
            return []

        matches: List[Tuple[int, str]] = []
        stack: List[TrieNode] = [start_node]
        while stack:
            current = stack.pop()
            if current.is_end and current.word is not None:
                matches.append((current.frequency, current.word))
            for child in current.children.values():
                stack.append(child)

        matches.sort(key=lambda item: (-item[0], item[1]))

        suggestions: List[str] = []
        seen = set()
        for _, word in matches:
            if word not in seen:
                seen.add(word)
                suggestions.append(word)
                if len(suggestions) >= limit:
                    break
        return suggestions
