from collections import deque
import json
import sys
import time
import uuid
import threading
from dataclasses import dataclass, field
from math import ceil
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional, Tuple

import cv2
import numpy as np
from ultralytics import YOLO
import math

try:
    from joblib import load
    JOBLIB_AVAILABLE = True
except Exception:
    JOBLIB_AVAILABLE = False


try:
    import torch

    TRACK_DEVICE = 0 if torch.cuda.is_available() else "cpu"
except Exception:  # pragma: no cover - environment dependent
    TRACK_DEVICE = "cpu"

try:
    # pyrefly: ignore [missing-import]
    from deepface import DeepFace

    FACE_RECOGNITION_AVAILABLE = True
    FACE_RECOGNITION_ERROR = None
except Exception as exc:  # pragma: no cover - environment dependent
    DeepFace = None
    FACE_RECOGNITION_AVAILABLE = False
    FACE_RECOGNITION_ERROR = str(exc)


try:
    import torch.nn as nn
    class ActionClassifierNet(nn.Module):
        def __init__(self, input_dim=16, hidden_dim=32, num_classes=3):
            super().__init__()
            self.gru = nn.GRU(input_dim, hidden_dim, batch_first=True, num_layers=1)
            self.fc = nn.Linear(hidden_dim, num_classes)
            
        def forward(self, x):
            out, _ = self.gru(x)
            return self.fc(out[:, -1, :])
except Exception:
    pass

ACTION_MODEL = None
ACTION_MODEL_PATH = Path("c:/Users/adars/OneDrive/Desktop/FY Project/TestTwo/detector/action_classifier.pth")

def load_action_classifier():
    global ACTION_MODEL
    if ACTION_MODEL is not None:
        return ACTION_MODEL
    if ACTION_MODEL_PATH.exists():
        try:
            import torch
            model = ActionClassifierNet()
            model.load_state_dict(torch.load(str(ACTION_MODEL_PATH), map_location="cpu"))
            model.eval()
            ACTION_MODEL = model
            print("[ACTION MODEL] Loaded PyTorch GRU Action Classifier successfully!")
            return ACTION_MODEL
        except Exception as e:
            print("[ACTION MODEL] Failed to load PyTorch action classifier:", e)
    return None


WEBCAM_INDEX = 0
POSE_MODEL_NAME = "yolov8n-pose.pt"
DETECT_MODEL_NAME = "threat_detection.pt"
COCO_MODEL_NAME = "yolov8s.pt"
TRACKER = "bytetrack.yaml"
MIN_CONF = 0.35
END_TIMEOUT_SEC = 2.0
TRACKED_PERSON_CLASSES = {"person", "knife", "bottle", "cell phone"}
CLASS_DISPLAY_NAMES = {
    "Gun": "Weapon (Gun)",
    "explosion": "Explosion/Threat",
    "grenade": "Weapon (Grenade)",
    "knife": "Knife/Weapon",
    "baseball bat": "Knife/Weapon",
    "scissors": "Knife/Weapon",
    "bottle": "Bottle",
    "cell phone": "Cell Phone",
    "person": "Person"
}
CLASS_CONF_THRESHOLDS = {
    "Gun": 0.20,
    "explosion": 0.25,
    "grenade": 0.20,
    "knife": 0.15,
    "baseball bat": 0.15,
    "scissors": 0.15,
    "bottle": 0.25,
    "cell phone": 0.30,
    "person": 0.35
}

CAMERA_WIDTH = 640
CAMERA_HEIGHT = 480
CAMERA_TARGET_FPS = 30
DETECTION_STRIDE = 2
MODEL_IMAGE_SIZE = 480
RECOGNITION_RETRY_INTERVAL_SEC = 0.4
UNKNOWN_IDENTITY_MATCH_THRESHOLD = 0.40

ROOT_DIR = Path(__file__).resolve().parent.parent
DETECTOR_DIR = Path(__file__).resolve().parent
MODELS_DIR = DETECTOR_DIR / "models"
DATA_DIR = DETECTOR_DIR / "data"
LOCAL_MEDIA_DIR = DATA_DIR / "Local Media"

SNAPSHOT_DIR = LOCAL_MEDIA_DIR / "snapshots"
VIDEO_DIR = LOCAL_MEDIA_DIR / "videos"
REGISTERED_FACES_DIR = LOCAL_MEDIA_DIR / "registered_faces"
SESSION_MISC_DIR = LOCAL_MEDIA_DIR / "Session Misc"
REGISTERED_FACES_FILE = DATA_DIR / "registered_faces.json"
LOCAL_SESSIONS_FILE = DATA_DIR / "sessions.json"
LOCAL_ALERTS_FILE = DATA_DIR / "alerts.json"
SESSION_MISC_FILE = DATA_DIR / "session_misc.json"

POSE_MODEL_PATH = MODELS_DIR / POSE_MODEL_NAME
DETECT_MODEL_PATH = MODELS_DIR / DETECT_MODEL_NAME
COCO_MODEL_PATH = MODELS_DIR / COCO_MODEL_NAME
LOCAL_MEDIA_DIR.mkdir(parents=True, exist_ok=True)
SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
VIDEO_DIR.mkdir(parents=True, exist_ok=True)
REGISTERED_FACES_DIR.mkdir(parents=True, exist_ok=True)
SESSION_MISC_DIR.mkdir(parents=True, exist_ok=True)
MODELS_DIR.mkdir(parents=True, exist_ok=True)

FACE_MODEL_NAME = "Facenet512"
FACE_DETECTOR_BACKEND = "yunet"
FACE_DISTANCE_METRIC = "cosine"
FACE_MATCH_THRESHOLD = 0.48
FACE_SEARCH_TOP_RATIO = 0.75
HEAD_FALLBACK_RATIO = 0.78
MIN_FACE_DETECT_SIZE = 24
MIN_RECOGNITION_SNAPSHOT_SIDE = 160
MIN_PERSON_BOX_AREA_RATIO = 0.005
MIN_PERSON_BOX_HEIGHT_RATIO = 0.06
MIN_PERSON_BOX_MIN_WIDTH = 20
MIN_PERSON_BOX_ASPECT_RATIO = 0.10
MAX_PERSON_BOX_ASPECT_RATIO = 3.5
MIN_TRACK_CONFIRMATION_SEC = 0.5
MIN_TRACK_CONFIRMATION_HITS = 3
SUSPICIOUS_RECORD_DELAY_SEC = 3.0
SUSPICIOUS_VIDEO_FPS = 12.0
SUSPICIOUS_MAX_GALLERY_IMAGES = 4
SUSPICIOUS_MEDIA_SEEN_GRACE_SEC = 0.4
SUSPICIOUS_PREROLL_FRAMES = max(1, ceil(SUSPICIOUS_RECORD_DELAY_SEC * SUSPICIOUS_VIDEO_FPS) + 2)
VIDEO_WRITER_OPTIONS = (
    ("avc1", ".mp4"),
    ("mp4v", ".mp4"),
    ("MJPG", ".avi"),
)

SESSION_ID = str(uuid.uuid4())

_REGISTRY_MTIME: Optional[float] = None
_REGISTRY_CACHE: List[Dict[str, Any]] = []
_FACE_RECOGNITION_WARNING_PRINTED = False

FACE_CASCADE = cv2.CascadeClassifier(
    str(Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml")
)
PROFILE_CASCADE = cv2.CascadeClassifier(
    str(Path(cv2.data.haarcascades) / "haarcascade_profileface.xml")
)


@dataclass
class RecognitionResult:
    person_name: Optional[str]
    registry_id: Optional[str]
    face_distance: Optional[float]
    face_threshold: Optional[float]
    recognition_status: str
    suspicious: bool
    label: str
    embedding: Optional[np.ndarray] = None
    identity_key: Optional[str] = None


@dataclass
class IdentityInfo:
    identity_key: str
    recognition_status: str
    registry_id: Optional[str]
    person_name: Optional[str]
    embedding: Optional[np.ndarray]
    last_seen_ts: float
    embedding_samples: int = 0


@dataclass
class TrackInfo:
    track_id: int
    cls: str
    bbox: Tuple[int, int, int, int]
    confidence: float
    start_ts: float
    last_seen_ts: float
    screenshot_path: str
    alert_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    screenshot_file_path: str = ""
    sent_start_alert: bool = False
    person_name: Optional[str] = None
    registry_id: Optional[str] = None
    face_distance: Optional[float] = None
    face_threshold: Optional[float] = None
    recognition_status: str = "unclassified"
    suspicious: bool = True
    label: str = "Detection"
    last_recognition_attempt_ts: float = 0.0
    identity_key: Optional[str] = None
    suspicious_since_ts: Optional[float] = None
    pending_gallery_paths: List[str] = field(default_factory=list)
    pending_gallery_file_paths: List[str] = field(default_factory=list)
    video_path: Optional[str] = None
    video_file_path: str = ""
    video_writer: Any = None
    video_preroll_frames: Deque[np.ndarray] = field(default_factory=deque)
    last_video_frame_ts: float = 0.0
    detection_hits: int = 0
    recognition_in_progress: bool = False
    start_alert_pending: bool = False
    body_bbox: Optional[Tuple[int, int, int, int]] = None
    keypoints: Optional[np.ndarray] = None
    keypoint_history: List[Any] = field(default_factory=list)
    motion_labels: List[str] = field(default_factory=list)
    recognition_attempts: int = 0
    motion_history: List[List[str]] = field(default_factory=list)
    crop_history: List[np.ndarray] = field(default_factory=list)
    latest_recognition_dict: Optional[Dict[str, Any]] = None
    face_history: List[Dict[str, Any]] = field(default_factory=list)



def now_ms() -> int:
    return int(time.time() * 1000)


def post_alert(payload: Dict[str, Any]) -> bool:
    # 1. Log alert and session locally to detector/ directory
    try:
        # Load local alerts
        alerts_file = Path(LOCAL_ALERTS_FILE)
        if alerts_file.exists():
            try:
                local_alerts = json.loads(alerts_file.read_text(encoding="utf-8") or "[]")
            except Exception:
                local_alerts = []
        else:
            local_alerts = []

        alert_id = payload.get("id")
        existing_alert_idx = -1
        for i, a in enumerate(local_alerts):
            if a.get("id") == alert_id:
                existing_alert_idx = i
                break

        if existing_alert_idx != -1:
            local_alerts[existing_alert_idx] = payload
        else:
            local_alerts.append(payload)

        alerts_file.write_text(json.dumps(local_alerts, indent=2, ensure_ascii=False), encoding="utf-8")

        # Load local sessions
        sessions_file = Path(LOCAL_SESSIONS_FILE)
        if sessions_file.exists():
            try:
                local_sessions = json.loads(sessions_file.read_text(encoding="utf-8") or "[]")
            except Exception:
                local_sessions = []
        else:
            local_sessions = []

        session_id = payload.get("session_id")
        session_entry = None
        for s in local_sessions:
            if s.get("session_id") == session_id:
                session_entry = s
                break

        if session_entry is None:
            now = time.time()
            lt = time.localtime(now)
            session_entry = {
                "session_id": session_id,
                "started_at": int(now * 1000),
                "date": time.strftime("%m/%d/%Y", lt),
                "time": time.strftime("%I:%M:%S %p", lt),
                "alert_ids": []
            }
            local_sessions.insert(0, session_entry)

        if alert_id and alert_id not in session_entry["alert_ids"]:
            session_entry["alert_ids"].insert(0, alert_id)

        sessions_file.write_text(json.dumps(local_sessions, indent=2, ensure_ascii=False), encoding="utf-8")
        return True

    except Exception as e:
        print(f"Error saving alert locally: {e}")
        return False


def cosine_distance(left: np.ndarray, right: np.ndarray) -> float:
    left_norm = np.linalg.norm(left)
    right_norm = np.linalg.norm(right)
    if left_norm == 0 or right_norm == 0:
        return 1.0

    similarity = float(np.dot(left, right) / (left_norm * right_norm))
    return 1.0 - similarity


def normalize_embedding(embedding: Optional[np.ndarray]) -> Optional[np.ndarray]:
    if embedding is None:
        return None

    normalized = np.asarray(embedding, dtype=np.float32)
    norm = np.linalg.norm(normalized)
    if norm == 0:
        return None
    return normalized / norm


def merge_identity_embedding(
    existing_embedding: Optional[np.ndarray],
    existing_samples: int,
    next_embedding: Optional[np.ndarray],
) -> Tuple[Optional[np.ndarray], int]:
    normalized_next = normalize_embedding(next_embedding)
    if normalized_next is None:
        return existing_embedding, max(0, int(existing_samples or 0))

    normalized_existing = normalize_embedding(existing_embedding)
    if normalized_existing is None:
        return normalized_next, 1

    sample_count = max(1, int(existing_samples or 0))
    merged = ((normalized_existing * sample_count) + normalized_next) / float(sample_count + 1)
    normalized_merged = normalize_embedding(merged)
    return normalized_merged, sample_count + 1


def remember_identity(
    identity_memory: Dict[str, IdentityInfo],
    identity_key: str,
    recognition: RecognitionResult,
    frame_ts: float,
) -> None:
    previous = identity_memory.get(identity_key)
    merged_embedding, embedding_samples = merge_identity_embedding(
        previous.embedding if previous else None,
        previous.embedding_samples if previous else 0,
        recognition.embedding,
    )
    identity_memory[identity_key] = IdentityInfo(
        identity_key=identity_key,
        recognition_status=recognition.recognition_status,
        registry_id=recognition.registry_id,
        person_name=recognition.person_name,
        embedding=merged_embedding,
        last_seen_ts=frame_ts,
        embedding_samples=embedding_samples,
    )


def find_best_unknown_identity_key(
    recognition: RecognitionResult,
    identity_memory: Dict[str, IdentityInfo],
    exclude_identity_key: Optional[str] = None,
) -> Optional[str]:
    candidate_embedding = normalize_embedding(recognition.embedding)
    if candidate_embedding is None:
        return None

    best_key = None
    best_distance = 999.0

    for identity_key, identity_info in identity_memory.items():
        if identity_key == exclude_identity_key:
            continue
        if identity_info.recognition_status != "unknown" or identity_info.embedding is None:
            continue

        distance = cosine_distance(candidate_embedding, identity_info.embedding)
        if distance < best_distance:
            best_distance = distance
            best_key = identity_key

    if best_key and best_distance <= UNKNOWN_IDENTITY_MATCH_THRESHOLD:
        return best_key

    return None


def save_image(img_bgr: np.ndarray, out_path: Path) -> None:
    if img_bgr is None or img_bgr.size == 0:
        raise ValueError("Cannot save an empty image.")

    cv2.imwrite(str(out_path), img_bgr)


def apply_recognition_result(track_info: TrackInfo, recognition: RecognitionResult, frame_ts: float) -> None:
    # Store raw results in a dict to feed the 15-attempt majority vote sliding window
    rec_dict = {
        "name": recognition.person_name or "unknown",
        "registry_id": recognition.registry_id,
        "face_distance": recognition.face_distance,
        "face_threshold": recognition.face_threshold,
        "status": recognition.recognition_status,
        "suspicious": recognition.suspicious,
        "label": recognition.label,
        "identity_key": recognition.identity_key
    }
    track_info.latest_recognition_dict = rec_dict
    track_info.last_recognition_attempt_ts = frame_ts
    track_info.identity_key = recognition.identity_key

    if not hasattr(track_info, "face_history") or track_info.face_history is None:
        track_info.face_history = []

    # Push only unique completed attempts into history (max window of 5 attempts)
    track_info.face_history.append(rec_dict)
    if len(track_info.face_history) > 5:
        track_info.face_history.pop(0)


def warn_face_recognition_unavailable() -> None:
    global _FACE_RECOGNITION_WARNING_PRINTED

    if _FACE_RECOGNITION_WARNING_PRINTED or FACE_RECOGNITION_AVAILABLE:
        return

    _FACE_RECOGNITION_WARNING_PRINTED = True
    print("Face recognition unavailable. People will stay marked as unknown.")
    if FACE_RECOGNITION_ERROR:
        print("DeepFace import error:", FACE_RECOGNITION_ERROR)


def describe_image_source(image_source: Any) -> str:
    if isinstance(image_source, (str, Path)):
        return str(image_source)
    if isinstance(image_source, np.ndarray):
        height, width = image_source.shape[:2]
        return f"ndarray[{width}x{height}]"
    return type(image_source).__name__


def load_bgr_image(image_source: Any) -> Optional[np.ndarray]:
    if isinstance(image_source, np.ndarray):
        return image_source
    if isinstance(image_source, (str, Path)):
        image = cv2.imread(str(image_source))
        if image is None or image.size == 0:
            return None
        return image
    return None


def build_face_embedding(image_source: Any, detect_face: bool) -> Optional[np.ndarray]:
    if not FACE_RECOGNITION_AVAILABLE:
        return None

    represent_kwargs = {
        "img_path": image_source,
        "model_name": FACE_MODEL_NAME,
        "enforce_detection": False,
        "detector_backend": FACE_DETECTOR_BACKEND if detect_face else "skip",
        "normalization": "base",
    }

    try:
        representations = DeepFace.represent(silent=True, **represent_kwargs)
    except TypeError:
        representations = DeepFace.represent(**represent_kwargs)
    except Exception as exc:  # pragma: no cover - runtime/model dependent
        print(f"Embedding generation failed for {describe_image_source(image_source)}: {exc}")
        return None

    if isinstance(representations, dict):
        representations = [representations]

    for representation in representations or []:
        embedding = representation.get("embedding")
        if embedding:
            return np.asarray(embedding, dtype=np.float32)

    return None


def load_registered_faces() -> List[Dict[str, Any]]:
    global _REGISTRY_CACHE, _REGISTRY_MTIME

    if not REGISTERED_FACES_FILE.exists():
        _REGISTRY_CACHE = []
        _REGISTRY_MTIME = None
        return _REGISTRY_CACHE

    current_mtime = REGISTERED_FACES_FILE.stat().st_mtime
    if _REGISTRY_MTIME == current_mtime:
        return _REGISTRY_CACHE

    try:
        raw_faces = json.loads(REGISTERED_FACES_FILE.read_text(encoding="utf-8") or "[]")
    except Exception as exc:
        print("Failed to read registered faces:", exc)
        _REGISTRY_CACHE = []
        _REGISTRY_MTIME = current_mtime
        return _REGISTRY_CACHE

    parsed_faces: List[Dict[str, Any]] = []
    for face in raw_faces:
        name = face.get("name")
        if not name:
            continue

        # Support both file_names (list) and file_name (string)
        file_names = face.get("file_names") or []
        if face.get("file_name"):
            file_names.append(face.get("file_name"))
        elif face.get("image_path") and not file_names:
            file_names.append(Path(face["image_path"]).name)

        if not file_names:
            continue

        for fn in file_names:
            face_file = REGISTERED_FACES_DIR / fn
            if not face_file.exists():
                continue

            embedding = build_face_embedding(str(face_file), detect_face=True)
            if FACE_RECOGNITION_AVAILABLE and embedding is None:
                print(f"Skipping pose image {fn} for {name} because no embedding could be created.")
                continue

            parsed_faces.append(
                {
                    "id": face.get("id"),
                    "name": name,
                    "file_path": str(face_file),
                    "file_name": fn,
                    "embedding": embedding,
                }
            )

    _REGISTRY_CACHE = parsed_faces
    _REGISTRY_MTIME = current_mtime
    print(f"Loaded {len(parsed_faces)} registered face pose(s) into memory.")
    return _REGISTRY_CACHE


def sanitize_bbox(frame_shape: Tuple[int, int, int], bbox) -> Tuple[int, int, int, int]:
    frame_height, frame_width = frame_shape[:2]
    x1, y1, x2, y2 = map(int, bbox)
    x1 = max(0, min(x1, frame_width - 1))
    y1 = max(0, min(y1, frame_height - 1))
    x2 = max(x1 + 1, min(x2, frame_width))
    y2 = max(y1 + 1, min(y2, frame_height))
    return x1, y1, x2, y2


def estimate_face_bbox(frame_shape: Tuple[int, int, int], body_bbox: Tuple[int, int, int, int]) -> Tuple[int, int, int, int]:
    x1, y1, x2, y2 = body_bbox
    w = x2 - x1
    h = y2 - y1
    if h <= 0 or w <= 0:
        return body_bbox

    aspect = w / h
    if aspect < 0.5:
        # Standing person (very tall box): face is top ~22%
        crop_h = int(h * 0.22)
        crop_w = int(w * 0.65)
    elif aspect < 0.8:
        # Upper body (moderately tall box): face is top ~38%
        crop_h = int(h * 0.38)
        crop_w = int(w * 0.75)
    else:
        # Head/Shoulders close-up (square-ish box): face is top ~78%
        crop_h = int(h * 0.78)
        crop_w = int(w * 0.85)

    x_center = (x1 + x2) // 2
    fx1 = x_center - crop_w // 2
    fy1 = y1
    fx2 = x_center + crop_w // 2
    fy2 = y1 + crop_h

    return sanitize_bbox(frame_shape, (fx1, fy1, fx2, fy2))


def get_box_intersection_ratio(box1: Tuple[int, int, int, int], box2: Tuple[int, int, int, int]) -> float:
    ix1 = max(box1[0], box2[0])
    iy1 = max(box1[1], box2[1])
    ix2 = min(box1[2], box2[2])
    iy2 = min(box1[3], box2[3])

    if ix2 <= ix1 or iy2 <= iy1:
        return 0.0

    intersection_area = (ix2 - ix1) * (iy2 - iy1)
    box1_area = (box1[2] - box1[0]) * (box1[3] - box1[1])

    if box1_area <= 0:
        return 0.0

    return float(intersection_area) / float(box1_area)


def get_box_iou(box1: Tuple[int, int, int, int], box2: Tuple[int, int, int, int]) -> float:
    """Compute Intersection over Union (IoU) between two bounding boxes."""
    ix1 = max(box1[0], box2[0])
    iy1 = max(box1[1], box2[1])
    ix2 = min(box1[2], box2[2])
    iy2 = min(box1[3], box2[3])

    if ix2 <= ix1 or iy2 <= iy1:
        return 0.0

    inter = (ix2 - ix1) * (iy2 - iy1)
    area1 = max(1, (box1[2] - box1[0]) * (box1[3] - box1[1]))
    area2 = max(1, (box2[2] - box2[0]) * (box2[3] - box2[1]))
    return float(inter) / float(area1 + area2 - inter)





def is_viable_person_bbox(frame_shape: Tuple[int, int, int], bbox: Tuple[int, int, int, int]) -> bool:
    x1, y1, x2, y2 = bbox
    w = x2 - x1
    h = y2 - y1
    if w <= 0 or h <= 0:
        return False

    frame_h, frame_w = frame_shape[:2]
    area = w * h
    frame_area = frame_w * frame_h
    
    area_ratio = area / frame_area
    height_ratio = h / frame_h
    aspect_ratio = w / h
    
    if area_ratio < MIN_PERSON_BOX_AREA_RATIO:
        return False
    if height_ratio < MIN_PERSON_BOX_HEIGHT_RATIO:
        return False
    if w < MIN_PERSON_BOX_MIN_WIDTH:
        return False
    if not (MIN_PERSON_BOX_ASPECT_RATIO <= aspect_ratio <= MAX_PERSON_BOX_ASPECT_RATIO):
        return False
        
    return True



def crop_bbox(img_bgr: np.ndarray, bbox: Tuple[int, int, int, int]) -> Optional[np.ndarray]:
    x1, y1, x2, y2 = bbox
    crop = img_bgr[y1:y2, x1:x2]
    if crop.size == 0:
        return None
    return crop


def detect_largest_face_bbox(img_bgr: Optional[np.ndarray]) -> Optional[Tuple[int, int, int, int]]:
    if img_bgr is None or img_bgr.size == 0 or FACE_CASCADE.empty():
        return None

    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    height, width = gray.shape[:2]
    min_face_size = max(MIN_FACE_DETECT_SIZE, min(height, width) // 8)
    faces = FACE_CASCADE.detectMultiScale(
        gray,
        scaleFactor=1.08,
        minNeighbors=4,
        minSize=(min_face_size, min_face_size),
    )

    # Try profile/side face fallback if frontal face not found
    if len(faces) == 0 and not PROFILE_CASCADE.empty():
        faces = PROFILE_CASCADE.detectMultiScale(
            gray,
            scaleFactor=1.10,
            minNeighbors=6,  # Higher minNeighbors to avoid false side-view detections
            minSize=(min_face_size, min_face_size),
        )

    if len(faces) == 0:
        return None

    x, y, face_width, face_height = max(faces, key=lambda item: item[2] * item[3])
    return int(x), int(y), int(face_width), int(face_height)


def crop_face_with_padding(
    img_bgr: Optional[np.ndarray],
    face_bbox: Optional[Tuple[int, int, int, int]],
) -> Optional[np.ndarray]:
    if img_bgr is None or img_bgr.size == 0 or face_bbox is None:
        return None

    x, y, face_width, face_height = face_bbox
    pad_x = int(face_width * 0.24)
    pad_y = int(face_height * 0.28)

    x1 = max(0, x - pad_x)
    y1 = max(0, y - pad_y)
    x2 = min(img_bgr.shape[1], x + face_width + pad_x)
    y2 = min(img_bgr.shape[0], y + face_height + pad_y)

    face_crop = img_bgr[y1:y2, x1:x2]
    if face_crop.size == 0:
        return None
    return face_crop


def build_head_fallback_crop(person_crop: Optional[np.ndarray]) -> Optional[np.ndarray]:
    if person_crop is None or person_crop.size == 0:
        return None

    height, width = person_crop.shape[:2]
    target_height = max(1, min(height, int(height * HEAD_FALLBACK_RATIO)))
    target_width = max(1, min(width, int(target_height * 0.95)))

    x1 = 0
    x2 = width
    if target_width < width:
        center_x = width // 2
        half_width = target_width // 2
        x1 = max(0, center_x - half_width)
        x2 = min(width, x1 + target_width)
        x1 = max(0, x2 - target_width)

    fallback_crop = person_crop[:target_height, x1:x2]
    if fallback_crop.size == 0:
        return person_crop
    return fallback_crop


def ensure_min_snapshot_size(img_bgr: Optional[np.ndarray]) -> Optional[np.ndarray]:
    if img_bgr is None or img_bgr.size == 0:
        return None

    height, width = img_bgr.shape[:2]
    current_min_side = min(height, width)
    if current_min_side >= MIN_RECOGNITION_SNAPSHOT_SIDE:
        return img_bgr

    scale = MIN_RECOGNITION_SNAPSHOT_SIDE / max(1, current_min_side)
    resized_width = max(1, int(width * scale))
    resized_height = max(1, int(height * scale))
    return cv2.resize(img_bgr, (resized_width, resized_height), interpolation=cv2.INTER_CUBIC)


def prefer_resized_image(img_bgr: Optional[np.ndarray]) -> Optional[np.ndarray]:
    if img_bgr is None or img_bgr.size == 0:
        return img_bgr

    resized = ensure_min_snapshot_size(img_bgr)
    if resized is not None and resized.size != 0:
        return resized
    return img_bgr


def extract_face_crop(person_crop: Optional[np.ndarray]) -> Optional[np.ndarray]:
    if person_crop is None or person_crop.size == 0:
        return None

    height, _ = person_crop.shape[:2]
    search_height = max(1, min(height, int(height * FACE_SEARCH_TOP_RATIO)))
    upper_crop = person_crop[:search_height, :]
    if upper_crop.size != 0:
        upper_face_bbox = detect_largest_face_bbox(upper_crop)
        if upper_face_bbox is not None:
            upper_face_crop = crop_face_with_padding(upper_crop, upper_face_bbox)
            if upper_face_crop is not None:
                return upper_face_crop

    full_face_bbox = detect_largest_face_bbox(person_crop)
    if full_face_bbox is not None:
        full_face_crop = crop_face_with_padding(person_crop, full_face_bbox)
        if full_face_crop is not None:
            return full_face_crop

    return None


def pick_snapshot_crop(person_crop: Optional[np.ndarray], frame: np.ndarray) -> np.ndarray:
    face_crop = extract_face_crop(person_crop)
    if face_crop is not None and face_crop.size != 0:
        return prefer_resized_image(face_crop)
    head_crop = build_head_fallback_crop(person_crop)
    if head_crop is not None and head_crop.size != 0:
        return prefer_resized_image(head_crop)
    if person_crop is not None and person_crop.size != 0:
        return prefer_resized_image(person_crop)
    return prefer_resized_image(frame)


def build_public_media_path(public_dir: str, filename: str) -> str:
    return f"data/Local Media/{public_dir}/{filename}"


def delete_local_file(file_path: str) -> None:
    if not file_path:
        return

    try:
        path = Path(file_path)
        if path.exists():
            path.unlink()
    except Exception as exc:
        print(f"Failed deleting media file {file_path}: {exc}")


def build_track_snapshot_image(track_info: TrackInfo, frame: np.ndarray) -> np.ndarray:
    body_bbox = track_info.body_bbox if track_info.body_bbox is not None else track_info.bbox
    person_crop = crop_bbox(frame, body_bbox)
    return pick_snapshot_crop(person_crop, frame)



def record_session_misc(session_id: str, track_id: int, screenshot_path: str, cls: str, person_name: Optional[str], timestamp: int) -> None:
    misc_file = Path(SESSION_MISC_FILE)
    try:
        if misc_file.exists():
            data = json.loads(misc_file.read_text(encoding="utf-8") or "[]")
        else:
            data = []
    except Exception:
        data = []

    if not any(item.get("screenshot_path") == screenshot_path for item in data):
        data.append({
            "session_id": session_id,
            "track_id": track_id,
            "screenshot_path": screenshot_path,
            "cls": cls,
            "person_name": person_name,
            "timestamp": timestamp
        })
        try:
            misc_file.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception as e:
            print(f"Error saving to session_misc.json: {e}")


def save_track_snapshot_image(track_info: TrackInfo, snapshot_img: np.ndarray) -> Tuple[str, str, str]:
    filename = f"{track_info.track_id}_{now_ms()}_{uuid.uuid4().hex[:6]}.jpg"
    out_path = SESSION_MISC_DIR / filename
    save_image(snapshot_img, out_path)
    return str(out_path), build_public_media_path("Session Misc", filename), filename


def should_collect_suspicious_media(track_info: TrackInfo) -> bool:
    return False


def should_send_start_alert(track_info: TrackInfo, frame_ts: float) -> bool:
    return (
        not track_info.sent_start_alert
        and not track_info.start_alert_pending
        and track_info.detection_hits >= MIN_TRACK_CONFIRMATION_HITS
        and frame_ts - track_info.start_ts >= MIN_TRACK_CONFIRMATION_SEC
    )


def clear_pending_gallery(track_info: TrackInfo) -> None:
    for file_path in track_info.pending_gallery_file_paths:
        delete_local_file(file_path)

    track_info.pending_gallery_paths.clear()
    track_info.pending_gallery_file_paths.clear()


def release_video_writer(track_info: TrackInfo, delete_file: bool) -> None:
    writer = track_info.video_writer
    if writer is not None:
        try:
            writer.release()
        except Exception:
            pass
        track_info.video_writer = None

    if delete_file and track_info.video_file_path:
        delete_local_file(track_info.video_file_path)
        track_info.video_file_path = ""
        track_info.video_path = None


def reset_suspicious_media(track_info: TrackInfo) -> None:
    clear_pending_gallery(track_info)
    release_video_writer(track_info, delete_file=True)
    track_info.video_preroll_frames.clear()
    track_info.suspicious_since_ts = None
    track_info.last_video_frame_ts = 0.0


def finalize_suspicious_media(track_info: TrackInfo) -> None:
    release_video_writer(track_info, delete_file=False)
    track_info.video_preroll_frames.clear()


def add_pending_gallery_snapshot(track_info: TrackInfo, file_path: str, public_path: str) -> None:
    if not should_collect_suspicious_media(track_info):
        delete_local_file(file_path)
        return

    if (
        len(track_info.pending_gallery_paths) >= max(0, SUSPICIOUS_MAX_GALLERY_IMAGES - 1)
        or not public_path
        or public_path == track_info.screenshot_path
        or public_path in track_info.pending_gallery_paths
    ):
        delete_local_file(file_path)
        return

    track_info.pending_gallery_paths.append(public_path)
    track_info.pending_gallery_file_paths.append(file_path)


def get_track_snapshot_gallery(track_info: TrackInfo) -> List[str]:
    gallery: List[str] = []
    for path in [track_info.screenshot_path, *track_info.pending_gallery_paths]:
        if path and path not in gallery:
            gallery.append(path)
        if len(gallery) >= SUSPICIOUS_MAX_GALLERY_IMAGES:
            break
    return gallery


def delete_primary_track_screenshot(track_info: TrackInfo) -> None:
    if track_info.screenshot_file_path:
        delete_local_file(track_info.screenshot_file_path)
        track_info.screenshot_file_path = ""
    track_info.screenshot_path = ""


def open_track_video_writer(track_info: TrackInfo, frame_shape: Tuple[int, int, int]) -> bool:
    if track_info.video_writer is not None and track_info.video_file_path:
        return True

    frame_height, frame_width = frame_shape[:2]
    base_name = f"{track_info.track_id}_{now_ms()}_{uuid.uuid4().hex[:6]}"

    for codec, extension in VIDEO_WRITER_OPTIONS:
        filename = f"{base_name}{extension}"
        out_path = VIDEO_DIR / filename
        writer = cv2.VideoWriter(
            str(out_path),
            cv2.VideoWriter_fourcc(*codec),
            SUSPICIOUS_VIDEO_FPS,
            (frame_width, frame_height),
        )

        if writer.isOpened():
            track_info.video_writer = writer
            track_info.video_file_path = str(out_path)
            track_info.video_path = build_public_media_path("videos", filename)
            return True

        writer.release()
        delete_local_file(str(out_path))

    print(f"Failed to open a video writer for track {track_info.track_id}.")
    return False


def update_track_media_capture(track_info: TrackInfo, frame: np.ndarray, frame_ts: float) -> None:
    if not should_collect_suspicious_media(track_info):
        if track_info.suspicious_since_ts is not None or track_info.video_writer is not None:
            reset_suspicious_media(track_info)
        return

    if track_info.suspicious_since_ts is None:
        track_info.suspicious_since_ts = track_info.start_ts

    if frame_ts - track_info.last_seen_ts > SUSPICIOUS_MEDIA_SEEN_GRACE_SEC:
        return

    frame_interval_sec = 1.0 / max(SUSPICIOUS_VIDEO_FPS, 1.0)
    if (
        track_info.last_video_frame_ts
        and frame_ts - track_info.last_video_frame_ts < frame_interval_sec
    ):
        return

    track_info.last_video_frame_ts = frame_ts
    frame_copy = frame.copy()

    if track_info.video_writer is None:
        track_info.video_preroll_frames.append(frame_copy)
        while len(track_info.video_preroll_frames) > SUSPICIOUS_PREROLL_FRAMES:
            track_info.video_preroll_frames.popleft()

        if frame_ts - track_info.suspicious_since_ts < SUSPICIOUS_RECORD_DELAY_SEC:
            return

        if not open_track_video_writer(track_info, frame_copy.shape):
            return

        while track_info.video_preroll_frames:
            track_info.video_writer.write(track_info.video_preroll_frames.popleft())
        return

    track_info.video_writer.write(frame_copy)


def assign_identity_key(
    recognition: RecognitionResult,
    identity_memory: Dict[str, IdentityInfo],
    frame_ts: float,
    current_identity_key: Optional[str] = None,
) -> RecognitionResult:
    if recognition.recognition_status in ("registered", "partial") and recognition.registry_id:
        identity_key = f"registered:{recognition.registry_id}"
        remember_identity(identity_memory, identity_key, recognition, frame_ts)
        recognition.identity_key = identity_key
        return recognition

    current_identity = identity_memory.get(current_identity_key) if current_identity_key else None
    best_key = find_best_unknown_identity_key(
        recognition,
        identity_memory,
        exclude_identity_key=current_identity_key,
    )

    if current_identity_key and current_identity and current_identity.recognition_status == "unknown":
        current_has_embedding = current_identity.embedding is not None
        current_embedding_samples = max(0, int(current_identity.embedding_samples or 0))
        chosen_identity_key = current_identity_key

        if best_key and (not current_has_embedding or current_embedding_samples <= 1):
            chosen_identity_key = best_key

        if chosen_identity_key != current_identity_key and not current_has_embedding:
            identity_memory.pop(current_identity_key, None)

        remember_identity(identity_memory, chosen_identity_key, recognition, frame_ts)
        recognition.identity_key = chosen_identity_key
        return recognition

    if best_key:
        remember_identity(identity_memory, best_key, recognition, frame_ts)
        recognition.identity_key = best_key
        return recognition

    identity_key = f"unknown:{uuid.uuid4().hex[:8]}"
    remember_identity(identity_memory, identity_key, recognition, frame_ts)
    recognition.identity_key = identity_key
    return recognition


_MASK_MODEL = None

def get_mask_model():
    global _MASK_MODEL
    if _MASK_MODEL is None:
        model_path = Path("c:/Users/adars/OneDrive/Desktop/FY Project/TestTwo/detector/models/yolov8s-protective-equipment-detection.pt")
        if model_path.exists():
            try:
                print(f"[MASK DETECT] Loading local YOLOv8 mask model: {model_path}...")
                _MASK_MODEL = YOLO(str(model_path))
                print("[MASK DETECT] Loaded local YOLOv8 mask model successfully!")
            except Exception as e:
                print(f"[MASK DETECT] Failed to load local model: {e}")
    return _MASK_MODEL


def is_mouth_covered(face_image: Optional[np.ndarray]) -> bool:
    if face_image is None or face_image.size == 0:
        return False

    model = get_mask_model()
    if model is None:
        return False

    try:
        results = model.predict(face_image, verbose=False)
        if len(results) > 0:
            boxes = results[0].boxes
            for box in boxes:
                cls_id = int(box.cls[0].item())
                label = results[0].names[cls_id]
                conf = float(box.conf[0].item())
                if label == "mask" and conf > 0.40:
                    print(f"[MASK DETECT] YOLO model detected mask with confidence: {conf:.3f}")
                    return True
    except Exception as e:
        print(f"[MASK DETECT] YOLO inference failed: {e}")
        return False

    return False


def recognize_person(face_image_source: Any, body_image_source: Optional[Any] = None) -> RecognitionResult:
    registry = [face for face in load_registered_faces() if face.get("embedding") is not None]

    if not registry:
        return RecognitionResult(
            person_name=None,
            registry_id=None,
            face_distance=None,
            face_threshold=FACE_MATCH_THRESHOLD,
            recognition_status="unknown",
            suspicious=True,
            label="Unknown person",
            embedding=None,
        )

    if not FACE_RECOGNITION_AVAILABLE:
        warn_face_recognition_unavailable()
        return RecognitionResult(
            person_name=None,
            registry_id=None,
            face_distance=None,
            face_threshold=FACE_MATCH_THRESHOLD,
            recognition_status="unknown",
            suspicious=True,
            label="Unknown person",
            embedding=None,
        )

    candidate_embedding = None
    face_image = load_bgr_image(face_image_source)
    mask_detected = is_mouth_covered(face_image)

    # 1. Try alignment-enabled face detection on the full body crop first (best matches)
    if body_image_source is not None:
        candidate_embedding = build_face_embedding(body_image_source, detect_face=True)

    # 2. Try alignment-enabled face detection on the mathematical face crop
    if candidate_embedding is None:
        candidate_embedding = build_face_embedding(face_image_source, detect_face=True)

    # 3. Fallback to direct embedding extraction on the mathematical face crop (fast, reliable fallback if detection fails)
    if candidate_embedding is None:
        candidate_embedding = build_face_embedding(face_image_source, detect_face=False)

    if candidate_embedding is None:
        alternative_crops: List[np.ndarray] = []
        if face_image is not None:
            detected_face_crop = extract_face_crop(face_image)
            if detected_face_crop is not None and detected_face_crop.size != 0:
                alternative_crops.append(prefer_resized_image(detected_face_crop))

            head_fallback_crop = build_head_fallback_crop(face_image)
            if head_fallback_crop is not None and head_fallback_crop.size != 0:
                resized_head_crop = prefer_resized_image(head_fallback_crop)
                if not alternative_crops or not np.array_equal(resized_head_crop, alternative_crops[-1]):
                    alternative_crops.append(resized_head_crop)

        for crop in alternative_crops:
            candidate_embedding = build_face_embedding(crop, detect_face=True)
            if candidate_embedding is not None:
                break

        if candidate_embedding is None:
            for crop in alternative_crops:
                candidate_embedding = build_face_embedding(crop, detect_face=False)
                if candidate_embedding is not None:
                    break

    if candidate_embedding is None:
        print("[RECOG] FAILED: Could not extract any face embedding from the crop.")
        return RecognitionResult(
            person_name=None,
            registry_id=None,
            face_distance=None,
            face_threshold=FACE_MATCH_THRESHOLD,
            recognition_status="unknown",
            suspicious=True,
            label="Unknown person",
            embedding=None,
        )

    print(f"[RECOG] Embedding extracted OK (dim={len(candidate_embedding)})")



    # Group matches by name to find best distance for each unique person
    best_matches_by_name = {}
    for registered_face in registry:
        name = registered_face["name"]
        distance = cosine_distance(candidate_embedding, registered_face["embedding"])
        print(f"[RECOG] vs '{name}' ({registered_face.get('file_name', '')}): distance={distance:.4f}")
        if name not in best_matches_by_name or distance < best_matches_by_name[name]["distance"]:
            best_matches_by_name[name] = {
                "distance": distance,
                "face": registered_face
            }

    sorted_candidates = sorted(best_matches_by_name.values(), key=lambda x: x["distance"])
    best_candidate = sorted_candidates[0]
    best_distance = best_candidate["distance"]
    best_match = best_candidate["face"]

    # Ambiguity check: compare best person match against the second best person match (different name)
    is_ambiguous = False
    if len(sorted_candidates) > 1:
        second_distance = sorted_candidates[1]["distance"]
        ratio = best_distance / max(1e-5, second_distance)
        if best_distance > FACE_MATCH_THRESHOLD:
            # For partial matches, require a stronger ratio (gap) to avoid false positives
            if ratio > 0.85:
                is_ambiguous = True
                print(f"[RECOG] Ambiguous partial match: '{best_match['name']}' ({best_distance:.4f}) vs '{sorted_candidates[1]['face']['name']}' ({second_distance:.4f}), ratio={ratio:.3f} > 0.85")
        else:
            # For sure matches, allow a slightly looser ratio but still prevent extreme overlap
            if ratio > 0.95:
                is_ambiguous = True
                print(f"[RECOG] Ambiguous sure match: '{best_match['name']}' ({best_distance:.4f}) vs '{sorted_candidates[1]['face']['name']}' ({second_distance:.4f}), ratio={ratio:.3f} > 0.95")

    if best_match and best_distance <= FACE_MATCH_THRESHOLD and not is_ambiguous and not mask_detected:
        # Cosine distance to percentage mapping: 0.0 is 100%, FACE_MATCH_THRESHOLD is 70%
        pct = int(100 - (best_distance / FACE_MATCH_THRESHOLD) * 30)
        pct = max(70, min(100, pct))
        print(f"[RECOG] MATCH: {best_match['name']} (distance={best_distance:.4f}, confidence={pct}%)")
        return RecognitionResult(
            person_name=best_match["name"],
            registry_id=best_match["id"],
            face_distance=best_distance,
            face_threshold=FACE_MATCH_THRESHOLD,
            recognition_status="registered",
            suspicious=False,
            label=f"{best_match['name']} ({pct}%)",
            embedding=candidate_embedding,
        )

    # Upper threshold for uncertain/partial/masked matches (e.g. 0.70)
    PARTIAL_MATCH_THRESHOLD = 0.70
    if best_match and best_distance <= PARTIAL_MATCH_THRESHOLD and not is_ambiguous:
        # Cosine distance to percentage mapping for partial: FACE_MATCH_THRESHOLD is 70%, 0.70 is 30%
        pct = int(70 - ((best_distance - FACE_MATCH_THRESHOLD) / (PARTIAL_MATCH_THRESHOLD - FACE_MATCH_THRESHOLD)) * 40)
        pct = max(30, min(69, pct))
        print(f"[RECOG] PARTIAL MATCH: {best_match['name']} (distance={best_distance:.4f}, confidence={pct}%)")
        return RecognitionResult(
            person_name=best_match["name"],
            registry_id=best_match["id"],
            face_distance=best_distance,
            face_threshold=PARTIAL_MATCH_THRESHOLD,
            recognition_status="partial",
            suspicious=True,
            label=f"Suspected: {best_match['name']} ({pct}%)",
            embedding=candidate_embedding,
        )

    reason = "ambiguous match" if is_ambiguous else f"distance {best_distance:.4f} > threshold"
    print(f"[RECOG] NO MATCH ({reason}): best was '{best_match['name'] if best_match else 'none'}' at distance={best_distance:.4f}")
    return RecognitionResult(
        person_name=best_match["name"] if best_match else None,
        registry_id=best_match["id"] if best_match else None,
        face_distance=best_distance if best_match else None,
        face_threshold=FACE_MATCH_THRESHOLD,
        recognition_status="unknown",
        suspicious=True,
        label="Unknown person",
        embedding=candidate_embedding,
    )

POSE_CONNECTIONS = [
    # Torso
    (5, 6), (5, 11), (6, 12), (11, 12),
    # Left Arm
    (5, 7), (7, 9),
    # Right Arm
    (6, 8), (8, 10),
    # Left Leg
    (11, 13), (13, 15),
    # Right Leg
    (12, 14), (14, 16)
]

def get_kpt_dist(kpts, idx1, idx2):
    if kpts is None or len(kpts) <= max(idx1, idx2):
        return 0.0
    x1, y1, conf1 = kpts[idx1]
    x2, y2, conf2 = kpts[idx2]
    if conf1 < 0.1 or conf2 < 0.1:
        return 0.0
    return math.hypot(x2 - x1, y2 - y1)

def get_kpt_xy(kpts, idx):
    if kpts is None or len(kpts) <= idx:
        return None
    x, y, conf = kpts[idx]
    if conf < 0.1:
        return None
    return (float(x), float(y))

def get_kpt_vel(history, idx, k):
    if len(history) < k + 1:
        return 0.0
    pos_curr = get_kpt_xy(history[-1], idx)
    pos_prev = get_kpt_xy(history[-1 - k], idx)
    if pos_curr and pos_prev:
        raw_dist = math.hypot(pos_curr[0] - pos_prev[0], pos_curr[1] - pos_prev[1])
        if raw_dist < 4.0:  # Dead-zone noise filter for keypoint jitter
            return 0.0
        return raw_dist / float(k)
    return 0.0

def get_kpt_acc(history, idx, k):
    if len(history) < 2 * k + 1:
        return 0.0
    pos_curr = get_kpt_xy(history[-1], idx)
    pos_mid = get_kpt_xy(history[-1 - k], idx)
    pos_prev = get_kpt_xy(history[-1 - 2 * k], idx)
    
    if pos_curr and pos_mid and pos_prev:
        raw_dist_curr = math.hypot(pos_curr[0] - pos_mid[0], pos_curr[1] - pos_mid[1])
        raw_dist_prev = math.hypot(pos_mid[0] - pos_prev[0], pos_mid[1] - pos_prev[1])
        
        v_curr = 0.0 if raw_dist_curr < 4.0 else raw_dist_curr / float(k)
        v_prev = 0.0 if raw_dist_prev < 4.0 else raw_dist_prev / float(k)
        return (v_curr - v_prev) / float(k)
    return 0.0

def get_elbow_angle(kpts, side="left"):
    if side == "left":
        s_idx, e_idx, w_idx = 5, 7, 9
    else:
        s_idx, e_idx, w_idx = 6, 8, 10
        
    s = get_kpt_xy(kpts, s_idx)
    e = get_kpt_xy(kpts, e_idx)
    w = get_kpt_xy(kpts, w_idx)
    
    if s and e and w:
        v1 = (s[0] - e[0], s[1] - e[1])
        v2 = (w[0] - e[0], w[1] - e[1])
        dot = v1[0]*v2[0] + v1[1]*v2[1]
        mag1 = math.hypot(v1[0], v1[1])
        mag2 = math.hypot(v2[0], v2[1])
        if mag1 > 0.1 and mag2 > 0.1:
            val = dot / (mag1 * mag2)
            val = max(-1.0, min(1.0, val))
            return math.degrees(math.acos(val))
    return None

def detect_strike_action(history) -> bool:
    if len(history) < 8:
        return False
        
    recent = history[-8:]
    
    left_angles = []
    right_angles = []
    
    for h in recent:
        left_angles.append(get_elbow_angle(h, "left"))
        right_angles.append(get_elbow_angle(h, "right"))
        
    # Check left arm strike
    for i in range(len(left_angles)):
        for j in range(i + 1, len(left_angles)):
            if j - i <= 5:
                ang_i = left_angles[i]
                ang_j = left_angles[j]
                if ang_i is not None and ang_j is not None:
                    if ang_j - ang_i >= 35.0 and ang_j >= 135.0:
                        w_i = get_kpt_xy(recent[i], 9)
                        w_j = get_kpt_xy(recent[j], 9)
                        if w_i and w_j:
                            raw_dist = math.hypot(w_j[0] - w_i[0], w_j[1] - w_i[1])
                            if raw_dist > 15.0:
                                return True
                                
    # Check right arm strike
    for i in range(len(right_angles)):
        for j in range(i + 1, len(right_angles)):
            if j - i <= 5:
                ang_i = right_angles[i]
                ang_j = right_angles[j]
                if ang_i is not None and ang_j is not None:
                    if ang_j - ang_i >= 35.0 and ang_j >= 135.0:
                        w_i = get_kpt_xy(recent[i], 10)
                        w_j = get_kpt_xy(recent[j], 10)
                        if w_i and w_j:
                            raw_dist = math.hypot(w_j[0] - w_i[0], w_j[1] - w_i[1])
                            if raw_dist > 15.0:
                                return True
                                
    return False

def predict_action_pytorch(keypoint_history) -> Optional[str]:
    try:
        import torch
        model = load_action_classifier()
        if model is None:
            return None
            
        if len(keypoint_history) < 10:
            return None
            
        # Take the last 100 frames
        history_slice = keypoint_history[-100:]
        if len(history_slice) < 100:
            padding_len = 100 - len(history_slice)
            history_slice = [history_slice[0]] * padding_len + history_slice
            
        frame_vectors = []
        for kpts in history_slice:
            extracted = []
            # joints order: 5: s_l, 6: s_r, 7: e_l, 8: e_r, 9: w_l, 10: w_r, 11: h_l, 12: h_r
            for idx in [5, 6, 7, 8, 9, 10, 11, 12]:
                if kpts is not None and len(kpts) > idx:
                    extracted.append([kpts[idx][0], kpts[idx][1]])
                else:
                    extracted.append([0.0, 0.0])
            extracted = np.array(extracted, dtype=np.float32) # [8, 2]
            
            # Normalize
            hip_l = extracted[6]
            hip_r = extracted[7]
            hip_center = (hip_l + hip_r) / 2.0
            
            sh_l = extracted[0]
            sh_r = extracted[1]
            sh_width = math.hypot(sh_l[0] - sh_r[0], sh_l[1] - sh_r[1])
            if sh_width < 15.0:
                sh_width = 15.0
                
            normalized = (extracted - hip_center) / sh_width
            frame_vectors.append(normalized.flatten())
            
        # Convert to tensor shape [1, 100, 16]
        input_tensor = torch.tensor([frame_vectors], dtype=torch.float32)
        with torch.no_grad():
            outputs = model(input_tensor)
            pred_class = int(torch.argmax(outputs, dim=1)[0].item())
            
        classes = ["calm", "gesturing", "hitting"]
        return classes[pred_class]
    except Exception as e:
        print("[ACTION MODEL] Error during PyTorch action prediction:", e)
        return None

def compute_lma_features(history):
    if not history:
        return None
        
    kpts = history[-1]
    
    # Baseline
    base_dist = get_kpt_dist(kpts, 11, 13) # left hip to left knee
    if base_dist < 5.0:
        base_dist = get_kpt_dist(kpts, 12, 14) # fallback to right hip to right knee
    if base_dist < 5.0:
        base_dist = 60.0
        
    norm_factor = base_dist / 60.0
    
    # Body distances
    l_ankle_l_hip = get_kpt_dist(kpts, 15, 11)
    r_ankle_r_hip = get_kpt_dist(kpts, 16, 12)
    l_wrist_nose = get_kpt_dist(kpts, 9, 0)
    r_wrist_nose = get_kpt_dist(kpts, 10, 0)
    l_wrist_l_hip = get_kpt_dist(kpts, 9, 11)
    r_wrist_r_hip = get_kpt_dist(kpts, 10, 12)
    
    max_k = 10
    k = max(1, min(max_k, (len(history) - 1) // 2))
    
    # Velocities
    l_ankle_v = get_kpt_vel(history, 15, k)
    r_ankle_v = get_kpt_vel(history, 16, k)
    l_hip_v = get_kpt_vel(history, 11, k)
    r_hip_v = get_kpt_vel(history, 12, k)
    l_wrist_v = get_kpt_vel(history, 9, k)
    r_wrist_v = get_kpt_vel(history, 10, k)
    
    # Accelerations
    l_ankle_a = get_kpt_acc(history, 15, k)
    r_ankle_a = get_kpt_acc(history, 16, k)
    l_hip_a = get_kpt_acc(history, 11, k)
    r_hip_a = get_kpt_acc(history, 12, k)
    l_wrist_a = get_kpt_acc(history, 9, k)
    r_wrist_a = get_kpt_acc(history, 10, k)
    
    # Normalize features
    feature_vector = [
        l_ankle_l_hip / norm_factor,
        r_ankle_r_hip / norm_factor,
        l_wrist_nose / norm_factor,
        r_wrist_nose / norm_factor,
        l_wrist_l_hip / norm_factor,
        r_wrist_r_hip / norm_factor,
        
        l_ankle_v / norm_factor,
        r_ankle_v / norm_factor,
        l_hip_v / norm_factor,
        r_hip_v / norm_factor,
        l_wrist_v / norm_factor,
        r_wrist_v / norm_factor,
        
        l_ankle_a / norm_factor,
        r_ankle_a / norm_factor,
        l_hip_a / norm_factor,
        r_hip_a / norm_factor,
        l_wrist_a / norm_factor,
        r_wrist_a / norm_factor
    ]
    
    return feature_vector

def get_heuristic_labels(history, feature_vector):
    l_ankle_l_hip, r_ankle_r_hip, l_wrist_nose, r_wrist_nose, l_wrist_l_hip, r_wrist_r_hip = feature_vector[0:6]
    l_ankle_v, r_ankle_v, l_hip_v, r_hip_v, l_wrist_v, r_wrist_v = feature_vector[6:12]
    l_ankle_a, r_ankle_a, l_hip_a, r_hip_a, l_wrist_a, r_wrist_a = feature_vector[12:18]
    
    active_labels = []
    
    kpts = history[-1]
    l_shoulder = get_kpt_xy(kpts, 5)
    r_shoulder = get_kpt_xy(kpts, 6)
    l_wrist = get_kpt_xy(kpts, 9)
    r_wrist = get_kpt_xy(kpts, 10)
    
    if len(history) > 10:
        prev_kpts = history[-10]
        curr_l_hip = get_kpt_dist(kpts, 9, 11)
        prev_l_hip = get_kpt_dist(prev_kpts, 9, 11)
        curr_r_hip = get_kpt_dist(kpts, 10, 12)
        prev_r_hip = get_kpt_dist(prev_kpts, 10, 12)
        
        dist_diff = (curr_l_hip - prev_l_hip) + (curr_r_hip - prev_r_hip)
        
        if dist_diff > 1.5:
            active_labels.append("opening")
        elif dist_diff < -1.5:
            active_labels.append("enclosing")
            
    if l_shoulder and r_shoulder and l_wrist and r_wrist:
        shoulder_width = math.hypot(l_shoulder[0] - r_shoulder[0], l_shoulder[1] - r_shoulder[1])
        l_dist_x = l_wrist[0] - l_shoulder[0]
        r_dist_x = r_wrist[0] - r_shoulder[0]
        
        if abs(l_dist_x) > 0.8 * shoulder_width and abs(r_dist_x) > 0.8 * shoulder_width:
            active_labels.append("side-open")
            
        midline = (l_shoulder[0] + r_shoulder[0]) / 2.0
        if (l_shoulder[0] < r_shoulder[0]):
            if l_wrist[0] > midline + 0.1 * shoulder_width or r_wrist[0] < midline - 0.1 * shoulder_width:
                active_labels.append("side-across")
        else:
            if l_wrist[0] < midline - 0.1 * shoulder_width or r_wrist[0] > midline + 0.1 * shoulder_width:
                active_labels.append("side-across")
                
    if len(history) > 15:
        avg_wrist_v = (l_wrist_v + r_wrist_v) / 2.0
        if avg_wrist_v > 4.5:
            l_coords_x = []
            for h in history[-15:]:
                pos = get_kpt_xy(h, 9)
                if pos:
                    l_coords_x.append(pos[0])
            if len(l_coords_x) > 5:
                diffs = [l_coords_x[j+1] - l_coords_x[j] for j in range(len(l_coords_x)-1)]
                signs = [1 if d > 0 else -1 for d in diffs if abs(d) > 0.5]
                direction_changes = sum(1 for j in range(len(signs)-1) if signs[j] != signs[j+1])
                if direction_changes >= 2:
                    active_labels.append("swing")
                    
    avg_vel = (l_wrist_v + r_wrist_v + l_ankle_v + r_ankle_v) / 4.0
    avg_acc = (l_wrist_a + r_wrist_a + l_ankle_a + r_ankle_a) / 4.0
    max_acc = max(abs(l_wrist_a), abs(r_wrist_a), abs(l_ankle_a), abs(r_ankle_a))
    
    # Check for geometric elbow-extension strike or extreme wrist acceleration
    is_striking = detect_strike_action(history)
    max_wrist_acc = max(abs(l_wrist_a), abs(r_wrist_a))
    if is_striking or max_wrist_acc > 15.0:
        active_labels.append("striking")
    
    if max_acc > 12.0:
        active_labels.append("implusive")
    elif avg_vel > 7.5 or avg_acc > 4.5:
        active_labels.append("strong")
    else:
        active_labels.append("light")
        
    if not active_labels:
        active_labels.append("light")
        
    return active_labels

_MOVEMENT_MODEL = None

def get_movement_model():
    global _MOVEMENT_MODEL
    if _MOVEMENT_MODEL is None:
        model_path = Path("c:/Users/adars/OneDrive/Desktop/FY Project/TestTwo/detector/randomForest_Four_base.joblib")
        if not model_path.exists():
            model_path = Path("c:/Users/adars/OneDrive/Desktop/FY Project/TestTwo/randomForest_Four_base.joblib")
        if model_path.exists() and JOBLIB_AVAILABLE:
            try:
                print(f"[MOVEMENT MODEL] Loading RandomForest model from: {model_path}...")
                _MOVEMENT_MODEL = load(str(model_path))
                print("[MOVEMENT MODEL] Loaded RandomForest model successfully!")
            except Exception as e:
                print("Error loading RandomForest model:", e)
    return _MOVEMENT_MODEL

def classify_movement(history, feature_vector):
    rfc = get_movement_model()
    if rfc is not None:
        try:
            pred_class_array = rfc.predict([feature_vector])
            pred_class_list = pred_class_array[0].tolist()
            
            classes = ['enclosing', 'implusive', 'light', 'opening', 'side-across','side-open', 'strong', 'swing']
            active_labels = [classes[i] for i, val in enumerate(pred_class_list) if val == 1]
            return active_labels
        except Exception as e:
            print("Error predicting using RandomForest model:", e)
            
    return get_heuristic_labels(history, feature_vector)

def draw_skeleton(img, kpts):
    if kpts is None:
        return
    for idx1, idx2 in POSE_CONNECTIONS:
        if idx1 < len(kpts) and idx2 < len(kpts):
            x1, y1, conf1 = kpts[idx1]
            x2, y2, conf2 = kpts[idx2]
            if conf1 > 0.3 and conf2 > 0.3:
                cv2.line(img, (int(x1), int(y1)), (int(x2), int(y2)), (0, 165, 255), 2)
    for idx, (x, y, conf) in enumerate(kpts):
        if idx in {0, 3, 4}:
            continue
        if conf > 0.3:
            cv2.circle(img, (int(x), int(y)), 4, (255, 0, 0), -1)

def draw_text_with_outline(img, text, org, font, scale, color, thickness):
    cv2.putText(img, text, org, font, scale, (0, 0, 0), thickness + 2, cv2.LINE_AA)
    cv2.putText(img, text, org, font, scale, color, thickness, cv2.LINE_AA)


def build_alert_payload(
    *,
    track_info: TrackInfo,
    event: str,
    timestamp_ms: int,
    screenshot_path: Optional[str] = None,
    snapshot_paths: Optional[List[str]] = None,
    video_path: Optional[str] = None,
    duration_ms: Optional[int] = None,
) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "id": track_info.alert_id,
        "session_id": SESSION_ID,
        "event": event,
        "track_id": track_info.track_id,
        "cls": track_info.cls,
        "timestamp": timestamp_ms,
        "start_timestamp": int(track_info.start_ts * 1000),
        "suspicious": track_info.suspicious,
        "person_name": track_info.person_name,
        "registry_id": track_info.registry_id,
        "face_distance": track_info.face_distance,
        "recognition_status": track_info.recognition_status,
        "label": track_info.label,
        "identity_key": track_info.identity_key,
        "motion_labels": track_info.motion_labels,
        "meta": {
            "face_threshold": track_info.face_threshold,
            "recognition_source": "deepface-embedding" if FACE_RECOGNITION_AVAILABLE else "unavailable",
            "suspicious_video_delay_sec": SUSPICIOUS_RECORD_DELAY_SEC,
        },
    }

    if event == "ended":
        payload["end_timestamp"] = timestamp_ms
        payload["duration_ms"] = duration_ms

    if screenshot_path:
        payload["screenshot_path"] = screenshot_path

    if snapshot_paths:
        payload["snapshot_paths"] = snapshot_paths

    if video_path:
        payload["video_path"] = video_path

    return payload


def distance_to_percent(dist: Optional[float]) -> int:
    if dist is None:
        return 0
    t = FACE_MATCH_THRESHOLD
    if dist <= t:
        pct = int(100 - (dist / t) * 30)
        return max(70, min(100, pct))
    elif dist <= 0.70:
        pct = int(70 - ((dist - t) / (0.70 - t)) * 40)
        return max(30, min(69, pct))
    elif dist <= 0.88:
        pct = int(30 - ((dist - 0.70) / 0.18) * 20)
        return max(10, min(29, pct))
    else:
        pct = int(10 - ((dist - 0.88) / 0.12) * 9)
        return max(1, min(9, pct))


def draw_detection_box(img: np.ndarray, track_info: TrackInfo) -> None:
    x1, y1, x2, y2 = track_info.bbox

    if track_info.cls == "person":
        if track_info.recognition_status == "registered":
            color = (34, 197, 94)
            status_label = "registered"
            label_text = track_info.label
        elif track_info.recognition_status == "partial":
            color = (0, 165, 255)  # Orange in BGR
            status_label = "uncertain"
            label_text = "Uncertain face"
        else:
            color = (0, 0, 255)
            status_label = "unknown"
            label_text = "Unknown person"

        cv2.rectangle(img, (x1, y1), (x2, y2), color, 2)
        
        if hasattr(track_info, "keypoints") and track_info.keypoints is not None:
            draw_skeleton(img, track_info.keypoints)
            
        motion_str = ", ".join(track_info.motion_labels) if track_info.motion_labels else "detecting"
        text = f"{label_text} | {status_label} | {track_info.confidence:.2f} | id:{track_info.track_id} | motion: {motion_str}"
    else:
        # Non-person objects get a distinct cyan/sky-blue border and a cleaner label
        color = (255, 191, 0)
        cv2.rectangle(img, (x1, y1), (x2, y2), color, 2)
        text = f"{track_info.label} | {track_info.confidence:.2f} | id:{track_info.track_id}"

    draw_text_with_outline(
        img,
        text,
        (x1, max(y1 - 8, 18)),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.5,
        (255, 255, 255),
        1
    )


class ThreadedCamera:
    def __init__(self, index: int, width: int, height: int, fps: int):
        if sys.platform.startswith("win") and hasattr(cv2, "CAP_DSHOW"):
            self.capture = cv2.VideoCapture(index, cv2.CAP_DSHOW)
        else:
            self.capture = cv2.VideoCapture(index)

        self.capture.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        self.capture.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        self.capture.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        self.capture.set(cv2.CAP_PROP_FPS, fps)
        if hasattr(cv2, "CAP_PROP_BUFFERSIZE"):
            self.capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)

        self.grabbed, self.frame = self.capture.read()
        self.frame_id = 0
        self.started = False
        self.read_lock = threading.Lock()

    def start(self):
        if self.started:
            return self
        self.started = True
        self.thread = threading.Thread(target=self.update, args=(), daemon=True)
        self.thread.start()
        return self

    def update(self):
        while self.started:
            grabbed, frame = self.capture.read()
            with self.read_lock:
                self.grabbed = grabbed
                if grabbed:
                    self.frame = frame
                    self.frame_id += 1

    def read(self) -> Tuple[bool, Optional[np.ndarray]]:
        with self.read_lock:
            frame_copy = self.frame.copy() if self.frame is not None else None
            return self.grabbed, frame_copy

    def isOpened(self) -> bool:
        return self.capture.isOpened()

    def release(self):
        self.started = False
        if hasattr(self, "thread") and self.thread.is_alive():
            self.thread.join(timeout=1.0)
        self.capture.release()


def create_camera_capture() -> ThreadedCamera:
    capture = ThreadedCamera(WEBCAM_INDEX, CAMERA_WIDTH, CAMERA_HEIGHT, CAMERA_TARGET_FPS)
    return capture.start()


def run_tracker_on_frame(model: YOLO, frame: np.ndarray, classes: List[int], conf: float = MIN_CONF):
    kwargs = {
        "source": frame,
        "persist": True,
        "tracker": TRACKER,
        "conf": conf,
        "verbose": False,
        "classes": classes,
        "imgsz": MODEL_IMAGE_SIZE,
    }

    if TRACK_DEVICE is not None:
        kwargs["device"] = TRACK_DEVICE

    try:
        return model.track(**kwargs)
    except TypeError:
        kwargs.pop("device", None)
        return model.track(**kwargs)


def process_detection_frame(
    pose_model: YOLO,
    detect_model: YOLO,
    coco_model: YOLO,
    frame: np.ndarray,
    frame_ts: float,
    tracks: Dict[int, TrackInfo],
    identity_memory: Dict[str, IdentityInfo],
) -> None:
    t_start = time.time()

    # 1. Run pose tracker for persons (class 0)
    t_pose_0 = time.time()
    pose_results = run_tracker_on_frame(pose_model, frame, classes=[0], conf=0.35)
    t_pose = (time.time() - t_pose_0) * 1000

    # 2. Run detect tracker for objects in custom threat model (class 3: knife only)
    t_threat_0 = time.time()
    detect_results = run_tracker_on_frame(detect_model, frame, classes=[3], conf=0.12)
    t_threat = (time.time() - t_threat_0) * 1000

    # 3. Run detect tracker for objects in COCO model - DISABLED for optimization!
    t_coco_0 = time.time()
    # coco_results = run_tracker_on_frame(coco_model, frame, classes=[39, 43, 67], conf=0.12)
    coco_results = []
    t_coco = (time.time() - t_coco_0) * 1000

    t_action_sum = 0.0

    combined_detections = []

    # Get only benign COCO detect boxes (cell phone, bottle) for person overlap filtering.
    # Threats and other objects should never suppress person detections.
    detect_boxes_geom = []
    if coco_results:
        c_res = coco_results[0]
        c_boxes = getattr(c_res, "boxes", []) or []
        for c_box in c_boxes:
            try:
                cls_id = int(c_box.cls[0].item())
                # 39: bottle, 67: cell phone
                if cls_id in (39, 67):
                    d_raw = c_box.xyxy[0].cpu().numpy().tolist()
                    detect_boxes_geom.append(sanitize_bbox(frame.shape, d_raw))
            except Exception:
                pass

    if pose_results:
        result = pose_results[0]
        boxes = getattr(result, "boxes", []) or []
        for i, box in enumerate(boxes):
            try:
                p_raw = box.xyxy[0].cpu().numpy().tolist()
                p_geom = sanitize_bbox(frame.shape, p_raw)
            except Exception:
                continue

            # Filter out phones/objects falsely detected as persons by the pose model.
            # A real person always has several visible body keypoints (confidence > 0.25).
            # A phone or background object detected as "person" has 0-1 visible keypoints.
            if hasattr(result, "keypoints") and result.keypoints is not None:
                kpts = result.keypoints
                if hasattr(kpts, "conf") and kpts.conf is not None and len(kpts.conf) > i:
                    conf_arr = kpts.conf[i]
                    if conf_arr is not None:
                        try:
                            conf_numpy = conf_arr.cpu().numpy()
                            visible_kpt_count = int(np.sum(conf_numpy > 0.25))
                            if visible_kpt_count < 4:
                                print(f"[FILTER] Suppressed fake person detection: only {visible_kpt_count} visible keypoints (need >= 4)")
                                continue
                        except Exception:
                            pass

            # Check if this person box overlaps too much with any object box (e.g. phone/bottle)
            is_false_person = False
            for d_geom in detect_boxes_geom:
                ratio = get_box_intersection_ratio(p_geom, d_geom)
                if ratio > 0.65:
                    is_false_person = True
                    print(f"[FILTER] Suppressed fake person detection overlapping with object (ratio={ratio:.2f})")
                    break

            if is_false_person:
                continue


            combined_detections.append({
                "box": box,
                "is_pose": True,
                "orig_idx": i,
                "result": result,
                "model_names": pose_model.names
            })

    if detect_results:
        result = detect_results[0]
        boxes = getattr(result, "boxes", []) or []
        for i, box in enumerate(boxes):
            combined_detections.append({
                "box": box,
                "is_pose": False,
                "is_coco": False,
                "orig_idx": i,
                "result": result,
                "model_names": detect_model.names
            })

    if coco_results:
        result = coco_results[0]
        boxes = getattr(result, "boxes", []) or []
        for i, box in enumerate(boxes):
            combined_detections.append({
                "box": box,
                "is_pose": False,
                "is_coco": True,
                "orig_idx": i,
                "result": result,
                "model_names": coco_model.names
            })

    # Build list of benign COCO detections for suppression (cell phone, bottle)
    coco_benign_boxes = []
    if coco_results:
        c_res = coco_results[0]
        c_boxes = getattr(c_res, "boxes", []) or []
        for c_box in c_boxes:
            try:
                c_cls_idx = int(c_box.cls[0])
                c_cls_name = coco_model.names.get(c_cls_idx, "")
                c_conf = float(c_box.conf[0])
                if c_cls_name in ("cell phone", "bottle") and c_conf >= 0.12:
                    c_raw = c_box.xyxy[0].cpu().numpy().tolist()
                    coco_benign_boxes.append({
                        "geom": sanitize_bbox(frame.shape, c_raw),
                        "cls": c_cls_name,
                        "conf": c_conf
                    })
            except Exception:
                pass

    for det in combined_detections:
        box = det["box"]
        is_pose = det["is_pose"]
        orig_idx = det["orig_idx"]
        result = det["result"]
        names_dict = det["model_names"]

        try:
            cls_idx = int(box.cls[0]) if hasattr(box.cls, "__len__") else int(getattr(box, "cls", 0))
        except Exception:
            cls_idx = int(getattr(box, "cls", 0) if hasattr(box, "cls") else 0)

        cls_name = names_dict.get(cls_idx, str(cls_idx))
        if cls_name not in TRACKED_PERSON_CLASSES:
            continue

        try:
            confidence = float(box.conf[0]) if hasattr(box.conf, "__len__") else float(getattr(box, "conf", 0.0))
        except Exception:
            confidence = float(getattr(box, "conf", 0.0) or 0.0)

        req_conf = CLASS_CONF_THRESHOLDS.get(cls_name, MIN_CONF)
        if cls_name in ("knife", "baseball bat", "scissors", "Gun", "bottle", "cell phone"):
            print(f"[DEBUG DETECT] Class: {cls_name}, Conf: {confidence:.3f} (threshold: {req_conf})")
        if confidence < req_conf:
            continue

        try:
            raw_bbox = box.xyxy[0].cpu().numpy().tolist()
        except Exception:
            try:
                raw_bbox = list(map(float, box.xyxy))
            except Exception:
                continue

        track_id = None
        if hasattr(box, "id"):
            try:
                value = box.id[0] if hasattr(box.id, "__len__") else box.id
                track_id = int(value)
            except Exception:
                try:
                    track_id = int(getattr(box, "id"))
                except Exception:
                    track_id = None
        elif hasattr(box, "track_id"):
            try:
                track_id = int(getattr(box, "track_id"))
            except Exception:
                track_id = None

        if track_id is None:
            continue

        # Offset track IDs from object detector to avoid clashes
        if not is_pose:
            if det.get("is_coco", False):
                track_id += 20000
            else:
                track_id += 10000

        body_bbox = sanitize_bbox(frame.shape, raw_bbox)

        # Suppression check: if this is a threat but overlaps with a benign COCO detection, suppress it.
        if not is_pose and cls_name in ("Gun", "explosion", "grenade", "knife", "baseball bat", "scissors"):
            is_suppressed = False
            for benign in coco_benign_boxes:
                iou = get_box_iou(body_bbox, benign["geom"])
                ratio_benign = get_box_intersection_ratio(benign["geom"], body_bbox)
                if iou > 0.35 or ratio_benign > 0.45:
                    print(f"[FILTER] Suppressing false threat '{cls_name}' (conf: {confidence:.3f}) overlapping with COCO benign '{benign['cls']}' (conf: {benign['conf']:.3f}, IoU: {iou:.2f}, ratio: {ratio_benign:.2f})")
                    is_suppressed = True
                    break
            if is_suppressed:
                continue

        # Suppression check: if this is a cell phone but it overlaps significantly with a person's estimated face region, suppress it.
        if not is_pose and cls_name == "cell phone":
            is_mask_false_positive = False
            for other_det in combined_detections:
                if other_det["is_pose"]:  # person pose detection
                    try:
                        p_box = other_det["box"]
                        p_raw = p_box.xyxy[0].cpu().numpy().tolist()
                        p_geom = sanitize_bbox(frame.shape, p_raw)
                        p_face_geom = estimate_face_bbox(frame.shape, p_geom)
                        
                        iou = get_box_iou(body_bbox, p_face_geom)
                        if iou > 0.30:  # cell phone box overlaps significantly with face region
                            print(f"[FILTER] Suppressing false cell phone '{cls_name}' (conf: {confidence:.3f}) overlapping with person's face region (IoU: {iou:.2f})")
                            is_mask_false_positive = True
                            break
                    except Exception:
                        pass
            if is_mask_false_positive:
                continue

        if cls_name == "person":
            if not is_viable_person_bbox(frame.shape, body_bbox):
                continue
            bbox = estimate_face_bbox(frame.shape, body_bbox)
        else:
            bbox = body_bbox

        if track_id not in tracks:
            track_info = TrackInfo(
                track_id=track_id,
                cls=cls_name,
                bbox=bbox,
                confidence=confidence,
                start_ts=frame_ts,
                last_seen_ts=frame_ts,
                screenshot_path="",
                sent_start_alert=False,
                last_recognition_attempt_ts=0.0,
                detection_hits=1,
                body_bbox=body_bbox if cls_name == "person" else None,
            )
            if cls_name == "person":
                face_crop = crop_bbox(frame, bbox)
                body_crop = crop_bbox(frame, body_bbox)

                def bg_recognize_new(t_info, f_crop, b_crop, ts):
                    try:
                        recognition = recognize_person(f_crop, body_image_source=b_crop)
                        recognition = assign_identity_key(
                            recognition,
                            identity_memory,
                            ts,
                            current_identity_key=t_info.identity_key,
                        )
                        previous_status = t_info.recognition_status
                        apply_recognition_result(t_info, recognition, ts)

                        if recognition.recognition_status == "registered":
                            if t_info.sent_start_alert:
                                payload = build_alert_payload(
                                    track_info=t_info,
                                    event="update",
                                    timestamp_ms=int(ts * 1000),
                                    screenshot_path=t_info.screenshot_path,
                                )
                                post_alert(payload)

                            reset_suspicious_media(t_info)
                    except Exception as e:
                        import traceback
                        print(f"[ERROR] bg_recognize_new failed for track {t_info.track_id}: {e}")
                        traceback.print_exc()
                    finally:
                        t_info.recognition_in_progress = False

                track_info.recognition_in_progress = True
                track_info.last_recognition_attempt_ts = frame_ts
                track_info.recognition_attempts = 1
                threading.Thread(
                    target=bg_recognize_new,
                    args=(track_info, face_crop, body_crop, frame_ts),
                    daemon=True
                ).start()
            else:
                track_info.label = CLASS_DISPLAY_NAMES.get(cls_name, cls_name.capitalize())
                track_info.recognition_status = "unclassified"
                track_info.suspicious = False

            tracks[track_id] = track_info
        else:
            track_info = tracks[track_id]
            track_info.bbox = bbox
            track_info.confidence = confidence
            track_info.last_seen_ts = frame_ts
            track_info.detection_hits += 1
            if cls_name == "person":
                track_info.body_bbox = body_bbox
            else:
                track_info.cls = cls_name
                track_info.label = CLASS_DISPLAY_NAMES.get(cls_name, cls_name.capitalize())

            # Run recognition periodically with smart backoff to save CPU
            if track_info.recognition_status == "registered":
                retry_interval = 15.0
            elif track_info.recognition_status == "partial":
                retry_interval = 5.0
            else:
                retry_interval = 0.8 if track_info.recognition_attempts < 3 else 6.0

            if (
                track_info.cls == "person"
                and not track_info.recognition_in_progress
                and frame_ts - track_info.last_recognition_attempt_ts >= retry_interval
            ):
                face_crop = crop_bbox(frame, track_info.bbox)
                body_crop = crop_bbox(frame, track_info.body_bbox) if track_info.body_bbox else face_crop

                # Increment attempts
                track_info.recognition_attempts += 1

                def bg_recognize_existing(t_info, f_crop, b_crop, ts):
                    try:
                        recognition = recognize_person(f_crop, body_image_source=b_crop)
                        recognition = assign_identity_key(
                            recognition,
                            identity_memory,
                            ts,
                            current_identity_key=t_info.identity_key,
                        )
                        previous_status = t_info.recognition_status
                        apply_recognition_result(t_info, recognition, ts)

                        if recognition.recognition_status == "registered":
                            if t_info.sent_start_alert:
                                payload = build_alert_payload(
                                    track_info=t_info,
                                    event="update",
                                    timestamp_ms=int(ts * 1000),
                                    screenshot_path=t_info.screenshot_path,
                                )
                                post_alert(payload)

                            reset_suspicious_media(t_info)
                    except Exception as e:
                        import traceback
                        print(f"[ERROR] bg_recognize_existing failed for track {t_info.track_id}: {e}")
                        traceback.print_exc()
                    finally:
                        t_info.recognition_in_progress = False

                track_info.recognition_in_progress = True
                track_info.last_recognition_attempt_ts = frame_ts
                threading.Thread(
                    target=bg_recognize_existing,
                    args=(track_info, face_crop, body_crop, frame_ts),
                    daemon=True
                ).start()

        # Extract keypoints
        keypoints_data = None
        if is_pose and hasattr(result, "keypoints") and result.keypoints is not None:
            kpts = result.keypoints
            if hasattr(kpts, "xy") and kpts.xy is not None and len(kpts.xy) > orig_idx:
                try:
                    xy = kpts.xy[orig_idx].cpu().numpy()
                    conf = kpts.conf[orig_idx].cpu().numpy() if (hasattr(kpts, "conf") and kpts.conf is not None) else np.ones(17, dtype=np.float32)

                    keypoints_data = np.zeros((17, 3), dtype=np.float32)
                    keypoints_data[:, 0:2] = xy
                    keypoints_data[:, 2] = conf
                    print(f"[POSE] Track {track_id}: keypoints extracted successfully (mean conf: {conf.mean():.2f})")
                except Exception as e:
                    print(f"[POSE] Error extracting keypoints for Track {track_id}: {e}")

        # Update track keypoint info
        if keypoints_data is not None:
            # Apply a lightweight exponential moving average (EMA) filter over the last frame to smooth out raw coordinate jumps/flips
            if len(track_info.keypoint_history) >= 1:
                prev_frame = track_info.keypoint_history[-1]
                smoothed_xy = 0.7 * keypoints_data[:, 0:2] + 0.3 * prev_frame[:, 0:2]
                keypoints_data[:, 0:2] = smoothed_xy

            track_info.keypoints = keypoints_data
            track_info.keypoint_history.append(keypoints_data)
            if len(track_info.keypoint_history) > 120:
                track_info.keypoint_history.pop(0)

            # Perform movement classification once every 5 frames
            t_act_start = time.time()
            if not hasattr(track_info, "action_check_counter"):
                track_info.action_check_counter = 0

            if track_info.action_check_counter % 5 == 0:
                if len(track_info.keypoint_history) >= 2:
                    feature_vector = compute_lma_features(track_info.keypoint_history)
                    if feature_vector:
                        track_info.motion_labels = classify_movement(track_info.keypoint_history, feature_vector)
                    else:
                        track_info.motion_labels = []
                        
                    # Predict high-level action using PyTorch GRU model
                    action_pred = predict_action_pytorch(track_info.keypoint_history)
                    if action_pred:
                        track_info.motion_labels.append(action_pred)
                else:
                    track_info.motion_labels = []
            
            track_info.action_check_counter += 1
            t_action_sum += (time.time() - t_act_start) * 1000

            if not hasattr(track_info, 'motion_history') or track_info.motion_history is None:
                track_info.motion_history = []
            track_info.motion_history.append(track_info.motion_labels)
            if len(track_info.motion_history) > 120:
                track_info.motion_history.pop(0)

            # --- Temporal Face Match Aggregation (60 frames sliding window) ---
            if not getattr(track_info, "latest_recognition_dict", None):
                track_info.latest_recognition_dict = {
                    "name": "unclassified",
                    "label": "Unknown person",
                    "status": "unclassified",
                    "registry_id": None,
                    "face_distance": None,
                    "face_threshold": FACE_MATCH_THRESHOLD,
                    "suspicious": True,
                    "identity_key": None
                }
            if not getattr(track_info, "face_history", None):
                track_info.face_history = [track_info.latest_recognition_dict]

            # Perform majority vote
            classified_votes = [d for d in track_info.face_history if d.get("status") != "unclassified"]
            if classified_votes:
                from collections import Counter
                name_counts = Counter(d.get("name") for d in classified_votes)
                most_common_name, count = name_counts.most_common(1)[0]
                
                # Retrieve the latest matching entry for this name to reflect their live status (mask on/off) instantly
                name_entries = [d for d in classified_votes if d.get("name") == most_common_name]
                best_entry = name_entries[-1]
                
                # Apply aggregated values to track_info
                track_info.person_name = best_entry.get("name") if best_entry.get("name") != "unknown" else None
                track_info.registry_id = best_entry.get("registry_id")
                track_info.face_distance = best_entry.get("face_distance")
                track_info.face_threshold = best_entry.get("face_threshold")
                track_info.recognition_status = best_entry.get("status")
                track_info.suspicious = best_entry.get("suspicious")
                track_info.label = best_entry.get("label")
                track_info.identity_key = best_entry.get("identity_key")

        if should_send_start_alert(track_info, frame_ts):
            track_info.start_alert_pending = True

            # Save snapshot of track face/body crop
            if not track_info.screenshot_path:
                try:
                    snapshot_img = build_track_snapshot_image(track_info, frame)
                    out_path, rel_path, _ = save_track_snapshot_image(track_info, snapshot_img)
                    track_info.screenshot_path = rel_path
                    track_info.screenshot_file_path = out_path
                    record_session_misc(
                        session_id=SESSION_ID,
                        track_id=track_info.track_id,
                        screenshot_path=rel_path,
                        cls=track_info.cls,
                        person_name=track_info.person_name,
                        timestamp=int(frame_ts * 1000)
                    )
                except Exception as e:
                    print(f"Error saving track snapshot: {e}")

            def bg_send_start_alert(t_info, ts):
                try:
                    payload = build_alert_payload(
                        track_info=t_info,
                        event="started",
                        timestamp_ms=int(ts * 1000),
                        screenshot_path=t_info.screenshot_path,
                    )
                    if post_alert(payload):
                        t_info.sent_start_alert = True
                finally:
                    t_info.start_alert_pending = False

            threading.Thread(
                target=bg_send_start_alert,
                args=(track_info, frame_ts),
                daemon=True
            ).start()

    t_total = (time.time() - t_start) * 1000
    print(f"[TIME] process_detection_frame: total={t_total:.1f}ms (Pose={t_pose:.1f}ms, Threat={t_threat:.1f}ms, COCO={t_coco:.1f}ms, Action={t_action_sum:.1f}ms)")




def flush_ended_tracks(frame_ts: float, tracks: Dict[int, TrackInfo]) -> None:
    to_delete: List[int] = []

    for track_id, track_info in list(tracks.items()):
        if frame_ts - track_info.last_seen_ts < END_TIMEOUT_SEC:
            continue

        duration_ms = int((track_info.last_seen_ts - track_info.start_ts) * 1000)
        to_delete.append(track_id)

        def bg_finalize_and_send_ended_alert(t_info, dur_ms):
            if should_collect_suspicious_media(t_info):
                finalize_suspicious_media(t_info)
                snapshot_paths = get_track_snapshot_gallery(t_info)
                video_path = t_info.video_path
            else:
                reset_suspicious_media(t_info)
                snapshot_paths = []
                video_path = None

            if t_info.sent_start_alert:
                payload = build_alert_payload(
                    track_info=t_info,
                    event="ended",
                    timestamp_ms=int(t_info.last_seen_ts * 1000),
                    screenshot_path=t_info.screenshot_path,
                    snapshot_paths=snapshot_paths,
                    video_path=video_path,
                    duration_ms=dur_ms,
                )
                post_alert(payload)
            else:
                delete_primary_track_screenshot(t_info)
                reset_suspicious_media(t_info)

        threading.Thread(
            target=bg_finalize_and_send_ended_alert,
            args=(track_info, duration_ms),
            daemon=True
        ).start()

    for track_id in to_delete:
        del tracks[track_id]


def create_sidebar_view(
    frame: np.ndarray,
    display_fps: float,
    person_count: int,
    object_count: int,
    active_motions: set
) -> np.ndarray:
    # 1. Create a 480x900 canvas
    canvas = np.zeros((480, 900, 3), dtype=np.uint8)

    # 2. Place camera frame on the left
    canvas[0:480, 0:640] = frame

    # 3. Render sidebar on the right side of the canvas
    canvas[0:480, 640:900] = (30, 26, 26) # Dark slate grey

    # Separator
    cv2.line(canvas, (640, 0), (640, 480), (60, 60, 60), 2)

    font = cv2.FONT_HERSHEY_SIMPLEX

    # A. Header title
    cv2.putText(canvas, "SURVEILLANCE", (655, 40), font, 0.62, (34, 197, 94), 2, cv2.LINE_AA) # Green accent
    cv2.line(canvas, (655, 50), (885, 50), (60, 60, 60), 1)

    # B. Performance Stats
    cv2.putText(canvas, f"FPS: {display_fps:.1f}", (655, 80), font, 0.45, (160, 160, 160), 1, cv2.LINE_AA)
    cv2.putText(canvas, f"Device: {TRACK_DEVICE}", (655, 105), font, 0.45, (160, 160, 160), 1, cv2.LINE_AA)

    # C. Counters
    cv2.putText(canvas, "COUNTERS", (655, 155), font, 0.55, (239, 68, 68), 1, cv2.LINE_AA) # Red accent
    cv2.line(canvas, (655, 165), (885, 165), (60, 60, 60), 1)

    cv2.putText(canvas, f"Persons: {person_count}", (655, 195), font, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
    cv2.putText(canvas, f"Objects: {object_count}", (655, 225), font, 0.5, (255, 255, 255), 1, cv2.LINE_AA)

    # D. Motions
    cv2.putText(canvas, "MOTION DETECTED", (655, 280), font, 0.55, (245, 158, 11), 1, cv2.LINE_AA) # Amber accent
    cv2.line(canvas, (655, 290), (885, 290), (60, 60, 60), 1)

    if active_motions:
        y_offset = 325
        for motion in sorted(list(active_motions)):
            cv2.circle(canvas, (665, y_offset - 5), 3, (245, 158, 11), -1)
            cv2.putText(canvas, motion.capitalize(), (680, y_offset), font, 0.45, (240, 240, 240), 1, cv2.LINE_AA)
            y_offset += 25
    else:
        cv2.putText(canvas, "No activity", (655, 325), font, 0.45, (130, 130, 130), 1, cv2.LINE_AA)

    return canvas


def main() -> None:
    warn_face_recognition_unavailable()
    load_registered_faces()

    if not POSE_MODEL_PATH.exists():
        print(f"Pose model weights not found at {POSE_MODEL_PATH}")
        return
    if not DETECT_MODEL_PATH.exists():
        print(f"Detect model weights not found at {DETECT_MODEL_PATH}")
        return
    if not COCO_MODEL_PATH.exists():
        print(f"COCO model weights not found at {COCO_MODEL_PATH}")
        return

    pose_model = YOLO(str(POSE_MODEL_PATH))
    detect_model = YOLO(str(DETECT_MODEL_PATH))
    coco_model = YOLO(str(COCO_MODEL_PATH))
    capture = create_camera_capture()
    if not capture.isOpened():
        print("Could not open the camera.")
        return

    print("Starting tracker. Press q to quit.")
    print("Session ID:", SESSION_ID)
    print(f"Tracking device: {TRACK_DEVICE}")

    tracks: Dict[int, TrackInfo] = {}
    identity_memory: Dict[str, IdentityInfo] = {}
    frame_index = 0
    fps_window_started = time.time()
    fps_window_frames = 0
    display_fps = 0.0

    try:
        while True:
            loop_start = time.time()
            ok, frame = capture.read()
            if not ok:
                print("Failed to read a frame from the camera.")
                break

            frame_ts = time.time()
            frame_index += 1
            fps_window_frames += 1

            if frame_index == 1 or frame_index % DETECTION_STRIDE == 0:
                process_detection_frame(pose_model, detect_model, coco_model, frame, frame_ts, tracks, identity_memory)

            for track_info in tracks.values():
                update_track_media_capture(track_info, frame, frame_ts)

            flush_ended_tracks(frame_ts, tracks)

            display_frame = frame.copy()
            active_motions = set()
            person_count = 0
            object_count = 0
            
            # Build a list of recently-seen tracks (seen within last 0.20s)
            recent_tracks = [
                t for t in tracks.values()
                if frame_ts - t.last_seen_ts < 0.20
            ]

            # Deduplicate overlapping tracks of the same class using IoU.
            # When the tracker briefly loses an object and reassigns a new ID,
            # both the stale ghost and the fresh track co-exist for up to END_TIMEOUT_SEC.
            # We suppress weaker/older duplicates so only one box is drawn per real object.
            DEDUP_IOU_THRESHOLD = 0.35
            suppressed_ids: set = set()
            # Sort so the most recently-seen track is prioritised, then by higher confidence
            recent_tracks_sorted = sorted(recent_tracks, key=lambda t: (t.last_seen_ts, t.confidence), reverse=True)
            for i, ti in enumerate(recent_tracks_sorted):
                if ti.track_id in suppressed_ids:
                    continue
                for tj in recent_tracks_sorted[i + 1:]:
                    if tj.track_id in suppressed_ids:
                        continue
                    is_same_category = False
                    if ti.cls == tj.cls:
                        is_same_category = True
                    else:
                        weapons = {"knife", "baseball bat", "scissors", "Gun", "grenade"}
                        if ti.cls in weapons and tj.cls in weapons:
                            is_same_category = True
                            
                    if not is_same_category:
                        continue
                    # Use body_bbox for persons (larger, more stable) for IoU.
                    # Also deduplicate using intersection ratio for weapons to avoid multiple overlapping boxes on a single object.
                    bbox_i = ti.body_bbox if ti.body_bbox is not None else ti.bbox
                    bbox_j = tj.body_bbox if tj.body_bbox is not None else tj.bbox
                    iou = get_box_iou(bbox_i, bbox_j)
                    area_i = (bbox_i[2] - bbox_i[0]) * (bbox_i[3] - bbox_i[1])
                    area_j = (bbox_j[2] - bbox_j[0]) * (bbox_j[3] - bbox_j[1])
                    smaller_box = bbox_i if area_i < area_j else bbox_j
                    larger_box = bbox_j if area_i < area_j else bbox_i
                    ratio_smaller = get_box_intersection_ratio(smaller_box, larger_box)
                    if iou >= DEDUP_IOU_THRESHOLD or ratio_smaller >= 0.45:
                        # Suppress the older / lower-hit duplicate
                        suppressed_ids.add(tj.track_id)

            for track_info in recent_tracks_sorted:
                if track_info.track_id in suppressed_ids:
                    continue
                draw_detection_box(display_frame, track_info)
                if track_info.motion_labels:
                    active_motions.update(track_info.motion_labels)
                if track_info.cls == "person":
                    person_count += 1
                else:
                    object_count += 1

            elapsed = frame_ts - fps_window_started
            if elapsed >= 1.0:
                display_fps = fps_window_frames / elapsed
                fps_window_started = frame_ts
                fps_window_frames = 0
                
            window_view = create_sidebar_view(display_frame, display_fps, person_count, object_count, active_motions)
            cv2.imshow("Tracking (press q to quit)", window_view)

            if cv2.waitKey(1) & 0xFF == ord("q"):
                break

            # Sleep to limit FPS to 60
            loop_elapsed = time.time() - loop_start
            delay = (1.0 / 60.0) - loop_elapsed
            if delay > 0:
                time.sleep(delay)

    except KeyboardInterrupt:
        print("Stopping...")
    finally:
        for track_info in tracks.values():
            reset_suspicious_media(track_info)
        capture.release()
        cv2.destroyAllWindows()

def draw_overlay(img: np.ndarray, display_fps: float) -> None:
    text = f"FPS: {display_fps:.1f} | Session: {SESSION_ID[:8]}"
    draw_text_with_outline(
        img,
        text,
        (10, 20),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.5,
        (0, 255, 0),
        1
    )


if __name__ == "__main__":
    main()
