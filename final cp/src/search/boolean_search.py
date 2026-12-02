"""Boolean query lexer, recursive-descent parser, and two-pointer posting merge.

Supports:
- Operators: AND, OR, NOT (precedence: NOT > AND > OR)
- Parentheses: (...)
- Quoted exact phrases: "..." (operators inside quotes are treated literally)
- Implicit AND between adjacent terms/phrases/groups (e.g. "artificial intelligence")
- Sorted posting-list intersection (AND), union (OR), and difference (NOT)
  using two-pointer merging.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, List, Sequence, Set, Tuple, TypeVar

T = TypeVar("T")


class BooleanQueryError(ValueError):
    """Raised when a Boolean query has invalid syntax."""


# ---------------------------------------------------------------------------
# Two-pointer merge algorithms on sorted posting lists
# ---------------------------------------------------------------------------

def intersect_postings(list_a: Sequence[T], list_b: Sequence[T]) -> List[T]:
    """Return sorted intersection of two sorted posting lists (AND)."""
    i = 0
    j = 0
    result: List[T] = []
    len_a = len(list_a)
    len_b = len(list_b)

    while i < len_a and j < len_b:
        a_val = list_a[i]
        b_val = list_b[j]
        if a_val == b_val:
            if not result or result[-1] != a_val:
                result.append(a_val)
            i += 1
            j += 1
        elif a_val < b_val:
            i += 1
        else:
            j += 1

    return result


def union_postings(list_a: Sequence[T], list_b: Sequence[T]) -> List[T]:
    """Return sorted union of two sorted posting lists (OR)."""
    i = 0
    j = 0
    result: List[T] = []
    len_a = len(list_a)
    len_b = len(list_b)

    while i < len_a and j < len_b:
        a_val = list_a[i]
        b_val = list_b[j]
        if a_val == b_val:
            chosen = a_val
            i += 1
            j += 1
        elif a_val < b_val:
            chosen = a_val
            i += 1
        else:
            chosen = b_val
            j += 1
        if not result or result[-1] != chosen:
            result.append(chosen)

    while i < len_a:
        val = list_a[i]
        if not result or result[-1] != val:
            result.append(val)
        i += 1

    while j < len_b:
        val = list_b[j]
        if not result or result[-1] != val:
            result.append(val)
        j += 1

    return result


def difference_postings(list_a: Sequence[T], list_b: Sequence[T]) -> List[T]:
    """Return sorted elements in `list_a` not present in `list_b` (A NOT B)."""
    i = 0
    j = 0
    result: List[T] = []
    len_a = len(list_a)
    len_b = len(list_b)

    while i < len_a and j < len_b:
        a_val = list_a[i]
        b_val = list_b[j]
        if a_val == b_val:
            i += 1
            j += 1
        elif a_val < b_val:
            if not result or result[-1] != a_val:
                result.append(a_val)
            i += 1
        else:
            j += 1

    while i < len_a:
        val = list_a[i]
        if not result or result[-1] != val:
            result.append(val)
        i += 1

    return result


# ---------------------------------------------------------------------------
# Lexer & AST
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Token:
    kind: str  # TERM, PHRASE, AND, OR, NOT, LPAREN, RPAREN
    value: str


class QueryNode:
    """Base AST node for parsed Boolean/phrase queries."""


@dataclass(frozen=True)
class TermNode(QueryNode):
    raw_term: str


@dataclass(frozen=True)
class PhraseNode(QueryNode):
    phrase: str


@dataclass(frozen=True)
class NotNode(QueryNode):
    child: QueryNode


@dataclass(frozen=True)
class AndNode(QueryNode):
    left: QueryNode
    right: QueryNode


@dataclass(frozen=True)
class OrNode(QueryNode):
    left: QueryNode
    right: QueryNode


@dataclass(frozen=True)
class DifferenceNode(QueryNode):
    left: QueryNode
    right: QueryNode


_OPERATORS = {"AND", "OR", "NOT"}


def tokenize_boolean_query(query: str) -> List[Token]:
    """Lex a query string into Boolean operators, parentheses, phrases, and terms."""
    tokens: List[Token] = []
    n = len(query)
    i = 0

    while i < n:
        ch = query[i]

        if ch.isspace():
            i += 1
            continue

        if ch == "(":
            tokens.append(Token("LPAREN", "("))
            i += 1
            continue

        if ch == ")":
            tokens.append(Token("RPAREN", ")"))
            i += 1
            continue

        if ch == '"':
            i += 1
            start = i
            while i < n and query[i] != '"':
                i += 1
            if i >= n:
                raise BooleanQueryError("Unclosed quotation mark in query.")
            phrase = query[start:i].strip()
            if not phrase:
                raise BooleanQueryError("Empty quoted phrase is not allowed.")
            tokens.append(Token("PHRASE", phrase))
            i += 1  # skip closing quote
            continue

        start = i
        while i < n and not query[i].isspace() and query[i] not in '()"':
            i += 1
        word = query[start:i]

        if word in _OPERATORS:
            tokens.append(Token(word, word))
        else:
            tokens.append(Token("TERM", word))

    return tokens


def has_boolean_syntax(query: str) -> bool:
    """Return True if query uses Boolean operators (AND/OR/NOT) or parentheses outside quotes."""
    try:
        tokens = tokenize_boolean_query(query)
    except BooleanQueryError:
        # Let the Boolean parser surface syntax errors cleanly.
        return True
    return any(tok.kind in {"AND", "OR", "NOT", "LPAREN", "RPAREN"} for tok in tokens)


def has_phrase_syntax(query: str) -> bool:
    """Return True if query contains quoted phrase syntax."""
    return '"' in query


class _BooleanParser:
    """Recursive-descent parser with precedence: NOT > AND > OR and parentheses."""

    def __init__(
        self,
        tokens: List[Token],
        is_ignorable_term: Callable[[str], bool] | None = None,
    ) -> None:
        self.tokens = tokens
        self.pos = 0
        self.is_ignorable_term = is_ignorable_term

    def peek(self) -> Token | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def consume(self) -> Token:
        tok = self.tokens[self.pos]
        self.pos += 1
        return tok

    def parse(self) -> QueryNode:
        if not self.tokens:
            raise BooleanQueryError("Query is empty.")
        node = self._parse_or()
        if self.peek() is not None:
            tok = self.peek()
            assert tok is not None
            raise BooleanQueryError(f"Unexpected '{tok.value}' in Boolean query.")
        return node

    def _parse_or(self) -> QueryNode:
        node = self._parse_and()
        while (tok := self.peek()) is not None and tok.kind == "OR":
            self.consume()
            if self.peek() is None or self.peek().kind in {"AND", "OR", "RPAREN"}:
                raise BooleanQueryError("Incomplete Boolean expression after 'OR'.")
            right = self._parse_and()
            node = OrNode(node, right)
        return node

    def _parse_and(self) -> QueryNode:
        node = self._parse_not()
        while (tok := self.peek()) is not None:
            if tok.kind == "AND":
                self.consume()
                if self.peek() is None or self.peek().kind in {"AND", "OR", "RPAREN"}:
                    raise BooleanQueryError("Incomplete Boolean expression after 'AND'.")
                right = self._parse_not()
                node = AndNode(node, right)
            elif tok.kind == "NOT":
                # Infix binary NOT: `A NOT B` means A \ B (A AND NOT B).
                self.consume()
                if self.peek() is None or self.peek().kind in {"AND", "OR", "RPAREN"}:
                    raise BooleanQueryError("Incomplete Boolean expression after 'NOT'.")
                right = self._parse_not()
                node = DifferenceNode(node, right)
            elif tok.kind in {"TERM", "PHRASE", "LPAREN"}:
                # Implicit AND between adjacent operands (e.g., "artificial intelligence").
                if (
                    tok.kind == "TERM"
                    and self.is_ignorable_term is not None
                    and self.is_ignorable_term(tok.value)
                ):
                    self.consume()
                    continue
                right = self._parse_not()
                node = AndNode(node, right)
            else:
                break
        return node

    def _parse_not(self) -> QueryNode:
        tok = self.peek()
        if tok is not None and tok.kind == "NOT":
            self.consume()
            if self.peek() is None or self.peek().kind in {"AND", "OR", "RPAREN"}:
                raise BooleanQueryError("Incomplete Boolean expression after 'NOT'.")
            return NotNode(self._parse_not())
        return self._parse_primary()

    def _parse_primary(self) -> QueryNode:
        tok = self.peek()
        if tok is None:
            raise BooleanQueryError("Unexpected end of Boolean query.")
        if tok.kind == "TERM":
            self.consume()
            return TermNode(tok.value)
        if tok.kind == "PHRASE":
            self.consume()
            return PhraseNode(tok.value)
        if tok.kind == "LPAREN":
            self.consume()
            if self.peek() is not None and self.peek().kind == "RPAREN":
                raise BooleanQueryError("Empty parentheses '()' are not allowed.")
            inner = self._parse_or()
            closing = self.peek()
            if closing is None or closing.kind != "RPAREN":
                raise BooleanQueryError("Unclosed '(' in Boolean query.")
            self.consume()
            return inner
        raise BooleanQueryError(f"Unexpected '{tok.value}' in Boolean query.")


def parse_boolean_query(
    query: str,
    is_ignorable_term: Callable[[str], bool] | None = None,
) -> QueryNode:
    """Parse a Boolean query string into an AST, raising BooleanQueryError if invalid."""
    tokens = tokenize_boolean_query(query)
    return _BooleanParser(tokens, is_ignorable_term=is_ignorable_term).parse()


def evaluate_boolean_ast(
    node: QueryNode,
    get_term_postings: Callable[[str], List[int]],
    get_phrase_postings: Callable[[str], List[int]],
    all_docs_sorted: Sequence[int],
) -> Tuple[List[int], Set[str]]:
    """Evaluate a parsed Boolean AST using two-pointer posting merges.

    Returns `(matching_doc_indices_sorted, positive_raw_terms_or_phrases)` where
    positive terms exclude negated subtrees so BM25 ranking scores relevant positive
    matches properly.
    """
    if isinstance(node, TermNode):
        return list(get_term_postings(node.raw_term)), {node.raw_term}

    if isinstance(node, PhraseNode):
        return list(get_phrase_postings(node.phrase)), {node.phrase}

    if isinstance(node, NotNode):
        excluded, _ = evaluate_boolean_ast(
            node.child, get_term_postings, get_phrase_postings, all_docs_sorted
        )
        return difference_postings(all_docs_sorted, excluded), set()

    if isinstance(node, AndNode):
        left_docs, left_pos = evaluate_boolean_ast(
            node.left, get_term_postings, get_phrase_postings, all_docs_sorted
        )
        right_docs, right_pos = evaluate_boolean_ast(
            node.right, get_term_postings, get_phrase_postings, all_docs_sorted
        )
        return intersect_postings(left_docs, right_docs), left_pos | right_pos

    if isinstance(node, OrNode):
        left_docs, left_pos = evaluate_boolean_ast(
            node.left, get_term_postings, get_phrase_postings, all_docs_sorted
        )
        right_docs, right_pos = evaluate_boolean_ast(
            node.right, get_term_postings, get_phrase_postings, all_docs_sorted
        )
        return union_postings(left_docs, right_docs), left_pos | right_pos

    if isinstance(node, DifferenceNode):
        left_docs, left_pos = evaluate_boolean_ast(
            node.left, get_term_postings, get_phrase_postings, all_docs_sorted
        )
        right_docs, _ = evaluate_boolean_ast(
            node.right, get_term_postings, get_phrase_postings, all_docs_sorted
        )
        return difference_postings(left_docs, right_docs), left_pos

    raise TypeError(f"Unsupported AST node: {type(node)!r}")
