import json
import shutil
import unittest
import uuid
from pathlib import Path

from ecosystem.config import get_settings
from ecosystem.domains.voice import VoicePipelineModule


class _FakeSpeechToTextClient:
    def __init__(self, *, transcript: str = "Cho toi ban tom tat hop sang nay") -> None:
        self.transcript = transcript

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
        return {
            "text": self.transcript,
            "model": "fake-stt",
            "provider": "fake",
            "response_keys": ["text"],
        }


class VoicePipelineModuleTests(unittest.IsolatedAsyncioTestCase):
    def _workspace_tmp_dir(self) -> Path:
        path = get_settings().tmp_dir / f"voice_pipeline_test_{uuid.uuid4().hex}"
        path.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(path, ignore_errors=True))
        return path

    def test_module_manifest_is_valid(self) -> None:
        root = self._workspace_tmp_dir()
        module = VoicePipelineModule(
            state_dir=root / "state",
            outputs_dir=root / "outputs",
            stt_client=_FakeSpeechToTextClient(),
            event_emitter=lambda kind, payload: None,
        )

        manifest = module.module_manifest()

        self.assertEqual(manifest.validate(), [])
        self.assertIn("voice_pipeline.speech_to_text", manifest.capability_names())

    async def test_transcribe_audio_writes_audit_record(self) -> None:
        root = self._workspace_tmp_dir()
        audio_path = root / "sample.ogg"
        audio_path.write_bytes(b"fake-voice")
        module = VoicePipelineModule(
            state_dir=root / "state",
            outputs_dir=root / "outputs",
            stt_client=_FakeSpeechToTextClient(),
            event_emitter=lambda kind, payload: None,
        )

        payload = await module.transcribe_audio(
            provider="telegram",
            session_id="telegram:42",
            chat_id="42",
            message_id=81,
            voice_file_id="voice-file-1",
            audio_path=audio_path,
            mime_type="audio/ogg",
            duration_seconds=11,
            file_size_bytes=audio_path.stat().st_size,
        )

        self.assertEqual(payload["status"], "completed")
        self.assertEqual(payload["transcript"], "Cho toi ban tom tat hop sang nay")
        record_path = Path(payload["transcript_record_path"])
        self.assertTrue(record_path.exists())
        record = json.loads(record_path.read_text(encoding="utf-8"))
        self.assertEqual(record["session_id"], "telegram:42")
        state = json.loads((root / "state" / "voice_pipeline_state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["last_status"], "completed")
        self.assertEqual(state["transcription_count"], 1)


if __name__ == "__main__":
    unittest.main()
