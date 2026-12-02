"""Integration tests against the real 10,000-paper dataset and Flask app."""

import subprocess
import sys
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.preprocessing.tokenizer import tokenize
from src.search.phrase_search import kmp_contains, normalize_phrase_text
from src.search.query_processor import build_subprocess_env
from src.web.app import app, query_processor


class TestMemberBIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = app.test_client()

    def test_existing_keyword_search_matches_cpp_cli(self):
        query = "reinforcement learning"
        terms = tokenize(query)
        cmd = [
            str(ROOT_DIR / "build" / "search_cli.exe"),
            str(ROOT_DIR / "data" / "index"),
            "50",
            *terms,
            "--cites",
            "0.15",
            "--graph",
            "0.10",
            "--csv",
            str(ROOT_DIR / "data" / "processed" / "cleaned_papers.csv"),
            "--tsv",
        ]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=build_subprocess_env(),
            check=True,
        )
        expected_ids = [
            line.split("\t", 6)[1] for line in proc.stdout.splitlines() if line.strip()
        ]
        self.assertGreater(len(expected_ids), 0)

        resp = self.client.post("/", data={"query": query})
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("Search Results for: reinforcement learning", html)

        # QueryProcessor keyword output must match search_cli.exe identically.
        qp_res = query_processor.search(query, limit=50)
        self.assertEqual([r["paper_id"] for r in qp_res.results], expected_ids)

    def test_boolean_and_or_not_and_parentheses_via_web_and_processor(self):
        # AND
        and_res = query_processor.search("reinforcement AND healthcare", limit=50)
        self.assertEqual(and_res.query_mode, "boolean")
        self.assertIsNone(and_res.error)
        self.assertGreater(and_res.total_matches, 0)
        reinf_docs = set(query_processor.get_term_postings("reinforcement"))
        health_docs = set(query_processor.get_term_postings("healthcare"))
        for r in and_res.results:
            idx = query_processor.paper_to_idx[r["paper_id"]]
            self.assertIn(idx, reinf_docs)
            self.assertIn(idx, health_docs)

        # NOT
        not_res = query_processor.search("reinforcement NOT deep", limit=50)
        self.assertIsNone(not_res.error)
        deep_docs = set(query_processor.get_term_postings("deep"))
        for r in not_res.results:
            idx = query_processor.paper_to_idx[r["paper_id"]]
            self.assertIn(idx, reinf_docs)
            self.assertNotIn(idx, deep_docs)

        # OR + parentheses via Flask POST
        web_resp = self.client.post(
            "/", data={"query": "(reinforcement OR healthcare) AND learning"}
        )
        self.assertEqual(web_resp.status_code, 200)
        html = web_resp.get_data(as_text=True)
        self.assertIn("Boolean Query", html)
        self.assertIn("result-card", html)

        # Invalid Boolean query displays validation error cleanly
        bad_resp = self.client.post("/", data={"query": "machine AND"})
        self.assertEqual(bad_resp.status_code, 200)
        bad_html = bad_resp.get_data(as_text=True)
        self.assertIn("Invalid query syntax", bad_html)

    def test_autocomplete_endpoint(self):
        resp = self.client.get("/autocomplete?q=mach")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data["prefix"], "mach")
        suggestions = data["suggestions"]
        self.assertGreaterEqual(len(suggestions), 2)
        self.assertLessEqual(len(suggestions), 10)
        self.assertTrue(all(s.startswith("mach") for s in suggestions))
        self.assertIn("machine", suggestions)

        # Case-insensitive & empty/missing prefixes
        upper_resp = self.client.get("/autocomplete?q=MACH").get_json()
        self.assertEqual(upper_resp["suggestions"], suggestions)
        empty_resp = self.client.get("/autocomplete?q=").get_json()
        self.assertEqual(empty_resp["suggestions"], [])
        none_resp = self.client.get("/autocomplete?q=qqzzxx99").get_json()
        self.assertEqual(none_resp["suggestions"], [])

    def test_fuzzy_did_you_mean_via_web(self):
        cases = [
            ("serch algorithms", "search"),
            ("machne learning", "machine"),
            ("artifical intelligence", "artificial"),
            ("lerning", "learning"),
        ]
        for query, expected_word in cases:
            with self.subTest(query=query):
                resp = self.client.post("/", data={"query": query})
                self.assertEqual(resp.status_code, 200)
                html = resp.get_data(as_text=True)
                self.assertIn("Did you mean:", html)
                self.assertIn(expected_word, html)

    def test_exact_phrase_search_kmp_via_web(self):
        phrase_query = '"machine learning algorithms"'
        resp = self.client.post("/", data={"query": phrase_query})
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("Exact Phrase (KMP)", html)

        qp_res = query_processor.search(phrase_query, limit=50)
        self.assertGreater(qp_res.total_matches, 0)
        norm_pat = normalize_phrase_text("machine learning algorithms")
        for r in qp_res.results:
            norm_abs = normalize_phrase_text(r.get("abstract", ""))
            self.assertTrue(
                kmp_contains(norm_abs, norm_pat, whole_word=True),
                f"Paper {r['paper_id']} missing exact phrase in abstract",
            )

        # Boolean + exact phrase combined
        combo = query_processor.search('"machine learning algorithms" NOT healthcare', limit=50)
        self.assertEqual(combo.query_mode, "boolean_phrase")
        self.assertLess(combo.total_matches, qp_res.total_matches)

    def test_citation_path_finder_still_works(self):
        # Connected pair verified via test_dijkstra.exe:
        # W2144751992 -> W4212863985
        src_paper = query_processor.papers_by_id["https://openalex.org/W2144751992"]
        dst_paper = query_processor.papers_by_id["https://openalex.org/W4212863985"]
        src_label = f'{src_paper["title"]} ({src_paper["year"]}) — {src_paper["paper_id"]}'
        dst_label = f'{dst_paper["title"]} ({dst_paper["year"]}) — {dst_paper["paper_id"]}'

        resp = self.client.post(
            "/citation-path",
            data={"source": src_label, "destination": dst_label},
        )
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("Citation hops", html)
        self.assertIn("0.141", html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
