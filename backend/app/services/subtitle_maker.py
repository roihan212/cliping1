from __future__ import annotations

from pathlib import Path
from typing import Sequence

from app.schemas import WordTimestamp


def _format_ass_time(seconds: float) -> str:
    s = max(0.0, seconds)
    hrs = int(s // 3600)
    mins = int((s % 3600) // 60)
    secs = s % 60
    return f"{hrs}:{mins:02d}:{secs:05.2f}"


class SubtitleMaker:
    """Generator file subtitle .ass bergaya Hormozi (pop-up & emphasis word highlight)."""

    ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Hormozi,Montserrat Bold,74,&H00FFFFFF,&H0000FFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,2,2,60,60,340,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    def generate_ass(
        self,
        words: Sequence[WordTimestamp],
        clip_start_time: float,
        output_path: Path,
        words_per_chunk: int = 3,
    ) -> Path:
        lines = [self.ASS_HEADER.rstrip()]
        chunks = [words[i : i + words_per_chunk] for i in range(0, len(words), words_per_chunk)]

        for chunk in chunks:
            if not chunk:
                continue
            chunk_start = max(0.0, chunk[0].start - clip_start_time)
            chunk_end = max(chunk_start + 0.1, chunk[-1].end - clip_start_time)

            for active_w in chunk:
                w_start = max(0.0, active_w.start - clip_start_time)
                w_end = max(w_start + 0.08, active_w.end - clip_start_time)
                formatted_tokens = []
                for tok in chunk:
                    if tok.idx == active_w.idx:
                        color = "&H0000FFFF&" if tok.highlight else "&H0000FF7F&"
                        formatted_tokens.append(f"{{\\c{color}\\fscx112\\fscy112}}{tok.word}{{\\r}}")
                    elif tok.highlight:
                        formatted_tokens.append(f"{{\\c&H0000D7FF&}}{tok.word}{{\\r}}")
                    else:
                        formatted_tokens.append(tok.word)
                text_line = " ".join(formatted_tokens)
                lines.append(
                    f"Dialogue: 0,{_format_ass_time(w_start)},{_format_ass_time(w_end)},Hormozi,,0,0,0,,{text_line}"
                )

            # Ensure no gap between words if needed
            _ = chunk_start, chunk_end

        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return output_path

