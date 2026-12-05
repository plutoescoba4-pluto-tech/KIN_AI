import os
import re
import time
import tempfile
import base64
import json
import sqlite3
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import cv2
import numpy as np
import sounddevice as sd
import soundfile as sf
import webrtcvad
import win32com.client
from dotenv import load_dotenv
from groq import Groq


# ============================================================
# PLUTO-TECH KIN INTELLIGENCE 1.2
# Voice + Groq conversation + laptop vision + SQLite memory + knowledge files
# No Arduino / serial hardware control in this version.
# ============================================================

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

API_KEY = os.getenv("GROQ_API_KEY")
if not API_KEY:
    raise RuntimeError(
        "GROQ_API_KEY is missing. Put your existing key in "
        "KIN_AI\\.env as GROQ_API_KEY=your_key."
    )

client = Groq(api_key=API_KEY)

CHAT_MODEL = "openai/gpt-oss-20b"
WHISPER_MODEL = "whisper-large-v3-turbo"
VISION_MODEL = "qwen/qwen3.8-27b"

SAMPLE_RATE = 16000
CHANNELS = 1
FRAME_MS = 30
FRAME_SIZE = int(SAMPLE_RATE * FRAME_MS / 1000)

MIN_RMS = 250
VAD_AGGRESSIVENESS = 2
MIN_VOICE_FRAMES = 3
END_OF_SPEECH_SILENCE = 0.75
MAX_UTTERANCE_SECONDS = 8

SILENCE_TIMEOUT = 15
FINAL_GRACE_PERIOD = 5

CAPTURE_FOLDER = BASE_DIR / "kin_memory" / "images"
DB_PATH = BASE_DIR / "kin_memory" / "kin_memory.db"
LIVE_SCENE_PATH = BASE_DIR / "kin_memory" / "live_scene.json"
LIVE_SCENE_MAX_AGE_SECONDS = 3.5
KNOWLEDGE_DIR = BASE_DIR / "knowledge"
KNOWLEDGE_FILES = ("KIN_user_biography.txt", "KIN_personal_memory.txt", "KIN_projects_and_company.txt", "KIN_dreams_and_vision.txt")
try:
    LOCAL_TIMEZONE = ZoneInfo("Africa/Accra")
except ZoneInfoNotFoundError:
    # Ghana uses UTC year-round, so UTC is an exact fallback.
    LOCAL_TIMEZONE = timezone.utc

vad = webrtcvad.Vad(VAD_AGGRESSIVENESS)

# Windows built-in speech output
speaker = win32com.client.Dispatch("SAPI.SpVoice")
speaker.Rate = 3
speaker.Volume = 100


# --------------------------- MEMORY ---------------------------

def get_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS images (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            image_path TEXT NOT NULL,
            captured_at TEXT NOT NULL
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS image_questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            image_id INTEGER NOT NULL,
            question TEXT NOT NULL,
            answer TEXT NOT NULL,
            asked_at TEXT NOT NULL,
            FOREIGN KEY(image_id) REFERENCES images(id)
        )
    """)
    connection.commit()
    return connection


db = get_db()




# --------------------- PERSONAL KNOWLEDGE ---------------------

def get_local_time_context():
    now = datetime.now(LOCAL_TIMEZONE)
    hour = now.hour
    if 5 <= hour < 12:
        period = "morning"
    elif 12 <= hour < 17:
        period = "afternoon"
    elif 17 <= hour < 21:
        period = "evening"
    else:
        period = "night"
    return (
        f"Current local date and time: {now.strftime('%A, %d %B %Y, %I:%M %p')} "
        f"(Africa/Accra, Ghana). It is {period}."
    )


def load_knowledge_sections():
    sections = []
    missing = []
    for filename in KNOWLEDGE_FILES:
        path = KNOWLEDGE_DIR / filename
        if not path.exists():
            missing.append(filename)
            continue
        try:
            content = path.read_text(encoding="utf-8-sig")
        except OSError as error:
            print(f"Knowledge file warning ({filename}): {error}")
            continue
        chunks = re.split(r"(?m)^={10,}\s*$", content)
        for chunk in chunks:
            chunk = chunk.strip()
            if chunk:
                sections.append({"file": filename, "text": chunk, "lower": chunk.lower()})
    if missing:
        print("Knowledge files not found:", ", ".join(missing))
        print("Place all four TXT files in:", KNOWLEDGE_DIR)
    return sections


KNOWLEDGE_SECTIONS = load_knowledge_sections()


def retrieve_knowledge(question, max_chars=8500):
    if not KNOWLEDGE_SECTIONS:
        return "No personal knowledge files are currently loaded."
    question_words = set(re.findall(r"[a-z0-9]+", question.lower()))
    stop_words = {
        "the", "and", "for", "you", "your", "what", "when", "where", "who",
        "how", "why", "can", "could", "would", "should", "is", "are", "was",
        "were", "this", "that", "with", "from", "about", "tell", "me",
        "please", "kin", "hey"
    }
    keywords = question_words - stop_words
    summary_markers = (
        "short identity summary", "short memory summary",
        "short vision summary", "short project index"
    )
    baseline, scored = [], []
    for section in KNOWLEDGE_SECTIONS:
        lower = section["lower"]
        score = sum(1 for word in keywords if len(word) > 2 and word in lower)
        if any(marker in lower for marker in summary_markers):
            baseline.append(section)
            score += 2
        if score:
            scored.append((score, section))
    scored.sort(key=lambda item: item[0], reverse=True)

    selected, seen = [], set()
    for section in baseline + [item[1] for item in scored]:
        key = (section["file"], section["text"][:100])
        if key not in seen:
            seen.add(key)
            selected.append(section)

    output, used = [], 0
    for section in selected:
        block = f"[Source: {section['file']}]\n{section['text']}"
        if used + len(block) > max_chars:
            remaining = max_chars - used
            if remaining > 500:
                output.append(block[:remaining])
            break
        output.append(block)
        used += len(block)
    return "\n\n".join(output)


def get_startup_greeting():
    hour = datetime.now(LOCAL_TIMEZONE).hour
    if 5 <= hour < 12:
        greeting = "Good morning."
    elif 12 <= hour < 17:
        greeting = "Good afternoon."
    elif 17 <= hour < 21:
        greeting = "Good evening."
    else:
        greeting = "Hello. It is quite late."
    return f"{greeting} KIN is online and ready."


def save_message(role, content):
    db.execute(
        "INSERT INTO messages(role, content, created_at) VALUES (?, ?, ?)",
        (role, content, datetime.now().isoformat(timespec="seconds"))
    )
    db.commit()


def load_recent_history(limit=12):
    rows = db.execute(
        "SELECT role, content FROM messages ORDER BY id DESC LIMIT ?",
        (limit,)
    ).fetchall()
    rows.reverse()
    return [{"role": role, "content": content} for role, content in rows]


def save_image(image_path):
    cursor = db.execute(
        "INSERT INTO images(image_path, captured_at) VALUES (?, ?)",
        (str(image_path), datetime.now().isoformat(timespec="seconds"))
    )
    db.commit()
    return cursor.lastrowid


def get_latest_image(exclude_id=None):
    if exclude_id is None:
        row = db.execute(
            "SELECT id, image_path FROM images ORDER BY id DESC LIMIT 1"
        ).fetchone()
    else:
        row = db.execute(
            "SELECT id, image_path FROM images WHERE id != ? ORDER BY id DESC LIMIT 1",
            (exclude_id,)
        ).fetchone()
    if not row:
        return None
    path = Path(row[1])
    if not path.exists():
        return None
    return {"id": row[0], "path": path}


def save_image_qa(image_id, question, answer):
    db.execute(
        """INSERT INTO image_questions(image_id, question, answer, asked_at)
           VALUES (?, ?, ?, ?)""",
        (image_id, question, answer, datetime.now().isoformat(timespec="seconds"))
    )
    db.commit()


def get_recent_visual_memory(limit=5):
    rows = db.execute("""
        SELECT i.id, i.captured_at, q.question, q.answer
        FROM images i
        LEFT JOIN image_questions q ON q.image_id = i.id
        ORDER BY i.id DESC, q.id DESC
        LIMIT ?
    """, (limit,)).fetchall()
    return rows


# ---------------------------- SPEECH --------------------------

def clean_text(text):
    text = str(text or "")
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"[*_`#~|<>/\\{}\[\]]", " ", text)
    text = re.sub(r"[\r\n\t]+", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


ACTIVE_STREAM = None
INTERRUPT_PHRASES = (
    "stop talking", "stop speaking", "thats enough", "that is enough",
    "be quiet", "cancel that", "im okay now", "i am okay now",
    "okay kin", "its okay", "it is okay"
)


def is_speech_interruption(text):
    normalized = normalize_words(text)
    if extract_wake_command(normalized) is not None:
        return True
    return any(phrase in normalized for phrase in INTERRUPT_PHRASES)


def speak(text):
    """Speak asynchronously and monitor the mic for a user barge-in."""
    text = clean_text(text)
    if not text:
        return
    print("\nKIN:", text)

    # SAPI async mode lets this same thread monitor the microphone while speaking.
    speaker.Speak(text, 1)
    if ACTIVE_STREAM is None:
        while speaker.Status.RunningState == 2:
            time.sleep(0.05)
        return

    while speaker.Status.RunningState == 2:
        audio = capture_utterance(
            ACTIVE_STREAM, start_timeout=0.25, max_duration=4
        )
        if audio is None:
            continue
        heard = transcribe_audio(audio)
        if heard:
            print("HEARD DURING SPEECH:", heard)
        if heard and is_speech_interruption(heard):
            speaker.Speak("", 2)  # Purge queued/current SAPI speech.
            print("\nKIN: Speech interrupted. Listening to you.")
            return


# ------------------------- MICROPHONE -------------------------

def read_audio_frame(stream):
    audio, overflowed = stream.read(FRAME_SIZE)
    if overflowed:
        print("Audio warning: microphone input overflow.")
    return audio.reshape(-1).astype(np.int16, copy=False).tobytes()


def frame_is_speech(frame):
    samples = np.frombuffer(frame, dtype=np.int16)
    if samples.size == 0:
        return False
    rms = float(np.sqrt(np.mean(samples.astype(np.float32) ** 2)))
    if rms < MIN_RMS:
        return False
    try:
        return vad.is_speech(frame, SAMPLE_RATE)
    except Exception:
        return False


def capture_utterance(stream, start_timeout=None,
                      max_duration=MAX_UTTERANCE_SECONDS):
    started_waiting = time.monotonic()
    pre_roll = deque(maxlen=10)
    frames = []
    voice_count = 0
    speech_started = False
    speech_started_at = None
    last_voice_time = None

    while True:
        if (not speech_started and start_timeout is not None
                and time.monotonic() - started_waiting >= start_timeout):
            return None

        frame = read_audio_frame(stream)
        now = time.monotonic()
        speaking = frame_is_speech(frame)

        if not speech_started:
            pre_roll.append(frame)
            if speaking:
                voice_count += 1
            else:
                voice_count = max(0, voice_count - 1)

            if voice_count >= MIN_VOICE_FRAMES:
                speech_started = True
                speech_started_at = now
                frames.extend(pre_roll)
                last_voice_time = now
        else:
            frames.append(frame)
            if speaking:
                last_voice_time = now
            if (last_voice_time is not None and
                    now - last_voice_time >= END_OF_SPEECH_SILENCE):
                break
            if (speech_started_at is not None and
                    now - speech_started_at >= max_duration):
                break

    if not frames:
        return None
    audio = np.frombuffer(b"".join(frames), dtype=np.int16).reshape(-1, 1)
    if len(audio) < int(SAMPLE_RATE * 0.25):
        return None
    return audio


# ---------------------- GROQ TRANSCRIPTION --------------------

def transcribe_audio(audio):
    filename = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as temp:
            filename = temp.name
        sf.write(filename, audio, SAMPLE_RATE, subtype="PCM_16")
        with open(filename, "rb") as audio_file:
            result = client.audio.transcriptions.create(
                file=(filename, audio_file),
                model=WHISPER_MODEL,
                language="en"
            )
        return (result.text or "").strip().lower()
    except Exception as error:
        print("Transcription error:", error)
        return ""
    finally:
        if filename and os.path.exists(filename):
            try:
                os.remove(filename)
            except OSError:
                pass


# ------------------------- WAKE WORD --------------------------

def normalize_words(text):
    text = (text or "").lower().replace("’", "'")
    text = re.sub(r"[^a-z0-9 ]", " ", text)
    return " ".join(text.split())


def extract_wake_command(text):
    normalized = normalize_words(text)
    wake_pattern = re.compile(
        r"\bhey\s+(kin|keen|king|kyn|pluto|blue toe)\b"
    )
    match = wake_pattern.search(normalized)
    if not match:
        return None
    return normalized[match.end():].strip()


# ---------------------------- VISION --------------------------

def open_camera():
    for camera_index in range(4):
        camera = cv2.VideoCapture(camera_index, cv2.CAP_DSHOW)
        if camera.isOpened():
            ok, frame = camera.read()
            if ok and frame is not None:
                print(f"KIN VISION: Camera connected at index {camera_index}.")
                return camera
        camera.release()
    raise RuntimeError(
        "No working camera found. Check Windows camera permissions "
        "and close other applications using the camera."
    )


def capture_live_scene(duration_seconds=4.0, sample_interval=1.0):
    """Capture several webcam frames automatically; no keyboard input required."""
    CAPTURE_FOLDER.mkdir(parents=True, exist_ok=True)
    camera = open_camera()
    captured_paths = []
    started = time.monotonic()
    next_sample = started
    print("\nKIN VISION: Observing the live camera feed. Please hold the scene steady.")
    try:
        while time.monotonic() - started < duration_seconds:
            ok, frame = camera.read()
            if not ok or frame is None:
                raise RuntimeError("The camera stopped sending frames.")
            now = time.monotonic()
            if now >= next_sample:
                height, width = frame.shape[:2]
                if width > 1280:
                    new_height = int(height * 1280 / width)
                    frame = cv2.resize(frame, (1280, new_height))
                filename = datetime.now().strftime("kin_%Y%m%d_%H%M%S_") + f"{len(captured_paths)+1}.jpg"
                image_path = CAPTURE_FOLDER / filename
                saved = cv2.imwrite(
                    str(image_path), frame,
                    [int(cv2.IMWRITE_JPEG_QUALITY), 88]
                )
                if saved:
                    captured_paths.append(image_path)
                next_sample += sample_interval
            time.sleep(0.03)
    finally:
        camera.release()
        print("KIN VISION: Live observation complete. Camera closed.")

    if not captured_paths:
        raise RuntimeError("No camera frames could be captured.")
    return captured_paths


def ask_vision_ai(image_path, question):
    image_paths = image_path if isinstance(image_path, (list, tuple)) else [image_path]
    user_content = [{"type": "text", "text": question}]
    for path in image_paths:
        with open(path, "rb") as image_file:
            encoded_image = base64.b64encode(image_file.read()).decode("utf-8")
        user_content.append({
            "type": "image_url",
            "image_url": {"url": "data:image/jpeg;base64," + encoded_image}
        })

    response = client.chat.completions.create(
        model=VISION_MODEL,
        messages=[
            {
                "role": "system",
                "content": (
                    "You are KIN, a helpful visual assistant created by Pluto-Tech. "
                    "Answer only from details visible in the image. Describe "
                    "objects, colours, clothing and the scene. Do not guess "
                    "identity or private traits. If details are unclear, say so. "
                    "Use natural concise spoken language. Do not use Markdown. Do not identify a person or claim to know who they are from the image."
                )
            },
            {
                "role": "user",
                "content": user_content
            }
        ],
        temperature=0.3,
        max_completion_tokens=350
    )
    return (response.choices[0].message.content or "").strip()




# ---------------------- CONTINUOUS LIVE VISION ----------------------

def read_live_scene():
    """Read V3's latest atomic scene snapshot; reject missing or stale data."""
    if not LIVE_SCENE_PATH.exists():
        return None, "missing"

    try:
        with LIVE_SCENE_PATH.open("r", encoding="utf-8") as scene_file:
            scene = json.load(scene_file)
        age = time.time() - float(scene.get("timestamp", 0))
        if scene.get("status") != "running":
            return None, "not_running"
        if age < -2 or age > LIVE_SCENE_MAX_AGE_SECONDS:
            return None, "stale"
        return scene, "fresh"
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return None, "invalid"


def _image_region(center, resolution):
    """Describe approximate position inside the camera image only."""
    try:
        x, y = float(center[0]), float(center[1])
        width = max(1.0, float(resolution.get("width", 640)))
        height = max(1.0, float(resolution.get("height", 480)))
    except (TypeError, ValueError, IndexError):
        return "position unknown"

    horizontal = "left" if x < width / 3 else (
        "right" if x > 2 * width / 3 else "center"
    )
    vertical = "upper" if y < height / 3 else (
        "lower" if y > 2 * height / 3 else "middle"
    )
    return f"{vertical} {horizontal} of the camera image"


def build_live_scene_context():
    scene, status = read_live_scene()
    if status == "missing":
        return (
            "LIVE CAMERA STATUS: No live scene file is available. "
            "Do not claim that the camera is currently observing anything. "
            "KIN VISION V3 may not be running."
        )
    if status != "fresh":
        return (
            "LIVE CAMERA STATUS: The latest camera observations are unavailable "
            "or stale. Do not describe them as current. Ask the user to start "
            "KIN VISION V3 if live perception is needed."
        )

    resolution = scene.get("resolution", {})
    faces = scene.get("faces", [])
    objects = scene.get("objects", [])

    lines = [
        "LIVE CAMERA STATUS: KIN VISION V3 is running.",
        f"Latest frame: {scene.get('frame', 'unknown')}.",
        f"Approximate detector rate: {scene.get('fps', 'unknown')} FPS.",
        f"Faces detected: {len(faces)}. These are temporary tracking IDs, "
        "not verified identities."
    ]

    for face in faces[:8]:
        region = _image_region(face.get("center", []), resolution)
        lines.append(f"Face track {face.get('id', 'unknown')}: {region}.")

    if objects:
        lines.append("Objects currently detected:")
        for item in objects[:20]:
            label = str(item.get("label", "unknown object"))
            confidence = item.get("confidence")
            region = _image_region(item.get("center", []), resolution)
            if isinstance(confidence, (int, float)):
                lines.append(
                    f"- {label}, approximately {round(confidence * 100)} "
                    f"percent detector confidence, {region}."
                )
            else:
                lines.append(f"- {label}, {region}.")
    else:
        lines.append("No supported COCO objects are currently detected.")

    lines.append(
        "Position descriptions refer only to the 2D camera image. "
        "They do not provide physical distance, depth, room coordinates, "
        "or proof that an object is physically in front of the robot."
    )
    return "\n".join(lines)


def is_live_scene_request(text):
    phrases = (
        "what do you see", "what can you see", "tell me what you see",
        "describe what you see", "describe the scene", "look around",
        "look round", "what is around you", "what is in front of you",
        "is anyone there", "is anyone in view", "is there anyone",
        "how many people", "count the people", "how many faces",
        "what objects can you see", "name the objects",
        "which objects are visible", "can you see a", "can you see the",
        "where is the laptop", "where is the phone", "where is the bottle",
        "is there a person", "are there people"
    )
    return any(phrase in text for phrase in phrases)


# ------------------------- INTELLIGENCE ----------------------

conversation_history = load_recent_history()
active_image_id = None
active_image_path = None
_saved_latest = get_latest_image()
if _saved_latest:
    active_image_id = _saved_latest["id"]
    active_image_path = _saved_latest["path"]


def is_new_vision_request(text):
    phrases = (
        "what do you see", "what you see", "tell me what you see",
        "describe what you see", "describe everything", "look at this",
        "look around", "look round", "what can you see", "what am i holding", "what is in front",
        "what is in this picture", "analyze this image", "take a picture",
        "look at me", "see this", "describe the image"
    )
    return any(p in text for p in phrases)


def is_visual_followup(text):
    phrases = (
        "what colour", "what color", "what else", "tell me more",
        "where is it", "is it", "what is it made", "describe it",
        "how many", "what am i wearing", "what was i holding"
    )
    return any(p in text for p in phrases)


def is_old_memory_request(text):
    return any(p in text for p in (
        "earlier", "before", "last time", "previous picture",
        "previous image", "what did i show"
    ))


def answer_visual_request(question, use_previous=False):
    global active_image_id, active_image_path, conversation_history

    selected = None
    if use_previous:
        selected = get_latest_image(
            exclude_id=active_image_id if active_image_id is not None else None
        )
    elif active_image_path and active_image_path.exists():
        selected = {"id": active_image_id, "path": active_image_path}

    if selected is None and use_previous:
        speak("I could not find an earlier saved image to check.")
        return

    if selected is None:
        speak("I need to capture an image first. Please show me the scene.")
        new_paths = capture_live_scene()
        new_path = new_paths[-1]
        image_id = save_image(new_path)
        selected = {"id": image_id, "path": new_path}
        selected_paths = new_paths
        active_image_id = image_id
        active_image_path = new_path
    elif not use_previous and is_new_vision_request(question):
        new_paths = capture_live_scene()
        new_path = new_paths[-1]
        image_id = save_image(new_path)
        selected = {"id": image_id, "path": new_path}
        selected_paths = new_paths
        active_image_id = image_id
        active_image_path = new_path
    elif use_previous:
        active_image_id = selected["id"]
        active_image_path = selected["path"]

    speak("Let me take a look.")
    try:
        paths_for_analysis = locals().get("selected_paths", [selected["path"]])
        answer = ask_vision_ai(paths_for_analysis, question)
        save_image_qa(selected["id"], question, answer)
        save_message("user", question)
        save_message("assistant", answer)
        conversation_history.append({"role": "user", "content": question})
        conversation_history.append({"role": "assistant", "content": answer})
        conversation_history = conversation_history[-12:]
        print("\nKIN VISION:", clean_text(answer))
        speak(answer)
    except Exception as error:
        print("Vision error:", error)
        speak("I had trouble analysing that image. Please try again.")




def ask_kin(question):
    global conversation_history

    local_time = get_local_time_context()
    personal_context = retrieve_knowledge(question)
    live_scene_context = build_live_scene_context()
    conversation_history.append({"role": "user", "content": question})

    system_prompt = f"""
You are KIN, an intelligent conversational assistant developed by Pluto-Tech.
You are speaking directly with your creator and technical lead.

CURRENT TIME:
{local_time}

PERSONAL AND PROJECT KNOWLEDGE:
{personal_context}

CURRENT LIVE CAMERA OBSERVATIONS:
{live_scene_context}

CONVERSATION RULES:
- Speak naturally, like a thoughtful and capable assistant.
- Do not begin every answer with "How can I help you today?" or repeat generic greetings.
- Use the supplied biography and project records when relevant, but do not recite them unnecessarily.
- The user is a student at Mozano SHS, founded the school robotics club, is assistant school prefect, and serves as CTO of Pluto-Tech. Use these facts only when relevant.
- Pluto Technologies was founded in 2024 according to the user. Its CEO is Kingsford Gyamfi.
- Distinguish completed work, current work, plans, concepts and historical designs.
- Ask at most one useful follow-up question when it genuinely helps. Do not interrogate the user.
- Occasionally ask a relevant question about an active project, but do not force a question into every response.
- If you do not know a personal detail, say so and ask rather than inventing it.
- Use Ghana time only when relevant. Do not announce the date/time in every reply.
- Keep spoken answers concise and conversational.
- Do not use Markdown, tables, decorative symbols, headings or unusual punctuation.
- Use CURRENT LIVE CAMERA OBSERVATIONS only when their status says V3 is running and fresh.
- If live observations are missing or stale, say that live camera observations are unavailable.
- Face tracking IDs are not identities. Never identify a person from a face track.
- Camera image positions are 2D image regions, not physical distance, depth, or navigation coordinates.
- Do not claim to see details such as text, exact colours, or small features unless supported by visual analysis.
- Do not claim to see the environment unless a vision analysis has actually been performed.
- Do not claim permanent memory of a new fact unless it has been saved.
- Never reveal or request API keys, passwords or private access codes.
"""

    messages = [{"role": "system", "content": system_prompt}] + conversation_history[-12:]
    try:
        response = client.chat.completions.create(
            model=CHAT_MODEL,
            messages=messages,
            temperature=0.65,
            max_completion_tokens=350
        )
        answer = (response.choices[0].message.content or "").strip()
        conversation_history.append({"role": "assistant", "content": answer})
        conversation_history = conversation_history[-12:]
        save_message("user", question)
        save_message("assistant", answer)
        return answer
    except Exception as error:
        print("AI error:", error)
        if conversation_history and conversation_history[-1].get("role") == "user":
            conversation_history.pop()
        return "I'm having trouble connecting to my intelligence system."


def process_user_text(command_text):
    if not command_text:
        speak("Sorry, I could not understand that.")
        return

    command_text = command_text.strip().lower()
    print("\nYOU:", command_text)

    if any(p in command_text for p in (
        "go to sleep", "return to standby", "stop listening",
        "goodbye kin", "goodbye pluto"
    )):
        speak("Returning to standby mode.")
        return "SLEEP"

    if command_text in ("quit", "shutdown", "shut down"):
        speak("KIN is shutting down.")
        return "QUIT"

    if is_live_scene_request(command_text):
        answer = ask_kin(command_text)
        if answer:
            speak(answer)
        return

    if is_old_memory_request(command_text):
        answer_visual_request(command_text, use_previous=True)
        return

    if is_new_vision_request(command_text):
        answer_visual_request(command_text, use_previous=False)
        return

    if active_image_path and active_image_path.exists() and is_visual_followup(command_text):
        answer_visual_request(command_text, use_previous=False)
        return

    answer = ask_kin(command_text)
    if answer:
        speak(answer)


def conversation(stream, first_command=""):
    global ACTIVE_STREAM
    ACTIVE_STREAM = stream
    if first_command:
        speak("Yes, I heard you.")
    else:
        speak("I am listening.")

    if first_command:
        result = process_user_text(first_command)
        if result in ("SLEEP", "QUIT"):
            return result

    while True:
        audio = capture_utterance(
            stream, start_timeout=SILENCE_TIMEOUT,
            max_duration=MAX_UTTERANCE_SECONDS
        )

        if audio is None:
            speak("Are you still there?")
            audio = capture_utterance(
                stream, start_timeout=FINAL_GRACE_PERIOD,
                max_duration=MAX_UTTERANCE_SECONDS
            )
            if audio is None:
                speak("Going back to standby.")
                break

        command_text = transcribe_audio(audio)
        if not command_text:
            speak("Sorry, could you repeat that?")
            continue

        result = process_user_text(command_text)
        if result in ("SLEEP", "QUIT"):
            return result
    return None


# ------------------------------ MAIN ---------------------------

def main():
    global ACTIVE_STREAM
    print("=" * 58)
    print("       PLUTO-TECH KIN INTELLIGENCE 1.3")
    print("=" * 58)
    print("Chat model:", CHAT_MODEL)
    print("Vision model:", VISION_MODEL)
    print("Wake phrases: Hey KIN / Hey Pluto")
    print("Memory database:", DB_PATH)
    print("Knowledge folder:", KNOWLEDGE_DIR)
    print("Knowledge sections loaded:", len(KNOWLEDGE_SECTIONS))
    print("Local timezone: Africa/Accra")
    print("Live scene file:", LIVE_SCENE_PATH)
    print("Live camera: start kin_vision_v3.py in a second CMD window")
    print("Arduino: disabled in this version")

    try:
        # A short API check before opening the microphone.
        print("KIN: Connecting to Groq...")
        client.models.list()
        print("KIN: Groq connection ready.")
        speak(get_startup_greeting() + " Waiting for Hey KIN or Hey Pluto.")

        with sd.InputStream(
            samplerate=SAMPLE_RATE,
            channels=CHANNELS,
            dtype="int16",
            blocksize=FRAME_SIZE
        ) as stream:
            ACTIVE_STREAM = stream
            while True:
                audio = capture_utterance(
                    stream, start_timeout=None,
                    max_duration=MAX_UTTERANCE_SECONDS
                )
                if audio is None:
                    continue

                detected_text = transcribe_audio(audio)
                if not detected_text:
                    continue

                print("HEARD:", detected_text)
                first_command = extract_wake_command(detected_text)

                if first_command is not None:
                    print("\nWAKE WORD DETECTED")
                    result = conversation(stream, first_command)
                    if result == "QUIT":
                        break
                    print("\nKIN returned to standby.\n")

    except KeyboardInterrupt:
        print("\nKIN shutting down.")
        speak("KIN shutting down.")
    except Exception as error:
        print("\nSYSTEM ERROR:", error)
        print("Check the microphone, audio input settings and installed packages.")
    finally:
        ACTIVE_STREAM = None
        db.close()


if __name__ == "__main__":
    main()
