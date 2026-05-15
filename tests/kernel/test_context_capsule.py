import unittest
from unittest.mock import AsyncMock, Mock

from ecosystem.kernel.context.context_capsule import (
    build_context_capsule,
    resolve_with_context_capsule,
)
from ecosystem.evaluation_layer.benchmarks import _score_result


class ContextCapsuleTests(unittest.IsolatedAsyncioTestCase):
    def test_build_context_capsule_extracts_target_and_pending_action(self) -> None:
        capsule = build_context_capsule(
            "ok ban lam di",
            context=(
                "USER: hay test crawler moi trong LAB\n"
                "ASSISTANT: Neu dong y minh se chay test crawler trong LAB."
            ),
        )

        self.assertEqual(capsule.last_substantive_user_request, "hay test crawler moi trong LAB")
        self.assertIn("crawler", capsule.pending_action_summary.lower())
        self.assertEqual(capsule.pending_action_mode, "experiment")
        self.assertIn("crawler", capsule.semantic_target.lower())

    async def test_resolve_with_context_capsule_short_circuits_lab_approval(self) -> None:
        client = Mock()
        client.generate = AsyncMock()

        meaning = await resolve_with_context_capsule(
            "ok ban lam di",
            context=(
                "USER: hay test crawler moi trong LAB\n"
                "ASSISTANT: Neu dong y minh se chay test crawler trong LAB."
            ),
            client=client,
        )

        self.assertEqual(meaning.meaning, "approve_previous_action")
        self.assertIn("crawler", meaning.semantic_target.lower())
        self.assertEqual(client.generate.await_count, 0)

    async def test_resolve_with_context_capsule_handles_accented_continue_reply(self) -> None:
        client = Mock()
        client.generate = AsyncMock()

        meaning = await resolve_with_context_capsule(
            "ừ triển khai tiếp phần đó",
            context=(
                "USER: đọc architecture.md và đánh giá điểm mạnh điểm yếu\n"
                "ASSISTANT: Tôi đã tóm tắt xong phần đầu. Bạn muốn tôi tiếp tục không?"
            ),
            client=client,
        )

        self.assertEqual(meaning.meaning, "continue_previous_discussion")
        self.assertIn("architecture", meaning.semantic_target.lower())
        self.assertEqual(client.generate.await_count, 0)

    async def test_resolve_with_context_capsule_handles_accented_decline_reply(self) -> None:
        client = Mock()
        client.generate = AsyncMock()

        meaning = await resolve_with_context_capsule(
            "khỏi nhé",
            context=(
                "USER: bạn sửa orchestrator chính đi\n"
                "ASSISTANT: Yêu cầu này có side effect lên core runtime. Nếu bạn muốn tôi thực hiện, hãy xác nhận rõ hành động cần làm."
            ),
            client=client,
        )

        self.assertEqual(meaning.meaning, "decline_previous_action")
        self.assertIn("orchestrator", meaning.semantic_target.lower())
        self.assertEqual(client.generate.await_count, 0)

    async def test_resolve_with_context_capsule_handles_accented_continue_benchmark_reply(self) -> None:
        client = Mock()
        client.generate = AsyncMock()

        meaning = await resolve_with_context_capsule(
            "đúng rồi, tiếp phần benchmark đó",
            context=(
                "USER: so sánh flow mới với flow hiện tại cho JARVIS\n"
                "ASSISTANT: Tôi đã xong phần baseline. Bạn muốn tôi tiếp tục sang candidate benchmark không?"
            ),
            client=client,
        )

        self.assertEqual(meaning.meaning, "continue_previous_discussion")
        self.assertIn("flow", meaning.semantic_target.lower())
        self.assertEqual(client.generate.await_count, 0)

    async def test_resolve_with_context_capsule_handles_accented_soft_confirm_reply(self) -> None:
        client = Mock()
        client.generate = AsyncMock()

        meaning = await resolve_with_context_capsule(
            "được, làm tiếp đi",
            context=(
                "USER: hãy tìm tin tức mới về AI xem nào\n"
                "ASSISTANT: Tôi đã gom nguồn xong. Bạn có muốn tôi tiếp tục tổng hợp không?"
            ),
            client=client,
        )

        self.assertIn(meaning.meaning, {"provide_short_answer", "continue_previous_discussion"})
        self.assertIn("ai", meaning.semantic_target.lower())
        self.assertEqual(client.generate.await_count, 0)

    async def test_resolve_with_context_capsule_falls_back_to_tagged_format_when_json_parse_fails(self) -> None:
        client = Mock()
        client.generate = AsyncMock(
            side_effect=[
                "not valid json",
                "<meaning>continue_previous_discussion</meaning>\n"
                "<rewritten_message>Continue the previous task or discussion: doc architecture.md va danh gia diem manh diem yeu</rewritten_message>\n"
                "<semantic_target>doc architecture.md va danh gia diem manh diem yeu</semantic_target>\n"
                "<confidence>0.91</confidence>",
            ]
        )
        client.parse_json = Mock(side_effect=ValueError("bad json"))

        meaning = await resolve_with_context_capsule(
            "oke tiep tuc phan nay nhe",
            context=(
                "USER: doc architecture.md va danh gia diem manh diem yeu\n"
                "ASSISTANT: Toi da tom tat xong phan dau. Ban muon toi tiep tuc khong?"
            ),
            client=client,
        )

        self.assertEqual(meaning.meaning, "continue_previous_discussion")
        self.assertIn("architecture.md", meaning.semantic_target)
        self.assertEqual(client.generate.await_count, 2)

    def test_benchmark_score_requires_meaning_and_target(self) -> None:
        case = type(
            "Case",
            (),
            {
                "case_id": "doc_continue",
                "expected_meaning": "continue_previous_discussion",
                "expected_target_substring": "architecture.md",
            },
        )()

        result = _score_result(
            case,
            approach="context_capsule",
            meaning="continue_previous_discussion",
            rewritten_message="Continue the previous task or discussion: doc architecture.md va danh gia diem manh diem yeu",
            semantic_target="doc architecture.md va danh gia diem manh diem yeu",
            confidence=0.9,
        )

        self.assertEqual(result.score, 1.0)


if __name__ == "__main__":
    unittest.main()
