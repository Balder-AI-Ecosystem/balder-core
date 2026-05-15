import unittest
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

from ecosystem.runtime.kernel_prelude import prepare_turn_preflight, run_self_model_prelude


class KernelPreludeTests(unittest.IsolatedAsyncioTestCase):
    def test_prepare_turn_preflight_builds_context_and_saves_user_turn(self) -> None:
        history = Mock()
        history.list_recent.return_value = [{"role": "assistant", "content": "previous"}]
        history.get_recent.side_effect = ["RAW_CONTEXT", "UPDATED_CONTEXT"]
        history.save = Mock()
        build_turn_note = Mock(return_value={"last_mode": "chat", "open_loop": False})

        result = prepare_turn_preflight(
            message="hello",
            history=history,
            build_turn_note=build_turn_note,
            format_turn_note=lambda note: f"TURN_NOTE[{note['last_mode']}]",
            merge_context=lambda *parts: "\n\n".join(str(part) for part in parts if str(part).strip()),
        )

        self.assertEqual(result["prior_turns"], [{"role": "assistant", "content": "previous"}])
        self.assertEqual(result["turn_note"]["last_mode"], "chat")
        self.assertEqual(result["raw_prior_context"], "RAW_CONTEXT")
        self.assertEqual(result["prior_context"], "RAW_CONTEXT\n\nTURN_NOTE[chat]")
        self.assertEqual(result["recent_context"], "UPDATED_CONTEXT\n\nTURN_NOTE[chat]")
        build_turn_note.assert_called_once_with("hello", [{"role": "assistant", "content": "previous"}])
        history.save.assert_called_once_with("user", "hello")

    def test_prepare_turn_preflight_uses_memory_module_when_provided(self) -> None:
        history = Mock()
        memory_module = Mock()
        memory_module.list_recent_turns.return_value = [{"role": "assistant", "content": "cached"}]
        memory_module.recent_context.side_effect = ["RAW_CONTEXT", "UPDATED_CONTEXT"]
        build_turn_note = Mock(return_value={"last_mode": "chat", "open_loop": False})

        result = prepare_turn_preflight(
            message="hello",
            history=history,
            memory_module=memory_module,
            build_turn_note=build_turn_note,
            format_turn_note=lambda note: f"TURN_NOTE[{note['last_mode']}]",
            merge_context=lambda *parts: "\n\n".join(str(part) for part in parts if str(part).strip()),
        )

        self.assertEqual(result["prior_turns"], [{"role": "assistant", "content": "cached"}])
        self.assertEqual(result["raw_prior_context"], "RAW_CONTEXT")
        self.assertEqual(result["recent_context"], "UPDATED_CONTEXT\n\nTURN_NOTE[chat]")
        memory_module.list_recent_turns.assert_called_once_with(history, limit=6)
        self.assertEqual(memory_module.recent_context.call_count, 2)
        memory_module.save_history_message.assert_called_once_with(history, "user", "hello")
        history.save.assert_not_called()

    async def test_run_self_model_prelude_routes_and_emits_progress(self) -> None:
        self_query = SimpleNamespace(
            activated=True,
            query_type="documentation_query",
            claim_label="verified_from_code",
        )
        self_router = SimpleNamespace(route=lambda message: self_query if message == "doc architecture" else None)
        event_emitter = Mock()

        async def to_thread_runner(func, *args):
            return func(*args)

        result = await run_self_model_prelude(
            message="doc architecture",
            self_router=self_router,
            direct_self_query_response=lambda query: "direct response" if query.activated else None,
            event_emitter=event_emitter,
            to_thread_runner=to_thread_runner,
            trace_factory=lambda *args, **kwargs: nullcontext(),
        )

        self.assertEqual(result["self_query"], self_query)
        self.assertEqual(result["direct_self_response"], "direct response")
        event_emitter.assert_called_once()
        self.assertEqual(event_emitter.call_args.args[0], "progress")
        self.assertEqual(event_emitter.call_args.args[1]["step"], "SELF_MODEL")


if __name__ == "__main__":
    unittest.main()
