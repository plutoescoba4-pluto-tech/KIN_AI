
import cv2
import numpy as np
import os
import time
import math
from collections import deque
import json
import tempfile
from datetime import datetime, timezone

# ==========================================
# KIN VISION V3 - PLUTO-TECH
# FACE + OBJECT DETECTION
# ==========================================

BASE = os.path.dirname(os.path.abspath(__file__))
MODEL_DIR = os.path.join(BASE, "models")

FACE_MODEL = os.path.join(
    MODEL_DIR, "face_detection_yunet_2023mar.onnx"
)

OBJECT_MODEL = os.path.join(
    MODEL_DIR, "yolov8n.onnx"
)

CAMERA_ID = 0
YOLO_SIZE = 640
YOLO_INTERVAL = 2
CONFIDENCE_THRESHOLD = 0.35
IOU_THRESHOLD = 0.45
MAX_TRACK_DISTANCE = 110
MAX_MISSING_FRAMES = 15
TRAIL_LENGTH = 35
MAP_WIDTH = 320

# Publish structured camera observations for KIN Intelligence.
SCENE_FILE = os.path.join(BASE, "kin_memory", "live_scene.json")
SCENE_PUBLISH_INTERVAL = 0.2  # approximately five updates per second

# COCO class names
CLASSES = [
    "person", "bicycle", "car", "motorcycle", "airplane",
    "bus", "train", "truck", "boat", "traffic light",
    "fire hydrant", "stop sign", "parking meter", "bench",
    "bird", "cat", "dog", "horse", "sheep", "cow",
    "elephant", "bear", "zebra", "giraffe", "backpack",
    "umbrella", "handbag", "tie", "suitcase", "frisbee",
    "skis", "snowboard", "sports ball", "kite", "baseball bat",
    "baseball glove", "skateboard", "surfboard", "tennis racket",
    "bottle", "wine glass", "cup", "fork", "knife", "spoon",
    "bowl", "banana", "apple", "sandwich", "orange", "broccoli",
    "carrot", "hot dog", "pizza", "donut", "cake", "chair",
    "couch", "potted plant", "bed", "dining table", "toilet",
    "tv", "laptop", "mouse", "remote", "keyboard", "cell phone",
    "microwave", "oven", "toaster", "sink", "refrigerator",
    "book", "clock", "vase", "scissors", "teddy bear",
    "hair drier", "toothbrush"
]

# ==========================================
# CHECK MODELS
# ==========================================

print("\n====================================")
print("       KIN VISION V3")
print("       PLUTO-TECH")
print("====================================")

for path in [FACE_MODEL, OBJECT_MODEL]:
    if not os.path.exists(path):
        raise FileNotFoundError("Model missing: " + path)

# ==========================================
# LOAD FACE MODEL
# ==========================================

face_detector = cv2.FaceDetectorYN.create(
    FACE_MODEL,
    "",
    (640, 480),
    0.7,
    0.3,
    5000
)

print("[OK] YuNet face model loaded.")

# ==========================================
# LOAD YOLO MODEL
# ==========================================

object_net = cv2.dnn.readNetFromONNX(OBJECT_MODEL)

print("[OK] YOLOv8n object model loaded.")

# ==========================================
# CAMERA
# ==========================================

camera = cv2.VideoCapture(CAMERA_ID)

if not camera.isOpened():
    raise RuntimeError("Cannot open webcam.")

camera.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

print("[OK] Camera connected.")
print("[OK] Vision tracking initialized.")
print("\nQ = Quit | M = Toggle map")

# ==========================================
# TRACKING DATABASE
# ==========================================

face_tracks = {}
object_tracks = {}

next_face_id = 1
next_object_id = 1

frame_number = 0
show_map = True
last_objects = []

# ==========================================
# NON-MAXIMUM SUPPRESSION
# ==========================================

def calculate_iou(a, b):

    ax, ay, aw, ah = a
    bx, by, bw, bh = b

    left = max(ax, bx)
    top = max(ay, by)
    right = min(ax + aw, bx + bw)
    bottom = min(ay + ah, by + bh)

    intersection = max(0, right-left) * max(0, bottom-top)

    area_a = aw * ah
    area_b = bw * bh

    union = area_a + area_b - intersection

    if union <= 0:
        return 0

    return intersection / union


def suppress_duplicates(detections):

    selected = []

    # Perform NMS separately for each class.
    class_ids = set(d["class_id"] for d in detections)

    for class_id in class_ids:

        group = [
            d for d in detections
            if d["class_id"] == class_id
        ]

        group.sort(
            key=lambda d: d["confidence"],
            reverse=True
        )

        while group:

            best = group.pop(0)
            selected.append(best)

            group = [
                item for item in group
                if calculate_iou(
                    best["bbox"], item["bbox"]
                ) < IOU_THRESHOLD
            ]

    return selected


# ==========================================
# YOLO OBJECT DETECTION
# ==========================================

def detect_objects(frame):

    height, width = frame.shape[:2]

    blob = cv2.dnn.blobFromImage(
        frame,
        1.0 / 255.0,
        (YOLO_SIZE, YOLO_SIZE),
        swapRB=True,
        crop=False
    )

    object_net.setInput(blob)

    output = object_net.forward()

    predictions = output[0].T

    scale_x = width / YOLO_SIZE
    scale_y = height / YOLO_SIZE

    detections = []

    for prediction in predictions:

        scores = prediction[4:84]

        class_id = int(np.argmax(scores))
        confidence = float(scores[class_id])

        if confidence < CONFIDENCE_THRESHOLD:
            continue

        if class_id >= len(CLASSES):
            continue

        cx, cy, bw, bh = prediction[:4]

        x = int((cx - bw / 2) * scale_x)
        y = int((cy - bh / 2) * scale_y)

        box_w = int(bw * scale_x)
        box_h = int(bh * scale_y)

        x = max(0, min(x, width - 1))
        y = max(0, min(y, height - 1))

        box_w = max(1, min(box_w, width - x))
        box_h = max(1, min(box_h, height - y))

        detections.append({
            "class_id": class_id,
            "label": CLASSES[class_id],
            "confidence": confidence,
            "bbox": (x, y, box_w, box_h),
            "center": (
                x + box_w // 2,
                y + box_h // 2
            )
        })

    return suppress_duplicates(detections)


# ==========================================
# GENERIC OBJECT TRACKER
# ==========================================

def update_tracking(items, tracks, prefix, frame_no, counter_name):

    global next_face_id, next_object_id

    if prefix == "F":
        next_id = next_face_id
    else:
        next_id = next_object_id

    matches = []

    for track_id, track in tracks.items():

        for index, item in enumerate(items):

            # Never match different object classes.
            if track["label"] != item["label"]:
                continue

            old_x, old_y = track["center"]
            new_x, new_y = item["center"]

            distance = math.sqrt(
                (new_x-old_x)**2 + (new_y-old_y)**2
            )

            if distance < MAX_TRACK_DISTANCE:
                matches.append(
                    (distance, track_id, index)
                )

    matches.sort(key=lambda x: x[0])

    used_tracks = set()
    used_items = set()

    for distance, track_id, index in matches:

        if track_id in used_tracks or index in used_items:
            continue

        item = items[index]

        item["track_id"] = track_id

        tracks[track_id]["center"] = item["center"]
        tracks[track_id]["bbox"] = item["bbox"]
        tracks[track_id]["last_seen"] = frame_no

        tracks[track_id]["trail"].append(
            item["center"]
        )

        used_tracks.add(track_id)
        used_items.add(index)

    for index, item in enumerate(items):

        if index in used_items:
            continue

        track_id = prefix + str(next_id)
        next_id += 1

        item["track_id"] = track_id

        tracks[track_id] = {
            "center": item["center"],
            "bbox": item["bbox"],
            "label": item["label"],
            "last_seen": frame_no,
            "trail": deque(maxlen=TRAIL_LENGTH)
        }

        tracks[track_id]["trail"].append(
            item["center"]
        )

    if prefix == "F":
        next_face_id = next_id
    else:
        next_object_id = next_id

    expired = [
        track_id for track_id, track in tracks.items()
        if frame_no - track["last_seen"] > MAX_MISSING_FRAMES
    ]

    for track_id in expired:
        del tracks[track_id]


# ==========================================
# FACE DETECTION
# ==========================================

def detect_faces(frame):

    height, width = frame.shape[:2]

    face_detector.setInputSize((width, height))

    _, results = face_detector.detect(frame)

    items = []

    if results is None:
        return items

    for face in results:

        x, y, w, h = map(int, face[:4])

        items.append({
            "label": "face",
            "bbox": (x, y, w, h),
            "center": (x + w // 2, y + h // 2),
            "landmarks": face[4:14].reshape(5, 2)
        })

    return items


# ==========================================
# DRAW FACES
# ==========================================

def draw_faces(frame, faces):

    for item in faces:

        x, y, w, h = item["bbox"]
        track_id = item["track_id"]

        cv2.rectangle(
            frame,
            (x, y),
            (x+w, y+h),
            (0, 255, 0),
            2
        )

        for point in item["landmarks"]:

            cv2.circle(
                frame,
                tuple(point.astype(int)),
                3,
                (0, 255, 255),
                -1
            )

        cv2.putText(
            frame,
            "FACE " + track_id,
            (x, max(y-10, 20)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (0, 255, 0),
            2
        )


# ==========================================
# DRAW OBJECTS
# ==========================================

def draw_objects(frame, objects):

    for item in objects:

        x, y, w, h = item["bbox"]

        label = item["label"]
        confidence = item["confidence"]
        track_id = item["track_id"]

        # Orange object bounding box.
        cv2.rectangle(
            frame,
            (x, y),
            (x+w, y+h),
            (0, 165, 255),
            2
        )

        text = (
            label + " " +
            str(round(confidence * 100)) + "% " +
            track_id
        )

        cv2.putText(
            frame,
            text,
            (x, max(y-8, 20)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.48,
            (0, 165, 255),
            2
        )


# ==========================================
# DRAW TRACKING TRAILS
# ==========================================

def draw_trails(frame, tracks, color):

    for track in tracks.values():

        points = list(track["trail"])

        for i in range(1, len(points)):

            cv2.line(
                frame,
                points[i-1],
                points[i],
                color,
                2
            )


# ==========================================
# 2D TRACKING MAP
# ==========================================

def draw_tracking_map(width, height):

    panel = np.zeros(
        (height, MAP_WIDTH, 3),
        dtype=np.uint8
    )

    cv2.putText(
        panel,
        "KIN TRACKING MAP",
        (15, 30),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        (0, 255, 255),
        2
    )

    left = 20
    right = MAP_WIDTH - 20
    top = 65
    bottom = height - 35

    center_x = (left + right) // 2
    center_y = (top + bottom) // 2

    cv2.rectangle(
        panel,
        (left, top),
        (right, bottom),
        (90, 90, 90),
        1
    )

    cv2.line(
        panel,
        (center_x, top),
        (center_x, bottom),
        (55, 55, 55),
        1
    )

    cv2.line(
        panel,
        (left, center_y),
        (right, center_y),
        (55, 55, 55),
        1
    )

    all_tracks = [
        (face_tracks, (0, 255, 0)),
        (object_tracks, (0, 165, 255))
    ]

    for collection, color in all_tracks:

        for track_id, track in collection.items():

            points = list(track["trail"])
            mapped = []

            for px, py in points:

                mx = left + int(
                    px / width * (right-left)
                )

                my = top + int(
                    py / height * (bottom-top)
                )

                mapped.append((mx, my))

            for i in range(1, len(mapped)):

                cv2.line(
                    panel,
                    mapped[i-1],
                    mapped[i],
                    color,
                    2
                )

            if mapped:

                cv2.circle(
                    panel,
                    mapped[-1],
                    5,
                    color,
                    -1
                )

                cv2.putText(
                    panel,
                    track_id,
                    (mapped[-1][0]+6, mapped[-1][1]-6),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.35,
                    (255, 255, 255),
                    1
                )

    cv2.putText(
        panel,
        "Faces: " + str(len(face_tracks)),
        (15, height-25),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.4,
        (0, 255, 0),
        1
    )

    return panel




# ==========================================
# LIVE SCENE PUBLISHER
# ==========================================

def publish_live_scene(frame_no, current_fps, frame_width, frame_height,
                       faces, objects):
    """
    Atomically publish the latest detector results.
    Coordinates are image pixels, not physical distance or robot-world coordinates.
    """
    scene_dir = os.path.dirname(SCENE_FILE)
    os.makedirs(scene_dir, exist_ok=True)

    face_data = []
    for item in faces:
        x, y, w, h = item["bbox"]
        face_data.append({
            "id": item.get("track_id", "F?"),
            "label": "face",
            "center": [int(item["center"][0]), int(item["center"][1])],
            "bbox": [int(x), int(y), int(w), int(h)]
        })

    object_data = []
    for item in objects:
        x, y, w, h = item["bbox"]
        object_data.append({
            "id": item.get("track_id", "O?"),
            "label": str(item["label"]),
            "confidence": round(float(item.get("confidence", 0.0)), 3),
            "center": [int(item["center"][0]), int(item["center"][1])],
            "bbox": [int(x), int(y), int(w), int(h)]
        })

    payload = {
        "status": "running",
        "timestamp": time.time(),
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "frame": int(frame_no),
        "fps": round(float(current_fps), 2),
        "resolution": {
            "width": int(frame_width),
            "height": int(frame_height)
        },
        "coordinate_system": "camera_image_pixels",
        "faces": face_data,
        "objects": object_data
    }

    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            suffix=".tmp",
            prefix="live_scene_",
            dir=scene_dir,
            delete=False
        ) as temp_file:
            json.dump(payload, temp_file, ensure_ascii=False)
            temp_file.flush()
            os.fsync(temp_file.fileno())
            temp_path = temp_file.name

        os.replace(temp_path, SCENE_FILE)
    finally:
        if temp_path and os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass


# ==========================================
# MAIN LOOP
# ==========================================

previous_time = time.time()
fps = 0.0
last_scene_publish = 0.0

current_faces = []

try:

    while True:

        success, frame = camera.read()

        if not success:
            print("[ERROR] Camera frame failed.")
            break

        frame_number += 1

        height, width = frame.shape[:2]

        # Run YuNet every frame.
        current_faces = detect_faces(frame)

        for item in current_faces:
            item["label"] = "face"

        update_tracking(
            current_faces,
            face_tracks,
            "F",
            frame_number,
            "face"
        )

        # Run YOLO at a controlled interval to reduce CPU load.
        if frame_number % YOLO_INTERVAL == 0:

            last_objects = detect_objects(frame)

            update_tracking(
                last_objects,
                object_tracks,
                "O",
                frame_number,
                "object"
            )

        # Draw detections.
        draw_faces(frame, current_faces)
        draw_objects(frame, last_objects)

        draw_trails(
            frame,
            face_tracks,
            (255, 150, 0)
        )

        draw_trails(
            frame,
            object_tracks,
            (0, 165, 255)
        )

        # FPS.
        now = time.time()
        elapsed = now - previous_time

        if elapsed > 0:
            fps = 0.9 * fps + 0.1 / elapsed

        previous_time = now

        # Keep the structured live scene file fresh for KIN Intelligence.
        if time.monotonic() - last_scene_publish >= SCENE_PUBLISH_INTERVAL:
            try:
                publish_live_scene(
                    frame_number, fps, width, height,
                    current_faces, last_objects
                )
                last_scene_publish = time.monotonic()
            except Exception as scene_error:
                print("[SCENE PUBLISH WARNING]", scene_error)

        # Dashboard information.
        cv2.putText(
            frame,
            "KIN VISION V3",
            (15, 30),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.8,
            (0, 255, 255),
            2
        )

        cv2.putText(
            frame,
            "Faces: " + str(len(current_faces)),
            (15, 60),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (0, 255, 0),
            2
        )

        cv2.putText(
            frame,
            "Objects: " + str(len(last_objects)),
            (15, 85),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (0, 165, 255),
            2
        )

        cv2.putText(
            frame,
            "FPS: " + str(round(fps, 1)),
            (15, 110),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (255, 255, 255),
            2
        )

        cv2.putText(
            frame,
            "PLUTO-TECH",
            (width-150, height-15),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (0, 255, 255),
            1
        )

        if show_map:

            panel = draw_tracking_map(width, height)

            output_frame = cv2.hconcat([
                frame,
                panel
            ])

        else:
            output_frame = frame

        cv2.imshow(
            "KIN VISION V3 - PLUTO-TECH",
            output_frame
        )

        key = cv2.waitKey(1) & 0xFF

        if key == ord("q"):
            break

        elif key == ord("m"):
            show_map = not show_map

except Exception as error:

    print("\n[KIN VISION ERROR]")
    print(type(error).__name__, str(error))

finally:

    camera.release()
    cv2.destroyAllWindows()

    print("\n====================================")
    print("KIN VISION V3 SHUTDOWN")
    print("PLUTO-TECH")
    print("====================================")
