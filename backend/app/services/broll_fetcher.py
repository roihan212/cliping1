from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Optional

import httpx

from app.config import settings
from app.schemas import BRollCue

logger = logging.getLogger(__name__)


class BRollFetcher:
    """
    Pengambil B-Roll kontekstual dari Pexels API dengan multi-query expansion
    dan pemeringkatan relevansi sebelum mengunduh aset (graceful fallback bila gagal).
    """

    PEXELS_SEARCH_URL = "https://api.pexels.com/videos/search"

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key if api_key is not None else settings.pexels_api_key

    def resolve_cue(self, cue: BRollCue, script_context: str, download_dir: Optional[Path] = None) -> BRollCue:
        if not cue.enabled or not self.api_key or not cue.queries:
            return cue

        candidates: list[dict] = []
        headers = {"Authorization": self.api_key}

        try:
            with httpx.Client(timeout=10.0) as client:
                for q in cue.queries[:3]:
                    resp = client.get(
                        self.PEXELS_SEARCH_URL,
                        headers=headers,
                        params={"query": q, "per_page": 5, "orientation": "portrait"},
                    )
                    if resp.status_code != 200:
                        continue
                    for video in resp.json().get("videos", []):
                        score = self._score_relevance(video, q, script_context)
                        best_file = self._pick_hd_file(video.get("video_files", []))
                        if best_file:
                            candidates.append({"url": best_file, "score": score})
        except Exception as exc:
            logger.warning("Gagal mengambil B-Roll dari Pexels (%s); melewati cue dengan aman.", exc)
            return cue

        if not candidates:
            return cue

        best = max(candidates, key=lambda c: c["score"])
        updated = cue.model_copy(
            update={
                "selected_asset_url": best["url"],
                "relevance_score": round(best["score"], 3),
            }
        )

        if download_dir is not None:
            local_file = self._download_asset(best["url"], download_dir)
            if local_file is not None:
                updated = updated.model_copy(update={"selected_asset_url": str(local_file)})

        return updated

    @staticmethod
    def _score_relevance(video_meta: dict, query: str, script_context: str) -> float:
        """Skor kecocokan sederhana berbasis overlap kata kunci URL/tags terhadap konteks skrip."""
        context_tokens = set(re.findall(r"[a-zA-Z0-9]+", script_context.lower()))
        query_tokens = set(re.findall(r"[a-zA-Z0-9]+", query.lower()))
        meta_text = f"{video_meta.get('url', '')}".lower()
        meta_tokens = set(re.findall(r"[a-zA-Z0-9]+", meta_text))

        q_overlap = len(query_tokens & meta_tokens) / max(len(query_tokens), 1)
        ctx_overlap = len(context_tokens & meta_tokens) / max(len(context_tokens), 1)
        dur = float(video_meta.get("duration", 0))
        dur_bonus = 0.2 if 3.0 <= dur <= 20.0 else 0.0
        return 0.5 * q_overlap + 0.3 * ctx_overlap + dur_bonus

    @staticmethod
    def _pick_hd_file(video_files: list[dict]) -> Optional[str]:
        hd = [f for f in video_files if f.get("width", 0) >= 720 and f.get("link")]
        if hd:
            hd.sort(key=lambda f: f.get("width", 0))
            return hd[0]["link"]
        for f in video_files:
            if f.get("link"):
                return f["link"]
        return None

    @staticmethod
    def _download_asset(url: str, download_dir: Path) -> Optional[Path]:
        try:
            download_dir.mkdir(parents=True, exist_ok=True)
            target = download_dir / f"broll_{abs(hash(url))}.mp4"
            if target.exists():
                return target
            with httpx.Client(timeout=20.0, follow_redirects=True) as client:
                r = client.get(url)
                r.raise_for_status()
                target.write_bytes(r.content)
            return target
        except Exception as exc:
            logger.warning("Gagal mengunduh file B-Roll %s: %s", url, exc)
            return None

