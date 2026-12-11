from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.config import settings
from app.services.broll_fetcher import BRollFetcher
from app.services.downloader import MediaDownloader
from app.services.shot_detector import ShotBoundaryDetector
from app.services.speaker_tracker import ActiveSpeakerTracker
from app.services.text_proofreader import TextProofreader
from app.services.transcriber import SpeechTranscriber
from app.services.video_editor import VideoEditor
from app.services.viral_analyzer import ViralAnalyzer


def run_cli(youtube_url: str, output_dir: Path, render_top_n: int = 1) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    downloader = MediaDownloader(work_dir=settings.temp_storage_dir)
    media = downloader.download_and_extract(youtube_url)

    transcriber = SpeechTranscriber()
    tx = transcriber.transcribe(media.audio_path, fallback_segments=media.fallback_transcript)

    proofreader = TextProofreader()
    proof = proofreader.proofread(tx.words)

    analyzer = ViralAnalyzer()
    edl = analyzer.analyze(
        video_id=media.video_id,
        words=proof.words,
        duration_seconds=media.duration_seconds,
        audio_path=media.audio_path,
        language=tx.language,
    )

    shot_detector = ShotBoundaryDetector()
    shot_cuts = shot_detector.detect_cuts_from_video(media.video_path)
    tracker = ActiveSpeakerTracker()
    broll = BRollFetcher()
    editor = VideoEditor()

    for cand in edl.candidates[:render_top_n]:
        cand.shot_cuts = [c for c in shot_cuts if cand.start_time <= c <= cand.end_time]
        cand.alignment_source = tx.alignment_source  # type: ignore[assignment]
        cand.proofread_status = proof.status
        cand.broll_cues = [
            broll.resolve_cue(cue, cand.hook_sentence, download_dir=output_dir / "broll")
            for cue in cand.broll_cues
        ]
        keyframes = tracker.analyze_video_clip(
            media.video_path, media.audio_path, cand.start_time, cand.end_time, shot_cuts=cand.shot_cuts
        )
        out_mp4 = output_dir / f"{media.video_id}_clip_{cand.clip_index}.mp4"
        editor.render_clip(media.video_path, out_mp4, cand, keyframes, work_dir=output_dir)

    edl_path = output_dir / f"{media.video_id}_edl.json"
    edl_path.write_text(edl.model_dump_json(indent=2), encoding="utf-8")
    print(json.dumps({"video_id": media.video_id, "edl_path": str(edl_path), "candidates": len(edl.candidates)}))


def main() -> None:
    parser = argparse.ArgumentParser(description="Auto-Clipper CLI (Fase 1-3 Core Engine)")
    parser.add_argument("youtube_url", help="URL video YouTube")
    parser.add_argument("--out", default="./outputs", help="Direktori output")
    parser.add_argument("--top", type=int, default=1, help="Jumlah klip teratas yang dirender")
    args = parser.parse_args()
    run_cli(args.youtube_url, Path(args.out), render_top_n=args.top)


if __name__ == "__main__":
    main()

