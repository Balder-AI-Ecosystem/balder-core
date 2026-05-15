"""Voice domain implementation."""

from .module import (
    OpenAICompatibleSpeechToTextClient,
    OpenAICompatibleTextToSpeechClient,
    VoicePipelineModule,
)

__all__ = [
    "OpenAICompatibleSpeechToTextClient",
    "OpenAICompatibleTextToSpeechClient",
    "VoicePipelineModule",
]
