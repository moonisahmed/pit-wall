import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("COHERE_API_KEY", "test-key")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import HTTPException  # noqa: E402

from app.main import AskRequest, chunk, collection_of, extract_cited_document_ids, require_admin  # noqa: E402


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
    def test_maps_document_prefixes_to_collections(self):
        self.assertEqual(collection_of("reg_fia2027_section_b_sporting"), "regulations")
        self.assertEqual(collection_of("companion_strategy"), "companion")
        self.assertEqual(collection_of("stewards_collisions"), "stewards")
        self.assertEqual(collection_of("other_doc"), "all")

    def test_ask_request_defaults_to_all_and_validates_collection(self):
        self.assertEqual(AskRequest(question="Why?").collection, "all")
        self.assertEqual(
            AskRequest(question="Why?", collection="stewards").collection, "stewards"
        )
        with self.assertRaises(Exception):
            AskRequest(question="Why?", collection="nope")


if __name__ == "__main__":
    unittest.main()
