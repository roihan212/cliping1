import json
from pathlib import Path
import numpy as np

from app.schemas import WordTimestamp, ClipCandidateEDL
from app.services.downloader import extract_youtube_video_id
from app.services.shot_detector import ShotBoundaryDetector
from app.services.speaker_tracker import ActiveSpeakerTracker, FaceTrackSample
from app.services.subtitle_maker import SubtitleMaker
from app.services.text_proofreader import TextProofreader
from app.services.video_editor import VideoEditor, LoudnormMeasurements
from app.services.viral_analyzer import ViralAnalyzer
from app.services.word_aligner import ForcedWordAligner, is_phoneme_alignable


def test_extract_youtube_video_id_variants():
    assert extract_youtube_video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert extract_youtube_video_id("https://youtu.be/dQw4w9WgXcQ?t=12") == "dQw4w9WgXcQ"
    assert extract_youtube_video_id("https://www.youtube.com/shorts/dQw4w9WgXcQ") == "dQw4w9WgXcQ"


def test_word_aligner_dtw_fallback_and_symbol_detection():
    assert is_phoneme_alignable("startup") is True
    assert is_phoneme_alignable("2026.") is False
    assert is_phoneme_alignable("£13.60") is False

    aligner = ForcedWordAligner(device="cpu")
    segments = [
        {
            "start": 1.0,
            "end": 2.5,
            "text": "Tahun 2026 bisnis tumbuh",
            "words": [
                {"word": "Tahun", "start": 1.0, "end": 1.3, "probability": 0.95},
                {"word": "2026", "start": 1.35, "end": 1.7, "probability": 0.90},
                {"word": "bisnis", "start": 1.75, "end": 2.1, "probability": 0.92},
                {"word": "tumbuh", "start": 2.15, "end": 2.5, "probability": 0.88},
            ],
        }
    ]
    words, source = aligner.align_segments(segments, audio_path=None, language_code="id")
    assert source == "dtw_fallback"
    assert len(words) == 4
    assert [w.idx for w in words] == [0, 1, 2, 3]


def test_text_proofreader_rllm_cf_accepts_valid_patch_and_rejects_hallucination():
    words = [
        WordTimestamp(idx=0, word="Jangan", start=1.0, end=1.3, confidence=0.95),
        WordTimestamp(idx=1, word="bikin", start=1.3, end=1.6, confidence=0.60),
        WordTimestamp(idx=2, word="startap", start=1.6, end=2.0, confidence=0.55),
        WordTimestamp(idx=3, word="dulu", start=2.0, end=2.3, confidence=0.92),
    ]

    # Kasus 1: Patch valid 1-ke-1
    valid_llm = lambda _p: json.dumps({"patches": [{"idx": 2, "word": "startup"}], "highlights": [0, 2]})
    res_ok = TextProofreader(llm_caller=valid_llm).proofread(words)
    assert res_ok.status == "verified_rllm_cf"
    assert len(res_ok.words) == len(words)
    assert res_ok.words[2].word == "startup"
    assert res_ok.words[2].highlight is True

    # Kasus 2: Faithful hallucination (menyisipkan spasi / multi-kata) -> harus fallback ke transkrip asli
    hallucinating_llm = lambda _p: json.dumps({"patches": [{"idx": 2, "word": "startup teknologi baru"}], "highlights": []})
    res_fb = TextProofreader(llm_caller=hallucinating_llm).proofread(words)
    assert res_fb.status == "fallback_raw"
    assert [w.word for w in res_fb.words] == [w.word for w in words]


def test_shot_detector_and_speaker_tracker_ema_reset():
    h1 = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    h2 = np.array([0.99, 0.01, 0.0], dtype=np.float32)
    h3 = np.array([0.0, 0.0, 1.0], dtype=np.float32)  # Hard cut!
    cuts = ShotBoundaryDetector(threshold=0.45).detect_cuts_from_histograms([h1, h2, h3], [0.0, 1.0, 2.0])
    assert cuts == [2.0]

    tracker = ActiveSpeakerTracker(ema_alpha=0.25)
    samples = [
        FaceTrackSample(timestamp=0.0, track_id=1, center_x=0.2, center_y=0.5, av_speech_score=0.9),
        FaceTrackSample(timestamp=1.0, track_id=1, center_x=0.22, center_y=0.5, av_speech_score=0.9),
        # Pada t=2.0 terjadi hard cut ke pembicara kanan (0.8) -> EMA harus di-reset langsung ke 0.8
        FaceTrackSample(timestamp=2.0, track_id=2, center_x=0.8, center_y=0.5, av_speech_score=0.92),
    ]
    keyframes = tracker.compute_crop_trajectory(samples, shot_cuts=cuts)
    assert keyframes[2].reset_ema is True
    assert keyframes[2].crop_center_x == 0.8


def test_viral_analyzer_word_boundary_snapping_and_multi_candidate():
    words = [
        WordTimestamp(idx=0, word="Jangan", start=10.0, end=10.4),
        WordTimestamp(idx=1, word="pernah", start=10.45, end=10.8),
        WordTimestamp(idx=2, word="menyerah", start=10.85, end=11.4),
        WordTimestamp(idx=3, word="sebelum", start=11.45, end=11.9),
        WordTimestamp(idx=4, word="berhasil", start=11.95, end=12.5),
    ]
    mock_llm = lambda _p: json.dumps(
        {
            "clips": [
                {
                    "approx_start": 10.2,
                    "approx_end": 12.2,
                    "viral_score": 95,
                    "viral_reason": "Hook kuat",
                    "hook_sentence": "Jangan pernah menyerah",
                    "suggested_title": "Prinsip Pantang Menyerah",
                    "social_caption": "Setuju?",
                    "hashtags": ["#mindset"],
                    "broll_cues": [],
                }
            ]
        }
    )
    edl = ViralAnalyzer(llm_caller=mock_llm).analyze(
        video_id="dQw4w9WgXcQ",
        words=words,
        duration_seconds=30.0,
    )
    assert len(edl.candidates) == 1
    cand = edl.candidates[0]
    # Kata pertama start=10.0 - 0.25 = 9.75; kata terakhir end=12.5 + 0.35 = 12.85
    assert cand.start_time == 9.75
    assert cand.end_time == 12.85


def test_subtitle_maker_and_video_editor_commands(tmp_path: Path):
    words = [
        WordTimestamp(idx=0, word="Jangan", start=10.0, end=10.4, highlight=True),
        WordTimestamp(idx=1, word="takut", start=10.45, end=10.8, highlight=False),
    ]
    ass_path = tmp_path / "sub.ass"
    SubtitleMaker().generate_ass(words, clip_start_time=9.75, output_path=ass_path)
    content = ass_path.read_text(encoding="utf-8")
    assert "Style: Hormozi" in content
    assert "Jangan" in content

    editor = VideoEditor()
    stats = LoudnormMeasurements(input_i=-20.0, input_tp=-3.0, input_lra=7.0, input_thresh=-30.0, target_offset=5.0)
    cmd_cuda = editor.build_render_cmd(
        input_path=tmp_path / "in.mp4",
        output_path=tmp_path / "out.mp4",
        ass_path=ass_path,
        start_time=9.75,
        duration=3.1,
        crop_keyframes=[],
        loudnorm_stats=stats,
        use_cuda=True,
    )
    joined = " ".join(cmd_cuda)
    assert "-hwaccel cuda -hwaccel_output_format cuda" in joined
    assert "h264_nvenc" in joined
    assert "loudnorm=I=-15.0:TP=-1.5" in joined
    assert "linear=true" in joined


def test_video_editor_broll_sfx_filter_complex(tmp_path: Path):
    ass_path = tmp_path / "sub.ass"
    ass_path.write_text("[Script Info]\n", encoding="utf-8")
    broll_file = tmp_path / "broll.mp4"
    broll_file.write_bytes(b"fake")
    sfx_file = tmp_path / "whoosh.wav"
    sfx_file.write_bytes(b"fake")

    cmd = VideoEditor().build_render_cmd(
        input_path=tmp_path / "in.mp4",
        output_path=tmp_path / "out.mp4",
        ass_path=ass_path,
        start_time=0.0,
        duration=10.0,
        crop_keyframes=[],
        use_cuda=False,
        broll_assets=[{"path": str(broll_file), "offset": 2.0, "duration": 3.0}],
        sfx_assets=[{"path": str(sfx_file), "offset": 2.0}],
        enable_auto_zoom=True,
    )
    joined = " ".join(cmd)
    assert "-filter_complex" in joined
    assert "overlay=0:0:enable='between(t,2.00,5.00)'" in joined
    assert "adelay=2000|2000" in joined
    assert "amix=inputs=2" in joined


def test_prosody_extractor_and_cleanup_tasks(tmp_path: Path):
    import os
    import time
    import wave
    from app.services.prosody_extractor import ProsodyExtractor
    from app.services.broll_fetcher import BRollFetcher
    from app.worker.cleanup_tasks import purge_old_temp_entries

    wav_path = tmp_path / "sample.wav"
    sr = 16000
    t = np.linspace(0, 4.0, sr * 4, endpoint=False)
    pcm = (np.sin(2 * np.pi * 440 * t) * 10000).astype(np.int16)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())

    words = [
        WordTimestamp(idx=0, word="Halo", start=0.2, end=0.6),
        WordTimestamp(idx=1, word="semua", start=0.7, end=1.2),
    ]
    pw = ProsodyExtractor().extract_window_prosody(wav_path, words, 0.0, 4.0)
    assert pw.rms_energy > 0.1
    assert pw.opening_3s_score > 0.3

    score = BRollFetcher._score_relevance(
        {"url": "https://pexels.com/video/stressed-founder-laptop-123", "duration": 6},
        query="stressed founder laptop",
        script_context="founder working on laptop late night",
    )
    assert score > 0.5

    old_dir = tmp_path / "old_job"
    old_dir.mkdir()
    old_time = time.time() - (7 * 3600)
    os.utime(old_dir, (old_time, old_time))
    removed = purge_old_temp_entries(tmp_path, ttl_hours=6)
    assert removed >= 1
    assert not old_dir.exists()


def test_video_editor_aspect_ratios_and_no_captions(tmp_path: Path):
    editor = VideoEditor()
    cmd_45 = editor.build_render_cmd(
        input_path=tmp_path / "in.mp4",
        output_path=tmp_path / "out_45.mp4",
        ass_path=None,
        start_time=0.0,
        duration=10.0,
        crop_keyframes=[],
        use_cuda=False,
        aspect_ratio="4:5",
        burned_in_captions=False,
    )
    joined_45 = " ".join(cmd_45)
    assert "crop=ih*4/5:ih" in joined_45
    assert "scale=1080:1350" in joined_45
    assert "ass=" not in joined_45

    cmd_169 = editor.build_render_cmd(
        input_path=tmp_path / "in.mp4",
        output_path=tmp_path / "out_169.mp4",
        ass_path=None,
        start_time=0.0,
        duration=10.0,
        crop_keyframes=[],
        use_cuda=False,
        aspect_ratio="16:9",
        burned_in_captions=False,
        enable_auto_zoom=False,
    )
    assert "scale=1920:1080" in " ".join(cmd_169)

