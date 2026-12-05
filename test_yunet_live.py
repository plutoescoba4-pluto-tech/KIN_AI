
import cv2
import os

model = os.path.join(
    "models",
    "face_detection_yunet_2023mar.onnx"
)

detector = cv2.FaceDetectorYN.create(
    model,
    "",
    (640, 480),
    0.7,
    0.3,
    5000
)

camera = cv2.VideoCapture(0)

if not camera.isOpened():
    print("Camera unavailable")
    raise SystemExit

print("KIN LIVE FACE DETECTION STARTED")
print("Press Q to quit")

try:
    while True:
        success, frame = camera.read()

        if not success:
            print("Frame capture failed")
            break

        detector.setInputSize(
            (frame.shape[1], frame.shape[0])
        )

        _, faces = detector.detect(frame)

        count = 0 if faces is None else len(faces)

        if faces is not None:
            for face in faces:
                x, y, w, h = map(int, face[:4])

                cv2.rectangle(
                    frame,
                    (x, y),
                    (x + w, y + h),
                    (0, 255, 0),
                    2
                )

                landmarks = face[4:14].reshape(5, 2)

                for point in landmarks:
                    cv2.circle(
                        frame,
                        tuple(point.astype(int)),
                        3,
                        (0, 255, 255),
                        -1
                    )

        cv2.putText(
            frame,
            "KIN FACES: " + str(count),
            (20, 35),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.8,
            (0, 255, 0),
            2
        )

        cv2.imshow("KIN LIVE FACE DETECTION", frame)

        key = cv2.waitKey(1) & 0xFF

        if key == ord("q"):
            break

except Exception as error:
    print("VISION ERROR:", repr(error))

finally:
    camera.release()
    cv2.destroyAllWindows()
    print("KIN CAMERA CLOSED")
