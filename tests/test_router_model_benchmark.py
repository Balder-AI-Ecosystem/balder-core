import unittest

from ecosystem.evals.router_model_benchmark import (
    _leaderboard,
    _normalize,
    _parse_tagged_router_output,
)


class RouterModelBenchmarkTests(unittest.TestCase):
    def test_parse_tagged_router_output_extracts_fields(self) -> None:
        parsed = _parse_tagged_router_output(
            "<action>Debug UI</action>\n<tone>Bất ngờ</tone>\n<router>CODE</router>"
        )
        self.assertEqual(parsed["router"], "CODE")
        self.assertEqual(parsed["action"], "debug ui")
        self.assertEqual(parsed["tone"], "bat ngo")

    def test_normalize_removes_vietnamese_accents(self) -> None:
        self.assertEqual(_normalize("Ừ triển khai tiếp phần đó đi"), "u trien khai tiep phan do di")

    def test_leaderboard_sorts_best_score_first(self) -> None:
        Probe = type("Probe", (), {})
        a = Probe()
        a.model = "m1"
        a.variant_id = "v1"
        a.parse_ok = True
        a.router_ok = True
        a.action_ok = True
        a.tone_ok = False
        a.score = 0.667
        b = Probe()
        b.model = "m2"
        b.variant_id = "v2"
        b.parse_ok = True
        b.router_ok = True
        b.action_ok = True
        b.tone_ok = True
        b.score = 1.0

        leaderboard = _leaderboard([a, b])
        self.assertEqual(leaderboard[0]["model"], "m2")
        self.assertEqual(leaderboard[0]["overall_score"], 1.0)


if __name__ == "__main__":
    unittest.main()
