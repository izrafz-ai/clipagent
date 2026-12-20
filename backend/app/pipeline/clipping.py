"""AI clip detection (Gemini structured outputs + failover + heuristic fallback), validation, snapping, dedup, and grading."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Optional

from pydantic import BaseModel, Field

from app.config import Settings


class RawClipCandidate(BaseModel):
    title: str = Field(description="Punchy, curiosity-driven short-form title (max 70 chars).")
    title_options: list[str] = Field(
        default_factory=list,
        description="3 distinct engaging title options for YouTube Shorts / TikTok / Reels.",
    )
    description: str = Field(
        default="", description="Short engaging social post description (1-2 sentences)."
    )
    hashtags: list[str] = Field(
        default_factory=list, description="5 to 8 relevant hashtags without spaces."
    )
    start_time: float = Field(description="Start timestamp in seconds (must align to start of a sentence/word).")
    end_time: float = Field(description="End timestamp in seconds (must align to end of a complete thought).")
    hook_sentence: str = Field(description="Opening spoken hook line verbatim from the clip.")
    reason: str = Field(description="Concise 1-2 sentence explanation of why this moment works as a short.")
    overall_score: int = Field(ge=1, le=100)
    hook_score: int = Field(ge=1, le=100)
    flow_score: int = Field(ge=1, le=100)
    value_score: int = Field(ge=1, le=100)


class CandidateListResponse(BaseModel):
    clips: list[RawClipCandidate]


@dataclass
class ValidatedClip:
    rank: int
    title: str
    title_options: list[str]
    description: str
    hashtags: list[str]
    start_time: float
    end_time: float
    duration_sec: float
    overall_score: int
    hook_score: int
    flow_score: int
    value_score: int
    hook_grade: str
    flow_grade: str
    value_grade: str
    hook_sentence: str
    reason: str


def score_to_grade(score: int) -> str:
    """Convert numeric 0–100 score to letter grade."""
    s = max(0, min(100, int(round(score))))
    if s >= 94:
        return "A+"
    if s >= 88:
        return "A"
    if s >= 83:
        return "A-"
    if s >= 78:
        return "B+"
    if s >= 73:
        return "B"
    if s >= 68:
        return "B-"
    if s >= 62:
        return "C+"
    if s >= 55:
        return "C"
    return "D"


def snap_boundaries_to_words(
    start_time: float,
    end_time: float,
    words: list[dict],
    *,
    video_duration: float,
    min_duration: float,
    max_duration: float,
    silences: Optional[list[dict]] = None,
) -> tuple[float, float]:
    """Snap clip boundaries to clean word/sentence/pause edges so audio never cuts mid-word."""
    clamped_start = max(0.0, min(start_time, max(0.0, video_duration - 1.0)))
    clamped_end = max(clamped_start + 1.0, min(end_time, video_duration))

    if not words:
        dur = clamped_end - clamped_start
        if dur > max_duration:
            clamped_end = clamped_start + max_duration
        return round(clamped_start, 3), round(clamped_end, 3)

    # Prefer snapping start to the beginning of a word right after a sentence end or pause
    def _is_sentence_start(idx: int) -> bool:
        if idx == 0:
            return True
        prev_txt = str(words[idx - 1]["word"]).strip()
        gap = float(words[idx]["start"]) - float(words[idx - 1]["end"])
        return prev_txt.endswith((".", "!", "?")) or gap >= 0.45

    def _is_sentence_end(idx: int) -> bool:
        if idx == len(words) - 1:
            return True
        txt = str(words[idx]["word"]).strip()
        gap = float(words[idx + 1]["start"]) - float(words[idx]["end"])
        return txt.endswith((".", "!", "?")) or gap >= 0.45

    # Pick nearest word start within 3.5s (strongly preferring sentence/pause start)
    best_s_idx = min(range(len(words)), key=lambda i: abs(float(words[i]["start"]) - clamped_start))
    best_s_cost = float("inf")
    for i, w in enumerate(words):
        dist = abs(float(w["start"]) - clamped_start)
        if dist <= 4.0:
            cost = dist - (1.8 if _is_sentence_start(i) else 0.0)
            if cost < best_s_cost:
                best_s_cost = cost
                best_s_idx = i

    snapped_start = max(0.0, float(words[best_s_idx]["start"]) - 0.08)

    # Pick end word ensuring duration stays within [min_duration, max_duration] where possible
    target_end = clamped_end
    best_e_idx = None
    best_e_cost = float("inf")
    for i in range(best_s_idx, len(words)):
        w_end = float(words[i]["end"])
        dur = w_end - snapped_start
        if dur < min_duration - 0.5:
            continue
        if dur > max_duration + 0.5:
            break
        dist = abs(w_end - target_end)
        cost = dist - (2.2 if _is_sentence_end(i) else 0.0)
        if cost < best_e_cost:
            best_e_cost = cost
            best_e_idx = i

    if best_e_idx is None:
        # Fallback: closest word end at least min_duration after snapped_start, capped by max_duration
        for i in range(best_s_idx, len(words)):
            w_end = float(words[i]["end"])
            if w_end - snapped_start >= min_duration:
                best_e_idx = i
                if w_end - snapped_start <= max_duration:
                    break
        if best_e_idx is None:
            best_e_idx = len(words) - 1

    snapped_end = min(video_duration, float(words[best_e_idx]["end"]) + 0.12)

    # Gently pull end into trailing silence midpoint if available right after word end
    if silences:
        for sil in silences:
            if float(words[best_e_idx]["end"]) - 0.1 <= sil["start"] <= snapped_end + 0.35:
                mid = (sil["start"] + min(sil["end"], sil["start"] + 0.35)) / 2.0
                if min_duration <= (mid - snapped_start) <= max_duration:
                    snapped_end = min(video_duration, mid)
                break

    if snapped_end - snapped_start > max_duration:
        # Hard-cap to last word ending inside max_duration
        cap_idx = best_e_idx
        while cap_idx > best_s_idx and float(words[cap_idx]["end"]) - snapped_start > max_duration:
            cap_idx -= 1
        snapped_end = min(video_duration, float(words[cap_idx]["end"]) + 0.05)

    return round(snapped_start, 3), round(snapped_end, 3)


def interval_overlap_ratio(a_start: float, a_end: float, b_start: float, b_end: float) -> float:
    """Return max(intersection / len_a, intersection / len_b) to catch nested near-duplicates."""
    inter = max(0.0, min(a_end, b_end) - max(a_start, b_start))
    if inter <= 0:
        return 0.0
    len_a = max(0.001, a_end - a_start)
    len_b = max(0.001, b_end - b_start)
    return max(inter / len_a, inter / len_b)


def remove_overlapping_clips(clips: list[ValidatedClip], max_overlap: float = 0.45) -> list[ValidatedClip]:
    """Keep highest-scoring clips and drop heavily overlapping near-duplicates."""
    ordered = sorted(clips, key=lambda c: (c.overall_score, c.hook_score), reverse=True)
    kept: list[ValidatedClip] = []
    for cand in ordered:
        if any(
            interval_overlap_ratio(cand.start_time, cand.end_time, k.start_time, k.end_time) > max_overlap
            for k in kept
        ):
            continue
        kept.append(cand)
    return kept


def _clean_hashtags(raw_tags: list[str], focus_preset: str, platform: str) -> list[str]:
    tags: list[str] = []
    for t in raw_tags:
        slug = re.sub(r"[^a-zA-Z0-9]", "", str(t).lstrip("#"))
        if slug:
            tag = f"#{slug}"
            if tag.lower() not in {x.lower() for x in tags}:
                tags.append(tag)
    defaults = ["#shorts", "#viralclips", "#podcastclips"] if "YouTube" in platform else ["#fyp", "#viral", "#clips"]
    for d in defaults:
        if len(tags) < 6 and d.lower() not in {x.lower() for x in tags}:
            tags.append(d)
    if focus_preset and len(tags) < 7:
        fp = "#" + re.sub(r"[^a-zA-Z0-9]", "", focus_preset.lower())
        if len(fp) > 2 and fp.lower() not in {x.lower() for x in tags}:
            tags.append(fp)
    return tags[:8]


def _extract_opening_sentence(words: list[dict], start: float, end: float) -> str:
    clipped = [w["word"] for w in words if float(w["end"]) > start and float(w["start"]) < end][:18]
    text = " ".join(clipped).strip()
    return text if text else "(Spoken moment)"


def validate_and_rank_candidates(
    raw_candidates: list[RawClipCandidate],
    words: list[dict],
    *,
    video_duration: float,
    min_duration: float,
    max_duration: float,
    target_count: int,
    platform: str,
    focus_preset: str,
    silences: Optional[list[dict]] = None,
) -> list[ValidatedClip]:
    """Deterministically validate, snap, deduplicate, grade, and rank AI/heuristic candidates."""
    validated: list[ValidatedClip] = []
    eff_min = min(float(min_duration), max(5.0, video_duration - 0.5))
    eff_max = min(float(max_duration), max(eff_min, video_duration))

    for raw in raw_candidates:
        if raw.end_time <= raw.start_time:
            continue
        if raw.start_time >= video_duration - 2.0 or raw.end_time <= 1.0:
            continue
        s, e = snap_boundaries_to_words(
            raw.start_time,
            raw.end_time,
            words,
            video_duration=video_duration,
            min_duration=eff_min,
            max_duration=eff_max,
            silences=silences,
        )
        dur = round(e - s, 2)
        if dur < eff_min - 1.0 or dur > eff_max + 1.0:
            continue

        title = raw.title.strip()[:85] or "Highlight Moment"
        opts = [t.strip()[:85] for t in raw.title_options if t.strip()]
        if not opts:
            opts = [
                title,
                f"Wait for the end — {title}",
                f"The moment everyone is talking about: {title}"[:85],
            ]
        elif title not in opts:
            opts = [title] + opts[:2]

        hook_text = raw.hook_sentence.strip() or _extract_opening_sentence(words, s, e)
        desc = raw.description.strip() or f"{hook_text[:140]} Watch the full breakdown."
        tags = _clean_hashtags(raw.hashtags, focus_preset, platform)

        h_score = max(1, min(100, int(raw.hook_score)))
        f_score = max(1, min(100, int(raw.flow_score)))
        v_score = max(1, min(100, int(raw.value_score)))
        o_score = max(1, min(100, int(round(0.42 * h_score + 0.28 * f_score + 0.30 * v_score if raw.overall_score <= 0 else raw.overall_score))))

        validated.append(
            ValidatedClip(
                rank=0,
                title=title,
                title_options=opts[:3],
                description=desc,
                hashtags=tags,
                start_time=s,
                end_time=e,
                duration_sec=dur,
                overall_score=o_score,
                hook_score=h_score,
                flow_score=f_score,
                value_score=v_score,
                hook_grade=score_to_grade(h_score),
                flow_grade=score_to_grade(f_score),
                value_grade=score_to_grade(v_score),
                hook_sentence=hook_text,
                reason=raw.reason.strip() or "Strong self-contained speaking moment with clear takeaway.",
            )
        )

    deduped = remove_overlapping_clips(validated, max_overlap=0.45)
    deduped.sort(key=lambda c: (c.overall_score, c.hook_score, c.value_score), reverse=True)
    final = deduped[:target_count]
    for idx, item in enumerate(final, start=1):
        item.rank = idx
    return final


def _build_windows(segments: list[dict], window_sec: float = 360.0, overlap_sec: float = 45.0) -> list[tuple[float, float, list[dict]]]:
    if not segments:
        return []
    total_end = float(segments[-1]["end"])
    if total_end <= window_sec + 30.0:
        return [(0.0, total_end, segments)]
    windows: list[tuple[float, float, list[dict]]] = []
    start = 0.0
    step = max(60.0, window_sec - overlap_sec)
    while start < total_end:
        end = min(total_end, start + window_sec)
        win_segs = [s for s in segments if float(s["end"]) > start and float(s["start"]) < end]
        if win_segs:
            windows.append((start, end, win_segs))
        if end >= total_end:
            break
        start += step
    return windows


def _format_signals_for_window(signals: dict, start: float, end: float) -> str:
    peaks = [p for p in (signals.get("energy_peaks") or []) if start <= p["time"] <= end]
    scenes = [t for t in (signals.get("scene_changes") or []) if start <= t <= end]
    peak_str = ", ".join(f"{p['time']:.0f}s({p['energy']:.2f})" for p in peaks[:20]) or "none"
    scene_str = ", ".join(f"{t:.0f}s" for t in scenes[:20]) or "none"
    return f"Loudness peaks (time/rel_energy): {peak_str}\nScene cuts: {scene_str}"


def _is_transient_error(exc: Exception) -> bool:
    low = str(exc).lower()
    return any(k in low for k in ("503", "429", "service_unavailable", "high demand", "rate limit", "resource_exhausted", "quota"))


def detect_clips_heuristic(
    segments: list[dict],
    words: list[dict],
    signals: dict,
    *,
    video_duration: float,
    min_duration: int,
    max_duration: int,
    target_count: int,
    platform: str,
    focus_preset: str,
) -> list[ValidatedClip]:
    """Transparent deterministic fallback when GEMINI_API_KEY is missing or unreachable."""
    hook_keywords = {
        "why", "how", "secret", "never", "always", "mistake", "crazy", "insane", "truth",
        "actually", "stop", "listen", "surprising", "funny", "wild", "wrong", "best", "worst",
        "shocking", "problem", "solution", "biggest", "nobody", "everyone", "imagine",
    }
    energy_times = [p["time"] for p in (signals.get("energy_peaks") or [])]
    scene_times = list(signals.get("scene_changes") or [])

    target_dur = max(float(min_duration), min(float(max_duration), (min_duration + max_duration) / 2.0))
    candidates: list[RawClipCandidate] = []
    if not segments:
        return []

    # Build sliding windows anchored on each segment start
    for i in range(len(segments)):
        s_start = float(segments[i]["start"])
        if s_start + min_duration > video_duration + 0.5:
            break
        acc_text_parts: list[str] = []
        j = i
        s_end = s_start
        while j < len(segments) and (float(segments[j]["end"]) - s_start) <= max_duration:
            acc_text_parts.append(str(segments[j]["text"]).strip())
            s_end = float(segments[j]["end"])
            j += 1
            if (s_end - s_start) >= target_dur:
                break
        dur = s_end - s_start
        if dur < min_duration:
            continue

        full_text = " ".join(acc_text_parts)
        first_sentence = acc_text_parts[0] if acc_text_parts else full_text[:100]
        low_first = first_sentence.lower()
        low_full = full_text.lower()

        word_count = len(full_text.split())
        wps = word_count / max(dur, 1.0)
        q_count = full_text.count("?")
        ex_count = full_text.count("!")
        kw_hits = sum(1 for kw in hook_keywords if f" {kw} " in f" {low_first} ")
        all_kw_hits = sum(1 for kw in hook_keywords if f" {kw} " in f" {low_full} ")
        peak_hits = sum(1 for t in energy_times if s_start <= t <= s_end)
        scene_hits = sum(1 for t in scene_times if s_start <= t <= s_end)

        hook_score = min(95, max(52, int(58 + kw_hits * 9 + ("?" in first_sentence) * 10 + ("!" in first_sentence) * 7 + min(peak_hits, 3) * 4)))
        flow_score = min(93, max(55, int(60 + min(wps, 3.6) * 6 + min(scene_hits, 3) * 3 + (1 if full_text.rstrip().endswith((".", "!", "?")) else -5))))
        value_score = min(94, max(52, int(56 + all_kw_hits * 4 + q_count * 4 + ex_count * 3 + min(peak_hits, 3) * 3)))
        overall = int(round(0.42 * hook_score + 0.28 * flow_score + 0.30 * value_score))

        # Concise readable title from opening words
        title_words = [re.sub(r"[^a-zA-Z0-9'’-]", "", w) for w in first_sentence.split()[:8]]
        title_words = [w for w in title_words if w]
        title = " ".join(title_words).capitalize() or f"Key Moment at {int(s_start)}s"
        if len(title) > 64:
            title = title[:61].rsplit(" ", 1)[0] + "…"

        reasons = []
        if "?" in first_sentence:
            reasons.append("opens with a curiosity question")
        if peak_hits:
            reasons.append(f"{peak_hits} audio energy peak(s)")
        if scene_hits:
            reasons.append(f"{scene_hits} visual cut(s)")
        if all_kw_hits:
            reasons.append("strong hook/payoff phrasing")
        reason_str = (
            f"Heuristic pick ({', '.join(reasons) if reasons else 'dense self-contained speech segment'})."
        )

        candidates.append(
            RawClipCandidate(
                title=title,
                title_options=[title, f"Don't miss this: {title}"[:80], f"{title} ({focus_preset})"[:80]],
                description=f"{first_sentence[:140]}",
                hashtags=[],
                start_time=s_start,
                end_time=s_end,
                hook_sentence=first_sentence[:180],
                reason=reason_str,
                overall_score=overall,
                hook_score=hook_score,
                flow_score=flow_score,
                value_score=value_score,
            )
        )

    return validate_and_rank_candidates(
        candidates,
        words,
        video_duration=video_duration,
        min_duration=min_duration,
        max_duration=max_duration,
        target_count=target_count,
        platform=platform,
        focus_preset=focus_preset,
        silences=signals.get("silences"),
    )


def detect_clips_with_gemini(
    segments: list[dict],
    words: list[dict],
    signals: dict,
    settings: Settings,
    *,
    video_duration: float,
    prompt: str,
    platform: str,
    focus_preset: str,
    min_duration: int,
    max_duration: int,
    target_count: int,
) -> tuple[list[ValidatedClip], str, str]:
    """Analyze overlapping transcript windows with Gemini API (official google-genai SDK).

    Returns (clips, analysis_mode, model_used). Falls back to labeled heuristic mode if no API key or error.
    """
    if not settings.gemini_api_key:
        clips = detect_clips_heuristic(
            segments, words, signals,
            video_duration=video_duration,
            min_duration=min_duration,
            max_duration=max_duration,
            target_count=target_count,
            platform=platform,
            focus_preset=focus_preset,
        )
        return clips, "heuristic", "heuristic-no-api-key"

    from google import genai

    client = genai.Client(
        api_key=settings.gemini_api_key,
        http_options={"timeout": 45000, "retry_options": {"attempts": 1}},
    )
    schema = CandidateListResponse.model_json_schema()
    windows = _build_windows(segments)
    per_window_target = max(target_count, min(12, int((target_count / max(1, len(windows))) + 4)))
    min_desired = min(target_count, max(5, int(video_duration // 50))) if video_duration >= 180 else min(target_count, 3)
    candidate_models = [settings.gemini_model] + [
        m for m in settings.gemini_fallback_models if m != settings.gemini_model
    ]

    all_raw: list[RawClipCandidate] = []
    used_models: list[str] = []

    system_prompt = (
        "You are ClipAgent, an expert short-form video editor and viral clip strategist. "
        "Select ONLY self-contained moments from the provided timestamped transcript with:\n"
        "1. A strong opening hook in the first 2 seconds (curiosity, tension, surprise, bold claim, or laugh).\n"
        "2. Clean narrative flow from a complete beginning to a clear payoff/ending.\n"
        "3. High value, quotability, relatability, or shareability.\n"
        f"4. Strict duration between {min_duration}s and {max_duration}s.\n"
        "5. Exact timestamps copied from the transcript bounds (never invent timestamps outside the window).\n"
        "Return JSON matching the exact schema only."
    )

    for w_start, w_end, win_segs in windows:
        transcript_lines = [
            f"[{float(s['start']):.2f}s - {float(s['end']):.2f}s] {s['text']}"
            for s in win_segs
        ]
        signal_summary = _format_signals_for_window(signals, w_start, w_end)
        user_msg = (
            f"Platform: {platform}\n"
            f"Focus preset: {focus_preset}\n"
            f"User instruction: {prompt}\n"
            f"Window: {w_start:.1f}s to {w_end:.1f}s (total video duration: {video_duration:.1f}s)\n"
            f"Return between {min_desired} and {per_window_target} distinct non-overlapping clip candidates, each strictly between {min_duration}s and {max_duration}s.\n\n"
            f"Audio/Visual Signals:\n{signal_summary}\n\n"
            f"Transcript:\n" + "\n".join(transcript_lines)
        )

        parsed_ok = False
        for model_name in candidate_models:
            try:
                interaction = client.interactions.create(
                    model=model_name,
                    system_instruction=system_prompt,
                    input=user_msg,
                    store=False,
                    generation_config={"thinking_level": "low"},
                    response_format={
                        "type": "text",
                        "mime_type": "application/json",
                        "schema": schema,
                    },
                )
                raw_text = (interaction.output_text or "").strip()
                parsed = CandidateListResponse.model_validate_json(raw_text)
                all_raw.extend(parsed.clips)
                used_models.append(model_name)
                parsed_ok = True
                break
            except Exception as exc:
                if _is_transient_error(exc) and model_name != candidate_models[-1]:
                    continue
                # Non-transient invalid JSON / schema error: skip window gracefully instead of crashing
                try:
                    # One quick JSON repair attempt on same model
                    if "json" in str(exc).lower() or "validation" in str(exc).lower():
                        retry = client.interactions.create(
                            model=model_name,
                            system_instruction=system_prompt,
                            input=user_msg + f"\n\nFix invalid JSON error: {str(exc)[:500]}",
                            store=False,
                            response_format={"type": "text", "mime_type": "application/json", "schema": schema},
                        )
                        parsed = CandidateListResponse.model_validate_json((retry.output_text or "").strip())
                        all_raw.extend(parsed.clips)
                        used_models.append(model_name)
                        parsed_ok = True
                except Exception:
                    pass
                break

        if not parsed_ok:
            continue

    if all_raw:
        validated = validate_and_rank_candidates(
            all_raw,
            words,
            video_duration=video_duration,
            min_duration=min_duration,
            max_duration=max_duration,
            target_count=target_count,
            platform=platform,
            focus_preset=focus_preset,
            silences=signals.get("silences"),
        )
        if validated:
            # If Gemini returned fewer than the minimum desired clips on a 3+ min video, top up with non-overlapping picks
            if len(validated) < min_desired:
                extras = detect_clips_heuristic(
                    segments, words, signals,
                    video_duration=video_duration,
                    min_duration=min_duration,
                    max_duration=max_duration,
                    target_count=target_count + 4,
                    platform=platform,
                    focus_preset=focus_preset,
                )
                # Keep all Gemini picks first, then fill distinct gaps
                kept = list(validated)
                for ex in extras:
                    if len(kept) >= min(target_count, max(5, len(validated))):
                        break
                    if not any(
                        interval_overlap_ratio(ex.start_time, ex.end_time, k.start_time, k.end_time) > 0.35
                        for k in kept
                    ):
                        kept.append(ex)
                kept.sort(key=lambda c: (c.overall_score, c.hook_score), reverse=True)
                validated = kept[:target_count]
                for idx, item in enumerate(validated, start=1):
                    item.rank = idx
            model_label = ", ".join(dict.fromkeys(used_models))
            return validated, "gemini", model_label

    # Fallback gracefully if every Gemini call failed
    clips = detect_clips_heuristic(
        segments, words, signals,
        video_duration=video_duration,
        min_duration=min_duration,
        max_duration=max_duration,
        target_count=target_count,
        platform=platform,
        focus_preset=focus_preset,
    )
    return clips, "heuristic", "heuristic-gemini-unavailable"
