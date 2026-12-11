from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, Field, HttpUrl


class WordTimestamp(BaseModel):
    idx: int = Field(..., ge=0)
    word: str
    start: float = Field(..., ge=0.0)
    end: float = Field(..., ge=0.0)
    highlight: bool = False
    confidence: Optional[float] = None
    alignment_source: Literal["wav2vec2_forced", "dtw_fallback"] = "wav2vec2_forced"


class BRollCue(BaseModel):
    timestamp_offset: float = Field(..., ge=0.0)
    duration: float = Field(..., gt=0.0)
    queries: list[str] = Field(default_factory=list)
    selected_asset_url: Optional[str] = None
    relevance_score: Optional[float] = None
    sfx: Optional[str] = "whoosh.wav"
    enabled: bool = True


class ClipCandidateEDL(BaseModel):
    clip_index: int = Field(..., ge=1)
    viral_score: int = Field(..., ge=0, le=100)
    opening_3s_score: float = Field(0.0, ge=0.0, le=1.0)
    viral_reason: str
    hook_sentence: str
    start_time: float = Field(..., ge=0.0)
    end_time: float = Field(..., gt=0.0)
    alignment_source: Literal["wav2vec2_forced", "dtw_fallback", "mixed"] = "wav2vec2_forced"
    proofread_status: Literal["verified_rllm_cf", "fallback_raw", "skipped_clean"] = "verified_rllm_cf"
    aspect_ratio: Literal["9:16", "4:5", "1:1", "16:9"] = "9:16"
    burned_in_captions: bool = True
    framing_mode: Literal["active_speaker_cut", "split_screen", "center_crop"] = "active_speaker_cut"
    shot_cuts: list[float] = Field(default_factory=list)
    proofread_words: list[WordTimestamp] = Field(default_factory=list)
    broll_cues: list[BRollCue] = Field(default_factory=list)
    suggested_title: str
    social_caption: str
    hashtags: list[str] = Field(default_factory=list)


class AnalysisResultEDL(BaseModel):
    video_id: str
    language: str = "id"
    duration_seconds: float = Field(..., ge=0.0)
    candidates: list[ClipCandidateEDL] = Field(default_factory=list)


# --- API Request / Response Schemas ---

class ProjectCreateRequest(BaseModel):
    youtube_url: HttpUrl
    user_id: str = "default_user"
    language_hint: Optional[str] = "id"
    max_clips: int = Field(5, ge=1, le=20)
    min_duration: int = Field(20, ge=10, le=180)
    max_duration: int = Field(60, ge=15, le=180)
    aspect_ratio: Literal["9:16", "4:5", "1:1", "16:9"] = "9:16"
    framing_mode: Literal["active_speaker_cut", "center_crop", "split_screen"] = "active_speaker_cut"
    burned_in_captions: bool = True
    fast_mode: bool = True


class ProjectStatusResponse(BaseModel):
    project_id: str
    video_id: str
    status: Literal["queued", "analyzing", "draft_ready", "rendering", "completed", "failed"]
    progress: int = Field(0, ge=0, le=100)
    current_stage: str = ""
    cache_hit: bool = False
    error_message: Optional[str] = None
    created_at: datetime


class ClipDraftUpdateRequest(BaseModel):
    start_time: Optional[float] = Field(None, ge=0.0)
    end_time: Optional[float] = Field(None, gt=0.0)
    proofread_words: Optional[list[WordTimestamp]] = None
    broll_cues: Optional[list[BRollCue]] = None
    aspect_ratio: Optional[Literal["9:16", "4:5", "1:1", "16:9"]] = None
    burned_in_captions: Optional[bool] = None
    framing_mode: Optional[Literal["active_speaker_cut", "split_screen", "center_crop"]] = None
    suggested_title: Optional[str] = None
    social_caption: Optional[str] = None


class ClipDraftResponse(BaseModel):
    clip_id: str
    project_id: str
    clip_index: int
    is_selected: bool
    status: str
    draft_video_url: Optional[str] = None
    final_video_url: Optional[str] = None
    edl: ClipCandidateEDL


class ClipDownloadResponse(BaseModel):
    clip_id: str
    filename: str
    download_url: str
    file_size_mb: float
    resolution: str = "1080x1920"
    social_caption: str


class QuotaResponse(BaseModel):
    user_id: str
    total_minutes: int
    used_minutes: float
    remaining_minutes: float

