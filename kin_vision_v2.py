
import cv2
import os
import time
import math
from collections import deque

# ==========================================
# KIN VISION V2 - PLUTO-TECH
# Face Detection and Visual Tracking
# ==========================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(
    BASE_DIR,
    "models",
    "face_detection_yunet_2023mar.onnx"
)

CAMERA_ID = 0
MAP_WIDTH = 320
MAX_TRACK_DISTANCE = 90
MAX_MISSING_FRAMES = 12
TRAIL_LENGTH = 35

# ==========================================
# LOAD YUNET FACE DETECTOR
# ==========================================

print("\n================================")
print("       KIN VISION V2")
print("       POWERED BY PLUTO-TECH")
print("================================")

if not os.path.exists(MODEL_PATH):
    raise FileNotFoundError(
        "YuNet model not found: " + MODEL_PATH
    )

detector = cv2.FaceDetectorYN.create(
    MODEL_PATH,
    "",
    (320, 320),
    0.7,
    0.3,
    5000
)

print("[OK] YuNet face detector loaded.")

# ==========================================
# OPEN CAMERA
# ==========================================

camera = cv2.VideoCapture(CAMERA_ID)

if not camera.isOpened():
    raise RuntimeError(
        "KIN cannot access the webcam. Check camera permissions."
    )

camera.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

print("[OK] Webcam connected.")
print("[OK] Tracking system initialized.")
print("\nPress Q to quit.")
print("Press M to toggle the tracking map.\n")

# ==========================================
# TRACKING DATABASE
# ==========================================

tracks = {}
next_track_id = 1
frame_number = 0
show_map = True

# ==========================================
# FACE TRACKING FUNCTION
# ==========================================

def update_tracks(faces, frame_number):
    global next_track_id

    detections = []

    if faces is not None:
        for face in faces:
            x, y, w, h = face[:4]

            center_x = int(x + w / 2)
            center_y = int(y + h / 2)

            detections.append({
                "face": face,
                "center": (center_x, center_y),
                "assigned": False
            })

    # Build possible matches between old tracks and new faces.
    possible_matches = []

    for track_id, track in tracks.items():
        old_x, old_y = track["center"]

        for index, detection in enumerate(detections):
            new_x, new_y = detection["center"]

            distance = math.sqrt(
                (new_x - old_x) ** 2 +
                (new_y - old_y) ** 2
            )

            if distance < MAX_TRACK_DISTANCE:
                possible_matches.append(
                    (distance, track_id, index)
                )

    # Match closest detections first.
    possible_matches.sort(key=lambda item: item[0])

    matched_tracks = set()
    matched_detections = set()

    for distance, track_id, index in possible_matches:

        if track_id in matched_tracks:
            continue

        if index in matched_detections:
            continue

        detection = detections[index]
        detection["assigned"] = True
        detection["track_id"] = track_id

        tracks[track_id]["center"] = detection["center"]
        tracks[track_id]["last_seen"] = frame_number
        tracks[track_id]["trail"].append(
            detection["center"]
        )

        matched_tracks.add(track_id)
        matched_detections.add(index)

    # Create new tracks for unmatched faces.
    for detection in detections:

        if detection["assigned"]:
            continue

        track_id = next_track_id
        next_track_id += 1

        detection["track_id"] = track_id

        tracks[track_id] = {
            "center": detection["center"],
            "last_seen": frame_number,
            "trail": deque(maxlen=TRAIL_LENGTH)
        }

        tracks[track_id]["trail"].append(
            detection["center"]
        )

    # Remove tracks that have disappeared for too long.
    expired = []

    for track_id, track in tracks.items():
        missing = frame_number - track["last_seen"]

        if missing > MAX_MISSING_FRAMES:
            expired.append(track_id)

    for track_id in expired:
        del tracks[track_id]

    return detections


# ==========================================
# DRAW FACE LANDMARKS
# ==========================================

def draw_landmarks(frame, face):

    # YuNet returns five facial landmark coordinates.
    landmarks = face[4:14].reshape(5, 2)

    for point in landmarks:
        px = int(point[0])
        py = int(point[1])

        cv2.circle(
            frame,
            (px, py),
            3,
            (0, 255, 255),
            -1
        )


# ==========================================
# DRAW TRACKING MAP
# ==========================================

def draw_map(frame_width, frame_height):

    panel = (
        20 * __import__("numpy").ones(
            (frame_height, MAP_WIDTH, 3),
            dtype="uint8"
        )
    )

    cv2.putText(
        panel,
        "KIN 2D TRACKING MAP",
        (15, 30),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        (0, 255, 255),
        2
    )

    map_left = 20
    map_top = 65
    map_right = MAP_WIDTH - 20
    map_bottom = frame_height - 35

    # Map boundary.
    cv2.rectangle(
        panel,
        (map_left, map_top),
        (map_right, map_bottom),
        (100, 100, 100),
        1
    )

    # Center lines.
    center_x = (map_left + map_right) // 2
    center_y = (map_top + map_bottom) // 2

    cv2.line(
        panel,
        (center_x, map_top),
        (center_x, map_bottom),
        (60, 60, 60),
        1
    )

    cv2.line(
        panel,
        (map_left, center_y),
        (map_right, center_y),
        (60, 60, 60),
        1
    )

    # Plot each face and its trail.
    for track_id, track in tracks.items():

        points = list(track["trail"])

        mapped_points = []

        for px, py in points:

            mx = map_left + int(
                (px / max(frame_width, 1)) *
                (map_right - map_left)
            )

            my = map_top + int(
                (py / max(frame_height, 1)) *
                (map_bottom - map_top)
            )

            mapped_points.append((mx, my))

        # Movement trail.
        for i in range(1, len(mapped_points)):
            cv2.line(
                panel,
                mapped_points[i - 1],
                mapped_points[i],
                (0, 180, 255),
                2
            )

        if mapped_points:
            current = mapped_points[-1]

            cv2.circle(
                panel,
                current,
                7,
                (0, 255, 0),
                -1
            )

            cv2.putText(
                panel,
                "F" + str(track_id),
                (current[0] + 8, current[1] - 8),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.4,
                (255, 255, 255),
                1
            )

    cv2.putText(
        panel,
        "Tracked faces: " + str(len(tracks)),
        (15, frame_height - 12),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.45,
        (0, 255, 0),
        1
    )

    return panel


# ==========================================
# MAIN VISION LOOP
# ==========================================

previous_time = time.time()
fps = 0.0

try:

    while True:

        success, frame = camera.read()

        if not success:
            print("[ERROR] Camera frame unavailable.")
            break

        frame_number += 1

        height, width = frame.shape[:2]

        # Update YuNet to match camera resolution.
        detector.setInputSize((width, height))

        # Detect faces.
        _, faces = detector.detect(frame)

        detections = update_tracks(
            faces,
            frame_number
        )

        # Draw each detected face.
        for detection in detections:

            face = detection["face"]
            track_id = detection["track_id"]

            x, y, w, h = face[:4]

            x = int(x)
            y = int(y)
            w = int(w)
            h = int(h)

            # Face bounding box.
            cv2.rectangle(
                frame,
                (x, y),
                (x + w, y + h),
                (0, 255, 0),
                2
            )

            # Facial landmarks.
            draw_landmarks(frame, face)

            # Tracking label.
            cv2.putText(
                frame,
                "FACE " + str(track_id),
                (x, max(y - 10, 20)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (0, 255, 0),
                2
            )

        # Draw movement trails on camera image.
        for track_id, track in tracks.items():

            trail = list(track["trail"])

            for i in range(1, len(trail)):

                cv2.line(
                    frame,
                    trail[i - 1],
                    trail[i],
                    (255, 150, 0),
                    2
                )

        # Calculate FPS.
        current_time = time.time()
        elapsed = current_time - previous_time

        if elapsed > 0:
            instant_fps = 1.0 / elapsed
            fps = 0.9 * fps + 0.1 * instant_fps

        previous_time = current_time

        # Information display.
        face_count = (
            0 if faces is None else len(faces)
        )

        cv2.putText(
            frame,
            "KIN VISION V2",
            (15, 30),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.8,
            (0, 255, 255),
            2
        )

        cv2.putText(
            frame,
            "Faces: " + str(face_count),
            (15, 60),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            (0, 255, 0),
            2
        )

        cv2.putText(
            frame,
            "FPS: " + str(round(fps, 1)),
            (15, 90),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            (255, 255, 255),
            2
        )

        cv2.putText(
            frame,
            "PLUTO-TECH",
            (width - 150, height - 15),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (0, 255, 255),
            1
        )

        # Add tracking map if enabled.
        if show_map:

            tracking_panel = draw_map(
                width,
                height
            )

            output = cv2.hconcat([
                frame,
                tracking_panel
            ])

        else:
            output = frame

        cv2.imshow(
            "KIN VISION V2 - PLUTO-TECH",
            output
        )

        key = cv2.waitKey(1) & 0xFF

        if key == ord("q"):
            break

        elif key == ord("m"):
            show_map = not show_map

except KeyboardInterrupt:
    print("\n[INFO] KIN Vision interrupted.")

finally:

    camera.release()
    cv2.destroyAllWindows()

    print("\n================================")
    print("KIN VISION V2 SHUTDOWN")
    print("PLUTO-TECH")
    print("================================")
