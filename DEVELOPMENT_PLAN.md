# Development Plan & Tasklist — Web Auto-Clipping Video YouTube

Dokumen ini menjadi panduan eksekusi dan pelacakan progres pengembangan aplikasi **Auto-Clipper AI** (konversi video YouTube 16:9 menjadi klip pendek vertikal 9:16), disusun dari sintesis `Blueprint Arsitektur.docx`, `Analisis Ilmiah Blueprint Auto-Clipping.docx`, dan `Rencana_Pengembangan_Aplikasi_Auto_Clipping.docx`.

---

## 1. Arsitektur & Prinsip Teknis Utama
- **Monorepo**: `frontend/` (Next.js 15 + Tailwind CSS) dan `backend/` (Python 3.11 + FastAPI + Celery + Redis + PostgreSQL + GPU Worker).
- **4 Pilar Perbaikan Ilmiah**:
  1. **Presisi Kata & Alih Kode**: `faster-whisper` + VAD + *forced phoneme alignment* `wav2vec2` (WhisperX) dengan *fallback* DTW untuk angka/simbol.
  2. **Anti-Halusinasi Teks**: Verifikasi 3 tahap ala **RLLM-CF** (*indexed word patch* + verifikasi 1-ke-1 + *auto-fallback* ke transkrip mentah).
  3. **Kurasi Viral Multimodal**: Teks + prosodi audio (`rms_energy`, `speech_rate_wps`, `pause_ratio`, `opening_3s_score` VVSA) + durasi dinamis berbasis keutuhan *payoff* + multi-kandidat berperingkat.
  4. **Audio-Visual ASD & Render GPU**: Pelacakan pembicara audio-visual (antarmuka Light-ASD/LR-ASD) + `ShotBoundaryDetector` untuk reset filter EMA pada *hard cut* + `loudnorm` *two-pass* (`-14` s.d. `-16` LUFS, `TP=-1.5`) + CUDA *zero-copy* (`-hwaccel cuda`, `h264_nvenc`).

---

## 2. Master Tasklist Pengembangan

### Fase 0: Setup Monorepo & Konfigurasi
- [x] Struktur direktori `backend/` dan `frontend/`
- [x] `docker-compose.yml` (Postgres, Redis, Backend, GPU Worker, Beat, Flower, Frontend)
- [x] `.env.example`, `backend/Dockerfile`, `backend/requirements.txt`
- [x] `backend/app/config.py` & `backend/app/schemas.py` (EDL JSON v2 & API schemas)

### Fase 1: Core Pipeline & CLI (Ingestion, ASR, Alignment)
- [x] `downloader.py`: Wrapper `yt-dlp` (maks. 1080p, rotasi proxy/cookies), ekstraksi `.wav` 16kHz mono, & YouTube Transcript API fallback
- [x] `word_aligner.py`: Forced phoneme alignment (`wav2vec2`) + fallback DTW aman untuk angka/simbol
- [x] `transcriber.py`: Wrapper `faster-whisper` dengan VAD filtering
- [x] `cli.py`: Runner CLI end-to-end lokal
- [ ] Integrasi & kalibrasi bobot Whisper *fine-tuned* bahasa Indonesia / alih kode ID-EN pada node GPU

### Fase 2: Anti-Halusinasi Teks & Smart Framing (AV-ASD + Shot Cut)
- [x] `text_proofreader.py`: Kerangka 3 tahap RLLM-CF (*pre-detect*, *indexed word patch*, *strict verify + fallback*)
- [x] `shot_detector.py`: Deteksi *hard cut* berbasis korelasi histogram HSV
- [x] `speaker_tracker.py`: Reset filter EMA otomatis pada `shot_cuts`, mode *split-screen*, & *center-crop fallback*
- [x] Implementasi ekstraksi face-track & energi audio lokal pada `analyze_video_clip()` sebagai fallback bila bobot Light-ASD belum dimuat
- [ ] Pemasangan bobot model ONNX/PyTorch **Light-ASD / LR-ASD** & *speaker diarization* (`pyannote-audio`) di GPU worker

### Fase 3: Kurasi Multimodal, B-Roll & Render GPU
- [x] `prosody_extractor.py`: Ekstraksi energi RMS, puncak energi, laju kata, rasio jeda, & `opening_3s_score`
- [x] `viral_analyzer.py`: Prompt multimodal Hook-Retention-Payoff, Word-Boundary Snapping (`-0.25s`/`+0.35s`), multi-kandidat, & Auto-Metadata SEO
- [x] `broll_fetcher.py`: *Multi-query* Pexels API + pemeringkatan relevansi kontekstual + *graceful fallback*
- [x] `subtitle_maker.py`: Generator `.ass` gaya Hormozi (pop-up & highlight kata)
- [x] `video_editor.py`: `loudnorm` *two-pass* (`-15.0 LUFS`, `TP=-1.5`) & CUDA *zero-copy* (`h264_nvenc` + fallback `libx264`)
- [x] Penambahan builder filter overlay B-Roll, Auto-Zoom / Punch-In, & pencampuran SFX (`whoosh.wav`/`pop.wav`) di `video_editor.py`
- [ ] Penyediaan aset statis produksi (`backend/assets/fonts/Montserrat-Bold.ttf`, `assets/sfx/whoosh.wav`, `pop.wav`, `ding.wav`)

### Fase 4: Backend API, Celery 2-Stage Queue & Object Storage
- [x] `database.py` & `models.py`: Tabel `UserQuota`, `VideoCache`, `Project`, `ClipDraft`
- [x] `routes.py`: CRUD proyek, kuota, edit draf EDL, pilih kandidat, & pemicu render Stage 2
- [x] `download_routes.py`: Signed URL S3/R2 & Bulk ZIP Export
- [x] Endpoint penyajian file lokal untuk mode development tanpa S3/R2
- [x] `celery_app.py`, `tasks.py`, `cleanup_tasks.py`: Antrean 2 tahap & pembersihan `temp_storage/` tiap 6 jam

### Fase 5: Frontend Next.js & Human-in-the-Loop Light Editor
- [x] `src/lib/api.ts`: Client API lengkap + tipe TypeScript EDL
- [x] Komponen `UrlInputForm.tsx`, `ProgressTracker.tsx`, `ClipCard.tsx`, `TimelineEditor.tsx`
- [x] Halaman `page.tsx`, `project/[id]/page.tsx`, `project/[id]/edit/[clipId]/page.tsx`
- [x] Konfigurasi Tailwind CSS (`tailwind.config.ts`, `postcss.config.mjs`, `globals.css`) & verifikasi `tsc --noEmit` / `next build`

### Fase 6: Pengujian & Kesiapan Produksi
- [x] Unit & API integration test (`backend/tests/test_ai_pipeline.py`, `test_api.py`)
- [x] Unit test tambahan (`ProsodyExtractor`, `BRollFetcher`, `VideoEditor` B-Roll/SFX/Auto-Zoom, & `cleanup_tasks`)
- [ ] Uji beban antrean Celery & profiling VRAM pada GPU NVIDIA ber-NVENC (T4 / A10G / RTX)
- [ ] Uji korpus nyata video podcast/debat alih kode Indonesia-Inggris

