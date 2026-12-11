from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Callable, Optional, Sequence

from app.config import settings
from app.schemas import AnalysisResultEDL, BRollCue, ClipCandidateEDL, WordTimestamp
from app.services.prosody_extractor import ProsodyExtractor, ProsodyWindow

logger = logging.getLogger(__name__)


class ViralAnalyzer:
    """
    Analisis momen viral multimodal:
    - Menggabungkan teks transkrip dengan metadata prosodi (energi, laju kata, jeda) & skor 3 detik pembuka.
    - Melonggarkan batas kaku 30-60 detik menjadi rentang dinamis berbasis keutuhan payoff (15-90 detik).
    - Menerapkan Word-Boundary Snapping (-0.25s sebelum kata pertama, +0.35s setelah kata terakhir).
    - Mengembalikan multi-kandidat berperingkat beserta Auto-Metadata SEO.
    """

    def __init__(
        self,
        llm_caller: Optional[Callable[[str], str]] = None,
        prosody_extractor: Optional[ProsodyExtractor] = None,
    ):
        self._llm_caller = llm_caller
        self.prosody_extractor = prosody_extractor or ProsodyExtractor()

    def analyze(
        self,
        video_id: str,
        words: Sequence[WordTimestamp],
        duration_seconds: float,
        audio_path: Optional[Path] = None,
        language: str = "id",
        max_candidates: int = 5,
    ) -> AnalysisResultEDL:
        if not words:
            return AnalysisResultEDL(video_id=video_id, language=language, duration_seconds=duration_seconds, candidates=[])

        prosody_windows = self._build_prosody_windows(audio_path, words, duration_seconds)
        raw_proposals = self._propose_clips(words, prosody_windows, max_candidates)

        candidates: list[ClipCandidateEDL] = []
        for rank, prop in enumerate(raw_proposals[:max_candidates], start=1):
            snapped_start, snapped_end, clip_words = self.snap_to_word_boundaries(
                words=words,
                approx_start=float(prop["approx_start"]),
                approx_end=float(prop["approx_end"]),
                max_duration=duration_seconds,
            )
            if not clip_words:
                continue

            open_score = 0.75
            if audio_path is not None:
                pw = self.prosody_extractor.extract_window_prosody(audio_path, clip_words, snapped_start, snapped_end)
                open_score = pw.opening_3s_score

            broll_cues = [
                BRollCue(
                    timestamp_offset=float(b.get("timestamp_offset", 5.0)),
                    duration=float(b.get("duration", 3.0)),
                    queries=list(b.get("queries") or [b.get("search_query", "business office")]),
                    sfx=b.get("sfx", "whoosh.wav"),
                )
                for b in prop.get("broll_cues", [])
            ]

            candidates.append(
                ClipCandidateEDL(
                    clip_index=rank,
                    viral_score=int(min(max(prop.get("viral_score", 80), 0), 100)),
                    opening_3s_score=open_score,
                    viral_reason=str(prop.get("viral_reason", "Segmen hook-retention-payoff dengan energi vokal tinggi.")),
                    hook_sentence=str(prop.get("hook_sentence", " ".join(w.word for w in clip_words[:10]))),
                    start_time=snapped_start,
                    end_time=snapped_end,
                    framing_mode="active_speaker_cut",
                    proofread_words=clip_words,
                    broll_cues=broll_cues,
                    suggested_title=str(prop.get("suggested_title", f"Klip Viral #{rank}")),
                    social_caption=str(prop.get("social_caption", "Setuju atau tidak? Tulis pendapatmu di komentar!")),
                    hashtags=list(prop.get("hashtags", ["#shorts", "#reels", "#edukasi"])),
                )
            )

        candidates.sort(key=lambda c: c.viral_score, reverse=True)
        for i, c in enumerate(candidates, start=1):
            c.clip_index = i

        return AnalysisResultEDL(
            video_id=video_id,
            language=language,
            duration_seconds=duration_seconds,
            candidates=candidates,
        )

    @staticmethod
    def snap_to_word_boundaries(
        words: Sequence[WordTimestamp],
        approx_start: float,
        approx_end: float,
        max_duration: float,
        pad_before: float = settings.word_boundary_pad_before,
        pad_after: float = settings.word_boundary_pad_after,
    ) -> tuple[float, float, list[WordTimestamp]]:
        """
        Mencocokkan batas awal/akhir LLM ke timestamp kata terdekat lalu memberi
        bantalan napas (-0.25s sebelum kata pertama, +0.35s setelah kata terakhir).
        """
        selected = [w for w in words if w.end >= approx_start and w.start <= approx_end]
        if not selected:
            # Ambil kata terdekat bila jendela terlalu sempit
            nearest = min(words, key=lambda w: abs(w.start - approx_start))
            selected = [nearest]

        first_word = selected[0]
        last_word = selected[-1]
        snapped_start = round(max(0.0, first_word.start - pad_before), 3)
        snapped_end = round(min(max_duration if max_duration > 0 else last_word.end + pad_after, last_word.end + pad_after), 3)
        if snapped_end <= snapped_start:
            snapped_end = round(snapped_start + 1.0, 3)

        reindexed = [
            w.model_copy(update={"idx": i})
            for i, w in enumerate(selected)
        ]
        return snapped_start, snapped_end, reindexed

    def _build_prosody_windows(
        self,
        audio_path: Optional[Path],
        words: Sequence[WordTimestamp],
        duration_seconds: float,
        window_size: float = 15.0,
    ) -> list[ProsodyWindow]:
        if audio_path is None or not audio_path.exists():
            return []
        windows: list[ProsodyWindow] = []
        t = 0.0
        total = duration_seconds or (words[-1].end if words else 0.0)
        while t < total:
            w_end = min(t + window_size, total)
            windows.append(self.prosody_extractor.extract_window_prosody(audio_path, words, t, w_end))
            t += window_size
        return windows

    def _propose_clips(
        self,
        words: Sequence[WordTimestamp],
        prosody_windows: Sequence[ProsodyWindow],
        max_candidates: int,
    ) -> list[dict]:
        if self._llm_caller is not None or settings.gemini_api_key:
            try:
                prompt = self._build_multimodal_prompt(words, prosody_windows, max_candidates)
                raw = self._call_llm(prompt)
                cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.DOTALL).strip()
                parsed = json.loads(cleaned)
                if isinstance(parsed, dict) and isinstance(parsed.get("clips"), list):
                    return parsed["clips"]
            except Exception as exc:
                logger.warning("LLM viral analyzer gagal (%s); memakai heuristik cadangan.", exc)

        return self._heuristic_fallback(words, prosody_windows, max_candidates)

    @staticmethod
    def _build_multimodal_prompt(
        words: Sequence[WordTimestamp],
        prosody_windows: Sequence[ProsodyWindow],
        max_candidates: int,
    ) -> str:
        compact_transcript = " ".join(f"[{w.start:.2f}]{w.word}" for w in words)
        prosody_summary = [
            {
                "start": pw.start,
                "end": pw.end,
                "rms": pw.rms_energy,
                "wps": pw.speech_rate_wps,
                "open3s": pw.opening_3s_score,
            }
            for pw in prosody_windows
        ]
        return (
            f"Pilih hingga {max_candidates} kandidat klip vertikal paling viral menggunakan kerangka Hook-Retention-Payoff.\n"
            "Durasi klip fleksibel (15-90 detik) selama payoff utuh dan 3 detik pembuka kuat.\n"
            "Gunakan sinyal prosodi (rms, wps, open3s) bersama teks transkrip.\n"
            "Kembalikan JSON: {\"clips\": [{\"approx_start\": float, \"approx_end\": float, \"viral_score\": int, "
            "\"viral_reason\": str, \"hook_sentence\": str, \"suggested_title\": str, \"social_caption\": str, "
            "\"hashtags\": [str], \"broll_cues\": [{\"timestamp_offset\": float, \"duration\": float, \"queries\": [str]}]}]}.\n"
            f"Prosody: {json.dumps(prosody_summary)}\n"
            f"Transcript: {compact_transcript[:18000]}"
        )

    def _call_llm(self, prompt: str) -> str:
        if self._llm_caller is not None:
            return self._llm_caller(prompt)
        from google import genai  # type: ignore
        client = genai.Client(api_key=settings.gemini_api_key)
        resp = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
        return resp.text or "{}"

    @staticmethod
    def _heuristic_fallback(
        words: Sequence[WordTimestamp],
        prosody_windows: Sequence[ProsodyWindow],
        max_candidates: int,
    ) -> list[dict]:
        total_start = words[0].start
        total_end = words[-1].end
        span = max(total_end - total_start, 1.0)
        target_len = min(45.0, span)
        proposals: list[dict] = []

        if prosody_windows:
            ranked = sorted(prosody_windows, key=lambda p: (p.opening_3s_score + p.rms_energy), reverse=True)
            for idx, pw in enumerate(ranked[:max_candidates]):
                c_start = pw.start
                c_end = min(total_end, c_start + target_len)
                proposals.append(
                    {
                        "approx_start": c_start,
                        "approx_end": c_end,
                        "viral_score": max(65, 92 - idx * 5),
                        "viral_reason": "Dipilih berdasarkan puncak energi vokal & kepadatan bicara 3 detik awal.",
                        "hook_sentence": " ".join(w.word for w in words if c_start <= w.start <= c_start + 8.0),
                        "suggested_title": f"Momen Menarik #{idx + 1}",
                        "social_caption": "Bagaimana menurutmu? Tulis di komentar!",
                        "hashtags": ["#shorts", "#reels", "#podcast"],
                        "broll_cues": [],
                    }
                )
        else:
            step = max(target_len, span / max(max_candidates, 1))
            for idx in range(max_candidates):
                c_start = total_start + idx * step
                if c_start >= total_end - 5.0:
                    break
                c_end = min(total_end, c_start + target_len)
                seg_words = [w.word for w in words if c_start <= w.start <= c_start + 10.0]
                proposals.append(
                    {
                        "approx_start": c_start,
                        "approx_end": c_end,
                        "viral_score": max(65, 92 - idx * 4),
                        "viral_reason": f"Segmen kandidat #{idx + 1} berdasarkan struktur transkrip.",
                        "hook_sentence": " ".join(seg_words[:12]) or "Highlight utama segmen ini.",
                        "suggested_title": f"Highlight #{idx + 1}",
                        "social_caption": "Setuju atau nggak? Komen di bawah!",
                        "hashtags": ["#shorts", "#klip"],
                        "broll_cues": [],
                    }
                )
        return proposals

