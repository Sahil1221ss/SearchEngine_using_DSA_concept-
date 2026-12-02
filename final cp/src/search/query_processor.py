"""Unified Query Processing module for Member B features.

Loads and caches in memory:
- Inverted index postings (from postings.tsv / inverted_index.json)
- Paper metadata & normalized abstracts (from docs.tsv & cleaned_papers.csv)
- Citation & in-corpus graph signals (for consistent hybrid ranking)
- Trie (for O(|prefix|) vocabulary autocomplete)
- BK-tree + Levenshtein DP (for typo-tolerant spelling suggestions)
- KMP PhraseSearcher (for exact consecutive phrase matching in abstracts)
- Boolean query parser & two-pointer posting-list evaluator
"""

from __future__ import annotations

import csv
import json
import math
import os
import re
import subprocess
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Set, Tuple

from src.preprocessing.stopwords import STOPWORDS
from src.preprocessing.tokenizer import tokenize
from src.search.boolean_search import (
    BooleanQueryError,
    PhraseNode,
    TermNode,
    evaluate_boolean_ast,
    has_boolean_syntax,
    has_phrase_syntax,
    intersect_postings,
    parse_boolean_query,
    tokenize_boolean_query,
)
from src.search.fuzzy import BKTree, FuzzyMatch, fuzzy_match_dp, levenshtein_distance
from src.search.phrase_search import PhraseSearcher, normalize_phrase_text
from src.search.trie import Trie

_ALPHA_WORD_RE = re.compile(r"[a-z0-9]+")
_HYPHEN_WORD_RE = re.compile(r"\b[a-z]+-[a-z]+\b")


@dataclass
class DocRecord:
    doc_idx: int
    paper_id: str
    length: int
    citations: int
    year: str
    title: str


@dataclass
class QuerySearchResponse:
    results: List[dict]
    query_mode: str  # "keyword", "boolean", "phrase", "boolean_phrase"
    did_you_mean: Optional[str] = None
    spelling_suggestions: List[dict] = field(default_factory=list)
    total_matches: int = 0
    error: Optional[str] = None


def build_subprocess_env() -> dict:
    """Ensure 64-bit MSYS2 UCRT64 runtime DLLs are visible before 32-bit MinGW."""
    env = os.environ.copy()
    ucrt_bin = Path(r"C:\msys64\ucrt64\bin")
    if ucrt_bin.is_dir():
        ucrt_str = str(ucrt_bin)
        current_path = env.get("PATH", "")
        parts = [p for p in current_path.split(os.pathsep) if p]
        if not parts or os.path.normcase(parts[0]) != os.path.normcase(ucrt_str):
            parts = [p for p in parts if os.path.normcase(p) != os.path.normcase(ucrt_str)]
            env["PATH"] = os.pathsep.join([ucrt_str, *parts])
    return env


def _scale_to_unit(values: List[float]) -> List[float]:
    if not values:
        return []
    low = min(values)
    high = max(values)
    if high <= low:
        return [0.0] * len(values)
    span = high - low
    return [(v - low) / span for v in values]


class QueryProcessor:
    """Cached query engine combining Member B DSA structures with existing ranking."""

    def __init__(
        self,
        docs: List[DocRecord],
        papers_by_id: Dict[str, dict],
        postings: Dict[str, List[Tuple[int, int]]],
        citation_signals: List[float],
        graph_signals: List[float],
        trie: Trie,
        bk_tree: BKTree,
        surface_freq: Dict[str, int],
        phrase_searcher: PhraseSearcher,
        search_executable: Optional[Path] = None,
        index_dir: Optional[Path] = None,
        csv_path: Optional[Path] = None,
    ) -> None:
        self.docs = docs
        self.papers_by_id = papers_by_id
        self.paper_to_idx: Dict[str, int] = {d.paper_id: d.doc_idx for d in docs}
        self.all_docs_sorted: List[int] = [d.doc_idx for d in docs]
        self.avg_length: float = (
            sum(d.length for d in docs) / len(docs) if docs else 0.0
        )

        self.postings = postings
        self.doc_ids_by_term: Dict[str, List[int]] = {
            term: [doc_idx for doc_idx, _ in plist]
            for term, plist in postings.items()
        }

        self.citation_signals = citation_signals
        self.graph_signals = graph_signals
        self.trie = trie
        self.bk_tree = bk_tree
        self.surface_freq = surface_freq
        self.phrase_searcher = phrase_searcher

        self.search_executable = search_executable
        self.index_dir = index_dir
        self.csv_path = csv_path

    @classmethod
    def from_project_root(cls, root_dir: Path) -> "QueryProcessor":
        """Load dataset, inverted index, citation graph signals, and DSA structures once."""
        root_dir = Path(root_dir).resolve()
        index_dir = root_dir / "data" / "index"
        csv_path = root_dir / "data" / "processed" / "cleaned_papers.csv"
        search_exe = root_dir / "build" / "search_cli.exe"

        csv.field_size_limit(2147483647)

        papers_by_id: Dict[str, dict] = {}
        csv_rows: List[dict] = []
        if csv_path.is_file():
            with open(csv_path, "r", encoding="utf-8", newline="") as f:
                for row in csv.DictReader(f):
                    pid = row["paper_id"].strip()
                    row["paper_id"] = pid
                    papers_by_id[pid] = row
                    csv_rows.append(row)

        # Load docs.tsv (preferred, aligned 0..N-1 with postings.tsv) or build from CSV.
        docs: List[DocRecord] = []
        docs_tsv = index_dir / "docs.tsv"
        if docs_tsv.is_file():
            with open(docs_tsv, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.rstrip("\r\n")
                    if not line:
                        continue
                    parts = line.split("\t", 5)
                    if len(parts) != 6:
                        continue
                    doc_idx = int(parts[0])
                    docs.append(
                        DocRecord(
                            doc_idx=doc_idx,
                            paper_id=parts[1],
                            length=int(parts[2]),
                            citations=int(parts[3]),
                            year=parts[4],
                            title=parts[5],
                        )
                    )
        else:
            for i, row in enumerate(csv_rows):
                try:
                    cites = int(row.get("citations") or 0)
                except ValueError:
                    cites = 0
                docs.append(
                    DocRecord(
                        doc_idx=i,
                        paper_id=row["paper_id"],
                        length=max(1, len(tokenize(row.get("search_text", "")))),
                        citations=cites,
                        year=row.get("year", ""),
                        title=row.get("title", ""),
                    )
                )

        paper_to_idx = {d.paper_id: d.doc_idx for d in docs}

        # Load postings.tsv (sorted doc_idx with weighted TF), or fallback to inverted_index.json.
        postings: Dict[str, List[Tuple[int, int]]] = {}
        postings_tsv = index_dir / "postings.tsv"
        inv_json = index_dir / "inverted_index.json"

        if postings_tsv.is_file():
            with open(postings_tsv, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.rstrip("\r\n")
                    if not line:
                        continue
                    parts = line.split("\t", 2)
                    if len(parts) != 3:
                        continue
                    term = parts[0]
                    plist: List[Tuple[int, int]] = []
                    for cell in parts[2].split():
                        doc_str, tf_str = cell.split(":", 1)
                        plist.append((int(doc_str), int(tf_str)))
                    postings[term] = plist
        elif inv_json.is_file():
            with open(inv_json, "r", encoding="utf-8") as f:
                raw_index = json.load(f)
            for term, pid_list in raw_index.items():
                doc_indices = sorted(
                    {paper_to_idx[pid] for pid in pid_list if pid in paper_to_idx}
                )
                postings[term] = [(idx, 1) for idx in doc_indices]

        # Build citation and in-corpus graph signals matching hybrid_ranker.cpp.
        n_docs = len(docs)
        raw_citations = [math.log1p(max(0, d.citations)) for d in docs]
        citation_signals = _scale_to_unit(raw_citations)

        incoming = [0] * n_docs
        edges_tsv = index_dir / "edges.tsv"
        if edges_tsv.is_file():
            with open(edges_tsv, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.rstrip("\r\n")
                    if not line:
                        continue
                    a_str, b_str = line.split("\t", 1)
                    b_idx = int(b_str)
                    if 0 <= b_idx < n_docs:
                        incoming[b_idx] += 1
        elif csv_rows:
            for d in docs:
                row = papers_by_id.get(d.paper_id)
                if not row:
                    continue
                for ref in (row.get("references") or "").split(";"):
                    ref_idx = paper_to_idx.get(ref.strip())
                    if ref_idx is not None and ref_idx != d.doc_idx:
                        incoming[ref_idx] += 1

        graph_signals = _scale_to_unit([math.log1p(c) for c in incoming])

        # Align abstracts with docs[doc_idx] order for exact phrase search.
        ordered_abstracts = [
            (d.paper_id, (papers_by_id.get(d.paper_id) or {}).get("abstract", ""))
            for d in docs
        ]
        phrase_searcher = PhraseSearcher(ordered_abstracts)

        # Build canonical surface vocabulary mapped to inverted-index terms.
        trie, bk_tree, surface_freq = cls._build_vocab_structures(
            papers_by_id=papers_by_id,
            postings=postings,
        )

        return cls(
            docs=docs,
            papers_by_id=papers_by_id,
            postings=postings,
            citation_signals=citation_signals,
            graph_signals=graph_signals,
            trie=trie,
            bk_tree=bk_tree,
            surface_freq=surface_freq,
            phrase_searcher=phrase_searcher,
            search_executable=search_exe if search_exe.is_file() else None,
            index_dir=index_dir,
            csv_path=csv_path if csv_path.is_file() else None,
        )

    @classmethod
    def from_in_memory(
        cls,
        papers: Sequence[dict],
        inverted_index: Optional[Dict[str, List[str]]] = None,
    ) -> "QueryProcessor":
        """Construct an in-memory QueryProcessor for deterministic tests."""
        papers_by_id: Dict[str, dict] = {}
        docs: List[DocRecord] = []
        raw_postings: Dict[str, List[Tuple[int, int]]] = {}

        for i, row in enumerate(papers):
            pid = row["paper_id"].strip()
            row_copy = {**row, "paper_id": pid}
            papers_by_id[pid] = row_copy
            try:
                cites = int(row.get("citations") or 0)
            except (TypeError, ValueError):
                cites = 0

            fields = (("title", 5), ("topics", 2), ("abstract", 1))
            tf_counter: Counter[str] = Counter()
            weighted_len = 0
            for field_name, weight in fields:
                toks = tokenize(row.get(field_name, "") or "")
                weighted_len += weight * len(toks)
                for tok in toks:
                    tf_counter[tok] += weight

            if weighted_len == 0 and row.get("search_text"):
                toks = tokenize(row["search_text"])
                weighted_len = len(toks)
                for tok in toks:
                    tf_counter[tok] += 1

            docs.append(
                DocRecord(
                    doc_idx=i,
                    paper_id=pid,
                    length=max(1, weighted_len),
                    citations=cites,
                    year=str(row.get("year", "")),
                    title=row.get("title", ""),
                )
            )
            for term, tf in tf_counter.items():
                raw_postings.setdefault(term, []).append((i, tf))

        paper_to_idx = {d.paper_id: d.doc_idx for d in docs}
        if inverted_index is not None:
            postings: Dict[str, List[Tuple[int, int]]] = {}
            for term, pids in inverted_index.items():
                existing_tf = dict(raw_postings.get(term, []))
                indices = sorted({paper_to_idx[p] for p in pids if p in paper_to_idx})
                postings[term] = [(idx, existing_tf.get(idx, 1)) for idx in indices]
        else:
            postings = raw_postings

        citation_signals = _scale_to_unit([math.log1p(max(0, d.citations)) for d in docs])
        graph_signals = [0.0] * len(docs)
        phrase_searcher = PhraseSearcher(
            [(d.paper_id, (papers_by_id.get(d.paper_id) or {}).get("abstract", "")) for d in docs]
        )
        trie, bk_tree, surface_freq = cls._build_vocab_structures(
            papers_by_id=papers_by_id,
            postings=postings,
            min_bktree_freq=1,
            min_hyphen_freq=1,
        )
        return cls(
            docs=docs,
            papers_by_id=papers_by_id,
            postings=postings,
            citation_signals=citation_signals,
            graph_signals=graph_signals,
            trie=trie,
            bk_tree=bk_tree,
            surface_freq=surface_freq,
            phrase_searcher=phrase_searcher,
        )

    @staticmethod
    def _build_vocab_structures(
        papers_by_id: Dict[str, dict],
        postings: Dict[str, List[Tuple[int, int]]],
        min_bktree_freq: int = 2,
        min_hyphen_freq: int = 5,
    ) -> Tuple[Trie, BKTree, Dict[str, int]]:
        """Build cached Trie and BK-tree from inverted index and corpus surface forms."""
        surface_counts: Counter[str] = Counter()
        hyphen_counts: Counter[str] = Counter()

        for row in papers_by_id.values():
            text = (
                row.get("search_text")
                or f"{row.get('title', '')} {row.get('abstract', '')} {row.get('topics', '')}"
            ).lower()
            for w in _ALPHA_WORD_RE.findall(text):
                if w not in STOPWORDS and len(w) >= 2:
                    surface_counts[w] += 1
            for hw in _HYPHEN_WORD_RE.findall(text):
                hyphen_counts[hw] += 1

        trie = Trie()
        bk_tree = BKTree()
        valid_surface_freq: Dict[str, int] = {}
        covered_stems: Set[str] = set()

        for word, count in surface_counts.items():
            stems = tokenize(word)
            if stems and all(s in postings for s in stems):
                valid_surface_freq[word] = count
                trie.insert(word, frequency=count)
                covered_stems.update(stems)
                if count >= min_bktree_freq:
                    bk_tree.insert(word, frequency=count)

        # Include hyphenated academic terms (e.g. "machine-learning") in Trie.
        for hw, count in hyphen_counts.items():
            if count >= min_hyphen_freq:
                stems = tokenize(hw)
                if stems and all(s in postings for s in stems):
                    trie.insert(hw, frequency=count)

        # Fallback: include any indexed stem that had no surface form mapped to it.
        for stem, plist in postings.items():
            if stem and stem not in covered_stems and stem not in valid_surface_freq:
                df = len(plist)
                trie.insert(stem, frequency=df)
                if len(stem) >= 2 and (df >= min_bktree_freq or not valid_surface_freq):
                    bk_tree.insert(stem, frequency=df)
                valid_surface_freq.setdefault(stem, df)

        return trie, bk_tree, valid_surface_freq

    # ------------------------------------------------------------------
    # Feature 2: Autocomplete (Trie)
    # ------------------------------------------------------------------
    def autocomplete(self, query: str, limit: int = 8) -> dict:
        """Return Trie prefix suggestions for the active prefix token."""
        raw = query or ""
        if not raw.strip() or raw[-1].isspace() or raw[-1] in '()"':
            return {
                "query": raw,
                "prefix": "",
                "suggestions": [],
                "completions": [],
            }

        # Extract trailing partial token after spaces or '('
        match = re.search(r"([A-Za-z0-9-]+)$", raw)
        if not match:
            return {
                "query": raw,
                "prefix": "",
                "suggestions": [],
                "completions": [],
            }

        prefix = match.group(1)
        # Don't autocomplete uppercase Boolean operators when explicitly typed
        if prefix in {"AND", "OR", "NOT"}:
            return {
                "query": raw,
                "prefix": prefix,
                "suggestions": [],
                "completions": [],
            }

        clamped_limit = max(1, min(int(limit), 10))
        suggestions = self.trie.search_prefix(prefix, limit=clamped_limit)
        head = raw[: match.start(1)]
        completions = [f"{head}{word}" for word in suggestions]

        return {
            "query": raw,
            "prefix": prefix,
            "suggestions": suggestions,
            "completions": completions,
        }

    # ------------------------------------------------------------------
    # Features 3 & 4: Fuzzy Matching (Levenshtein DP + BK-tree)
    # ------------------------------------------------------------------
    def find_similar_words(
        self,
        word: str,
        max_distance: int = 2,
        limit: int = 5,
        use_bk_tree: bool = True,
    ) -> List[FuzzyMatch]:
        """Lookup similar vocabulary terms using BK-tree (default) or DP scan."""
        cleaned = (word or "").strip().lower()
        if not cleaned:
            return []

        if use_bk_tree and len(self.bk_tree) > 0:
            return self.bk_tree.search(cleaned, max_distance=max_distance, limit=limit)

        return fuzzy_match_dp(
            cleaned,
            self.surface_freq.keys(),
            max_distance=max_distance,
            limit=limit,
            frequencies=self.surface_freq,
        )

    def suggest_spelling(self, query: str) -> Tuple[Optional[str], List[dict]]:
        """Check query words against vocabulary; return (did_you_mean, term_suggestions).

        Never modifies the executed query silently; returns clear suggestions when
        a term is missing from the index or appears to be a rare typo of a common term.
        """
        if not query or not query.strip():
            return None, []

        # Preserve operators, parentheses, and quotes while checking word tokens.
        parts = re.split(r'(\s+|[()"])', query)
        corrected_parts = list(parts)
        suggestions: List[dict] = []
        changed = False
        in_quotes = False

        for idx, part in enumerate(parts):
            if part == '"':
                in_quotes = not in_quotes
                continue
            if not part or part.isspace() or part in {"(", ")"}:
                continue
            if not in_quotes and part in {"AND", "OR", "NOT"}:
                continue

            subtokens = _ALPHA_WORD_RE.findall(part.lower())
            if not subtokens:
                continue

            part_changed = False
            new_part = part
            for w in subtokens:
                if w in STOPWORDS or len(w) <= 2:
                    continue
                stems = tokenize(w)
                df = min((len(self.postings.get(s, [])) for s in stems), default=0)
                w_freq = self.surface_freq.get(w, 0)

                # Trigger suggestion if term is absent (df == 0) OR a rare typo (df <= 2, freq <= 2).
                needs_check = df == 0 or (df <= 2 and w_freq <= 2)
                if not needs_check:
                    continue

                max_d = 1 if len(w) <= 4 else 2
                matches = self.find_similar_words(w, max_distance=max_d, limit=5)
                # Filter out the exact word itself and ensure correction is meaningful.
                better = [
                    m for m in matches
                    if m.word != w and m.distance > 0 and m.frequency > max(w_freq * 5, 2)
                ]
                if not better and df == 0:
                    better = [m for m in matches if m.word != w and m.distance > 0]

                if better:
                    best = better[0]
                    # Prefer distance 1 if available; only accept distance 2 when reasonably common.
                    if best.distance == 1 or (best.distance == 2 and (df == 0 or best.frequency >= 20)):
                        new_part = re.sub(
                            re.escape(w),
                            best.word,
                            new_part,
                            count=1,
                            flags=re.IGNORECASE,
                        )
                        part_changed = True
                        changed = True
                        suggestions.append(
                            {
                                "original": w,
                                "suggestion": best.word,
                                "distance": best.distance,
                                "alternatives": [m.word for m in better[:3]],
                            }
                        )
            if part_changed:
                corrected_parts[idx] = new_part

        if not changed:
            return None, []
        return "".join(corrected_parts), suggestions

    # ------------------------------------------------------------------
    # Posting-list retrieval & KMP exact phrase matching
    # ------------------------------------------------------------------
    def get_term_postings(self, raw_term: str) -> List[int]:
        """Return sorted doc_idx list for `raw_term` using existing tokenizer."""
        stems = tokenize(raw_term)
        if not stems:
            return []

        posting_lists = [self.doc_ids_by_term.get(s, []) for s in stems]
        result = posting_lists[0]
        for plist in posting_lists[1:]:
            result = intersect_postings(result, plist)
        return result

    def get_phrase_postings(self, phrase: str) -> List[int]:
        """Return sorted doc_idx list of papers whose abstract contains `phrase` via KMP."""
        norm_phrase = normalize_phrase_text(phrase)
        if not norm_phrase:
            return []

        # If phrase contains URL-like prefixes, skip inverted-index prefiltering because
        # text_cleaner strips URLs during indexing.
        has_url = "http" in phrase.lower() or "www." in phrase.lower()
        stems = [] if has_url else tokenize(phrase)

        candidates: Optional[List[int]] = None
        if stems:
            lists = [self.doc_ids_by_term.get(s, []) for s in stems]
            # Sort shortest list first to minimize two-pointer work.
            lists.sort(key=len)
            candidates = lists[0]
            for plist in lists[1:]:
                candidates = intersect_postings(candidates, plist)
                if not candidates:
                    return []

        return self.phrase_searcher.search_doc_indices(
            phrase,
            candidate_indices=candidates,
        )

    # ------------------------------------------------------------------
    # Ranking over filtered doc_idx matches (matches hybrid_ranker.cpp)
    # ------------------------------------------------------------------
    def rank_matching_docs(
        self,
        matching_doc_indices: Sequence[int],
        positive_raw_terms: Sequence[str],
        limit: int = 50,
        w_cites: float = 0.15,
        w_graph: float = 0.10,
    ) -> List[dict]:
        """Rank matching documents using BM25 + OpenAlex citations + graph signals."""
        if not matching_doc_indices or limit <= 0:
            return []

        match_set: Set[int] = set(matching_doc_indices)
        n_docs = len(self.docs)

        stemmed_terms: List[str] = []
        for raw in positive_raw_terms:
            stemmed_terms.extend(tokenize(raw))
        distinct_terms = sorted(set(stemmed_terms))

        k1 = 1.2
        b = 0.75
        bm25_scores: Dict[int, float] = {idx: 0.0 for idx in match_set}

        if distinct_terms and self.avg_length > 0:
            for term in distinct_terms:
                plist = self.postings.get(term)
                if not plist:
                    continue
                df = len(plist)
                idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
                for doc_idx, tf in plist:
                    if doc_idx not in match_set:
                        continue
                    doc_len = self.docs[doc_idx].length
                    norm = tf + k1 * (1.0 - b + b * doc_len / self.avg_length)
                    bm25_scores[doc_idx] += idf * tf * (k1 + 1.0) / norm

        # Pure BM25 order (break ties by larger paper_id descending, matching MinHeap).
        bm25_ranked = sorted(
            bm25_scores.items(),
            key=lambda kv: self.docs[kv[0]].paper_id,
            reverse=True,
        )
        bm25_ranked.sort(key=lambda kv: -kv[1])

        bm25_rank_map = {doc_idx: r for r, (doc_idx, _) in enumerate(bm25_ranked, start=1)}
        candidates = bm25_ranked[: max(100, limit)]
        best_bm25 = candidates[0][1] if candidates else 0.0
        w_bm25 = 1.0 - w_cites - w_graph

        hybrid_scored: List[Tuple[int, float]] = []
        for doc_idx, bm25_val in candidates:
            if best_bm25 > 0.0:
                norm_bm25 = bm25_val / best_bm25
                blended = (
                    w_bm25 * norm_bm25
                    + w_cites * self.citation_signals[doc_idx]
                    + w_graph * self.graph_signals[doc_idx]
                )
            else:
                # Fallback when query has no positive indexed terms (e.g. unary NOT or stopword phrase)
                cite_sum = w_cites + w_graph
                if cite_sum > 0:
                    blended = (
                        w_cites * self.citation_signals[doc_idx]
                        + w_graph * self.graph_signals[doc_idx]
                    ) / cite_sum
                else:
                    blended = 0.0
            hybrid_scored.append((doc_idx, blended))

        hybrid_scored.sort(
            key=lambda kv: self.docs[kv[0]].paper_id,
            reverse=True,
        )
        hybrid_scored.sort(key=lambda kv: -kv[1])

        results: List[dict] = []
        for rank_num, (doc_idx, score) in enumerate(hybrid_scored[:limit], start=1):
            doc = self.docs[doc_idx]
            paper = self.papers_by_id.get(doc.paper_id, {})
            results.append(
                {
                    **paper,
                    "paper_id": doc.paper_id,
                    "rank": str(rank_num),
                    "score": f"{score:.6f}",
                    "bm25_rank": str(bm25_rank_map.get(doc_idx, rank_num)),
                    "citations": paper.get("citations", str(doc.citations)),
                    "year": paper.get("year", doc.year),
                    "title": paper.get("title", doc.title),
                }
            )
        return results

    # ------------------------------------------------------------------
    # Normal keyword search via existing C++ search_cli.exe
    # ------------------------------------------------------------------
    def _run_cpp_keyword_search(self, query: str, limit: int = 50) -> List[dict]:
        terms = tokenize(query)
        if not terms:
            return []

        if self.search_executable and self.index_dir and self.csv_path:
            command = [
                str(self.search_executable),
                str(self.index_dir),
                str(limit),
                *terms,
                "--cites",
                "0.15",
                "--graph",
                "0.10",
                "--csv",
                str(self.csv_path),
                "--tsv",
            ]
            process = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=build_subprocess_env(),
                check=True,
            )
            results: List[dict] = []
            for line in process.stdout.splitlines():
                parts = line.split("\t", 6)
                if len(parts) != 7:
                    continue
                rank, paper_id, score, bm25_rank, citations, year, title = parts
                paper = self.papers_by_id.get(paper_id)
                if paper:
                    results.append(
                        {
                            **paper,
                            "rank": rank,
                            "score": score,
                            "bm25_rank": bm25_rank,
                            "title": title,
                        }
                    )
            return results

        # Pure-Python fallback (used only in isolated unit tests without C++ binary).
        doc_sets: List[int] = []
        seen = set()
        for t in terms:
            for d in self.doc_ids_by_term.get(t, []):
                if d not in seen:
                    seen.add(d)
                    doc_sets.append(d)
        doc_sets.sort()
        return self.rank_matching_docs(doc_sets, [query], limit=limit)

    # ------------------------------------------------------------------
    # Unified entry point for Flask & integration tests
    # ------------------------------------------------------------------
    def search(self, query: str, limit: int = 50) -> QuerySearchResponse:
        """Process keyword, Boolean, and/or exact phrase queries with spell suggestions."""
        cleaned_query = (query or "").strip()
        if not cleaned_query:
            return QuerySearchResponse(results=[], query_mode="keyword")

        did_you_mean, term_suggestions = self.suggest_spelling(cleaned_query)
        is_boolean = has_boolean_syntax(cleaned_query)
        is_phrase = has_phrase_syntax(cleaned_query)

        if not is_boolean and not is_phrase:
            results = self._run_cpp_keyword_search(cleaned_query, limit=limit)
            return QuerySearchResponse(
                results=results,
                query_mode="keyword",
                did_you_mean=did_you_mean,
                spelling_suggestions=term_suggestions,
                total_matches=len(results),
            )

        try:
            ast = parse_boolean_query(
                cleaned_query,
                is_ignorable_term=lambda w: not tokenize(w),
            )
        except BooleanQueryError as exc:
            return QuerySearchResponse(
                results=[],
                query_mode="boolean" if is_boolean else "phrase",
                did_you_mean=did_you_mean,
                spelling_suggestions=term_suggestions,
                error=f"Invalid query syntax: {exc}",
            )

        # Strip unindexed stopwords only when used in implicit-AND multi-word phrases,
        # never when adjacent to explicit operators (handled by AST cleanup).
        matching_docs, positive_terms = evaluate_boolean_ast(
            ast,
            get_term_postings=self.get_term_postings,
            get_phrase_postings=self.get_phrase_postings,
            all_docs_sorted=self.all_docs_sorted,
        )

        if is_boolean and is_phrase:
            mode = "boolean_phrase"
        elif is_boolean:
            mode = "boolean"
        else:
            mode = "phrase"

        ranked = self.rank_matching_docs(
            matching_docs,
            list(positive_terms),
            limit=limit,
        )
        return QuerySearchResponse(
            results=ranked,
            query_mode=mode,
            did_you_mean=did_you_mean,
            spelling_suggestions=term_suggestions,
            total_matches=len(matching_docs),
        )
