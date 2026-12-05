
import cv2

print("KIN CAMERA TEST")
print("OpenCV version:", cv2.__version__)

camera = cv2.VideoCapture(0)

if not camera.isOpened():
    print("ERROR: KIN cannot access the webcam.")
    print("Check whether another application is using it.")
    raise SystemExit

print("SUCCESS: Webcam connected.")

while True:
    success, frame = camera.read()

    if not success:
        print("Could not read webcam frame.")
        break

    cv2.putText(
        frame,
        "KIN VISION V2 - CAMERA ONLINE",
        (20, 40),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.7,
        (0, 255, 0),
        2
    )

    cv2.imshow("KIN Vision V2 - Camera Test", frame)

    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

camera.release()
cv2.destroyAllWindows()
