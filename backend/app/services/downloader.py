from __future__ import annotations

import logging
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, urlparse

from app.config import settings

logger = logging.getLogger(__name__)

_YT_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{11}$")


def get_ffmpeg_exe() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg  # type: ignore
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


@dataclass
class IngestedMedia:
    video_id: str
    video_path: Path
    audio_path: Path
    duration_seconds: float
    title: str = ""
    fallback_transcript: Optional[list[dict]] = None


def extract_youtube_video_id(url: str) -> str:
    """Extract canonical 11-char YouTube video_id from watch, shorts, or youtu.be URLs."""
    parsed = urlparse(str(url))
    host = parsed.netloc.lower()
    if "youtu.be" in host:
        vid = parsed.path.lstrip("/").split("/")[0]
        if _YT_ID_RE.match(vid):
            return vid
    if "youtube.com" in host or "youtube-nocookie.com" in host:
        if parsed.path.startswith("/shorts/") or parsed.path.startswith("/embed/"):
            parts = [p for p in parsed.path.split("/") if p]
            if len(parts) >= 2 and _YT_ID_RE.match(parts[1]):
                return parts[1]
        qs = parse_qs(parsed.query)
        if "v" in qs and _YT_ID_RE.match(qs["v"][0]):
            return qs["v"][0]
    raise ValueError(f"URL YouTube tidak valid atau video_id tidak ditemukan: {url}")


class MediaDownloader:
    """Wrapper yt-dlp dengan rotasi proxy/cookies, ekstraksi audio 16kHz mono, dan fallback transkrip."""

    def __init__(self, work_dir: Optional[Path] = None):
        self.work_dir = Path(work_dir or settings.temp_storage_dir)
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self._proxies = [p.strip() for p in settings.ytdlp_proxy_list.split(",") if p.strip()]
        self._proxy_idx = 0

    def _next_proxy(self) -> Optional[str]:
        if not self._proxies:
            return None
        proxy = self._proxies[self._proxy_idx % len(self._proxies)]
        self._proxy_idx += 1
        return proxy

    def download_audio_only(self, youtube_url: str) -> tuple[str, Path, float]:
        """Fast-path: unduh hanya stream audio (.wav 16kHz mono) tanpa mengunduh video 1080p penuh."""
        video_id = extract_youtube_video_id(youtube_url)
        project_dir = self.work_dir / video_id
        project_dir.mkdir(parents=True, exist_ok=True)
        audio_path = project_dir / f"{video_id}.wav"

        if not audio_path.exists():
            try:
                import yt_dlp
            except ImportError as exc:
                raise RuntimeError("yt-dlp belum terpasang di environment ini.") from exc

            raw_audio = project_dir / f"{video_id}_raw.m4a"
            ydl_opts = {
                "format": "bestaudio[ext=m4a]/bestaudio/best",
                "outtmpl": str(raw_audio),
                "quiet": True,
                "no_warnings": True,
            }
            proxy = self._next_proxy()
            if proxy:
                ydl_opts["proxy"] = proxy
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(youtube_url, download=True)
                duration = float(info.get("duration") or 0.0)
            self._extract_wav_16k_mono(raw_audio, audio_path)
            raw_audio.unlink(missing_ok=True)
            return video_id, audio_path, duration

        return video_id, audio_path, self._probe_duration(audio_path)

    def download_segment(self, youtube_url: str, start_time: float, end_time: float, clip_id: str) -> Path:
        """
        Unduh HANYA segmen klip yang dipilih (mis. 30-60 detik) memakai yt-dlp --download-sections
        agar Stage 2 tidak perlu mengunduh video berdurasi penuh (memangkas waktu hingga 95%).
        """
        video_id = extract_youtube_video_id(youtube_url)
        project_dir = self.work_dir / video_id
        project_dir.mkdir(parents=True, exist_ok=True)
        seg_path = project_dir / f"seg_{clip_id}.mp4"
        if seg_path.exists():
            return seg_path

        try:
            import yt_dlp
        except ImportError as exc:
            raise RuntimeError("yt-dlp belum terpasang di environment ini.") from exc

        ydl_opts = {
            "format": f"bestvideo[height<={settings.max_video_height}][ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
            "outtmpl": str(seg_path),
            "merge_output_format": "mp4",
            "download_ranges": yt_dlp.utils.download_range_func(None, [(max(0.0, start_time), end_time)]),
            "force_keyframes_at_cuts": True,
            "ffmpeg_location": get_ffmpeg_exe(),
            "quiet": True,
            "no_warnings": True,
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([youtube_url])
        return seg_path

    def download_and_extract(self, youtube_url: str) -> IngestedMedia:
        video_id = extract_youtube_video_id(youtube_url)
        project_dir = self.work_dir / video_id
        project_dir.mkdir(parents=True, exist_ok=True)

        video_path = project_dir / f"{video_id}.mp4"
        audio_path = project_dir / f"{video_id}.wav"

        if not video_path.exists():
            self._run_ytdlp(youtube_url, video_path)

        if not audio_path.exists():
            self._extract_wav_16k_mono(video_path, audio_path)

        duration = self._probe_duration(video_path)
        fallback_tx = self.fetch_youtube_transcript_fallback(video_id)

        return IngestedMedia(
            video_id=video_id,
            video_path=video_path,
            audio_path=audio_path,
            duration_seconds=duration,
            fallback_transcript=fallback_tx,
        )

    def _run_ytdlp(self, youtube_url: str, output_path: Path) -> None:
        try:
            import yt_dlp
        except ImportError as exc:
            raise RuntimeError("yt-dlp belum terpasang di environment ini.") from exc

        ydl_opts = {
            "format": f"bestvideo[height<={settings.max_video_height}][ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
            "outtmpl": str(output_path),
            "merge_output_format": "mp4",
            "quiet": True,
            "no_warnings": True,
        }
        proxy = self._next_proxy()
        if proxy:
            ydl_opts["proxy"] = proxy
        if settings.ytdlp_cookies_path and Path(settings.ytdlp_cookies_path).exists():
            ydl_opts["cookiefile"] = settings.ytdlp_cookies_path

        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([youtube_url])

    @staticmethod
    def _extract_wav_16k_mono(video_path: Path, audio_path: Path) -> None:
        cmd = [
            get_ffmpeg_exe(), "-y", "-i", str(video_path),
            "-vn", "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1",
            str(audio_path),
        ]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

    @staticmethod
    def _probe_duration(video_path: Path) -> float:
        cmd = [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(video_path),
        ]
        try:
            res = subprocess.run(cmd, check=True, capture_output=True, text=True)
            return float(res.stdout.strip())
        except Exception:
            return 0.0

    @staticmethod
    def fetch_youtube_transcript_fallback(video_id: str, languages: tuple[str, ...] = ("id", "en")) -> Optional[list[dict]]:
        try:
            from youtube_transcript_api import YouTubeTranscriptApi
            if hasattr(YouTubeTranscriptApi, "get_transcript"):
                return YouTubeTranscriptApi.get_transcript(video_id, languages=list(languages))
            fetched = YouTubeTranscriptApi().fetch(video_id, languages=list(languages))
            return [
                {"start": float(s.start), "duration": float(s.duration), "text": str(s.text)}
                for s in fetched
            ]
        except Exception as exc:
            logger.debug("YouTube Transcript API fallback tidak tersedia untuk %s: %s", video_id, exc)
            return None

