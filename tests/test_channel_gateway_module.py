import json
import shutil
import unittest
import uuid
from pathlib import Path

from ecosystem.channels import ChannelGatewayModule, TelegramChannelManager, ZaloChannelManager
from ecosystem.config import get_settings
from ecosystem.voice import VoicePipelineModule


class _FakeTransport:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def send_message(
        self,
        *,
        chat_id: str,
        text: str,
        reply_to_message_id: int | None = None,
    ) -> dict:
        payload = {
            "chat_id": chat_id,
            "text": text,
            "reply_to_message_id": reply_to_message_id,
        }
        self.calls.append(payload)
        return {"ok": True, "result": {"message_id": 9001, **payload}}


class _FakeZaloTransport:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def send_message(
        self,
        *,
        user_id: str,
        text: str,
    ) -> dict:
        payload = {
            "user_id": user_id,
            "text": text,
        }
        self.calls.append(payload)
        return {"error": 0, "data": {"message_id": "zalo-9001", **payload}}


class _FakeFileTransport:
    def __init__(self, *, content: bytes = b"voice-bytes", remote_path: str = "voice/file_1.ogg") -> None:
        self.content = content
        self.remote_path = remote_path
        self.get_calls: list[str] = []
        self.download_calls: list[dict[str, str]] = []

    def get_file(self, *, file_id: str) -> dict:
        self.get_calls.append(file_id)
        return {
            "file_id": file_id,
            "file_path": self.remote_path,
            "file_size": len(self.content),
        }

    def download_file(self, *, remote_path: str, destination: Path) -> Path:
        self.download_calls.append({"remote_path": remote_path, "destination": str(destination)})
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(self.content)
        return destination


class _FakeSpeechToTextClient:
    def __init__(self, *, transcript: str = "Dat lich hop luc 9h sang mai", failure: str | None = None) -> None:
        self.transcript = transcript
        self.failure = failure
        self.calls: list[dict[str, str | None]] = []

    def configured(self) -> bool:
        return True

    async def transcribe(
        self,
        *,
        audio_path: Path,
        mime_type: str | None = None,
        language: str | None = None,
        prompt: str | None = None,
    ) -> dict:
        self.calls.append({"audio_path": str(audio_path), "mime_type": mime_type})
        if self.failure:
            raise RuntimeError(self.failure)
        return {
            "text": self.transcript,
            "model": "fake-stt",
            "provider": "fake",
            "response_keys": ["text"],
        }


class ChannelGatewayModuleTests(unittest.IsolatedAsyncioTestCase):
    def _workspace_tmp_dir(self) -> Path:
        path = get_settings().tmp_dir / f"channel_gateway_test_{uuid.uuid4().hex}"
        path.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(path, ignore_errors=True))
        return path

    def test_module_manifest_is_valid(self) -> None:
        state_dir = self._workspace_tmp_dir()
        module = ChannelGatewayModule(
            telegram_manager=TelegramChannelManager(
                state_dir=state_dir,
                bot_token="telegram-token",
                webhook_secret="secret",
                transport=_FakeTransport(),
                event_emitter=lambda kind, payload: None,
            )
        )

        manifest = module.module_manifest()

        self.assertEqual(manifest.validate(), [])
        self.assertEqual(manifest.module_name, "channel_gateway")
        self.assertIn("channel_gateway.telegram_webhook", manifest.capability_names())

    def test_runtime_snapshot_wraps_telegram_snapshot(self) -> None:
        state_dir = self._workspace_tmp_dir()
        module = ChannelGatewayModule(
            telegram_manager=TelegramChannelManager(
                state_dir=state_dir,
                bot_token="telegram-token",
                webhook_secret="secret",
                transport=_FakeTransport(),
                event_emitter=lambda kind, payload: None,
            ),
            zalo_manager=ZaloChannelManager(
                state_dir=state_dir,
                access_token="zalo-token",
                webhook_secret="zalo-secret",
                transport=_FakeZaloTransport(),
                event_emitter=lambda kind, payload: None,
            ),
        )

        payload = module.runtime_snapshot()

        self.assertEqual(payload["status"], "ready")
        self.assertTrue(payload["available"])
        self.assertEqual(payload["telegram"]["auth_status"], "configured")
        self.assertEqual(payload["zalo"]["auth_status"], "configured")

    async def test_telegram_manager_processes_text_message_and_sends_reply(self) -> None:
        state_dir = self._workspace_tmp_dir()
        transport = _FakeTransport()
        manager = TelegramChannelManager(
            state_dir=state_dir,
            bot_token="telegram-token",
            webhook_secret="secret",
            allowed_chat_ids={"42"},
            transport=transport,
            event_emitter=lambda kind, payload: None,
        )
        captured: list[tuple[str, str | None]] = []

        async def fake_turn_runner(message: str, *, session_id: str | None = None) -> dict:
            captured.append((message, session_id))
            return {"content": "Da nhan daily brief."}

        payload = await manager.handle_webhook(
            {
                "update_id": 1001,
                "message": {
                    "message_id": 77,
                    "chat": {"id": 42, "type": "private"},
                    "from": {"id": 42},
                    "text": "Cho toi daily brief",
                },
            },
            turn_runner=fake_turn_runner,
        )

        self.assertEqual(payload["status"], "completed")
        self.assertEqual(captured, [("Cho toi daily brief", "telegram:42")])
        self.assertEqual(transport.calls[0]["chat_id"], "42")
        self.assertEqual(transport.calls[0]["text"], "Da nhan daily brief.")
        state = json.loads((state_dir / "telegram_channel_state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["last_result_status"], "completed")
        self.assertEqual(state["last_delivery_status"], "completed")
        delivery_log = json.loads(Path(state["last_delivery_log_path"]).read_text(encoding="utf-8"))
        self.assertEqual(delivery_log["provider"], "telegram")
        self.assertEqual(delivery_log["session_id"], "telegram:42")
        self.assertEqual(delivery_log["channel_target"]["type"], "chat_id")
        self.assertEqual(delivery_log["delivery_status"], "completed")

    async def test_zalo_manager_processes_text_message_and_sends_reply(self) -> None:
        state_dir = self._workspace_tmp_dir()
        transport = _FakeZaloTransport()
        manager = ZaloChannelManager(
            state_dir=state_dir,
            access_token="zalo-token",
            webhook_secret="secret",
            allowed_user_ids={"u-42"},
            transport=transport,
            event_emitter=lambda kind, payload: None,
        )
        captured: list[tuple[str, str | None]] = []

        async def fake_turn_runner(message: str, *, session_id: str | None = None) -> dict:
            captured.append((message, session_id))
            return {"content": "Da nhan lenh office tu Zalo."}

        payload = await manager.handle_webhook(
            {
                "event_name": "user_send_text",
                "sender": {"id": "u-42"},
                "message": {
                    "text": "gửi giúp tôi email cho client@example.com với tiêu đề Follow-up và nội dung Here is the requested update.",
                    "msg_id": "zmsg-1",
                },
            },
            turn_runner=fake_turn_runner,
        )

        self.assertEqual(payload["status"], "completed")
        self.assertEqual(
            captured,
            [("gửi giúp tôi email cho client@example.com với tiêu đề Follow-up và nội dung Here is the requested update.", "zalo:u-42")],
        )
        self.assertEqual(transport.calls[0]["user_id"], "u-42")
        self.assertEqual(transport.calls[0]["text"], "Da nhan lenh office tu Zalo.")
        state = json.loads((state_dir / "zalo_channel_state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["last_result_status"], "completed")
        self.assertEqual(state["last_delivery_status"], "completed")
        delivery_log = json.loads(Path(state["last_delivery_log_path"]).read_text(encoding="utf-8"))
        self.assertEqual(delivery_log["provider"], "zalo")
        self.assertEqual(delivery_log["session_id"], "zalo:u-42")
        self.assertEqual(delivery_log["channel_target"]["type"], "user_id")
        self.assertEqual(delivery_log["delivery_status"], "completed")

    async def test_zalo_manager_blocks_users_outside_allowlist(self) -> None:
        state_dir = self._workspace_tmp_dir()
        transport = _FakeZaloTransport()
        manager = ZaloChannelManager(
            state_dir=state_dir,
            access_token="zalo-token",
            allowed_user_ids={"u-42"},
            transport=transport,
            event_emitter=lambda kind, payload: None,
        )
        called = False

        async def fake_turn_runner(message: str, *, session_id: str | None = None) -> dict:
            nonlocal called
            called = True
            return {"content": "Khong duoc goi."}

        payload = await manager.handle_webhook(
            {
                "sender": {"id": "u-999"},
                "message": {"text": "hello", "msg_id": "zmsg-2"},
            },
            turn_runner=fake_turn_runner,
        )

        self.assertEqual(payload["status"], "blocked")
        self.assertFalse(called)
        self.assertEqual(transport.calls, [])

    async def test_telegram_manager_blocks_chats_outside_allowlist(self) -> None:
        state_dir = self._workspace_tmp_dir()
        transport = _FakeTransport()
        manager = TelegramChannelManager(
            state_dir=state_dir,
            bot_token="telegram-token",
            allowed_chat_ids={"42"},
            transport=transport,
            event_emitter=lambda kind, payload: None,
        )
        called = False

        async def fake_turn_runner(message: str, *, session_id: str | None = None) -> dict:
            nonlocal called
            called = True
            return {"content": "Khong duoc goi."}

        payload = await manager.handle_webhook(
            {
                "update_id": 1002,
                "message": {
                    "message_id": 78,
                    "chat": {"id": 999, "type": "private"},
                    "from": {"id": 999},
                    "text": "hello",
                },
            },
            turn_runner=fake_turn_runner,
        )

        self.assertEqual(payload["status"], "blocked")
        self.assertFalse(called)
        self.assertEqual(transport.calls, [])

    async def test_telegram_manager_marks_voice_updates_as_unsupported_without_voice_pipeline(self) -> None:
        state_dir = self._workspace_tmp_dir()
        transport = _FakeTransport()
        manager = TelegramChannelManager(
            state_dir=state_dir,
            bot_token="telegram-token",
            transport=transport,
            event_emitter=lambda kind, payload: None,
        )
        called = False

        async def fake_turn_runner(message: str, *, session_id: str | None = None) -> dict:
            nonlocal called
            called = True
            return {"content": "Khong duoc goi."}

        payload = await manager.handle_webhook(
            {
                "update_id": 1003,
                "message": {
                    "message_id": 79,
                    "chat": {"id": 42, "type": "private"},
                    "from": {"id": 42},
                    "voice": {"file_id": "voice-file-1"},
                },
            },
            turn_runner=fake_turn_runner,
        )

        self.assertEqual(payload["status"], "unsupported")
        self.assertFalse(called)
        self.assertEqual(transport.calls[0]["chat_id"], "42")
        self.assertIn("voice pipeline chua duoc bat", transport.calls[0]["text"])

    async def test_telegram_manager_processes_voice_message_and_sends_text_reply(self) -> None:
        state_dir = self._workspace_tmp_dir()
        outputs_dir = state_dir / "outputs"
        transport = _FakeTransport()
        file_transport = _FakeFileTransport()
        stt_client = _FakeSpeechToTextClient(transcript="Dat lich hop luc 9h sang mai")
        voice_pipeline = VoicePipelineModule(
            state_dir=state_dir,
            outputs_dir=outputs_dir,
            stt_client=stt_client,
            event_emitter=lambda kind, payload: None,
        )
        manager = TelegramChannelManager(
            state_dir=state_dir,
            bot_token="telegram-token",
            transport=transport,
            file_transport=file_transport,
            voice_pipeline=voice_pipeline,
            event_emitter=lambda kind, payload: None,
        )
        captured: list[tuple[str, str | None]] = []

        async def fake_turn_runner(message: str, *, session_id: str | None = None) -> dict:
            captured.append((message, session_id))
            return {"content": "Da dat lich nhap nho bang text."}

        payload = await manager.handle_webhook(
            {
                "update_id": 1004,
                "message": {
                    "message_id": 80,
                    "chat": {"id": 42, "type": "private"},
                    "from": {"id": 42},
                    "voice": {
                        "file_id": "voice-file-2",
                        "mime_type": "audio/ogg",
                        "duration": 9,
                        "file_size": 3210,
                    },
                },
            },
            turn_runner=fake_turn_runner,
        )

        self.assertEqual(payload["status"], "completed")
        self.assertEqual(captured, [("Dat lich hop luc 9h sang mai", "telegram:42")])
        self.assertEqual(file_transport.get_calls, ["voice-file-2"])
        self.assertEqual(transport.calls[0]["text"], "Da dat lich nhap nho bang text.")
        self.assertEqual(payload["voice_pipeline"]["status"], "completed")
        self.assertTrue(Path(payload["voice_pipeline"]["transcript_record_path"]).exists())
        state = json.loads((state_dir / "telegram_channel_state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["last_voice_status"], "completed")
        self.assertIn("Dat lich hop luc 9h sang mai", state["last_voice_transcript_excerpt"])
        delivery_log = json.loads(Path(state["last_delivery_log_path"]).read_text(encoding="utf-8"))
        self.assertEqual(delivery_log["provider"], "telegram")
        self.assertEqual(delivery_log["message_refs"]["source_message_id"], "80")
        self.assertEqual(delivery_log["metadata"]["source_message_kind"], "voice")

    async def test_telegram_manager_falls_back_to_text_when_voice_transcription_fails(self) -> None:
        state_dir = self._workspace_tmp_dir()
        outputs_dir = state_dir / "outputs"
        transport = _FakeTransport()
        file_transport = _FakeFileTransport()
        voice_pipeline = VoicePipelineModule(
            state_dir=state_dir,
            outputs_dir=outputs_dir,
            stt_client=_FakeSpeechToTextClient(failure="stt provider down"),
            event_emitter=lambda kind, payload: None,
        )
        manager = TelegramChannelManager(
            state_dir=state_dir,
            bot_token="telegram-token",
            transport=transport,
            file_transport=file_transport,
            voice_pipeline=voice_pipeline,
            event_emitter=lambda kind, payload: None,
        )
        called = False

        async def fake_turn_runner(message: str, *, session_id: str | None = None) -> dict:
            nonlocal called
            called = True
            return {"content": "Khong duoc goi."}

        payload = await manager.handle_webhook(
            {
                "update_id": 1005,
                "message": {
                    "message_id": 81,
                    "chat": {"id": 42, "type": "private"},
                    "from": {"id": 42},
                    "voice": {"file_id": "voice-file-3", "mime_type": "audio/ogg"},
                },
            },
            turn_runner=fake_turn_runner,
        )

        self.assertEqual(payload["status"], "fallback_text")
        self.assertFalse(called)
        self.assertEqual(payload["voice_pipeline"]["status"], "failed")
        self.assertIn("Hay thu gui lai bang text", transport.calls[0]["text"])
        state = json.loads((state_dir / "telegram_channel_state.json").read_text(encoding="utf-8"))
        delivery_log = json.loads(Path(state["last_delivery_log_path"]).read_text(encoding="utf-8"))
        self.assertEqual(delivery_log["delivery_status"], "completed")
        self.assertEqual(delivery_log["metadata"]["source_message_kind"], "voice")

    def test_verify_webhook_secret_accepts_matching_or_missing_secret(self) -> None:
        state_dir = self._workspace_tmp_dir()
        manager = TelegramChannelManager(
            state_dir=state_dir,
            bot_token="telegram-token",
            webhook_secret="secret",
            transport=_FakeTransport(),
            event_emitter=lambda kind, payload: None,
        )
        open_manager = TelegramChannelManager(
            state_dir=state_dir,
            bot_token="telegram-token",
            webhook_secret="",
            transport=_FakeTransport(),
            event_emitter=lambda kind, payload: None,
        )

        self.assertTrue(manager.verify_webhook_secret("secret"))
        self.assertFalse(manager.verify_webhook_secret("wrong"))
        self.assertTrue(open_manager.verify_webhook_secret(None))

    def test_zalo_verify_webhook_secret_accepts_matching_or_missing_secret(self) -> None:
        state_dir = self._workspace_tmp_dir()
        manager = ZaloChannelManager(
            state_dir=state_dir,
            access_token="zalo-token",
            webhook_secret="secret",
            transport=_FakeZaloTransport(),
            event_emitter=lambda kind, payload: None,
        )
        open_manager = ZaloChannelManager(
            state_dir=state_dir,
            access_token="zalo-token",
            webhook_secret="",
            transport=_FakeZaloTransport(),
            event_emitter=lambda kind, payload: None,
        )

        self.assertTrue(manager.verify_webhook_secret("secret"))
        self.assertFalse(manager.verify_webhook_secret("wrong"))
        self.assertTrue(open_manager.verify_webhook_secret(None))


if __name__ == "__main__":
    unittest.main()
