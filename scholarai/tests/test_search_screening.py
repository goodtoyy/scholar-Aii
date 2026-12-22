import unittest
from app.services.search_screening import screen, targeted_queries
from app.services.scholarxiv import _deduplicate_papers

H = "Chronic low-grade systemic inflammation contributes to major depressive disorder."

class ScreeningTests(unittest.TestCase):
    def test_direct(self):
        self.assertTrue(screen({"title":"Inflammation and depression", "abstract":"Inflammation was associated with depression severity."}, H)["eligible"])
    def test_unrelated(self):
        self.assertFalse(screen({"title":"Inflammation in kidney disease", "abstract":"Inflammation was associated with renal outcomes."}, H)["eligible"])
    def test_incidental(self):
        self.assertFalse(screen({"title":"Renal biomarkers", "abstract":"Inflammation was measured. Depression was recorded as a baseline characteristic."}, H)["eligible"])
    def test_null(self):
        self.assertTrue(screen({"title":"Inflammation and depression", "abstract":"No significant association between inflammation and depression was found."}, H)["eligible"])
    def test_missing_abstract(self):
        self.assertFalse(screen({"title":"Inflammation and depression"}, H)["eligible"])
    def test_queries(self):
        self.assertGreater(len(targeted_queries(H, {}, 8)), 3)
    def test_dedup(self):
        p = _deduplicate_papers([{"title":"Same paper","source":"A","paper_id":"1"},{"title":"Same paper","source":"B","doi":"10.1/x","abstract":"Full abstract"}])
        self.assertEqual(len(p), 1)
        self.assertEqual(p[0]["abstract"], "Full abstract")
