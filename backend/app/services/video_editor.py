from __future__ import annotations

import json
import logging
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from app.config import settings
from app.schemas import ClipCandidateEDL
from app.services.downloader import get_ffmpeg_exe
from app.services.speaker_tracker import CropKeyframe
from app.services.subtitle_maker import SubtitleMaker

logger = logging.getLogger(__name__)


@dataclass
class LoudnormMeasurements:
    input_i: float
    input_tp: float
    input_lra: float
    input_thresh: float
    target_offset: float


class VideoEditor:
    """
    Eksekutor FFmpeg produksi:
    - Normalisasi audio loudnorm two-pass target -14 s.d. -16 LUFS (TP=-1.5)
      untuk menghindari volume terlalu pelan atau overshoot pada SFX.
    - Pipeline zero-copy CUDA (-hwaccel cuda -hwaccel_output_format cuda + h264_nvenc)
      pada GPU ber-NVENC dengan fallback aman ke libx264.
    - Burn-in subtitle .ass gaya Hormozi, crop 9:16 dari trajectory AV-ASD, & Auto-Zoom ringan.
    """

    def __init__(self, subtitle_maker: Optional[SubtitleMaker] = None):
        self.subtitle_maker = subtitle_maker or SubtitleMaker()

    def build_loudnorm_pass1_cmd(self, input_path: Path, start_time: float, duration: float) -> list[str]:
        af = (
            f"loudnorm=I={settings.loudnorm_target_i}:"
            f"TP={settings.loudnorm_target_tp}:"
            f"LRA={settings.loudnorm_target_lra}:print_format=json"
        )
        return [
            get_ffmpeg_exe(), "-y",
            "-ss", f"{start_time:.3f}",
            "-t", f"{duration:.3f}",
            "-i", str(input_path),
            "-af", af,
            "-f", "null", "-",
        ]

    @staticmethod
    def _resolve_dimensions_and_crop(
        aspect_ratio: str,
        avg_center_x: float,
        low_res_draft: bool,
    ) -> tuple[int, int, str]:
        scale_div = 2 if low_res_draft else 1
        dims = {
            "9:16": (1080 // scale_div, 1920 // scale_div, f"crop=ih*9/16:ih:(iw-ih*9/16)*{avg_center_x:.4f}:0"),
            "4:5": (1080 // scale_div, 1350 // scale_div, f"crop=ih*4/5:ih:(iw-ih*4/5)*{avg_center_x:.4f}:0"),
            "1:1": (1080 // scale_div, 1080 // scale_div, f"crop=ih:ih:(iw-ih)*{avg_center_x:.4f}:0"),
            "16:9": (1920 // scale_div, 1080 // scale_div, ""),
        }
        out_w, out_h, crop_part = dims.get(aspect_ratio, dims["9:16"])
        # Ensure even dimensions for x264/nvenc
        out_w -= out_w % 2
        out_h -= out_h % 2
        scale_part = f"scale={out_w}:{out_h}"
        expr = f"{crop_part},{scale_part}" if crop_part else scale_part
        return out_w, out_h, expr

    def build_render_cmd(
        self,
        input_path: Path,
        output_path: Path,
        ass_path: Optional[Path],
        start_time: float,
        duration: float,
        crop_keyframes: list[CropKeyframe],
        loudnorm_stats: Optional[LoudnormMeasurements] = None,
        use_cuda: bool = settings.enable_cuda_zerocopy,
        low_res_draft: bool = False,
        broll_assets: Optional[list[dict]] = None,
        sfx_assets: Optional[list[dict]] = None,
        enable_auto_zoom: bool = True,
        aspect_ratio: str = "9:16",
        burned_in_captions: bool = True,
    ) -> list[str]:
        avg_center_x = (
            sum(k.crop_center_x for k in crop_keyframes) / len(crop_keyframes)
            if crop_keyframes
            else 0.5
        )
        out_w, out_h, crop_expr = self._resolve_dimensions_and_crop(aspect_ratio, avg_center_x, low_res_draft)
        if enable_auto_zoom and not low_res_draft:
            # Auto-Zoom / Punch-In halus 1.00 -> 1.05 setiap siklus 4 detik
            crop_expr += f",scale=iw*(1+0.05*abs(sin(t*PI/4))):ih*(1+0.05*abs(sin(t*PI/4))),crop={out_w}:{out_h}"

        ass_filter = ""
        if burned_in_captions and ass_path is not None:
            escaped_ass = str(ass_path).replace("\\", "/").replace(":", "\\:")
            ass_filter = f",ass='{escaped_ass}'"

        cmd = [get_ffmpeg_exe(), "-y"]
        if use_cuda:
            cmd.extend(["-hwaccel", "cuda", "-hwaccel_output_format", "cuda"])

        cmd.extend([
            "-ss", f"{start_time:.3f}",
            "-t", f"{duration:.3f}",
            "-i", str(input_path),
        ])

        active_brolls = [b for b in (broll_assets or []) if b.get("path") and Path(b["path"]).exists()]
        active_sfx = [s for s in (sfx_assets or []) if s.get("path") and Path(s["path"]).exists()]
        for b in active_brolls:
            cmd.extend(["-i", str(b["path"])])
        for s in active_sfx:
            cmd.extend(["-i", str(s["path"])])

        if use_cuda:
            base_vf = f"hwdownload,format=nv12,{crop_expr}{ass_filter}"
            vcodec = ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "21"]
        else:
            base_vf = f"{crop_expr}{ass_filter}"
            vcodec = ["-c:v", "libx264", "-preset", "veryfast" if low_res_draft else "medium", "-crf", "23"]

        if loudnorm_stats is not None:
            loudnorm_af = (
                f"loudnorm=I={settings.loudnorm_target_i}:TP={settings.loudnorm_target_tp}:"
                f"LRA={settings.loudnorm_target_lra}:"
                f"measured_I={loudnorm_stats.input_i}:measured_TP={loudnorm_stats.input_tp}:"
                f"measured_LRA={loudnorm_stats.input_lra}:measured_thresh={loudnorm_stats.input_thresh}:"
                f"offset={loudnorm_stats.target_offset}:linear=true"
            )
        else:
            loudnorm_af = f"loudnorm=I={settings.loudnorm_target_i}:TP={settings.loudnorm_target_tp}:LRA={settings.loudnorm_target_lra}"

        if active_brolls or active_sfx:
            fc_parts = [f"[0:v]{base_vf}[vbase]"]
            last_v = "vbase"
            for i, b in enumerate(active_brolls, start=1):
                t0 = float(b.get("offset", 0.0))
                t1 = t0 + float(b.get("duration", 3.0))
                fc_parts.append(
                    f"[{i}:v]scale={out_w}:{out_h}:force_original_aspect_ratio=increase,crop={out_w}:{out_h}[bv{i}]"
                )
                fc_parts.append(
                    f"[{last_v}][bv{i}]overlay=0:0:enable='between(t,{t0:.2f},{t1:.2f})'[v{i}]"
                )
                last_v = f"v{i}"

            sfx_start_idx = 1 + len(active_brolls)
            if active_sfx:
                sfx_labels = []
                for j, s in enumerate(active_sfx):
                    in_idx = sfx_start_idx + j
                    delay_ms = max(0, int(float(s.get("offset", 0.0)) * 1000))
                    fc_parts.append(f"[{in_idx}:a]adelay={delay_ms}|{delay_ms},volume=0.45[sfx{j}]")
                    sfx_labels.append(f"[sfx{j}]")
                mix_inputs = "[0:a]" + "".join(sfx_labels)
                fc_parts.append(f"{mix_inputs}amix=inputs={1 + len(active_sfx)}:duration=first[amixed]")
                fc_parts.append(f"[amixed]{loudnorm_af}[aout]")
                a_map = "[aout]"
            else:
                fc_parts.append(f"[0:a]{loudnorm_af}[aout]")
                a_map = "[aout]"

            cmd.extend(["-filter_complex", ";".join(fc_parts), "-map", f"[{last_v}]", "-map", a_map])
        else:
            cmd.extend(["-vf", base_vf, "-af", loudnorm_af])

        cmd.extend(vcodec)
        cmd.extend(["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(output_path)])
        return cmd

    @staticmethod
    def parse_loudnorm_json(stderr_text: str) -> Optional[LoudnormMeasurements]:
        match = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", stderr_text, flags=re.DOTALL)
        if not match:
            return None
        data = json.loads(match.group(0))
        return LoudnormMeasurements(
            input_i=float(data["input_i"]),
            input_tp=float(data["input_tp"]),
            input_lra=float(data["input_lra"]),
            input_thresh=float(data["input_thresh"]),
            target_offset=float(data["target_offset"]),
        )

    def render_clip(
        self,
        source_video: Path,
        output_path: Path,
        candidate: ClipCandidateEDL,
        crop_keyframes: list[CropKeyframe],
        work_dir: Path,
        low_res_draft: bool = False,
        fast_mode: bool = False,
    ) -> Path:
        duration = max(candidate.end_time - candidate.start_time, 1.0)
        ass_path: Optional[Path] = None
        if candidate.burned_in_captions:
            ass_path = work_dir / f"clip_{candidate.clip_index}.ass"
            self.subtitle_maker.generate_ass(candidate.proofread_words, candidate.start_time, ass_path)

        # Pass 1: ukur kenyaringan audio untuk loudnorm two-pass (dilewati saat fast_mode/draft)
        stats: Optional[LoudnormMeasurements] = None
        if not fast_mode and not low_res_draft:
            pass1_cmd = self.build_loudnorm_pass1_cmd(source_video, candidate.start_time, duration)
            try:
                p1 = subprocess.run(pass1_cmd, capture_output=True, text=True, check=True)
                stats = self.parse_loudnorm_json(p1.stderr)
            except Exception as exc:
                logger.warning("Loudnorm pass-1 gagal (%s); lanjut dengan single-pass.", exc)

        broll_assets = [
            {"path": cue.selected_asset_url, "offset": cue.timestamp_offset, "duration": cue.duration}
            for cue in candidate.broll_cues
            if cue.enabled and cue.selected_asset_url
        ]
        sfx_assets = [
            {"path": str(Path("assets/sfx") / cue.sfx), "offset": cue.timestamp_offset}
            for cue in candidate.broll_cues
            if cue.enabled and cue.sfx
        ]

        # Pass 2: render (coba CUDA zero-copy dulu, fallback ke CPU libx264 bila CUDA gagal)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        if settings.enable_cuda_zerocopy:
            cuda_cmd = self.build_render_cmd(
                source_video, output_path, ass_path, candidate.start_time, duration,
                crop_keyframes, loudnorm_stats=stats, use_cuda=True, low_res_draft=low_res_draft,
                broll_assets=broll_assets, sfx_assets=sfx_assets,
                aspect_ratio=candidate.aspect_ratio, burned_in_captions=candidate.burned_in_captions,
            )
            try:
                subprocess.run(cuda_cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                return output_path
            except Exception as exc:
                logger.warning("Render CUDA gagal (%s); fallback ke CPU libx264.", exc)

        cpu_cmd = self.build_render_cmd(
            source_video, output_path, ass_path, candidate.start_time, duration,
            crop_keyframes, loudnorm_stats=stats, use_cuda=False, low_res_draft=low_res_draft,
            broll_assets=broll_assets, sfx_assets=sfx_assets,
            aspect_ratio=candidate.aspect_ratio, burned_in_captions=candidate.burned_in_captions,
        )
        subprocess.run(cpu_cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        return output_path

