from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Auto-Clipper API"
    environment: str = "development"

    # API Keys
    gemini_api_key: str = ""
    pexels_api_key: str = ""
    sentry_dsn: str = ""

    # Database & Broker
    database_url: str = "sqlite:///./autoclipper.db"
    redis_url: str = "redis://localhost:6379/0"

    # Object Storage (S3 / Cloudflare R2)
    s3_endpoint_url: str = ""
    s3_access_key_id: str = ""
    s3_secret_access_key: str = ""
    s3_bucket_name: str = "auto-clipper-exports"
    s3_public_cdn_url: str = ""

    # Quota & Cleanup
    default_quota_minutes: int = 120
    temp_storage_dir: Path = Path("temp_storage")
    temp_cleanup_ttl_hours: int = 6

    # Ingestion
    ytdlp_proxy_list: str = ""
    ytdlp_cookies_path: str = ""
    max_video_height: int = 1080

    # ASR & Alignment
    whisper_model_size: str = "large-v3"
    whisper_compute_type: str = "int8"
    whisper_batch_size: int = 8
    enable_forced_alignment: bool = True

    # Viral Cutter & Framing
    word_boundary_pad_before: float = 0.25
    word_boundary_pad_after: float = 0.35
    ema_alpha: float = 0.25
    shot_cut_threshold: float = 0.45

    # Audio & Video Render
    enable_cuda_zerocopy: bool = True
    loudnorm_target_i: float = -15.0  # -14 to -16 LUFS for social platforms
    loudnorm_target_tp: float = -1.5
    loudnorm_target_lra: float = 11.0
    output_width: int = 1080
    output_height: int = 1920


settings = Settings()

