from __future__ import annotations

import logging
from pathlib import Path
from typing import Sequence

import numpy as np

from app.config import settings

logger = logging.getLogger(__name__)


class ShotBoundaryDetector:
    """
    Deteksi batas adegan (hard cut) untuk mengatur ulang filter penghalusan kamera (EMA/Kalman)
    agar perpindahan kamera instan tidak menghasilkan artefak panning lambat melintasi layar.
    """

    def __init__(self, threshold: float = settings.shot_cut_threshold):
        self.threshold = threshold

    def detect_cuts_from_video(self, video_path: Path, sample_fps: float = 5.0) -> list[float]:
        """Detect hard-cut timestamps (in seconds) using HSV histogram correlation via OpenCV."""
        try:
            import cv2  # type: ignore
        except ImportError:
            logger.info("OpenCV tidak terpasang; melewati deteksi shot cut dari video.")
            return []

        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            return []

        native_fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        step = max(int(round(native_fps / sample_fps)), 1)

        prev_hist = None
        cuts: list[float] = []
        frame_idx = 0

        try:
            while True:
                ret, frame = cap.read()
                if not ret:
                    break
                if frame_idx % step == 0:
                    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
                    hist = cv2.calcHist([hsv], [0, 1], None, [32, 32], [0, 180, 0, 256])
                    cv2.normalize(hist, hist)
                    if prev_hist is not None:
                        corr = cv2.compareHist(prev_hist, hist, cv2.HISTCMP_CORREL)
                        diff = 1.0 - float(corr)
                        if diff >= self.threshold:
                            cuts.append(round(frame_idx / native_fps, 3))
                    prev_hist = hist
                frame_idx += 1
        finally:
            cap.release()

        return cuts

    def detect_cuts_from_histograms(
        self,
        histograms: Sequence[np.ndarray],
        timestamps: Sequence[float],
    ) -> list[float]:
        """Pure-NumPy shot cut detection from precomputed frame histograms (unit-testable)."""
        if len(histograms) != len(timestamps) or len(histograms) < 2:
            return []
        cuts: list[float] = []
        for i in range(1, len(histograms)):
            h1 = np.asarray(histograms[i - 1], dtype=np.float32).ravel()
            h2 = np.asarray(histograms[i], dtype=np.float32).ravel()
            denom = (np.linalg.norm(h1) * np.linalg.norm(h2)) + 1e-8
            cos_sim = float(np.dot(h1, h2) / denom)
            if (1.0 - cos_sim) >= self.threshold:
                cuts.append(round(float(timestamps[i]), 3))
        return cuts

