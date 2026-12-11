from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Optional

from app.schemas import WordTimestamp

logger = logging.getLogger(__name__)

# Token yang hanya berisi angka, mata uang, atau simbol sering tidak ada di kamus karakter wav2vec2.
_UNALIGNABLE_TOKEN_RE = re.compile(r"^[\d\W_]+$")


def is_phoneme_alignable(token: str) -> bool:
    """Return True if token contains alphabetic characters suitable for wav2vec2 phoneme alignment."""
    cleaned = token.strip()
    if not cleaned:
        return False
    return not bool(_UNALIGNABLE_TOKEN_RE.match(cleaned))


class ForcedWordAligner:
    """
    Penyelarasan batas kata tingkat fonem ala WhisperX (wav2vec2) dengan fallback aman ke
    timestamp DTW faster-whisper untuk angka, simbol, atau bahasa yang tidak terpetakan.
    """

    def __init__(self, device: str = "cpu"):
        self.device = device
        self._whisperx = None
        try:
            import whisperx  # type: ignore
            self._whisperx = whisperx
        except ImportError:
            logger.info("whisperx tidak terpasang; menggunakan mode fallback DTW yang aman.")

    def align_segments(
        self,
        segments: list[dict],
        audio_path: Optional[Path] = None,
        language_code: str = "id",
    ) -> tuple[list[WordTimestamp], str]:
        """
        Align raw ASR segments into indexed WordTimestamp list.
        Returns (words, alignment_source_summary).
        """
        if self._whisperx is not None and audio_path is not None and Path(audio_path).exists():
            try:
                return self._align_with_whisperx(segments, audio_path, language_code)
            except Exception as exc:
                logger.warning("wav2vec2 forced alignment gagal (%s); fallback ke DTW.", exc)

        return self._fallback_dtw_words(segments), "dtw_fallback"

    def _align_with_whisperx(
        self,
        segments: list[dict],
        audio_path: Path,
        language_code: str,
    ) -> tuple[list[WordTimestamp], str]:
        audio = self._whisperx.load_audio(str(audio_path))
        align_model, metadata = self._whisperx.load_align_model(
            language_code=language_code,
            device=self.device,
        )
        aligned = self._whisperx.align(
            segments,
            align_model,
            metadata,
            audio,
            self.device,
            return_char_alignments=False,
        )
        raw_dtw_lookup = self._build_dtw_lookup(segments)
        words_out: list[WordTimestamp] = []
        used_forced = False
        used_fallback = False
        idx = 0

        for seg in aligned.get("segments", []):
            for w in seg.get("words", []):
                text = str(w.get("word", "")).strip()
                if not text:
                    continue
                start = w.get("start")
                end = w.get("end")
                score = w.get("score")

                if start is not None and end is not None and is_phoneme_alignable(text):
                    source = "wav2vec2_forced"
                    used_forced = True
                else:
                    fb_start, fb_end = raw_dtw_lookup.get(idx, (0.0, 0.25))
                    start = start if start is not None else fb_start
                    end = end if end is not None else max(fb_end, start + 0.15)
                    source = "dtw_fallback"
                    used_fallback = True

                words_out.append(
                    WordTimestamp(
                        idx=idx,
                        word=text,
                        start=round(float(start), 3),
                        end=round(max(float(end), float(start) + 0.01), 3),
                        confidence=float(score) if score is not None else None,
                        alignment_source=source,
                    )
                )
                idx += 1

        summary = "mixed" if (used_forced and used_fallback) else ("wav2vec2_forced" if used_forced else "dtw_fallback")
        return words_out, summary

    @staticmethod
    def _build_dtw_lookup(segments: list[dict]) -> dict[int, tuple[float, float]]:
        lookup: dict[int, tuple[float, float]] = {}
        idx = 0
        for seg in segments:
            seg_words = seg.get("words") or []
            if seg_words:
                for w in seg_words:
                    lookup[idx] = (float(w.get("start", 0.0)), float(w.get("end", 0.25)))
                    idx += 1
            else:
                tokens = str(seg.get("text", "")).split()
                if not tokens:
                    continue
                s0 = float(seg.get("start", 0.0))
                s1 = float(seg.get("end", s0 + 0.5))
                step = max((s1 - s0) / len(tokens), 0.05)
                for i, _ in enumerate(tokens):
                    lookup[idx] = (s0 + i * step, s0 + (i + 1) * step)
                    idx += 1
        return lookup

    @classmethod
    def _fallback_dtw_words(cls, segments: list[dict]) -> list[WordTimestamp]:
        """Convert Whisper DTW word_timestamps (or segment-level split) into indexed WordTimestamp list."""
        words_out: list[WordTimestamp] = []
        idx = 0
        for seg in segments:
            seg_words = seg.get("words") or []
            if seg_words:
                for w in seg_words:
                    text = str(w.get("word", "")).strip()
                    if not text:
                        continue
                    start = float(w.get("start", 0.0))
                    end = max(float(w.get("end", start + 0.1)), start + 0.01)
                    words_out.append(
                        WordTimestamp(
                            idx=idx,
                            word=text,
                            start=round(start, 3),
                            end=round(end, 3),
                            confidence=float(w["probability"]) if "probability" in w else None,
                            alignment_source="dtw_fallback",
                        )
                    )
                    idx += 1
            else:
                tokens = str(seg.get("text", "")).split()
                if not tokens:
                    continue
                s0 = float(seg.get("start", 0.0))
                s1 = max(float(seg.get("end", s0 + 0.5)), s0 + 0.05 * len(tokens))
                step = (s1 - s0) / len(tokens)
                for i, tok in enumerate(tokens):
                    words_out.append(
                        WordTimestamp(
                            idx=idx,
                            word=tok,
                            start=round(s0 + i * step, 3),
                            end=round(s0 + (i + 1) * step, 3),
                            alignment_source="dtw_fallback",
                        )
                    )
                    idx += 1
        return words_out

