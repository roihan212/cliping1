from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from app.config import settings
from app.schemas import WordTimestamp
from app.services.word_aligner import ForcedWordAligner

logger = logging.getLogger(__name__)


@dataclass
class TranscriptionResult:
    language: str
    segments: list[dict]
    words: list[WordTimestamp]
    alignment_source: str


class SpeechTranscriber:
    """
    Wrapper faster-whisper dengan VAD filtering untuk menekan halusinasi jeda,
    dilanjutkan forced phoneme alignment (wav2vec2) lewat ForcedWordAligner.
    """

    def __init__(self, device: str = "auto", aligner: Optional[ForcedWordAligner] = None):
        self.device = self._resolve_device(device)
        self.aligner = aligner or ForcedWordAligner(device=self.device)
        self._model = None

    @staticmethod
    def _resolve_device(device: str) -> str:
        if device != "auto":
            return device
        try:
            import torch  # type: ignore
            return "cuda" if torch.cuda.is_available() else "cpu"
        except ImportError:
            return "cpu"

    def _load_model(self):
        if self._model is not None:
            return self._model
        try:
            from faster_whisper import WhisperModel  # type: ignore
        except ImportError as exc:
            raise RuntimeError("faster-whisper belum terpasang di environment ini.") from exc

        compute_type = settings.whisper_compute_type if self.device == "cuda" else "int8"
        self._model = WhisperModel(
            settings.whisper_model_size,
            device=self.device,
            compute_type=compute_type,
        )
        return self._model

    def transcribe(
        self,
        audio_path: Path,
        language_hint: Optional[str] = "id",
        fallback_segments: Optional[list[dict]] = None,
    ) -> TranscriptionResult:
        """Transcribe audio with VAD + word timestamps, then run wav2vec2 forced alignment."""
        raw_segments: list[dict] = []
        detected_lang = language_hint or "id"

        try:
            model = self._load_model()
            segments_iter, info = model.transcribe(
                str(audio_path),
                language=language_hint,
                beam_size=5,
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 500},
                word_timestamps=True,
            )
            detected_lang = getattr(info, "language", detected_lang) or detected_lang
            for seg in segments_iter:
                raw_segments.append(
                    {
                        "start": float(seg.start),
                        "end": float(seg.end),
                        "text": seg.text.strip(),
                        "words": [
                            {
                                "word": w.word.strip(),
                                "start": float(w.start),
                                "end": float(w.end),
                                "probability": float(getattr(w, "probability", 1.0)),
                            }
                            for w in (seg.words or [])
                        ],
                    }
                )
        except Exception as exc:
            if fallback_segments:
                logger.warning("faster-whisper gagal (%s); menggunakan fallback transcript API.", exc)
                raw_segments = [
                    {
                        "start": float(s.get("start", 0.0)),
                        "end": float(s.get("start", 0.0)) + float(s.get("duration", 1.0)),
                        "text": str(s.get("text", "")).strip(),
                        "words": [],
                    }
                    for s in fallback_segments
                ]
            else:
                raise

        if settings.enable_forced_alignment:
            words, alignment_source = self.aligner.align_segments(
                raw_segments,
                audio_path=audio_path,
                language_code=detected_lang,
            )
        else:
            words = self.aligner._fallback_dtw_words(raw_segments)
            alignment_source = "dtw_fallback"

        return TranscriptionResult(
            language=detected_lang,
            segments=raw_segments,
            words=words,
            alignment_source=alignment_source,
        )

