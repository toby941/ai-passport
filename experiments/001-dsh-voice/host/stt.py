"""Speech-to-text for the bridge: local faster-whisper, no cloud call.

Audio arrives as raw signed 16-bit little-endian mono PCM at 16 kHz, exactly what
the ES8311 path on the device produces. faster-whisper is imported lazily so the
rest of the bridge (and its tests) run without the model stack installed.
"""

from __future__ import annotations

import numpy as np

SAMPLE_RATE = 16000
MIN_SECONDS = 0.3


class TranscriptionError(Exception):
    """The clip could not be transcribed."""


class Transcriber:
    def __init__(
        self,
        model_size: str = "small",
        language: str = "zh",
        device: str = "cpu",
        compute_type: str = "int8",
    ) -> None:
        self.model_size = model_size
        self.language = language
        self.device = device
        self.compute_type = compute_type
        self._model = None

    def _ensure_model(self):
        if self._model is not None:
            return self._model
        try:
            from faster_whisper import WhisperModel
        except ImportError as error:
            raise TranscriptionError(
                "faster-whisper is not installed; run: pip install -r requirements.txt"
            ) from error
        self._model = WhisperModel(
            self.model_size,
            device=self.device,
            compute_type=self.compute_type,
        )
        return self._model

    def transcribe(self, pcm: bytes) -> str:
        if len(pcm) < 2:
            raise TranscriptionError("empty recording")
        audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        seconds = len(audio) / SAMPLE_RATE
        if seconds < MIN_SECONDS:
            raise TranscriptionError(f"recording too short: {seconds:.2f}s")

        segments, _info = self._ensure_model().transcribe(
            audio,
            language=self.language,
            beam_size=1,
            vad_filter=True,
            condition_on_previous_text=False,
        )
        return "".join(segment.text for segment in segments).strip()


class EchoTranscriber:
    """Deterministic stand-in used by --echo so the plumbing can be tested."""

    def transcribe(self, pcm: bytes) -> str:
        seconds = len(pcm) / 2 / SAMPLE_RATE
        return f"[echo] 收到 {seconds:.1f} 秒语音"
