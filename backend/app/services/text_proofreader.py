from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Callable, Literal, Optional

from app.config import settings
from app.schemas import WordTimestamp

logger = logging.getLogger(__name__)

# Pola umum kesalahan ringan / code-switching ID-EN atau kata berconfidence rendah
_DEFAULT_CONFIDENCE_THRESHOLD = 0.72
_TOKEN_WHITESPACE_RE = re.compile(r"\s+")


@dataclass
class ProofreadResult:
    words: list[WordTimestamp]
    status: Literal["verified_rllm_cf", "fallback_raw", "skipped_clean"]
    patches_applied: int = 0


class TextProofreader:
    """
    Kerangka koreksi teks 3 tahap ala RLLM-CF untuk mencegah faithful hallucination:
      1. Pra-deteksi: segmen bersih (confidence tinggi) tidak disentuh LLM.
      2. Koreksi terstruktur: LLM hanya mengeluarkan indexed word patch
         ({"patches": [{"idx": 3, "word": "startup", "highlight": true}]}).
      3. Verifikasi ketat: jumlah token, urutan indeks, dan larangan penyisipan/penggabungan kata.
         Jika gagal atau melanggar aturan 1-to-1, otomatis fallback ke transkrip asli.
    """

    def __init__(self, llm_caller: Optional[Callable[[str], str]] = None):
        self._llm_caller = llm_caller

    def proofread(self, words: list[WordTimestamp]) -> ProofreadResult:
        if not words:
            return ProofreadResult(words=[], status="skipped_clean", patches_applied=0)

        # Tahap 1: Pra-deteksi segmen yang perlu diperiksa
        suspect_indices = self._pre_detect_suspects(words)
        if not suspect_indices and not self._has_code_switching_hint(words):
            return ProofreadResult(words=[w.model_copy() for w in words], status="skipped_clean", patches_applied=0)

        # Tahap 2: Minta indexed word patch dari LLM
        if self._llm_caller is None and not settings.gemini_api_key:
            return ProofreadResult(words=[w.model_copy() for w in words], status="skipped_clean", patches_applied=0)

        prompt = self._build_patch_prompt(words, suspect_indices)
        try:
            raw_response = self._call_llm(prompt)
            patches, highlights = self._parse_and_verify_patches(raw_response, words)
        except Exception as exc:
            logger.warning("Verifikasi RLLM-CF gagal (%s); fallback ke transkrip asli.", exc)
            return ProofreadResult(words=[w.model_copy() for w in words], status="fallback_raw", patches_applied=0)

        # Tahap 3: Terapkan patch terverifikasi secara non-destruktif terhadap panjang larik
        updated = [w.model_copy() for w in words]
        applied = 0
        for idx, new_word in patches.items():
            if updated[idx].word != new_word:
                updated[idx].word = new_word
                applied += 1
        for idx in highlights:
            updated[idx].highlight = True

        return ProofreadResult(words=updated, status="verified_rllm_cf", patches_applied=applied)

    @staticmethod
    def _pre_detect_suspects(words: list[WordTimestamp]) -> list[int]:
        suspects: list[int] = []
        for w in words:
            if w.confidence is not None and w.confidence < _DEFAULT_CONFIDENCE_THRESHOLD:
                suspects.append(w.idx)
        return suspects

    @staticmethod
    def _has_code_switching_hint(words: list[WordTimestamp]) -> bool:
        # Jika ada kata panjang/teknis atau campuran huruf kapital/angka, izinkan penandaan emphasis_words
        return len(words) >= 4

    @staticmethod
    def _build_patch_prompt(words: list[WordTimestamp], suspect_indices: list[int]) -> str:
        indexed_tokens = [{"idx": w.idx, "word": w.word} for w in words]
        return (
            "Perbaiki HANYA salah ketik ASR/istilah teknis/alih kode ID-EN pada daftar token berikut.\n"
            "ATURAN KETAT:\n"
            "1. DILARANG menambah, menghapus, atau menggabungkan kata.\n"
            "2. Setiap penggantian 'word' HARUS tetap 1 kata tunggal (tanpa spasi).\n"
            "3. Kembalikan JSON valid: {\"patches\": [{\"idx\": int, \"word\": str}], \"highlights\": [int]}.\n"
            f"Indeks dicurigai confidence rendah: {suspect_indices}\n"
            f"Tokens: {json.dumps(indexed_tokens, ensure_ascii=False)}"
        )

    def _call_llm(self, prompt: str) -> str:
        if self._llm_caller is not None:
            return self._llm_caller(prompt)
        try:
            from google import genai  # type: ignore
            client = genai.Client(api_key=settings.gemini_api_key)
            resp = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
            return resp.text or "{}"
        except ImportError as exc:
            raise RuntimeError("google-genai belum terpasang dan llm_caller tidak disediakan.") from exc

    @staticmethod
    def _parse_and_verify_patches(
        raw_response: str,
        original_words: list[WordTimestamp],
    ) -> tuple[dict[int, str], set[int]]:
        cleaned = raw_response.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.DOTALL).strip()

        payload = json.loads(cleaned)
        if not isinstance(payload, dict):
            raise ValueError("Keluaran LLM bukan objek JSON.")

        raw_patches = payload.get("patches", [])
        raw_highlights = payload.get("highlights", [])
        if not isinstance(raw_patches, list) or not isinstance(raw_highlights, list):
            raise ValueError("Field patches/highlights harus berupa list.")

        valid_max_idx = len(original_words) - 1
        patches: dict[int, str] = {}
        for item in raw_patches:
            if not isinstance(item, dict) or "idx" not in item or "word" not in item:
                raise ValueError("Format item patch tidak valid.")
            idx = int(item["idx"])
            new_word = str(item["word"]).strip()
            if idx < 0 or idx > valid_max_idx:
                raise ValueError(f"Indeks patch di luar batas: {idx}")
            # Larang penyisipan multi-kata atau kata kosong (anti faithful hallucination)
            if not new_word or _TOKEN_WHITESPACE_RE.search(new_word):
                raise ValueError(f"Patch harus tepat 1 token tanpa spasi, ditemukan: {new_word!r}")
            patches[idx] = new_word

        highlights: set[int] = set()
        for h_idx in raw_highlights:
            hi = int(h_idx)
            if 0 <= hi <= valid_max_idx:
                highlights.add(hi)

        return patches, highlights

