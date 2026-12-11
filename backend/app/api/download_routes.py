from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import ClipDraft, Project
from app.schemas import ClipCandidateEDL, ClipDownloadResponse

router = APIRouter(prefix="/api/v1", tags=["downloads"])


def _safe_filename(title: str, clip_index: int) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", title).strip("_")[:48] or f"clip_{clip_index}"
    return f"{clip_index:02d}_{slug}_HD.mp4"


def _build_signed_url(object_key: str, filename: str, clip_id: str) -> str:
    if settings.s3_endpoint_url and settings.s3_access_key_id and settings.s3_secret_access_key:
        try:
            import boto3
            s3 = boto3.client(
                "s3",
                endpoint_url=settings.s3_endpoint_url,
                aws_access_key_id=settings.s3_access_key_id,
                aws_secret_access_key=settings.s3_secret_access_key,
            )
            return s3.generate_presigned_url(
                "get_object",
                Params={
                    "Bucket": settings.s3_bucket_name,
                    "Key": object_key,
                    "ResponseContentDisposition": f'attachment; filename="{filename}"',
                },
                ExpiresIn=3600,
            )
        except Exception:
            pass

    if settings.s3_public_cdn_url:
        base = settings.s3_public_cdn_url.rstrip("/")
        return f"{base}/{Path(object_key).name}?disposition=attachment"
    return f"/api/v1/clips/{clip_id}/file"


@router.get("/clips/{clip_id}/download", response_model=ClipDownloadResponse)
def get_clip_download_link(clip_id: str, db: Session = Depends(get_db)):
    clip = db.query(ClipDraft).filter(ClipDraft.id == clip_id).first()
    if not clip:
        raise HTTPException(status_code=404, detail="Klip tidak ditemukan.")

    edl = ClipCandidateEDL.model_validate_json(clip.edl_json)
    filename = _safe_filename(edl.suggested_title, clip.clip_index)
    object_key = clip.final_video_key or clip.draft_video_key or f"exports/{clip.id}.mp4"
    url = _build_signed_url(object_key, filename, clip.id)

    return ClipDownloadResponse(
        clip_id=clip.id,
        filename=filename,
        download_url=url,
        file_size_mb=clip.file_size_mb,
        resolution=f"{settings.output_width}x{settings.output_height}",
        social_caption=edl.social_caption,
    )


@router.get("/clips/{clip_id}/file")
def download_local_clip_file(clip_id: str, db: Session = Depends(get_db)):
    """Endpoint fallback lokal untuk mengunduh .mp4 saat mode development tanpa S3/R2."""
    clip = db.query(ClipDraft).filter(ClipDraft.id == clip_id).first()
    if not clip:
        raise HTTPException(status_code=404, detail="Klip tidak ditemukan.")
    file_path = clip.final_video_key or clip.draft_video_key
    if not file_path or not Path(file_path).exists():
        raise HTTPException(status_code=404, detail="File video lokal belum tersedia.")
    edl = ClipCandidateEDL.model_validate_json(clip.edl_json)
    filename = _safe_filename(edl.suggested_title, clip.clip_index)
    return FileResponse(path=file_path, media_type="video/mp4", filename=filename)


@router.get("/projects/{project_id}/download-all")
def download_all_clips_zip(project_id: str, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Proyek tidak ditemukan.")

    clips = (
        db.query(ClipDraft)
        .filter(ClipDraft.project_id == project_id)
        .order_by(ClipDraft.clip_index.asc())
        .all()
    )
    if not clips:
        raise HTTPException(status_code=404, detail="Belum ada klip pada proyek ini.")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for clip in clips:
            edl = ClipCandidateEDL.model_validate_json(clip.edl_json)
            fname = _safe_filename(edl.suggested_title, clip.clip_index)
            local_path: Optional[Path] = Path(clip.final_video_key) if clip.final_video_key else None
            if local_path and local_path.exists():
                zf.write(local_path, arcname=fname)
            else:
                # Sertakan metadata caption sebagai bukti paket bila file lokal belum dirender
                zf.writestr(f"{fname}.caption.txt", edl.social_caption)
    buf.seek(0)

    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="project_{project.video_id}_clips.zip"'},
    )

