import json
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app.models import ClipDraft, Project
from app.schemas import ClipCandidateEDL, WordTimestamp


def _make_test_client(tmp_path):
    db_file = tmp_path / "test_api.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app), TestingSessionLocal


def test_health_quota_and_project_lifecycle(tmp_path, monkeypatch):
    client, SessionLocal = _make_test_client(tmp_path)
    monkeypatch.setattr("app.worker.tasks.SessionLocal", SessionLocal)
    monkeypatch.setattr(
        "app.services.downloader.MediaDownloader.fetch_youtube_transcript_fallback",
        staticmethod(lambda _vid, languages=("id", "en"): [{"start": 0.0, "duration": 2.0, "text": "Tes cepat klip viral"}]),
    )

    r_health = client.get("/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "ok"

    r_quota = client.get("/api/v1/quota/user_1")
    assert r_quota.status_code == 200
    assert r_quota.json()["remaining_minutes"] == 120.0

    r_proj = client.post(
        "/api/v1/projects",
        json={"youtube_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "user_id": "user_1"},
    )
    assert r_proj.status_code == 201
    proj_data = r_proj.json()
    assert proj_data["video_id"] == "dQw4w9WgXcQ"
    project_id = proj_data["project_id"]

    # Seed 1 ClipDraft untuk menguji PATCH, select, download metadata, dan ZIP export
    db = SessionLocal()
    cand = ClipCandidateEDL(
        clip_index=1,
        viral_score=94,
        opening_3s_score=0.88,
        viral_reason="Kontras tinggi",
        hook_sentence="Jangan pernah bangun produk sebelum ada pembeli.",
        start_time=10.0,
        end_time=45.0,
        proofread_words=[WordTimestamp(idx=0, word="Jangan", start=10.25, end=10.6, highlight=True)],
        suggested_title="Kesalahan Pemula",
        social_caption="Setuju? #bisnis",
        hashtags=["#bisnis"],
    )
    clip = ClipDraft(
        project_id=project_id,
        clip_index=1,
        is_selected=True,
        status="draft_ready",
        edl_json=cand.model_dump_json(),
    )
    db.add(clip)
    db.commit()
    db.refresh(clip)
    clip_id = clip.id
    db.close()

    r_clips = client.get(f"/api/v1/projects/{project_id}/clips")
    assert r_clips.status_code == 200
    assert len(r_clips.json()) >= 1

    r_patch = client.patch(
        f"/api/v1/clips/{clip_id}",
        json={"suggested_title": "Judul Baru Terkurasi", "framing_mode": "split_screen"},
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["edl"]["suggested_title"] == "Judul Baru Terkurasi"
    assert r_patch.json()["edl"]["framing_mode"] == "split_screen"

    r_dl = client.get(f"/api/v1/clips/{clip_id}/download")
    assert r_dl.status_code == 200
    assert r_dl.json()["filename"] == "01_Judul_Baru_Terkurasi_HD.mp4"

    r_zip = client.get(f"/api/v1/projects/{project_id}/download-all")
    assert r_zip.status_code == 200
    assert r_zip.headers["content-type"] == "application/zip"

    # Uji endpoint file lokal untuk mode development tanpa S3/R2
    local_mp4 = tmp_path / "final_clip.mp4"
    local_mp4.write_bytes(b"mp4-bytes")
    db = SessionLocal()
    c_row = db.query(ClipDraft).filter(ClipDraft.id == clip_id).first()
    c_row.final_video_key = str(local_mp4)
    db.commit()
    db.close()

    r_file = client.get(f"/api/v1/clips/{clip_id}/file")
    assert r_file.status_code == 200
    assert r_file.content == b"mp4-bytes"

    r_list = client.get("/api/v1/projects")
    assert r_list.status_code == 200
    assert any(p["project_id"] == project_id for p in r_list.json())

    r_del = client.delete(f"/api/v1/projects/{project_id}")
    assert r_del.status_code == 204

    app.dependency_overrides.clear()

