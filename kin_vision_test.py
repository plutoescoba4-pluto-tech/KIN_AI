import cv2
from datetime import datetime
from pathlib import Path


def find_camera():
    """Try common Windows camera indexes and return the first working camera."""
    for index in range(4):
        camera = cv2.VideoCapture(index, cv2.CAP_DSHOW)

        if not camera.isOpened():
            camera.release()
            continue

        success, frame = camera.read()
        if success and frame is not None:
            print(f"KIN VISION: Camera connected at index {index}.")
            return camera

        camera.release()

    return None


def main():
    print("=" * 52)
    print("             PLUTO-TECH KIN VISION 1.0")
    print("=" * 52)
    print("Starting laptop camera...")

    camera = find_camera()

    if camera is None:
        print("ERROR: No working camera was found.")
        print("Check Windows camera permissions and close other camera apps.")
        input("Press ENTER to exit.")
        return

    camera.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

    capture_folder = Path.cwd() / "kin_vision_captures"
    capture_folder.mkdir(exist_ok=True)

    print("\nCamera ready.")
    print("SPACE = capture an image")
    print("Q or ESC = close camera")

    try:
        while True:
            success, frame = camera.read()

            if not success or frame is None:
                print("ERROR: Camera frame could not be read.")
                break

            preview = frame.copy()
            cv2.putText(
                preview,
                "KIN VISION 1.0 | SPACE: CAPTURE | Q: QUIT",
                (15, 30),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.65,
                (0, 220, 0),
                2,
                cv2.LINE_AA,
            )

            cv2.imshow("KIN VISION 1.0 - Laptop Camera", preview)
            key = cv2.waitKey(1) & 0xFF

            if key == ord("q") or key == 27:
                break

            if key == 32:
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                image_path = capture_folder / f"kin_capture_{timestamp}.jpg"

                if cv2.imwrite(str(image_path), frame):
                    print(f"Image saved: {image_path}")
                else:
                    print("ERROR: Image could not be saved.")

    finally:
        camera.release()
        cv2.destroyAllWindows()
        print("KIN VISION: Camera closed.")


if __name__ == "__main__":
    main()
