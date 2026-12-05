import os
import cv2
import base64
import sqlite3
from datetime import datetime
from pathlib import Path
from groq import Groq
from dotenv import load_dotenv

MODEL = "qwen/qwen3.8-27b"
BASE_DIR = Path(__file__).resolve().parent
MEMORY_DIR = BASE_DIR / "kin_memory"
IMAGE_DIR = MEMORY_DIR / "images"
DATABASE_PATH = MEMORY_DIR / "kin_memory.db"


def get_client():
    load_dotenv(BASE_DIR / ".env")
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError(
            "GROQ_API_KEY was not found. Check your .env file in the KIN_AI folder."
        )
    return Groq(api_key=api_key)


def connect_database():
    MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    IMAGE_DIR.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(DATABASE_PATH)
    connection.execute("PRAGMA foreign_keys = ON")

    connection.execute("""
        CREATE TABLE IF NOT EXISTS images (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            captured_at TEXT NOT NULL,
            image_path TEXT NOT NULL
        )
    """)

    connection.execute("""
        CREATE TABLE IF NOT EXISTS conversations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            image_id INTEGER NOT NULL,
            asked_at TEXT NOT NULL,
            question TEXT NOT NULL,
            answer TEXT NOT NULL,
            FOREIGN KEY (image_id) REFERENCES images(id)
        )
    """)

    connection.commit()
    return connection


def capture_image():
    camera = None
    for index in range(4):
        test_camera = cv2.VideoCapture(index, cv2.CAP_DSHOW)
        if test_camera.isOpened():
            ok, frame = test_camera.read()
            if ok and frame is not None:
                camera = test_camera
                print(f"KIN: Camera connected at index {index}.")
                break
        test_camera.release()

    if camera is None:
        raise RuntimeError("No working camera found.")

    print("\nSPACE = capture image | Q or ESC = cancel")
    try:
        while True:
            ok, frame = camera.read()
            if not ok or frame is None:
                raise RuntimeError("Camera frame could not be read.")

            preview = frame.copy()
            cv2.putText(
                preview,
                "KIN MEMORY | SPACE: CAPTURE | Q: CANCEL",
                (15, 30),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.62,
                (0, 220, 0),
                2,
                cv2.LINE_AA,
            )
            cv2.imshow("KIN VISION MEMORY - Laptop Camera", preview)
            key = cv2.waitKey(1) & 0xFF

            if key in (ord("q"), 27):
                return None

            if key == 32:
                height, width = frame.shape[:2]
                if width > 1280:
                    new_height = int(height * 1280 / width)
                    frame = cv2.resize(frame, (1280, new_height))

                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
                image_path = IMAGE_DIR / f"kin_image_{timestamp}.jpg"
                saved = cv2.imwrite(
                    str(image_path),
                    frame,
                    [int(cv2.IMWRITE_JPEG_QUALITY), 90],
                )
                if not saved:
                    raise RuntimeError("Could not save captured image.")
                return image_path
    finally:
        camera.release()
        cv2.destroyAllWindows()
        print("KIN: Camera closed.")


def save_image_record(connection, image_path):
    captured_at = datetime.now().astimezone().isoformat(timespec="seconds")
    cursor = connection.execute(
        "INSERT INTO images (captured_at, image_path) VALUES (?, ?)",
        (captured_at, str(image_path.resolve())),
    )
    connection.commit()
    image_id = cursor.lastrowid
    print(f"KIN: Image saved in visual memory as ID {image_id}.")
    return image_id


def get_image_record(connection, image_id):
    return connection.execute(
        "SELECT id, captured_at, image_path FROM images WHERE id = ?",
        (image_id,),
    ).fetchone()


def latest_image_record(connection):
    return connection.execute(
        "SELECT id, captured_at, image_path FROM images ORDER BY id DESC LIMIT 1"
    ).fetchone()


def show_history(connection):
    rows = connection.execute("""
        SELECT images.id, images.captured_at, images.image_path,
               COUNT(conversations.id)
        FROM images
        LEFT JOIN conversations ON conversations.image_id = images.id
        GROUP BY images.id
        ORDER BY images.id DESC
        LIMIT 15
    """).fetchall()

    if not rows:
        print("\nKIN: There are no saved images yet.")
        return

    print("\n========== KIN VISUAL MEMORY ==========")
    for image_id, captured_at, image_path, question_count in rows:
        exists = Path(image_path).is_file()
        status = "available" if exists else "file missing"
        print(
            f"ID {image_id} | {captured_at} | "
            f"{question_count} questions | {status}"
        )
    print("=======================================")


def ask_vision(client, connection, image_record, question):
    image_id, captured_at, image_path = image_record
    path = Path(image_path)

    if not path.is_file():
        raise FileNotFoundError(f"Saved image file is missing: {path}")

    with path.open("rb") as image_file:
        encoded = base64.b64encode(image_file.read()).decode("utf-8")

    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {
                "role": "system",
                "content": (
                    "You are KIN, a visual assistant created by Pluto-Tech. "
                    "Answer using only what is visible in the supplied image. "
                    "Be concise, natural, and honest about uncertainty. "
                    "Do not guess a person's identity or private characteristics. "
                    "The image may be an older saved image, so do not claim it "
                    "shows the user's present surroundings."
                ),
            },
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": question},
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/jpeg;base64,{encoded}"
                        },
                    },
                ],
            },
        ],
        temperature=0.3,
        max_completion_tokens=350,
    )

    answer = (response.choices[0].message.content or "").strip()
    if not answer:
        answer = "I could not produce an answer for that image."

    asked_at = datetime.now().astimezone().isoformat(timespec="seconds")
    connection.execute(
        """
        INSERT INTO conversations (image_id, asked_at, question, answer)
        VALUES (?, ?, ?, ?)
        """,
        (image_id, asked_at, question, answer),
    )
    connection.commit()
    return answer


def show_image_conversation(connection, image_id):
    rows = connection.execute(
        """
        SELECT asked_at, question, answer
        FROM conversations
        WHERE image_id = ?
        ORDER BY id
        """,
        (image_id,),
    ).fetchall()

    if not rows:
        print("KIN: No previous questions are saved for this image.")
        return

    print(f"\n========== CONVERSATION FOR IMAGE {image_id} ==========")
    for asked_at, question, answer in rows:
        print(f"\nYOU ({asked_at}): {question}")
        print(f"KIN: {answer}")
    print("=======================================================")


def main():
    print("=" * 58)
    print("          PLUTO-TECH KIN VISUAL MEMORY 1.0")
    print("=" * 58)

    connection = None
    try:
        client = get_client()
        connection = connect_database()
        print("KIN: AI connection ready.")
        print(f"KIN: SQLite memory: {DATABASE_PATH}")

        active_image = latest_image_record(connection)
        if active_image:
            print(f"KIN: Restored latest saved image, ID {active_image[0]}.")
        else:
            print("KIN: No previous images. Capture your first image.")

        print("\nCOMMANDS:")
        print("  new       - capture a new image")
        print("  ask       - ask about the currently selected image")
        print("  history   - list saved images")
        print("  use ID    - select an older image, e.g. use 2")
        print("  details   - show saved questions and answers for selected image")
        print("  quit      - exit KIN memory")

        while True:
            command = input("\nKIN MEMORY> ").strip()
            lower = command.lower()

            if lower in ("quit", "exit", "q"):
                break

            elif lower == "history":
                show_history(connection)

            elif lower == "new":
                image_path = capture_image()
                if image_path is not None:
                    image_id = save_image_record(connection, image_path)
                    active_image = get_image_record(connection, image_id)
                else:
                    print("KIN: Capture cancelled.")

            elif lower.startswith("use "):
                try:
                    requested_id = int(lower.split(maxsplit=1)[1])
                    record = get_image_record(connection, requested_id)
                    if record and Path(record[2]).is_file():
                        active_image = record
                        print(f"KIN: Selected saved image ID {requested_id}.")
                    elif record:
                        print("KIN: That image record exists, but its JPG file is missing.")
                    else:
                        print("KIN: No image has that ID.")
                except (ValueError, IndexError):
                    print("Use the format: use 2")

            elif lower == "details":
                if active_image:
                    show_image_conversation(connection, active_image[0])
                else:
                    print("KIN: Select or capture an image first.")

            elif lower in ("ask", ""):
                if not active_image:
                    print("KIN: Capture an image first by typing new.")
                    continue

                question = input("YOU: ").strip()
                if not question:
                    print("KIN: Please enter a question.")
                    continue

                print("\nKIN: Analyzing saved image...")
                answer = ask_vision(client, connection, active_image, question)
                print("\nKIN:", answer)

            else:
                print("KIN: Command not recognized. Type new, ask, history, use ID, details, or quit.")

    except Exception as error:
        print("\nKIN MEMORY ERROR:", error)
        print("Check your internet connection, .env file, packages and camera.")
    finally:
        if connection is not None:
            connection.close()
        input("\nPress ENTER to close KIN Visual Memory.")


if __name__ == "__main__":
    main()
