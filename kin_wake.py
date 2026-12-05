import os
import re
import time
import tempfile
from collections import deque

import numpy as np
import sounddevice as sd
import soundfile as sf
import webrtcvad
import win32com.client
import serial

from dotenv import load_dotenv
from groq import Groq


# ============================================================
# PLUTO-TECH KIN WAKE ENGINE V4
# Wake phrases: "Hey KIN" or "Hey Pluto"
# Hardware: Arduino Uno on COM3
# ============================================================

load_dotenv()
API_KEY = os.getenv("GROQ_API_KEY")

if not API_KEY:
    raise RuntimeError("GROQ_API_KEY is missing from your .env file.")

client = Groq(api_key=API_KEY)

CHAT_MODEL = "openai/gpt-oss-20b"
WHISPER_MODEL = "whisper-large-v3-turbo"

SAMPLE_RATE = 16000
CHANNELS = 1
FRAME_MS = 30
FRAME_SIZE = int(SAMPLE_RATE * FRAME_MS / 1000)  # 480 samples

# Audio detection tuning. If KIN misses your voice, lower MIN_RMS to 150.
MIN_RMS = 250
VAD_AGGRESSIVENESS = 2
MIN_VOICE_FRAMES = 3
END_OF_SPEECH_SILENCE = 0.75
MAX_UTTERANCE_SECONDS = 8

SILENCE_TIMEOUT = 15
FINAL_GRACE_PERIOD = 5

ARDUINO_PORT = "COM3"
ARDUINO_BAUD = 9600

arduino = None
vad = webrtcvad.Vad(VAD_AGGRESSIVENESS)

# Windows built-in speech output
speaker = win32com.client.Dispatch("SAPI.SpVoice")
speaker.Rate = 3
speaker.Volume = 100


# ------------------------- SPEAKER ---------------------------

def clean_text(text):
    """Remove formatting characters that should not be spoken."""
    text = str(text or "")
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"[*_`#~|<>/\\{}\[\]]", " ", text)
    text = re.sub(r"[\r\n\t]+", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def speak(text):
    text = clean_text(text)
    if not text:
        return
    print("\nKIN:", text)
    speaker.Speak(text)


# ---------------------- ARDUINO SERIAL -----------------------

EXPECTED_REPLIES = {
    "LED_ON": "LED_ON_SUCCESS",
    "LED_OFF": "LED_OFF_SUCCESS",
    "LOOK_LEFT": "SERVO_LEFT_SUCCESS",
    "LOOK_STRAIGHT": "SERVO_CENTER_SUCCESS",
    "LOOK_RIGHT": "SERVO_RIGHT_SUCCESS",
}


def connect_arduino():
    global arduino

    if arduino is not None and arduino.is_open:
        return True

    try:
        arduino = serial.Serial(
            ARDUINO_PORT,
            ARDUINO_BAUD,
            timeout=3,
            write_timeout=3
        )

        # The Uno normally resets when the serial port opens.
        time.sleep(2)
        arduino.reset_input_buffer()

        print("KIN: Arduino connected on", ARDUINO_PORT)
        return True

    except serial.SerialException as error:
        print("KIN: Arduino connection failed:", error)
        arduino = None
        return False


def send_arduino_command(command):
    global arduino

    if not connect_arduino():
        return False

    try:
        arduino.write((command + "\n").encode("utf-8"))
        arduino.flush()

        reply = arduino.readline().decode(
            "utf-8", errors="ignore"
        ).strip()

        if reply:
            print("ARDUINO:", reply)
        else:
            print("ARDUINO: No reply received.")

        expected = EXPECTED_REPLIES.get(command)
        if expected and reply == expected:
            return True

        if command == "STATUS" and reply == "KIN_CONTROLLER_ONLINE":
            return True

        print("KIN: Arduino did not confirm", command)
        return False

    except (serial.SerialException, OSError) as error:
        print("KIN: Serial communication error:", error)
        try:
            arduino.close()
        except Exception:
            pass
        arduino = None
        return False


# ------------------ HARDWARE COMMANDS ------------------------

def identify_hardware_command(text):
    text = re.sub(r"[^a-zA-Z ]", " ", text.lower())
    text = " ".join(text.split())

    if re.search(r"\b(look|turn|face|point)\s+(to\s+)?(the\s+)?left\b", text):
        return "LOOK_LEFT"

    if re.search(r"\b(look|turn|face|point)\s+(to\s+)?(the\s+)?right\b", text):
        return "LOOK_RIGHT"

    if any(phrase in text for phrase in (
        "look straight", "look forward", "face forward",
        "look ahead", "look at me", "face me"
    )):
        return "LOOK_STRAIGHT"

    if any(phrase in text for phrase in (
        "turn on the light", "switch on the light",
        "turn the light on", "light on", "turn on the led",
        "switch on the led"
    )):
        return "LED_ON"

    if any(phrase in text for phrase in (
        "turn off the light", "switch off the light",
        "turn the light off", "light off", "turn off the led",
        "switch off the led"
    )):
        return "LED_OFF"

    return None


def execute_hardware_command(command):
    spoken_responses = {
        "LOOK_LEFT": "Okay, looking left.",
        "LOOK_RIGHT": "Okay, looking right.",
        "LOOK_STRAIGHT": "Okay, looking straight.",
        "LED_ON": "Turning on the light.",
        "LED_OFF": "Turning off the light."
    }

    print("\nKIN HARDWARE COMMAND:", command)
    if send_arduino_command(command):
        speak(spoken_responses[command])
    else:
        speak("I understood the command, but the Arduino did not confirm it. Please check the controller and wiring.")


# ----------------------- MICROPHONE --------------------------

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


def capture_utterance(stream, start_timeout=None, max_duration=MAX_UTTERANCE_SECONDS):
    """
    Wait for a real speech segment, retain a short pre-roll, and stop
    after 0.75 seconds of silence. Returns int16 audio or None.
    """
    started_waiting = time.monotonic()
    pre_roll = deque(maxlen=10)  # 300 ms
    frames = []
    voice_count = 0
    speech_started = False
    speech_started_at = None
    last_voice_time = None

    while True:
        if (
            not speech_started
            and start_timeout is not None
            and time.monotonic() - started_waiting >= start_timeout
        ):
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

            if last_voice_time is not None:
                if now - last_voice_time >= END_OF_SPEECH_SILENCE:
                    break

            if speech_started_at is not None and now - speech_started_at >= max_duration:
                break

    if not frames:
        return None

    audio_bytes = b"".join(frames)
    audio = np.frombuffer(audio_bytes, dtype=np.int16).reshape(-1, 1)

    # Reject very short detections.
    if len(audio) < int(SAMPLE_RATE * 0.25):
        return None

    return audio


# ---------------------- GROQ WHISPER -------------------------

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


# ------------------------- WAKE WORD -------------------------

def normalize_words(text):
    text = (text or "").lower().replace("’", "'")
    text = re.sub(r"[^a-z0-9 ]", " ", text)
    return " ".join(text.split())


def extract_wake_command(text):
    """
    Returns the words spoken after a wake phrase.
    Accepts common Whisper variations of KIN and Pluto.
    """
    normalized = normalize_words(text)

    wake_pattern = re.compile(
        r"\bhey\s+(kin|keen|king|kyn|pluto|blue toe)\b"
    )

    match = wake_pattern.search(normalized)
    if not match:
        return None

    return normalized[match.end():].strip()


# -------------------------- KIN AI ----------------------------

conversation_history = []


def ask_kin(question):
    global conversation_history

    conversation_history.append({
        "role": "user",
        "content": question
    })

    messages = [{
        "role": "system",
        "content": (
            "You are KIN, an intelligent conversational robot assistant "
            "developed by PLUTO-TECH. Speak naturally and helpfully. "
            "Understand follow-up questions using the conversation context. "
            "Keep spoken answers concise and clear. Do not use Markdown, "
            "tables, decorative symbols, or unnecessary punctuation."
        )
    }] + conversation_history

    try:
        response = client.chat.completions.create(
            model=CHAT_MODEL,
            messages=messages,
            temperature=0.5,
            max_completion_tokens=350
        )

        answer = response.choices[0].message.content or ""
        conversation_history.append({
            "role": "assistant",
            "content": answer
        })

        conversation_history = conversation_history[-12:]
        return answer

    except Exception as error:
        print("AI error:", error)
        conversation_history.pop()
        return "I'm having trouble connecting to my AI brain."


# -------------------- CONVERSATION LOGIC ---------------------

def process_user_text(command_text):
    if not command_text:
        speak("Sorry, I could not understand that.")
        return

    print("\nYOU:", command_text)

    if any(phrase in command_text for phrase in (
        "go to sleep", "return to standby", "stop listening",
        "goodbye kin", "goodbye pluto"
    )):
        speak("Returning to standby mode.")
        return "SLEEP"

    hardware_command = identify_hardware_command(command_text)
    if hardware_command:
        execute_hardware_command(hardware_command)
        return

    answer = ask_kin(command_text)
    if answer:
        speak(answer)


def conversation(stream, first_command=""):
    global conversation_history
    conversation_history = []

    speak("Yes? I'm listening.")

    # If the user said "Hey Pluto, look left" in one utterance,
    # process "look left" immediately instead of losing that command.
    if first_command:
        result = process_user_text(first_command)
        if result == "SLEEP":
            return

    while True:
        audio = capture_utterance(
            stream,
            start_timeout=SILENCE_TIMEOUT,
            max_duration=MAX_UTTERANCE_SECONDS
        )

        if audio is None:
            speak("Are you still there?")
            audio = capture_utterance(
                stream,
                start_timeout=FINAL_GRACE_PERIOD,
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
        if result == "SLEEP":
            break


# -------------------------- MAIN ------------------------------

def main():
    print("=" * 54)
    print("       PLUTO-TECH KIN WAKE ENGINE V4")
    print("=" * 54)
    print("Wake phrases: Hey KIN / Hey Pluto")
    print("Arduino port:", ARDUINO_PORT)
    print("Microphone:", SAMPLE_RATE, "Hz mono")

    if connect_arduino():
        print("Hardware controller connected.")
    else:
        print("Hardware unavailable. AI conversation can still run.")

    speak("KIN systems online. Waiting for Hey KIN or Hey Pluto.")

    try:
        # One continuous microphone stream avoids restarting the
        # recording device for every tiny audio frame.
        with sd.InputStream(
            samplerate=SAMPLE_RATE,
            channels=CHANNELS,
            dtype="int16",
            blocksize=FRAME_SIZE
        ) as stream:

            while True:
                audio = capture_utterance(
                    stream,
                    start_timeout=None,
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
                    conversation(stream, first_command)

                    print("\nKIN returned to standby.\n")

    except KeyboardInterrupt:
        print("\nKIN shutting down.")
        speak("KIN shutting down.")

    except Exception as error:
        print("System error:", error)
        print("Check that the microphone is available and set to 16 kHz input.")

    finally:
        if arduino is not None:
            try:
                arduino.close()
            except Exception:
                pass


if __name__ == "__main__":
    main()
