"""Framing modes: Smart Crop (OpenCV face tracking + smoothed trajectory), Center Crop, and Blur Fit."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol


class FaceDetector(Protocol):
    """Protocol allowing OpenCV or MediaPipe face detection to be swapped cleanly."""

    def detect_primary_face_center_x(self, frame_bgr) -> float | None:
        ...


class OpenCVHaarFaceDetector:
    """CPU-friendly OpenCV Haar cascade face detector (zero external model download)."""

    def __init__(self) -> None:
        import cv2

        cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        self._cascade = cv2.CascadeClassifier(cascade_path)
        self._cv2 = cv2

    def detect_primary_face_center_x(self, frame_bgr) -> float | None:
        cv2 = self._cv2
        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
        faces = self._cascade.detectMultiScale(
            gray,
            scaleFactor=1.15,
            minNeighbors=5,
            minSize=(max(36, gray.shape[1] // 18), max(36, gray.shape[0] // 12)),
        )
        if len(faces) == 0:
            return None
        # Pick the largest visible face (primary speaker)
        x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
        return float(x + w / 2.0) / float(gray.shape[1])


def smooth_positions(values: list[float], alpha: float = 0.25, deadzone: float = 0.03) -> list[float]:
    """Exponential moving average with deadzone to keep vertical framing calm and jitter-free."""
    if not values:
        return []
    out = [values[0]]
    for v in values[1:]:
        prev = out[-1]
        if abs(v - prev) < deadzone:
            out.append(prev)
        else:
            out.append(prev + alpha * (v - prev))
    return out


def compute_smart_crop_keyframes(
    video_path: Path,
    start_sec: float,
    end_sec: float,
    *,
    sample_fps: float = 1.5,
    detector: FaceDetector | None = None,
) -> list[tuple[float, float]]:
    """Sample frames inside [start_sec, end_sec] and return smoothed (rel_time_sec, norm_center_x) keyframes.

    Returns empty list when no face is found so renderer cleanly falls back to Center Crop.
    """
    import cv2

    det = detector or OpenCVHaarFaceDetector()
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return []

    raw_samples: list[tuple[float, float | None]] = []
    duration = max(0.5, end_sec - start_sec)
    step = 1.0 / max(0.5, sample_fps)
    t = 0.0
    try:
        while t <= duration and len(raw_samples) < 120:
            cap.set(cv2.CAP_PROP_POS_MSEC, (start_sec + t) * 1000.0)
            ok, frame = cap.read()
            if not ok or frame is None:
                break
            # Downscale large frames for fast detection
            h, w = frame.shape[:2]
            if w > 640:
                scale = 640.0 / w
                frame = cv2.resize(frame, (640, max(1, int(h * scale))))
            cx = det.detect_primary_face_center_x(frame)
            raw_samples.append((round(t, 2), cx))
            t += step
    finally:
        cap.release()

    detected = [(ts, cx) for ts, cx in raw_samples if cx is not None]
    if not detected:
        return []

    # Median fallback fills brief missed detections
    sorted_cx = sorted(cx for _, cx in detected)
    median_cx = sorted_cx[len(sorted_cx) // 2]

    filled: list[float] = []
    last_good = median_cx
    for _, cx in raw_samples:
        if cx is not None:
            # Outlier clamp so stray background detections don't whip-pan the camera
            if abs(cx - last_good) > 0.35 and len(detected) >= 3:
                filled.append(last_good)
            else:
                last_good = cx
                filled.append(cx)
        else:
            filled.append(last_good)

    smoothed = smooth_positions(filled, alpha=0.22, deadzone=0.035)
    # Emit compact keyframe list (max ~10 keyframes) for clean FFmpeg expression
    raw_pairs = [(raw_samples[i][0], round(smoothed[i], 4)) for i in range(len(raw_samples))]
    if len(raw_pairs) <= 10:
        return raw_pairs
    stride = max(1, len(raw_pairs) // 10)
    compact = raw_pairs[::stride]
    if compact[-1][0] != raw_pairs[-1][0]:
        compact.append(raw_pairs[-1])
    return compact


def build_crop_x_expression(keyframes: list[tuple[float, float]], src_w: int, crop_w: int) -> str:
    """Build a smooth piecewise-linear FFmpeg crop x(t) expression clamped inside [0, src_w - crop_w]."""
    max_x = max(0, src_w - crop_w)
    if max_x == 0 or not keyframes:
        return str(max_x // 2)

    def _px(norm_x: float) -> int:
        return max(0, min(max_x, int(round(norm_x * src_w - crop_w / 2.0))))

    if len(keyframes) == 1:
        return str(_px(keyframes[0][1]))

    # Build nested if(lt(t,t1), lerp(...), ...) expression
    expr = str(_px(keyframes[-1][1]))
    for i in range(len(keyframes) - 2, -1, -1):
        t0, x0_n = keyframes[i]
        t1, x1_n = keyframes[i + 1]
        x0 = _px(x0_n)
        x1 = _px(x1_n)
        dt = max(0.05, t1 - t0)
        if x0 == x1:
            seg = f"{x0}"
        else:
            seg = f"({x0}+({x1 - x0})*(t-{t0:.2f})/{dt:.2f})"
        expr = f"if(lt(t,{t1:.2f}),{seg},{expr})"
    return expr


def build_video_filter(
    framing_mode: str,
    src_w: int,
    src_h: int,
    keyframes: list[tuple[float, float]] | None = None,
    *,
    out_w: int = 1080,
    out_h: int = 1920,
) -> tuple[str, bool]:
    """Return (ffmpeg_filter_graph, uses_filter_complex) for the requested framing mode."""
    target_ar = out_w / out_h  # 0.5625
    src_ar = (src_w / src_h) if src_h > 0 else (16.0 / 9.0)

    if framing_mode == "blur_fit":
        fg = (
            f"[0:v]split=2[bg][fg];"
            f"[bg]scale={out_w}:{out_h}:force_original_aspect_ratio=increase,"
            f"crop={out_w}:{out_h},boxblur=24:6,eq=brightness=-0.08[bg2];"
            f"[fg]scale={out_w}:{out_h}:force_original_aspect_ratio=decrease[fg2];"
            f"[bg2][fg2]overlay=(W-w)/2:(H-h)/2,setsar=1[vout]"
        )
        return fg, True

    # Smart Crop or Center Crop
    if src_ar > target_ar:
        # Landscape source -> crop horizontally to 9:16
        crop_h = src_h
        crop_w = min(src_w, int(round(src_h * target_ar)) // 2 * 2)
        if framing_mode == "smart_crop" and keyframes:
            x_expr = build_crop_x_expression(keyframes, src_w, crop_w)
            vf = f"crop=w={crop_w}:h={crop_h}:x='{x_expr}':y=0,scale={out_w}:{out_h},setsar=1"
        else:
            vf = f"crop=w={crop_w}:h={crop_h}:x={(src_w - crop_w) // 2}:y=0,scale={out_w}:{out_h},setsar=1"
        return vf, False

    # Already vertical or taller -> scale & center crop vertically
    vf = (
        f"scale={out_w}:{out_h}:force_original_aspect_ratio=increase,"
        f"crop={out_w}:{out_h},setsar=1"
    )
    return vf, False
