from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from faster_whisper import WhisperModel


def _env(name: str, default: str) -> str:
    return str(os.getenv(name, default)).strip() or default


MODEL_NAME = _env("AUTOBOT_LOCAL_STT_MODEL", "Systran/faster-whisper-small")
DEVICE = _env("AUTOBOT_LOCAL_STT_DEVICE", "auto")
COMPUTE_TYPE = _env("AUTOBOT_LOCAL_STT_COMPUTE_TYPE", "default")

app = FastAPI(title="Autobot Local STT", version="0.1.0")


@lru_cache(maxsize=1)
def get_model() -> WhisperModel:
    return WhisperModel(MODEL_NAME, device=DEVICE, compute_type=COMPUTE_TYPE)


@app.get("/health")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "local_stt",
        "model": MODEL_NAME,
        "device": DEVICE,
        "compute_type": COMPUTE_TYPE,
    }


@app.get("/v1/models")
async def list_models() -> dict[str, list[dict[str, str]]]:
    return {
        "data": [
            {
                "id": MODEL_NAME,
                "object": "model",
                "owned_by": "local",
            }
        ]
    }


@app.post("/v1/audio/transcriptions")
async def transcribe_audio(
    file: UploadFile = File(...),
    model: str = Form(...),
    language: str | None = Form(default=None),
    prompt: str | None = Form(default=None),
) -> dict[str, Any]:
    requested_model = str(model or "").strip()
    if requested_model and requested_model != MODEL_NAME:
        raise HTTPException(status_code=400, detail=f"Unsupported model '{requested_model}'. Expected '{MODEL_NAME}'.")

    suffix = Path(file.filename or "audio.bin").suffix or ".bin"
    with NamedTemporaryFile(delete=False, suffix=suffix) as handle:
        temp_path = Path(handle.name)
        while True:
            chunk = await file.read(1024 * 1024)
            if not chunk:
                break
            handle.write(chunk)

    try:
        transcription_segments, info = get_model().transcribe(
            str(temp_path),
            language=str(language or "").strip() or None,
            initial_prompt=str(prompt or "").strip() or None,
            vad_filter=True,
        )
        text = " ".join(segment.text.strip() for segment in transcription_segments if segment.text.strip()).strip()
        if not text:
            raise HTTPException(status_code=422, detail="Empty transcript.")
        detected_language = str(language or getattr(info, "language", "") or "").strip() or None
        return {
            "text": text,
            "model": MODEL_NAME,
            "language": detected_language,
            "duration": getattr(info, "duration", None),
            "provider": "local_faster_whisper",
        }
    finally:
        temp_path.unlink(missing_ok=True)
