"""Unit tests for timestamp validation, word snapping, overlap removal, and score-to-grade conversion."""

from app.pipeline.clipping import (
    RawClipCandidate,
    ValidatedClip,
    detect_clips_heuristic,
    interval_overlap_ratio,
    remove_overlapping_clips,
    score_to_grade,
    snap_boundaries_to_words,
    validate_and_rank_candidates,
)


def test_score_to_grade_boundaries():
    assert score_to_grade(98) == "A+"
    assert score_to_grade(94) == "A+"
    assert score_to_grade(90) == "A"
    assert score_to_grade(85) == "A-"
    assert score_to_grade(80) == "B+"
    assert score_to_grade(74) == "B"
    assert score_to_grade(69) == "B-"
    assert score_to_grade(63) == "C+"
    assert score_to_grade(57) == "C"
    assert score_to_grade(40) == "D"


def test_overlap_ratio_and_dedup_keeps_best_score():
    assert interval_overlap_ratio(10, 30, 20, 40) == 0.5
    assert interval_overlap_ratio(10, 30, 35, 50) == 0.0

    def _clip(title: str, s: float, e: float, score: int) -> ValidatedClip:
        return ValidatedClip(
            rank=0, title=title, title_options=[title], description="", hashtags=[],
            start_time=s, end_time=e, duration_sec=e - s,
            overall_score=score, hook_score=score, flow_score=score, value_score=score,
            hook_grade=score_to_grade(score), flow_grade=score_to_grade(score), value_grade=score_to_grade(score),
            hook_sentence="", reason="",
        )

    c1 = _clip("Weaker Overlap", 10.0, 35.0, 72)
    c2 = _clip("Stronger Primary", 12.0, 37.0, 91)
    c3 = _clip("Distinct Moment", 55.0, 80.0, 85)
    kept = remove_overlapping_clips([c1, c2, c3], max_overlap=0.45)
    assert [c.title for c in kept] == ["Stronger Primary", "Distinct Moment"]


def test_snap_boundaries_never_cuts_mid_word():
    words = [
        {"word": "First", "start": 0.5, "end": 1.0},
        {"word": "thought.", "start": 1.1, "end": 1.8},
        {"word": "Here", "start": 2.4, "end": 2.8},
        {"word": "is", "start": 2.9, "end": 3.1},
        {"word": "the", "start": 3.2, "end": 3.4},
        {"word": "big", "start": 3.5, "end": 3.9},
        {"word": "secret!", "start": 4.0, "end": 4.7},
        {"word": "And", "start": 5.3, "end": 5.6},
        {"word": "more.", "start": 5.7, "end": 6.4},
    ]
    # Pretend mid-word targets 2.65s and 4.4s -> should snap cleanly to word/sentence edges around 2.4s and 4.7s
    words_long = list(words)
    t = 7.0
    for i in range(20):
        words_long.append({"word": f"word{i}" + ("." if i == 19 else ""), "start": t, "end": t + 0.8})
        t += 1.0
    s, e = snap_boundaries_to_words(2.65, 22.4, words_long, video_duration=40.0, min_duration=15.0, max_duration=30.0)
    assert s <= 2.45
    assert s >= 2.2
    assert e >= 22.0
    assert 15.0 <= (e - s) <= 30.0


def test_validate_and_rank_filters_invalid_and_sorts():
    words = [
        {"word": "Wait", "start": float(i), "end": float(i) + 0.6} if i % 5 == 0 else {"word": "ok.", "start": float(i), "end": float(i) + 0.6}
        for i in range(120)
    ]
    raw = [
        RawClipCandidate(
            title="Reversed", start_time=50, end_time=20, hook_sentence="x", reason="bad",
            overall_score=99, hook_score=99, flow_score=99, value_score=99,
        ),
        RawClipCandidate(
            title="Second Best", start_time=5, end_time=30, hook_sentence="Wait", reason="good",
            overall_score=82, hook_score=80, flow_score=82, value_score=84,
        ),
        RawClipCandidate(
            title="Top Pick", start_time=60, end_time=88, hook_sentence="Wait", reason="best",
            overall_score=93, hook_score=95, flow_score=90, value_score=91,
        ),
    ]
    out = validate_and_rank_candidates(
        raw, words, video_duration=120.0, min_duration=15, max_duration=45,
        target_count=5, platform="YouTube Shorts", focus_preset="Viral moments",
    )
    assert len(out) == 2
    assert out[0].title == "Top Pick" and out[0].rank == 1 and out[0].hook_grade == "A+"
    assert out[1].title == "Second Best" and out[1].rank == 2


def test_detect_clips_heuristic_returns_ranked_non_overlapping_clips():
    sample_texts = [
        "Why does nobody talk about the biggest mistake new founders make?",
        "They spend six months building features before talking to a single user.",
        "Here is the surprising truth we discovered after launching fast.",
        "Actually listen to what customers complain about on day one!",
        "Never guess what your market wants when real feedback is free.",
        "That single habit saved us months of wasted engineering effort.",
    ]
    segments = []
    words = []
    t = 0.0
    for idx in range(24):
        txt = sample_texts[idx % len(sample_texts)]
        toks = txt.split()
        seg_start = t
        for tok in toks:
            words.append({"word": tok, "start": round(t, 2), "end": round(t + 0.42, 2)})
            t += 0.48
        segments.append({"index": idx, "start": round(seg_start, 2), "end": round(t, 2), "text": txt})
        t += 0.55

    signals = {
        "energy_peaks": [{"time": 12.0, "energy": 0.9}, {"time": 55.0, "energy": 0.95}, {"time": 95.0, "energy": 0.85}],
        "scene_changes": [15.0, 58.0, 98.0],
        "silences": [],
    }
    clips = detect_clips_heuristic(
        segments,
        words,
        signals,
        video_duration=t,
        min_duration=15,
        max_duration=45,
        target_count=4,
        platform="YouTube Shorts",
        focus_preset="Viral moments",
    )
    assert len(clips) >= 2
    assert [c.rank for c in clips] == list(range(1, len(clips) + 1))
    scores = [c.overall_score for c in clips]
    assert scores == sorted(scores, reverse=True)
    for c in clips:
        assert 15.0 <= c.duration_sec <= 45.0
        assert c.hook_grade and c.flow_grade and c.value_grade
    for i in range(len(clips)):
        for j in range(i + 1, len(clips)):
            assert interval_overlap_ratio(clips[i].start_time, clips[i].end_time, clips[j].start_time, clips[j].end_time) <= 0.45
