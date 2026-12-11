from __future__ import annotations

import json
import logging
from pathlib import Path

from app.config import settings
from app.database import SessionLocal
from app.models import ClipDraft, Project, UserQuota, VideoCache
from app.schemas import AnalysisResultEDL, ClipCandidateEDL
from app.services.broll_fetcher import BRollFetcher
from app.services.downloader import MediaDownloader
from app.services.shot_detector import ShotBoundaryDetector
from app.services.speaker_tracker import ActiveSpeakerTracker
from app.services.text_proofreader import TextProofreader
from app.services.transcriber import SpeechTranscriber
from app.services.video_editor import VideoEditor
from app.services.viral_analyzer import ViralAnalyzer
from app.services.word_aligner import ForcedWordAligner
from app.worker.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="app.worker.tasks.run_stage1_analysis")
def run_stage1_analysis(
    project_id: str,
    language_hint: str = "id",
    max_clips: int = 5,
    framing_mode: str = "active_speaker_cut",
    fast_mode: bool = True,
    aspect_ratio: str = "9:16",
    burned_in_captions: bool = True,
) -> dict:
    """
    Stage 1 (Fast-Path):
    - Cek VideoCache terlebih dahulu.
    - Jika fast_mode=True dan YouTube Transcript API tersedia, lewati unduhan video penuh & ASR (selesai dalam hitungan detik).
    - Jika transkrip tidak tersedia, unduh audio-only (bukan video 1080p penuh) lalu jalankan Whisper.
    """
    db = SessionLocal()
    try:
        project = db.query(Project).filter(Project.id == project_id).first()
        if not project:
            return {"status": "not_found"}

        project.status = "analyzing"
        project.progress = 15
        project.current_stage = "Memeriksa cache & transkrip cepat"
        db.commit()

        cached = db.query(VideoCache).filter(VideoCache.video_id == project.video_id).first()
        if cached:
            edl = AnalysisResultEDL.model_validate_json(cached.edl_json)
            project.cache_hit = True
            project.progress = 85
            project.current_stage = "Memuat kandidat klip dari cache"
            db.commit()
        else:
            downloader = MediaDownloader(work_dir=settings.temp_storage_dir)
            words = []
            detected_lang = language_hint
            duration_seconds = 0.0
            audio_path = None
            alignment_source = "dtw_fallback"

            fallback_tx = downloader.fetch_youtube_transcript_fallback(
                project.video_id, languages=(language_hint, "id", "en")
            )
            if fast_mode and fallback_tx:
                project.progress = 45
                project.current_stage = "Fast-Path: Memproses transkrip YouTube instan"
                db.commit()
                raw_segments = [
                    {
                        "start": float(s.get("start", 0.0)),
                        "end": float(s.get("start", 0.0)) + float(s.get("duration", 1.0)),
                        "text": str(s.get("text", "")).strip(),
                        "words": [],
                    }
                    for s in fallback_tx
                ]
                words = ForcedWordAligner._fallback_dtw_words(raw_segments)
                duration_seconds = words[-1].end if words else 0.0
            else:
                project.progress = 30
                project.current_stage = "Mengunduh audio-only & menjalankan ASR"
                db.commit()
                _, audio_path, duration_seconds = downloader.download_audio_only(project.youtube_url)
                transcriber = SpeechTranscriber()
                tx = transcriber.transcribe(
                    audio_path,
                    language_hint=language_hint,
                    fallback_segments=fallback_tx,
                )
                words = tx.words
                detected_lang = tx.language
                alignment_source = tx.alignment_source
                if not duration_seconds and words:
                    duration_seconds = words[-1].end

            project.progress = 70
            project.current_stage = "Koreksi teks RLLM-CF & analisis viral multimodal"
            db.commit()

            proofreader = TextProofreader()
            proof = proofreader.proofread(words)

            analyzer = ViralAnalyzer()
            edl = analyzer.analyze(
                video_id=project.video_id,
                words=proof.words,
                duration_seconds=duration_seconds,
                audio_path=audio_path,
                language=detected_lang,
                max_candidates=max_clips,
            )

            for cand in edl.candidates:
                cand.framing_mode = framing_mode  # type: ignore[assignment]
                cand.aspect_ratio = aspect_ratio  # type: ignore[assignment]
                cand.burned_in_captions = burned_in_captions
                cand.alignment_source = alignment_source  # type: ignore[assignment]
                cand.proofread_status = proof.status

            db.add(
                VideoCache(
                    video_id=project.video_id,
                    language=edl.language,
                    duration_seconds=edl.duration_seconds,
                    edl_json=edl.model_dump_json(),
                )
            )
            quota = db.query(UserQuota).filter(UserQuota.user_id == project.user_id).first()
            if quota:
                quota.used_minutes = round(quota.used_minutes + (duration_seconds / 60.0), 2)
            db.commit()

        # Simpan seluruh kandidat ke ClipDraft
        saved_clips: list[tuple[ClipDraft, ClipCandidateEDL]] = []
        for idx, cand in enumerate(edl.candidates):
            cand.aspect_ratio = aspect_ratio  # type: ignore[assignment]
            cand.burned_in_captions = burned_in_captions
            cand.framing_mode = framing_mode  # type: ignore[assignment]
            row = ClipDraft(
                project_id=project.id,
                clip_index=cand.clip_index,
                is_selected=(idx == 0),
                status="draft_ready",
                edl_json=cand.model_dump_json(),
            )
            db.add(row)
            saved_clips.append((row, cand))
        db.commit()

        # Auto-render fast low-res preview .mp4 untuk klip #1 agar langsung berbentuk video di galeri
        if saved_clips:
            project.progress = 85
            project.current_stage = "Merender pratinjau video cepat (540x960)"
            db.commit()
            try:
                top_row, top_cand = saved_clips[0]
                db.refresh(top_row)
                work_dir = Path(settings.temp_storage_dir) / project.video_id
                dl = MediaDownloader(work_dir=settings.temp_storage_dir)
                seg_video = dl.download_segment(project.youtube_url, top_cand.start_time, top_cand.end_time, top_row.id)
                shifted_words = [
                    w.model_copy(
                        update={
                            "start": max(0.0, w.start - top_cand.start_time),
                            "end": max(0.05, w.end - top_cand.start_time),
                        }
                    )
                    for w in top_cand.proofread_words
                ]
                shifted_cand = top_cand.model_copy(
                    update={
                        "start_time": 0.0,
                        "end_time": max(top_cand.end_time - top_cand.start_time, 1.0),
                        "proofread_words": shifted_words,
                    }
                )
                draft_mp4 = work_dir / f"draft_{top_row.id}.mp4"
                VideoEditor().render_clip(
                    seg_video,
                    draft_mp4,
                    shifted_cand,
                    [],
                    work_dir=work_dir,
                    low_res_draft=True,
                    fast_mode=True,
                )
                top_row.draft_video_key = str(draft_mp4)
                top_row.file_size_mb = round(draft_mp4.stat().st_size / (1024 * 1024), 2) if draft_mp4.exists() else 0.0
                db.commit()
            except Exception as preview_exc:
                logger.warning("Pratinjau otomatis dilewati (%s); user tetap bisa klik Render Final HD.", preview_exc)

        project.status = "draft_ready"
        project.progress = 100
        project.current_stage = "Draf kandidat klip & pratinjau video siap"
        db.commit()
        return {"status": "draft_ready", "candidates": len(edl.candidates)}
    except Exception as exc:
        logger.exception("Stage 1 gagal untuk proyek %s", project_id)
        project = db.query(Project).filter(Project.id == project_id).first()
        if project:
            project.status = "failed"
            project.error_message = str(exc)
            project.current_stage = "Gagal pada tahap analisis"
            db.commit()
        return {"status": "failed", "error": str(exc)}
    finally:
        db.close()


@celery_app.task(name="app.worker.tasks.run_stage2_final_render")
def run_stage2_final_render(clip_id: str) -> dict:
    """Stage 2: Final HD Assembly 1080x1920 dengan CUDA zero-copy & loudnorm two-pass."""
    db = SessionLocal()
    try:
        clip = db.query(ClipDraft).filter(ClipDraft.id == clip_id).first()
        if not clip:
            return {"status": "not_found"}
        project = db.query(Project).filter(Project.id == clip.project_id).first()
        if not project:
            return {"status": "project_not_found"}

        clip.status = "rendering"
        project.status = "rendering"
        project.current_stage = f"Merender HD klip #{clip.clip_index}"
        db.commit()

        cand = ClipCandidateEDL.model_validate_json(clip.edl_json)
        work_dir = Path(settings.temp_storage_dir) / project.video_id
        downloader = MediaDownloader(work_dir=settings.temp_storage_dir)
        # Segment-only download: hanya mengunduh potongan 30-60 detik, bukan video penuh!
        source_video = downloader.download_segment(project.youtube_url, cand.start_time, cand.end_time, clip.id)
        source_audio = work_dir / f"{project.video_id}.wav"

        broll = BRollFetcher()
        cand.broll_cues = [
            broll.resolve_cue(cue, cand.hook_sentence, download_dir=work_dir / "broll")
            for cue in cand.broll_cues
        ]

        # Shift word timestamps relatif terhadap segmen yang sudah dipotong
        shifted_cand = cand.model_copy(
            update={
                "start_time": 0.0,
                "end_time": max(cand.end_time - cand.start_time, 1.0),
            }
        )
        shot_cuts = ShotBoundaryDetector().detect_cuts_from_video(source_video)
        tracker = ActiveSpeakerTracker()
        keyframes = tracker.analyze_video_clip(
            source_video, source_audio, 0.0, shifted_cand.end_time, shot_cuts=shot_cuts
        )

        out_mp4 = work_dir / f"final_{clip.id}.mp4"
        editor = VideoEditor()
        editor.render_clip(
            source_video,
            out_mp4,
            shifted_cand,
            keyframes,
            work_dir=work_dir,
            low_res_draft=False,
            fast_mode=True,
        )

        clip.final_video_key = str(out_mp4)
        clip.file_size_mb = round(out_mp4.stat().st_size / (1024 * 1024), 2) if out_mp4.exists() else 0.0
        clip.status = "completed"
        project.status = "completed"
        project.current_stage = "Render HD selesai"
        db.commit()
        return {"status": "completed", "clip_id": clip.id}
    except Exception as exc:
        logger.exception("Stage 2 gagal untuk klip %s", clip_id)
        clip = db.query(ClipDraft).filter(ClipDraft.id == clip_id).first()
        if clip:
            clip.status = "failed"
            db.commit()
        return {"status": "failed", "error": str(exc)}
    finally:
        db.close()

