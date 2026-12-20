"""Framing modes: Smart Crop (YuNet ONNX + multi-face active-speaker tracking, Haar fallback), Center Crop, and Blur Fit."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

DEFAULT_YUNET_MODEL_PATH = Path(__file__).resolve().parent / "models" / "face_detection_yunet_2023mar.onnx"

FaceBox = tuple[int, int, int, int, float]  # (x, y, w, h, confidence)


class FaceDetector(Protocol):
    """Protocol allowing YuNet, Haar, or MediaPipe face detectors to be swapped cleanly."""

    def detect_faces(self, frame_bgr) -> list[FaceBox]:
        ...

    def detect_primary_face_center_x(self, frame_bgr) -> float | None:
        ...


class YuNetFaceDetector:
    """Fast CPU-friendly OpenCV YuNet ONNX face detector (models/face_detection_yunet_2023mar.onnx)."""

    name = "yunet"

    def __init__(
        self,
        model_path: Path | None = None,
        *,
        score_threshold: float = 0.65,
        nms_threshold: float = 0.3,
        top_k: int = 5000,
    ) -> None:
        import cv2

        path = Path(model_path or DEFAULT_YUNET_MODEL_PATH)
        if not path.is_file():
            raise FileNotFoundError(f"YuNet ONNX model not found at {path}")
        if not hasattr(cv2, "FaceDetectorYN"):
            raise RuntimeError("Installed OpenCV build does not expose cv2.FaceDetectorYN")

        self._cv2 = cv2
        self._model_path = path
        self._detector = cv2.FaceDetectorYN.create(
            str(path),
            "",
            (320, 320),
            float(score_threshold),
            float(nms_threshold),
            int(top_k),
        )
        self._input_size = (320, 320)

    def detect_faces(self, frame_bgr) -> list[FaceBox]:
        h, w = frame_bgr.shape[:2]
        if w <= 0 or h <= 0:
            return []
        if self._input_size != (w, h):
            self._detector.setInputSize((w, h))
            self._input_size = (w, h)
        _, raw_faces = self._detector.detect(frame_bgr)
        if raw_faces is None or len(raw_faces) == 0:
            return []

        boxes: list[FaceBox] = []
        for row in raw_faces:
            fx = max(0, int(round(float(row[0]))))
            fy = max(0, int(round(float(row[1]))))
            fw = int(round(float(row[2])))
            fh = int(round(float(row[3])))
            score = float(row[14]) if len(row) > 14 else 1.0
            fw = min(fw, w - fx)
            fh = min(fh, h - fy)
            if fw >= 18 and fh >= 18:
                boxes.append((fx, fy, fw, fh, score))
        boxes.sort(key=lambda b: b[2] * b[3], reverse=True)
        return boxes

    def detect_primary_face_center_x(self, frame_bgr) -> float | None:
        faces = self.detect_faces(frame_bgr)
        if not faces:
            return None
        x, _, fw, _, _ = faces[0]
        return float(x + fw / 2.0) / float(frame_bgr.shape[1])


class OpenCVHaarFaceDetector:
    """CPU-friendly OpenCV Haar cascade fallback (zero external model file required)."""

    name = "haar"

    def __init__(self) -> None:
        import cv2

        cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        self._cascade = cv2.CascadeClassifier(cascade_path)
        self._cv2 = cv2

    def detect_faces(self, frame_bgr) -> list[FaceBox]:
        cv2 = self._cv2
        h, w = frame_bgr.shape[:2]
        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
        faces = self._cascade.detectMultiScale(
            gray,
            scaleFactor=1.15,
            minNeighbors=5,
            minSize=(max(36, w // 18), max(36, h // 12)),
        )
        if len(faces) == 0:
            return []
        boxes = [(int(x), int(y), int(fw), int(fh), 1.0) for x, y, fw, fh in faces]
        boxes.sort(key=lambda b: b[2] * b[3], reverse=True)
        return boxes

    def detect_primary_face_center_x(self, frame_bgr) -> float | None:
        faces = self.detect_faces(frame_bgr)
        if not faces:
            return None
        x, _, fw, _, _ = faces[0]
        return float(x + fw / 2.0) / float(frame_bgr.shape[1])


def create_default_face_detector(model_path: Path | None = None) -> FaceDetector:
    """Prefer YuNet ONNX face detector; fall back cleanly to OpenCV Haar if unavailable."""
    try:
        return YuNetFaceDetector(model_path=model_path)
    except Exception:
        return OpenCVHaarFaceDetector()


@dataclass
class _SpeakerTrack:
    track_id: int
    norm_cx: float
    area: int
    last_seen_idx: int
    prev_mouth_patch: object | None = None
    motion_ema: float = 0.0


def extract_mouth_patch(frame_bgr, box: FaceBox):
    """Extract normalized grayscale lower-35% mouth region resized to 40x20 for motion energy."""
    import cv2

    frame_h, frame_w = frame_bgr.shape[:2]
    x, y, w, h, _ = box
    mx0 = max(0, min(frame_w - 1, x + int(round(w * 0.12))))
    mx1 = max(mx0 + 1, min(frame_w, x + int(round(w * 0.88))))
    my0 = max(0, min(frame_h - 1, y + int(round(h * 0.65))))
    my1 = max(my0 + 1, min(frame_h, y + h))
    crop = frame_bgr[my0:my1, mx0:mx1]
    if crop.size == 0:
        return None
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
    return cv2.resize(gray, (40, 20), interpolation=cv2.INTER_AREA)


class ActiveSpeakerTracker:
    """Tracks faces across sampled frames and picks the active speaker via mouth-region motion + hysteresis."""

    def __init__(
        self,
        *,
        match_distance: float = 0.14,
        min_relative_area: float = 0.18,
        switch_ratio: float = 1.35,
        min_switch_motion: float = 0.015,
        confirm_samples: int = 2,
        motion_alpha: float = 0.5,
        max_stale_samples: int = 4,
    ) -> None:
        self._match_distance = match_distance
        self._min_relative_area = min_relative_area
        self._switch_ratio = switch_ratio
        self._min_switch_motion = min_switch_motion
        self._confirm_samples = confirm_samples
        self._motion_alpha = motion_alpha
        self._max_stale_samples = max_stale_samples

        self._next_id = 1
        self._tracks: dict[int, _SpeakerTrack] = {}
        self.active_track_id: int | None = None
        self._pending_track_id: int | None = None
        self._pending_count: int = 0
        self.saw_multi_face: bool = False

    def _compute_motion(self, prev_patch, cur_patch) -> float:
        import numpy as np

        if prev_patch is None or cur_patch is None:
            return 0.0
        diff = np.abs(cur_patch.astype(np.float32) - prev_patch.astype(np.float32))
        return float(np.mean(diff) / 255.0)

    def update(self, frame_idx: int, frame_bgr, raw_boxes: list[FaceBox]) -> float | None:
        """Update tracks with current frame detections and return active speaker normalized center X."""
        if not raw_boxes:
            self._prune(frame_idx)
            return None

        frame_w = max(1, int(frame_bgr.shape[1]))
        largest_area = max(b[2] * b[3] for b in raw_boxes)
        boxes = [b for b in raw_boxes if (b[2] * b[3]) >= self._min_relative_area * largest_area]
        if not boxes:
            boxes = [raw_boxes[0]]

        if len(boxes) >= 2:
            self.saw_multi_face = True

        # Greedy one-to-one horizontal proximity match
        unmatched_tracks = set(self._tracks.keys())
        visible_ids: list[int] = []

        for box in boxes:
            x, _, bw, bh, _ = box
            norm_cx = float(x + bw / 2.0) / float(frame_w)
            area = bw * bh
            patch = extract_mouth_patch(frame_bgr, box)

            best_tid: int | None = None
            best_dist = self._match_distance
            for tid in unmatched_tracks:
                dist = abs(norm_cx - self._tracks[tid].norm_cx)
                if dist < best_dist:
                    best_dist = dist
                    best_tid = tid

            if best_tid is not None:
                unmatched_tracks.remove(best_tid)
                tr = self._tracks[best_tid]
                raw_motion = self._compute_motion(tr.prev_mouth_patch, patch)
                tr.motion_ema = (1.0 - self._motion_alpha) * tr.motion_ema + self._motion_alpha * raw_motion
                tr.norm_cx = norm_cx
                tr.area = area
                tr.last_seen_idx = frame_idx
                tr.prev_mouth_patch = patch
                visible_ids.append(best_tid)
            else:
                tid = self._next_id
                self._next_id += 1
                self._tracks[tid] = _SpeakerTrack(
                    track_id=tid,
                    norm_cx=norm_cx,
                    area=area,
                    last_seen_idx=frame_idx,
                    prev_mouth_patch=patch,
                    motion_ema=0.0,
                )
                visible_ids.append(tid)

        self._prune(frame_idx)

        if len(visible_ids) == 1:
            only_id = visible_ids[0]
            self.active_track_id = only_id
            self._pending_track_id = None
            self._pending_count = 0
            return self._tracks[only_id].norm_cx

        # Multi-face active-speaker selection with hysteresis
        if self.active_track_id not in visible_ids:
            chosen_id = max(
                visible_ids,
                key=lambda tid: (self._tracks[tid].motion_ema, self._tracks[tid].area),
            )
            self.active_track_id = chosen_id
            self._pending_track_id = None
            self._pending_count = 0
            return self._tracks[chosen_id].norm_cx

        current = self._tracks[self.active_track_id]
        others = [tid for tid in visible_ids if tid != self.active_track_id]
        best_other_id = max(
            others,
            key=lambda tid: (self._tracks[tid].motion_ema, self._tracks[tid].area),
        )
        best_other = self._tracks[best_other_id]
        threshold = max(self._min_switch_motion, current.motion_ema * self._switch_ratio)

        if best_other.motion_ema > threshold:
            if self._pending_track_id == best_other_id:
                self._pending_count += 1
            else:
                self._pending_track_id = best_other_id
                self._pending_count = 1
            if self._pending_count >= self._confirm_samples:
                self.active_track_id = best_other_id
                self._pending_track_id = None
                self._pending_count = 0
        else:
            self._pending_track_id = None
            self._pending_count = 0

        return self._tracks[self.active_track_id].norm_cx

    def _prune(self, frame_idx: int) -> None:
        stale = [
            tid
            for tid, tr in self._tracks.items()
            if (frame_idx - tr.last_seen_idx) > self._max_stale_samples
        ]
        for tid in stale:
            del self._tracks[tid]
            if self.active_track_id == tid:
                self.active_track_id = None
            if self._pending_track_id == tid:
                self._pending_track_id = None
                self._pending_count = 0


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
    sample_fps: float = 2.0,
    detector: FaceDetector | None = None,
) -> list[tuple[float, float]]:
    """Sample frames inside [start_sec, end_sec] and return smoothed (rel_time_sec, norm_center_x) keyframes.

    Uses YuNet ONNX + multi-face active-speaker tracking by default, with Haar fallback.
    Returns empty list when no face is found so renderer cleanly falls back to Center Crop.
    """
    import cv2

    det = detector or create_default_face_detector()
    tracker = ActiveSpeakerTracker()
    use_multi_face = hasattr(det, "detect_faces")
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return []

    raw_samples: list[tuple[float, float | None]] = []
    duration = max(0.5, end_sec - start_sec)
    step = 1.0 / max(0.5, sample_fps)
    t = 0.0
    frame_idx = 0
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
            if use_multi_face:
                boxes = det.detect_faces(frame)
                cx = tracker.update(frame_idx, frame, boxes)
            else:
                cx = det.detect_primary_face_center_x(frame)
            raw_samples.append((round(t, 2), cx))
            t += step
            frame_idx += 1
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
            # Single-face outlier clamp prevents stray background detections from whip-panning.
            # Multi-face active-speaker switches are already gated by hysteresis inside ActiveSpeakerTracker.
            if not tracker.saw_multi_face and abs(cx - last_good) > 0.35 and len(detected) >= 3:
                filled.append(last_good)
            else:
                last_good = cx
                filled.append(cx)
        else:
            filled.append(last_good)

    if tracker.saw_multi_face:
        smoothed = smooth_positions(filled, alpha=0.28, deadzone=0.03)
    else:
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
