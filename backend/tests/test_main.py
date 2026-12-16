import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("COHERE_API_KEY", "test-key")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import HTTPException  # noqa: E402

from app.main import FIA_SOURCES, AskRequest, chunk, extract_article_refs, extract_cited_document_ids, merge_candidates, require_admin  # noqa: E402


class ChunkTests(unittest.TestCase):
    def test_short_document_produces_one_passage(self):
        text = " ".join(["word"] * 30)
        self.assertEqual(chunk(text), [text])

    def test_tiny_document_is_filtered_out(self):
        self.assertEqual(chunk("too short"), [])


class CitationTests(unittest.TestCase):
    def test_extracts_current_cohere_citation_shape(self):
        citations = [
            SimpleNamespace(
                sources=[SimpleNamespace(id="12"), SimpleNamespace(id="18")]
            ),
            SimpleNamespace(sources=[SimpleNamespace(id="12")]),
            SimpleNamespace(sources=[]),
        ]
        self.assertEqual(extract_cited_document_ids(citations), {"12", "18"})

    def test_handles_missing_citations(self):
        self.assertEqual(extract_cited_document_ids(None), set())


class AdminTests(unittest.TestCase):
    def test_rejects_missing_or_wrong_token(self):
        os.environ["ADMIN_TOKEN"] = "correct-token"
        with self.assertRaises(HTTPException):
            require_admin(None)
        with self.assertRaises(HTTPException):
            require_admin("wrong-token")

    def test_accepts_correct_token(self):
        os.environ["ADMIN_TOKEN"] = "correct-token"
        self.assertIsNone(require_admin("correct-token"))


class CollectionTests(unittest.TestCase):
    def test_fia_sources_cover_all_six_sections(self):
        self.assertEqual([s["section"] for s in FIA_SOURCES], list("abcdef"))
        for source in FIA_SOURCES:
            self.assertTrue(source["url"].startswith("https://www.fia.com/"))

    def test_ask_request_requires_a_question(self):
        self.assertEqual(AskRequest(question="Why?").question, "Why?")
        with self.assertRaises(Exception):
            AskRequest(question="")



class MergeCandidatesTest(unittest.TestCase):
    def test_unions_by_id_keeping_vector_scores(self):
        vector = [{"id": 1, "score": 0.6}, {"id": 2, "score": 0.5}]
        keyword = [{"id": 2, "score": 0.5}, {"id": 3, "score": 0.2}]
        merged = merge_candidates(vector, keyword)
        self.assertEqual({row["id"] for row in merged}, {1, 2, 3})
        self.assertEqual(len(merged), 3)


class ArticleRefsTest(unittest.TestCase):
    def test_extracts_cited_articles_in_order_without_duplicates(self):
        passages = [
            {"text": "as defined in Article 1.2.2 and Article 3.4"},
            {"text": "see Article 1.2.2 again"},
        ]
        self.assertEqual(extract_article_refs(passages), ["1.2.2", "3.4"])
