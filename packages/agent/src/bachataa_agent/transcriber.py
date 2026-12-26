"""Turns speech into text on this computer, with Whisper. Claude does not accept audio."""

import asyncio
import io
import platform
import sys

from faster_whisper import WhisperModel
from loguru import logger

from bachataa_agent.config import AgentConfig


class Transcriber:
    def __init__(self, config: AgentConfig) -> None:
        self._name = config.transcribe_model
        self._device = config.transcribe_device
        if self._device == "auto":
            apple_silicon = sys.platform == "darwin" and platform.machine() == "arm64"
            self._device = "mps" if apple_silicon else "cpu"
        self._model: WhisperModel | None = None
        # Whisper already uses the whole chip: run one transcription at a time.
        self._lock = asyncio.Lock()

    async def transcribe(self, audio: bytes) -> str:
        """Return what is said, in the language spoken, or "" if there is no speech."""
        async with self._lock:
            return await asyncio.to_thread(self._transcribe, audio)

    def _transcribe(self, audio: bytes) -> str:
        if self._model is None:
            logger.info("Loading speech model {}. The first time, it is downloaded.", self._name)
            self._model = WhisperModel(
                self._name,
                device=self._device,
                compute_type="float16" if self._device == "mps" else "int8",
            )
        # The filter drops silence, in which Whisper tends to invent words.
        segments, _ = self._model.transcribe(io.BytesIO(audio), vad_filter=True)
        return " ".join(segment.text.strip() for segment in segments).strip()
