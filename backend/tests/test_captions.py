"""Unit tests for word cue grouping, animated ASS generation (3 presets), and SRT generation."""

from app.pipeline.captions import (
    format_ass_time,
    format_srt_time,
    generate_ass,
    generate_srt,
    group_words_into_cues,
)


def test_time_formatters():
    assert format_ass_time(65.43) == "0:01:05.43"
    assert format_srt_time(65.432) == "00:01:05,432"


def test_group_words_into_3_to_5_word_cues():
    words = [
        {"word": "This", "start": 10.0, "end": 10.3},
        {"word": "changed", "start": 10.3, "end": 10.7},
        {"word": "everything", "start": 10.7, "end": 11.2},
        {"word": "for", "start": 11.2, "end": 11.4},
        {"word": "us.", "start": 11.4, "end": 11.9},
        {"word": "Watch", "start": 12.2, "end": 12.5},
        {"word": "what", "start": 12.5, "end": 12.8},
        {"word": "happens", "start": 12.8, "end": 13.3},
        {"word": "next!", "start": 13.3, "end": 13.8},
    ]
    cues = group_words_into_cues(words, clip_start=10.0, clip_end=15.0)
    assert len(cues) == 2
    assert cues[0]["start"] == 0.0
    assert cues[0]["text"] == "This changed everything for us."
    assert len(cues[1]["words"]) == 4


def test_generate_ass_all_presets_and_srt():
    cues = [
        {
            "start": 0.0,
            "end": 1.8,
            "text": "Stop scrolling right now",
            "words": [
                {"word": "Stop", "start": 0.0, "end": 0.4},
                {"word": "scrolling", "start": 0.4, "end": 0.9},
                {"word": "right", "start": 0.9, "end": 1.3},
                {"word": "now", "start": 1.3, "end": 1.8},
            ],
        }
    ]
    hormozi = generate_ass(cues, style="hormozi", font_size=74, margin_v=300)
    assert "PlayResX: 1080" in hormozi and "PlayResY: 1920" in hormozi
    assert "&H0000E5FF&" in hormozi
    assert "STOP" in hormozi and "SCROLLING" in hormozi
    assert hormozi.count("Dialogue:") == 4

    karaoke = generate_ass(cues, style="karaoke")
    assert "\\kf" in karaoke
    assert karaoke.count("Dialogue:") == 1

    minimal = generate_ass(cues, style="minimal_white")
    assert "Helvetica" in minimal
    assert minimal.count("Dialogue:") == 4

    srt = generate_srt(cues)
    assert "1\n00:00:00,000 --> 00:00:01,800\nStop scrolling right now" in srt
