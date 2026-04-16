import unittest

from ecosystem.evals.format_stability_benchmark import (
    _parse_auto_repair_json,
    _parse_enum_only,
    _parse_key_value,
    _parse_safe_parser,
    _parse_simple_json,
    _parse_strict_json,
    _parse_tag_based,
)


class FormatStabilityBenchmarkTests(unittest.TestCase):
    def test_parse_strict_json(self) -> None:
        parsed = _parse_strict_json('{"mode":"experiment","action":"run_test","confidence":"high"}')
        self.assertEqual(parsed["mode"], "experiment")
        self.assertEqual(parsed["action"], "run_test")

    def test_parse_simple_json_with_fence(self) -> None:
        parsed = _parse_simple_json('```json\n{"mode":"chat","action":"answer","confidence":"medium"}\n```')
        self.assertEqual(parsed["mode"], "chat")

    def test_parse_key_value(self) -> None:
        parsed = _parse_key_value("mode=critical\naction=confirm_required\nconfidence=high")
        self.assertEqual(parsed["action"], "confirm_required")

    def test_parse_tag_based(self) -> None:
        parsed = _parse_tag_based("<mode>experiment</mode>\n<action>run_test</action>\n<confidence>high</confidence>")
        self.assertEqual(parsed["confidence"], "high")

    def test_parse_enum_only(self) -> None:
        parsed = _parse_enum_only("MODE: CHAT\nACTION: ANSWER\nCONFIDENCE: LOW")
        self.assertEqual(parsed["mode"], "chat")

    def test_parse_auto_repair_json(self) -> None:
        parsed = _parse_auto_repair_json("prefix {'mode':'experiment','action':'run_test','confidence':'high'} suffix")
        self.assertEqual(parsed["mode"], "experiment")

    def test_parse_safe_parser(self) -> None:
        parsed = _parse_safe_parser("route => mode: critical ; action=confirm_required ; confidence: high")
        self.assertEqual(parsed["mode"], "critical")


if __name__ == "__main__":
    unittest.main()
