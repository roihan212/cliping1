from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return str(uuid.uuid4())


class UserQuota(Base):
    __tablename__ = "user_quotas"

    user_id = Column(String(64), primary_key=True, index=True)
    total_minutes = Column(Integer, default=120, nullable=False)
    used_minutes = Column(Float, default=0.0, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class VideoCache(Base):
    __tablename__ = "video_cache"

    video_id = Column(String(32), primary_key=True, index=True)
    language = Column(String(16), default="id", nullable=False)
    duration_seconds = Column(Float, default=0.0, nullable=False)
    edl_json = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow)


class Project(Base):
    __tablename__ = "projects"

    id = Column(String(36), primary_key=True, default=_uuid)
    user_id = Column(String(64), index=True, nullable=False)
    youtube_url = Column(String(512), nullable=False)
    video_id = Column(String(32), index=True, nullable=False)
    status = Column(String(32), default="queued", nullable=False)
    progress = Column(Integer, default=0, nullable=False)
    current_stage = Column(String(128), default="Menunggu antrean", nullable=False)
    cache_hit = Column(Boolean, default=False, nullable=False)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    clips = relationship("ClipDraft", back_populates="project", cascade="all, delete-orphan")


class ClipDraft(Base):
    __tablename__ = "clip_drafts"

    id = Column(String(36), primary_key=True, default=_uuid)
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=False)
    clip_index = Column(Integer, nullable=False)
    is_selected = Column(Boolean, default=False, nullable=False)
    status = Column(String(32), default="draft_ready", nullable=False)
    edl_json = Column(Text, nullable=False)
    draft_video_key = Column(String(512), nullable=True)
    final_video_key = Column(String(512), nullable=True)
    file_size_mb = Column(Float, default=0.0, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    project = relationship("Project", back_populates="clips")

