"""Caption grouping (3–5 words), animated ASS subtitle generation (3 presets), and SRT export."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable


def group_words_into_cues(
    words: list[dict],
    clip_start: float,
    clip_end: float,
    *,
    min_words: int = 3,
    max_words: int = 5,
    max_pause_sec: float = 0.65,
) -> list[dict]:
    """Slice transcript words inside [clip_start, clip_end] into 3–5 word caption cues relative to 0.0."""
    sliced: list[dict] = []
    for w in words:
        ws = float(w["start"])
        we = float(w["end"])
        if we <= clip_start + 0.02 or ws >= clip_end - 0.02:
            continue
        rel_s = max(0.0, round(ws - clip_start, 3))
        rel_e = min(round(clip_end - clip_start, 3), round(we - clip_start, 3))
        if rel_e <= rel_s:
            rel_e = round(rel_s + 0.06, 3)
        token = str(w.get("word") or "").strip()
        if token:
            sliced.append({"word": token, "start": rel_s, "end": rel_e})

    if not sliced:
        return []

    cues: list[dict] = []
    bucket: list[dict] = []

    def _flush() -> None:
        if not bucket:
            return
        cues.append(
            {
                "start": bucket[0]["start"],
                "end": bucket[-1]["end"],
                "text": " ".join(item["word"] for item in bucket),
                "words": list(bucket),
            }
        )
        bucket.clear()

    for idx, item in enumerate(sliced):
        bucket.append(item)
        text = item["word"]
        ends_sentence = text.endswith((".", "!", "?"))
        ends_clause = text.endswith((",", ";", ":"))
        next_gap = (
            (sliced[idx + 1]["start"] - item["end"]) if idx + 1 < len(sliced) else 999.0
        )
        if (
            len(bucket) >= max_words
            or (ends_sentence and len(bucket) >= 1)
            or (ends_clause and len(bucket) >= min_words)
            or (next_gap >= max_pause_sec and len(bucket) >= 1)
        ):
            _flush()

    _flush()

    # Merge any trailing single orphan word if it's short and close to the previous cue
    if len(cues) >= 2 and len(cues[-1]["words"]) == 1:
        prev = cues[-2]
        last = cues[-1]
        if len(prev["words"]) < max_words and (last["start"] - prev["end"]) < 0.4:
            prev["words"].extend(last["words"])
            prev["end"] = last["end"]
            prev["text"] = " ".join(w["word"] for w in prev["words"])
            cues.pop()

    return cues


def format_ass_time(seconds: float) -> str:
    """Format seconds as H:MM:SS.cc (centiseconds) for ASS subtitles."""
    sec = max(0.0, seconds)
    total_cs = int(round(sec * 100))
    cs = total_cs % 100
    total_s = total_cs // 100
    s = total_s % 60
    total_m = total_s // 60
    m = total_m % 60
    h = total_m // 60
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def format_srt_time(seconds: float) -> str:
    """Format seconds as HH:MM:SS,mmm for SRT subtitles."""
    sec = max(0.0, seconds)
    total_ms = int(round(sec * 1000))
    ms = total_ms % 1000
    total_s = total_ms // 1000
    s = total_s % 60
    total_m = total_s // 60
    m = total_m % 60
    h = total_m // 60
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _escape_ass_text(text: str) -> str:
    return text.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ").strip()


def _sync_words_with_edited_text(cue: dict) -> list[dict]:
    """If the user edited cue.text in the editor, redistribute word timestamps evenly across edited words."""
    edited_tokens = [t for t in str(cue.get("text") or "").strip().split() if t]
    orig_words = cue.get("words") or []
    orig_tokens = [str(w.get("word") or "").strip() for w in orig_words if str(w.get("word") or "").strip()]
    if edited_tokens and edited_tokens == orig_tokens and orig_words:
        return orig_words
    if not edited_tokens:
        return []
    start = float(cue["start"])
    end = max(start + 0.15, float(cue["end"]))
    span = end - start
    step = span / len(edited_tokens)
    return [
        {
            "word": tok,
            "start": round(start + i * step, 3),
            "end": round(start + (i + 1) * step, 3),
        }
        for i, tok in enumerate(edited_tokens)
    ]


def generate_ass(
    cues: Iterable[dict],
    *,
    style: str = "hormozi",
    font_size: int = 72,
    margin_v: int = 280,
    play_res_x: int = 1080,
    play_res_y: int = 1920,
) -> str:
    """Generate 1080x1920 animated word-by-word ASS subtitles.

    Presets:
    - hormozi: bold uppercase white text, currently spoken word highlighted bright yellow (&H0000FFFF&)
    - minimal_white: clean mixed-case white caption with subtle soft dark shadow and subtle active emphasis
    - karaoke: bold uppercase with progressive ASS \\kf karaoke fill sweep from white to vibrant yellow
    """
    norm_style = style.lower().strip()
    if norm_style == "minimal_white":
        font_name = "Helvetica"
        bold = -1
        outline = 3
        shadow = 2
        primary = "&H00FFFFFF"
        secondary = "&H00B5B5B5"
        eff_size = max(40, int(font_size * 0.85))
    elif norm_style == "karaoke":
        font_name = "Arial Black"
        bold = -1
        outline = 6
        shadow = 4
        primary = "&H0000E5FF"   # filled yellow (BGR)
        secondary = "&H00FFFFFF" # unfilled white
        eff_size = font_size
    else:
        norm_style = "hormozi"
        font_name = "Arial Black"
        bold = -1
        outline = 7
        shadow = 4
        primary = "&H00FFFFFF"
        secondary = "&H0000E5FF"
        eff_size = font_size

    header = f"""[Script Info]
Title: ClipAgent Animated Captions
ScriptType: v4.00+
WrapStyle: 0
ScaledBorderAndShadow: yes
PlayResX: {play_res_x}
PlayResY: {play_res_y}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font_name},{eff_size},{primary},{secondary},&H00000000,&H80000000,{bold},0,0,0,100,100,1,0,1,{outline},{shadow},2,70,70,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines: list[str] = [header.rstrip("\n")]

    for cue in cues:
        words = _sync_words_with_edited_text(cue)
        if not words:
            continue
        cue_start = float(cue["start"])
        cue_end = max(cue_start + 0.1, float(cue["end"]))

        if norm_style == "karaoke":
            parts: list[str] = []
            for w in words:
                dur_cs = max(5, int(round((float(w["end"]) - float(w["start"])) * 100)))
                token = _escape_ass_text(str(w["word"]).upper())
                parts.append(f"{{\\kf{dur_cs}}}{token}")
            joined = " ".join(parts)
            lines.append(
                f"Dialogue: 0,{format_ass_time(cue_start)},{format_ass_time(cue_end)},Default,,0,0,0,,{joined}"
            )
            continue

        # Per-word active highlight events (hormozi & minimal_white)
        for active_idx, active_w in enumerate(words):
            ev_start = float(active_w["start"]) if active_idx > 0 else cue_start
            ev_end = (
                float(words[active_idx + 1]["start"])
                if active_idx + 1 < len(words)
                else cue_end
            )
            if ev_end <= ev_start:
                ev_end = ev_start + 0.05

            rendered_tokens: list[str] = []
            for j, w in enumerate(words):
                raw_tok = _escape_ass_text(str(w["word"]))
                tok = raw_tok.upper() if norm_style == "hormozi" else raw_tok
                if j == active_idx:
                    if norm_style == "hormozi":
                        # Bright yellow (&H0000E5FF&) + subtle pop scale
                        rendered_tokens.append(
                            f"{{\\c&H0000E5FF&\\fscx110\\fscy110}}{tok}{{\\c&H00FFFFFF&\\fscx100\\fscy100}}"
                        )
                    else:
                        rendered_tokens.append(f"{{\\c&H00E8F9FF&\\b1}}{tok}{{\\c&H00FFFFFF&\\b0}}")
                else:
                    rendered_tokens.append(tok)

            lines.append(
                f"Dialogue: 0,{format_ass_time(ev_start)},{format_ass_time(ev_end)},Default,,0,0,0,,{' '.join(rendered_tokens)}"
            )

    return "\n".join(lines) + "\n"


def generate_srt(cues: Iterable[dict]) -> str:
    """Generate clean standard SRT subtitle file from caption cues."""
    blocks: list[str] = []
    idx = 1
    for cue in cues:
        text = str(cue.get("text") or "").strip()
        if not text:
            continue
        start = float(cue["start"])
        end = max(start + 0.1, float(cue["end"]))
        blocks.append(f"{idx}\n{format_srt_time(start)} --> {format_srt_time(end)}\n{text}")
        idx += 1
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def write_caption_files(
    cues: Iterable[dict],
    ass_path: Path,
    srt_path: Path,
    *,
    style: str = "hormozi",
    font_size: int = 72,
    margin_v: int = 280,
) -> tuple[Path, Path]:
    ass_path.parent.mkdir(parents=True, exist_ok=True)
    srt_path.parent.mkdir(parents=True, exist_ok=True)
    ass_path.write_text(
        generate_ass(cues, style=style, font_size=font_size, margin_v=margin_v),
        encoding="utf-8",
    )
    srt_path.write_text(generate_srt(cues), encoding="utf-8")
    return ass_path, srt_path
