"""Unit tests for all five Member B DSA algorithms and query features."""

import sys
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.search.boolean_search import (
    BooleanQueryError,
    difference_postings,
    evaluate_boolean_ast,
    intersect_postings,
    parse_boolean_query,
    union_postings,
)
from src.search.fuzzy import BKTree, fuzzy_match_dp, levenshtein_distance
from src.search.phrase_search import (
    PhraseSearcher,
    compute_lps,
    kmp_contains,
    kmp_search,
    normalize_phrase_text,
)
from src.search.trie import Trie


class TestBooleanSearch(unittest.TestCase):
    def setUp(self):
        self.postings = {
            "machine": [1, 2, 4, 7, 10],
            "learning": [2, 4, 5, 8, 10],
            "deep": [3, 4, 9],
            "artificial": [1, 6, 9],
            "intelligence": [6, 8, 9],
            "empty": [],
            "dup": [2, 2, 4, 4],
        }
        self.all_docs = list(range(1, 11))

    def _eval(self, query: str):
        ast = parse_boolean_query(query)
        return evaluate_boolean_ast(
            ast,
            get_term_postings=lambda t: self.postings.get(t.lower(), []),
            get_phrase_postings=lambda p: [2, 4] if "and" in p.lower() else [4],
            all_docs_sorted=self.all_docs,
        )

    def test_two_pointer_intersection_and(self):
        self.assertEqual(intersect_postings([1, 2, 4, 7], [2, 4, 5, 8]), [2, 4])
        docs, pos = self._eval("machine AND learning")
        self.assertEqual(docs, [2, 4, 10])
        self.assertEqual(pos, {"machine", "learning"})

    def test_two_pointer_union_or(self):
        self.assertEqual(union_postings([1, 4], [2, 4, 5]), [1, 2, 4, 5])
        docs, _ = self._eval("machine OR deep")
        self.assertEqual(docs, [1, 2, 3, 4, 7, 9, 10])

    def test_two_pointer_difference_not(self):
        self.assertEqual(difference_postings([1, 2, 4, 7, 10], [2, 4, 5, 8, 10]), [1, 7])
        docs, pos = self._eval("machine NOT learning")
        self.assertEqual(docs, [1, 7])
        self.assertEqual(pos, {"machine"})

    def test_empty_posting_lists(self):
        self.assertEqual(intersect_postings([1, 2, 3], []), [])
        self.assertEqual(intersect_postings([], [1, 2, 3]), [])
        self.assertEqual(union_postings([], [1, 2]), [1, 2])
        self.assertEqual(difference_postings([], [1, 2]), [])
        self.assertEqual(difference_postings([1, 2], []), [1, 2])
        docs, _ = self._eval("machine AND empty")
        self.assertEqual(docs, [])

    def test_duplicate_terms_and_duplicate_postings(self):
        self.assertEqual(intersect_postings(self.postings["dup"], [2, 4, 6]), [2, 4])
        docs_and, _ = self._eval("machine AND machine")
        self.assertEqual(docs_and, [1, 2, 4, 7, 10])
        docs_or, _ = self._eval("deep OR deep")
        self.assertEqual(docs_or, [3, 4, 9])

    def test_operator_precedence_not_gt_and_gt_or(self):
        # machine AND learning OR artificial intelligence
        # => (machine AND learning) OR (artificial AND intelligence)
        # => [2,4,10] OR [6,9] => [2,4,6,9,10]
        docs, _ = self._eval("machine AND learning OR artificial intelligence")
        self.assertEqual(docs, [2, 4, 6, 9, 10])

        # deep OR NOT learning => [3,4,9] OR [1,3,6,7,9] => [1,3,4,6,7,9]
        docs2, _ = self._eval("deep OR NOT learning")
        self.assertEqual(docs2, [1, 3, 4, 6, 7, 9])

    def test_parentheses(self):
        # (machine OR deep) AND learning => [1,2,3,4,7,9,10] AND [2,4,5,8,10] => [2,4,10]
        docs, _ = self._eval("(machine OR deep) AND learning")
        self.assertEqual(docs, [2, 4, 10])

    def test_quoted_phrase_with_operator_words_not_parsed_as_operator(self):
        docs, pos = self._eval('"machine and learning"')
        self.assertEqual(docs, [2, 4])
        self.assertEqual(pos, {"machine and learning"})

        docs2, _ = self._eval('"machine AND learning" OR deep')
        self.assertEqual(docs2, [2, 3, 4, 9])

    def test_invalid_boolean_expressions(self):
        invalid_queries = [
            "",
            "AND learning",
            "OR learning",
            "machine AND",
            "machine OR",
            "machine NOT",
            "machine AND OR learning",
            "(machine OR deep",
            "machine OR deep)",
            "()",
            '"unclosed phrase',
            '""',
        ]
        for q in invalid_queries:
            with self.subTest(query=q):
                with self.assertRaises(BooleanQueryError):
                    parse_boolean_query(q)


class TestTrie(unittest.TestCase):
    def setUp(self):
        self.trie = Trie()
        self.trie.insert("machine", frequency=500)
        self.trie.insert("machinery", frequency=50)
        self.trie.insert("machine-learning", frequency=200)
        self.trie.insert("macro", frequency=30)
        self.trie.insert("learning", frequency=600)
        self.trie.insert("machine", frequency=500)  # duplicate insert

    def test_insert_and_contains(self):
        self.assertEqual(len(self.trie), 5)
        self.assertTrue(self.trie.contains("machine"))
        self.assertTrue(self.trie.contains("MACHINE"))
        self.assertFalse(self.trie.contains("mach"))

    def test_existing_prefix_and_ordering(self):
        suggestions = self.trie.search_prefix("mach", limit=8)
        self.assertEqual(suggestions, ["machine", "machine-learning", "machinery"])

    def test_case_insensitive_prefix(self):
        self.assertEqual(
            self.trie.search_prefix("MaCh"),
            ["machine", "machine-learning", "machinery"],
        )

    def test_nonexistent_and_empty_prefix(self):
        self.assertEqual(self.trie.search_prefix("xyz"), [])
        self.assertEqual(self.trie.search_prefix(""), [])
        self.assertEqual(self.trie.search_prefix("   "), [])

    def test_suggestion_limit(self):
        for i in range(15):
            self.trie.insert(f"term{i:02d}", frequency=15 - i)
        res = self.trie.search_prefix("term", limit=5)
        self.assertEqual(len(res), 5)
        self.assertEqual(res[0], "term00")


class TestLevenshteinAndBKTree(unittest.TestCase):
    def test_levenshtein_edge_cases(self):
        self.assertEqual(levenshtein_distance("search", "search"), 0)
        self.assertEqual(levenshtein_distance("Search", "search"), 0)
        self.assertEqual(levenshtein_distance("serch", "search"), 1)      # insertion
        self.assertEqual(levenshtein_distance("searchh", "search"), 1)    # deletion
        self.assertEqual(levenshtein_distance("soarch", "search"), 1)     # substitution
        self.assertEqual(levenshtein_distance("", ""), 0)
        self.assertEqual(levenshtein_distance("", "abc"), 3)
        self.assertEqual(levenshtein_distance("abcd", ""), 4)
        self.assertEqual(levenshtein_distance("kitten", "sitting"), 3)

    def test_fuzzy_match_dp_ranking_and_dedup(self):
        vocab = ["search", "search", "research", "church", "mach", "machine"]
        matches = fuzzy_match_dp("serch", vocab, max_distance=2, limit=5)
        words = [m.word for m in matches]
        self.assertEqual(words[0], "search")
        self.assertEqual(len(words), len(set(words)))

    def test_bk_tree_operations(self):
        empty_tree = BKTree()
        self.assertEqual(empty_tree.search("search", max_distance=2), [])

        tree = BKTree()
        vocab = {
            "search": 400,
            "machine": 900,
            "machinery": 80,
            "artificial": 500,
            "learning": 950,
            "leaning": 20,
        }
        tree.insert_many(vocab)
        tree.insert("search", frequency=400)  # duplicate insert
        self.assertEqual(len(tree), len(vocab))

        # Distance 0 exact lookup
        exact = tree.search("machine", max_distance=0)
        self.assertEqual([m.word for m in exact], ["machine"])
        self.assertEqual(tree.search("machne", max_distance=0), [])

        # Typo lookups match brute-force DP
        for typo, expected_top in [
            ("serch", "search"),
            ("machne", "machine"),
            ("artifical", "artificial"),
            ("lerning", "learning"),
        ]:
            bk_res = tree.search(typo, max_distance=2, limit=5)
            dp_res = fuzzy_match_dp(
                typo, vocab.keys(), max_distance=2, limit=5, frequencies=vocab
            )
            self.assertEqual(bk_res, dp_res)
            self.assertEqual(bk_res[0].word, expected_top)


class TestKMPPhraseSearch(unittest.TestCase):
    def test_lps_and_repeated_characters(self):
        self.assertEqual(compute_lps("ababa"), [0, 0, 1, 2, 3])
        self.assertEqual(kmp_search("ababa bababa", "ababa", whole_word=True), [0])
        self.assertEqual(kmp_search("aaaaaa", "aa", whole_word=False), [0, 1, 2, 3, 4])

    def test_phrase_search_positions_and_boundaries(self):
        papers = [
            ("p0", "Machine learning algorithms improve diagnosis."),       # beginning
            ("p1", "We evaluate several machine learning algorithms."),        # end
            ("p2", "Machine, learning!   ALGORITHMS in healthcare."),        # punctuation/case
            ("p3", "Machine algorithms and learning models."),               # non-consecutive
            ("p4", "Submachine learning algorithms are hypothetical."),      # left substring
            ("p5", "Machine learning algorithmic analysis."),                # right substring
            ("p6", ""),                                                      # missing/empty abstract
            ("p7", None),                                                    # None abstract
        ]
        searcher = PhraseSearcher(papers)
        hits = searcher.search_paper_ids("machine learning algorithms")
        self.assertEqual(hits, ["p0", "p1", "p2"])

        # Whole-word check for single token
        self.assertEqual(
            kmp_contains(normalize_phrase_text("deep learning"), "learn", whole_word=True),
            False,
        )
        self.assertEqual(
            kmp_contains(normalize_phrase_text("learn fast"), "learn", whole_word=True),
            True,
        )

    def test_empty_phrase(self):
        searcher = PhraseSearcher([("p0", "Some abstract text.")])
        self.assertEqual(searcher.search_paper_ids(""), [])
        self.assertEqual(searcher.search_paper_ids("!!!"), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
