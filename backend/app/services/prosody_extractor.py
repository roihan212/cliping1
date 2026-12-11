from __future__ import annotations

import logging
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import numpy as np

from app.schemas import WordTimestamp

logger = logging.getLogger(__name__)


@dataclass
class ProsodyWindow:
    start: float
    end: float
    rms_energy: float
    peak_energy: float
    speech_rate_wps: float
    pause_ratio: float
    opening_3s_score: float


class ProsodyExtractor:
    """
    Ekstraksi fitur prosodi (energi RMS, puncak energi, laju bicara kata/detik, rasio jeda)
    untuk memperkaya peringkat momen viral multimodal dan skor dinamika 3 detik pembuka (VVSA).
    """

    def extract_window_prosody(
        self,
        audio_path: Path,
        words: Sequence[WordTimestamp],
        start: float,
        end: float,
    ) -> ProsodyWindow:
        duration = max(end - start, 0.1)
        window_words = [w for w in words if w.end >= start and w.start <= end]
        speech_rate = len(window_words) / duration

        voiced_dur = sum(max(0.0, min(w.end, end) - max(w.start, start)) for w in window_words)
        pause_ratio = max(0.0, min(1.0, 1.0 - (voiced_dur / duration)))

        rms_energy, peak_energy, opening_rms = self._read_wav_energy(audio_path, start, end)
        # Skor pembuka 3 detik menggabungkan energi awal dan kepadatan kata 3 detik pertama
        first_3s_words = [w for w in window_words if w.start <= start + 3.0]
        opening_wps = len(first_3s_words) / min(3.0, duration)
        opening_score = min(1.0, round(0.5 * min(opening_rms * 4.0, 1.0) + 0.5 * min(opening_wps / 3.5, 1.0), 3))

        return ProsodyWindow(
            start=round(start, 3),
            end=round(end, 3),
            rms_energy=round(rms_energy, 4),
            peak_energy=round(peak_energy, 4),
            speech_rate_wps=round(speech_rate, 3),
            pause_ratio=round(pause_ratio, 3),
            opening_3s_score=opening_score,
        )

    @staticmethod
    def _read_wav_energy(audio_path: Path, start: float, end: float) -> tuple[float, float, float]:
        if not audio_path.exists():
            return 0.0, 0.0, 0.0
        try:
            with wave.open(str(audio_path), "rb") as wf:
                sr = wf.getframerate()
                n_channels = wf.getnchannels()
                total_frames = wf.getnframes()
                start_frame = max(0, min(int(start * sr), total_frames))
                end_frame = max(start_frame, min(int(end * sr), total_frames))
                wf.setpos(start_frame)
                raw = wf.readframes(end_frame - start_frame)
            if not raw:
                return 0.0, 0.0, 0.0
            samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
            if n_channels > 1:
                samples = samples.reshape(-1, n_channels).mean(axis=1)
            rms = float(np.sqrt(np.mean(samples ** 2)))
            peak = float(np.max(np.abs(samples)))
            opening_len = min(len(samples), int(3.0 * sr))
            opening_rms = float(np.sqrt(np.mean(samples[:opening_len] ** 2))) if opening_len > 0 else rms
            return rms, peak, opening_rms
        except Exception as exc:
            logger.debug("Gagal membaca energi WAV %s: %s", audio_path, exc)
            return 0.0, 0.0, 0.0

