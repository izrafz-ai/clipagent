"""Unit tests for YuNet ONNX loader, Haar fallback, active-speaker tracking, smoothing, and FFmpeg filters."""

from pathlib import Path

import numpy as np

from app.pipeline.framing import (
    ActiveSpeakerTracker,
    YuNetFaceDetector,
    build_video_filter,
    create_default_face_detector,
    smooth_positions,
)


def _make_two_speaker_frame(left_mouth_val: int, right_mouth_val: int) -> np.ndarray:
    """Create a 360x640 BGR frame with controllable lower-face mouth intensity for two speakers."""
    frame = np.zeros((360, 640, 3), dtype=np.uint8)
    # Left face box: (80, 100, 100, 120) -> mouth y: 178..220, x: 92..168
    frame[178:220, 92:168] = left_mouth_val
    # Right face box: (460, 100, 100, 120) -> mouth y: 178..220, x: 472..548
    frame[178:220, 472:548] = right_mouth_val
    return frame


def test_yunet_detector_loads_and_handles_blank_frame():
    det = YuNetFaceDetector()
    assert det.name == "yunet"
    blank = np.zeros((360, 640, 3), dtype=np.uint8)
    assert det.detect_faces(blank) == []
    assert det.detect_primary_face_center_x(blank) is None


def test_create_default_detector_falls_back_to_haar_when_model_missing():
    det = create_default_face_detector(Path("/nonexistent/missing_yunet.onnx"))
    assert det.name == "haar"


def test_smooth_positions_deadzone_and_ema():
    vals = [0.50, 0.51, 0.52, 0.70, 0.70]
    out = smooth_positions(vals, alpha=0.25, deadzone=0.03)
    assert out[0] == 0.50
    assert out[1] == 0.50  # within deadzone
    assert out[2] == 0.50  # within deadzone
    assert out[3] == 0.55  # 0.50 + 0.25 * (0.70 - 0.50)
    assert out[4] == 0.5875  # 0.55 + 0.25 * (0.70 - 0.55)


def test_active_speaker_tracker_hysteresis_and_switch():
    tracker = ActiveSpeakerTracker(confirm_samples=2, switch_ratio=1.35, min_switch_motion=0.015)
    left_box = (80, 100, 100, 120, 0.95)
    right_box = (460, 100, 100, 120, 0.95)
    boxes = [left_box, right_box]

    # Phase 1: left speaks actively, right is still
    cx = None
    for i in range(4):
        frame = _make_two_speaker_frame(240 if i % 2 else 10, 40)
        cx = tracker.update(i, frame, boxes)
    assert tracker.saw_multi_face is True
    assert cx is not None and cx < 0.35

    # Phase 2: single frame burst on right should NOT immediately whip-pan
    cx_after_one = tracker.update(4, _make_two_speaker_frame(240, 240), boxes)
    assert cx_after_one is not None and cx_after_one < 0.35

    # Phase 3: right speaks consistently while left stays still -> switches after confirmation
    cx_final = None
    for i in range(5, 10):
        frame = _make_two_speaker_frame(20, 240 if i % 2 else 10)
        cx_final = tracker.update(i, frame, boxes)
    assert cx_final is not None and cx_final > 0.65


def test_active_speaker_ignores_tiny_background_face():
    tracker = ActiveSpeakerTracker()
    main_speaker = (80, 80, 160, 180, 0.95)  # area 28800
    tiny_bg = (500, 180, 40, 45, 0.75)  # area 1800 (< 18% of 28800)
    cx = tracker.update(0, np.zeros((360, 640, 3), dtype=np.uint8), [main_speaker, tiny_bg])
    assert tracker.saw_multi_face is False
    assert cx is not None and abs(cx - (160.0 / 640.0)) < 0.01


def test_build_video_filter_blur_fit_and_smart_crop():
    fg, is_complex = build_video_filter("blur_fit", 1280, 720)
    assert is_complex is True
    assert "boxblur" in fg and "overlay" in fg and "[vout]" in fg

    vf_smart, is_complex_smart = build_video_filter(
        "smart_crop",
        1280,
        720,
        keyframes=[(0.0, 0.25), (3.0, 0.75)],
    )
    assert is_complex_smart is False
    assert "crop=w=" in vf_smart and "if(lt(t," in vf_smart and "scale=1080:1920" in vf_smart

    vf_center, is_complex_center = build_video_filter("center_crop", 1280, 720)
    assert is_complex_center is False
    assert "if(lt(t," not in vf_center and "scale=1080:1920" in vf_center
