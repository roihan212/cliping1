from __future__ import annotations

import logging
import socket
from typing import List
from urllib.parse import urlparse

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import ClipDraft, Project, UserQuota, VideoCache
from app.schemas import (
    ClipCandidateEDL,
    ClipDraftResponse,
    ClipDraftUpdateRequest,
    ProjectCreateRequest,
    ProjectStatusResponse,
    QuotaResponse,
)
from app.services.downloader import extract_youtube_video_id

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1", tags=["projects"])


def _is_broker_available() -> bool:
    """Fast 150ms TCP check so local dev without Redis never blocks on Celery retries."""
    try:
        parsed = urlparse(settings.redis_url)
        host = parsed.hostname or "localhost"
        port = parsed.port or 6379
        with socket.create_connection((host, port), timeout=0.15):
            return True
    except OSError:
        return False


def _get_or_create_quota(db: Session, user_id: str) -> UserQuota:
    quota = db.query(UserQuota).filter(UserQuota.user_id == user_id).first()
    if not quota:
        quota = UserQuota(user_id=user_id, total_minutes=settings.default_quota_minutes, used_minutes=0.0)
        db.add(quota)
        db.commit()
        db.refresh(quota)
    return quota


@router.get("/quota/{user_id}", response_model=QuotaResponse)
def get_user_quota(user_id: str, db: Session = Depends(get_db)):
    quota = _get_or_create_quota(db, user_id)
    remaining = max(0.0, round(quota.total_minutes - quota.used_minutes, 2))
    return QuotaResponse(
        user_id=quota.user_id,
        total_minutes=quota.total_minutes,
        used_minutes=quota.used_minutes,
        remaining_minutes=remaining,
    )


@router.post("/projects", response_model=ProjectStatusResponse, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreateRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    try:
        video_id = extract_youtube_video_id(str(payload.youtube_url))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    quota = _get_or_create_quota(db, payload.user_id)
    if quota.used_minutes >= quota.total_minutes:
        raise HTTPException(status_code=429, detail="Kuota menit video Anda telah habis.")

    cached = db.query(VideoCache).filter(VideoCache.video_id == video_id).first() is not None

    project = Project(
        user_id=payload.user_id,
        youtube_url=str(payload.youtube_url),
        video_id=video_id,
        status="queued",
        progress=0,
        current_stage="Menunggu antrean Stage 1",
        cache_hit=cached,
    )
    db.add(project)
    db.commit()
    db.refresh(project)

    from app.worker.tasks import run_stage1_analysis
    if _is_broker_available():
        run_stage1_analysis.delay(
            project.id,
            payload.language_hint or "id",
            payload.max_clips,
            payload.framing_mode,
            payload.fast_mode,
            payload.aspect_ratio,
            payload.burned_in_captions,
        )
    else:
        logger.info("Redis tidak aktif; menjalankan Stage 1 secara instan via FastAPI BackgroundTasks.")
        background_tasks.add_task(
            run_stage1_analysis,
            project.id,
            payload.language_hint or "id",
            payload.max_clips,
            payload.framing_mode,
            payload.fast_mode,
            payload.aspect_ratio,
            payload.burned_in_captions,
        )

    return ProjectStatusResponse(
        project_id=project.id,
        video_id=project.video_id,
        status=project.status,  # type: ignore[arg-type]
        progress=project.progress,
        current_stage=project.current_stage,
        cache_hit=project.cache_hit,
        error_message=project.error_message,
        created_at=project.created_at,
    )


@router.get("/projects", response_model=List[ProjectStatusResponse])
def list_projects(limit: int = 30, db: Session = Depends(get_db)):
    rows = db.query(Project).order_by(Project.created_at.desc()).limit(limit).all()
    return [
        ProjectStatusResponse(
            project_id=p.id,
            video_id=p.video_id,
            status=p.status,  # type: ignore[arg-type]
            progress=p.progress,
            current_stage=p.current_stage,
            cache_hit=p.cache_hit,
            error_message=p.error_message,
            created_at=p.created_at,
        )
        for p in rows
    ]


@router.delete("/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(project_id: str, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Proyek tidak ditemukan.")
    db.delete(project)
    db.commit()
    return None


@router.get("/projects/{project_id}", response_model=ProjectStatusResponse)
def get_project_status(project_id: str, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Proyek tidak ditemukan.")
    return ProjectStatusResponse(
        project_id=project.id,
        video_id=project.video_id,
        status=project.status,  # type: ignore[arg-type]
        progress=project.progress,
        current_stage=project.current_stage,
        cache_hit=project.cache_hit,
        error_message=project.error_message,
        created_at=project.created_at,
    )


@router.get("/projects/{project_id}/clips", response_model=List[ClipDraftResponse])
def list_project_clips(project_id: str, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Proyek tidak ditemukan.")
    clips = (
        db.query(ClipDraft)
        .filter(ClipDraft.project_id == project_id)
        .order_by(ClipDraft.clip_index.asc())
        .all()
    )
    return [_to_clip_response(c) for c in clips]


@router.patch("/clips/{clip_id}", response_model=ClipDraftResponse)
def update_clip_draft(clip_id: str, payload: ClipDraftUpdateRequest, db: Session = Depends(get_db)):
    clip = db.query(ClipDraft).filter(ClipDraft.id == clip_id).first()
    if not clip:
        raise HTTPException(status_code=404, detail="Draf klip tidak ditemukan.")

    edl = ClipCandidateEDL.model_validate_json(clip.edl_json)
    updates = payload.model_dump(exclude_none=True)
    if "start_time" in updates:
        edl.start_time = updates["start_time"]
    if "end_time" in updates:
        edl.end_time = updates["end_time"]
    if edl.end_time <= edl.start_time:
        raise HTTPException(status_code=400, detail="end_time harus lebih besar dari start_time.")
    if payload.proofread_words is not None:
        edl.proofread_words = payload.proofread_words
    if payload.broll_cues is not None:
        edl.broll_cues = payload.broll_cues
    if payload.framing_mode is not None:
        edl.framing_mode = payload.framing_mode
    if payload.aspect_ratio is not None:
        edl.aspect_ratio = payload.aspect_ratio
    if payload.burned_in_captions is not None:
        edl.burned_in_captions = payload.burned_in_captions
    if payload.suggested_title is not None:
        edl.suggested_title = payload.suggested_title
    if payload.social_caption is not None:
        edl.social_caption = payload.social_caption

    clip.edl_json = edl.model_dump_json()
    db.commit()
    db.refresh(clip)
    return _to_clip_response(clip)


@router.post("/clips/{clip_id}/select", response_model=ClipDraftResponse)
def select_clip_candidate(clip_id: str, db: Session = Depends(get_db)):
    clip = db.query(ClipDraft).filter(ClipDraft.id == clip_id).first()
    if not clip:
        raise HTTPException(status_code=404, detail="Draf klip tidak ditemukan.")
    db.query(ClipDraft).filter(ClipDraft.project_id == clip.project_id).update({"is_selected": False})
    clip.is_selected = True
    db.commit()
    db.refresh(clip)
    return _to_clip_response(clip)


@router.post("/clips/{clip_id}/render", response_model=ClipDraftResponse)
def trigger_final_render(
    clip_id: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    clip = db.query(ClipDraft).filter(ClipDraft.id == clip_id).first()
    if not clip:
        raise HTTPException(status_code=404, detail="Draf klip tidak ditemukan.")
    clip.status = "rendering"
    db.commit()
    db.refresh(clip)
    from app.worker.tasks import run_stage2_final_render
    if _is_broker_available():
        run_stage2_final_render.delay(clip.id)
    else:
        logger.info("Redis tidak aktif; menjalankan Stage 2 via FastAPI BackgroundTasks.")
        background_tasks.add_task(run_stage2_final_render, clip.id)
    return _to_clip_response(clip)


def _to_clip_response(clip: ClipDraft) -> ClipDraftResponse:
    edl = ClipCandidateEDL.model_validate_json(clip.edl_json)
    draft_url = f"/api/v1/clips/{clip.id}/file" if clip.draft_video_key else None
    final_url = f"/api/v1/clips/{clip.id}/file" if clip.final_video_key else None
    return ClipDraftResponse(
        clip_id=clip.id,
        project_id=clip.project_id,
        clip_index=clip.clip_index,
        is_selected=clip.is_selected,
        status=clip.status,
        draft_video_url=draft_url,
        final_video_url=final_url,
        edl=edl,
    )

