import unittest

from ecosystem.domains.action_router.semantic_surface_router import score_surface_semantics


class SemanticSurfaceRouterTests(unittest.TestCase):
    def test_scores_office_for_drive_plus_calendar_language(self) -> None:
        result = score_surface_semantics(
            "toi can tao report tong hop tren drive va sap lich hop cho tuan sau"
        )
        self.assertEqual(result["top_surface"], "office")
        self.assertGreater(result["top_score"], 0.46)
        self.assertGreaterEqual(result["matched_phrase_count"]["office"], 2)

    def test_scores_web_for_social_search_language(self) -> None:
        result = score_surface_semantics(
            "vao facebook tim group abc va doc bai viet moi nhat cho toi"
        )
        self.assertEqual(result["top_surface"], "web")
        self.assertGreater(result["top_score"], 0.46)

    def test_does_not_force_desktop_surface(self) -> None:
        result = score_surface_semantics("mo mot ung dung tren may cua toi")
        self.assertIn(result["top_surface"], {"office", "web", "lab"})
        self.assertLess(result["top_score"], 0.46)


if __name__ == "__main__":
    unittest.main()
