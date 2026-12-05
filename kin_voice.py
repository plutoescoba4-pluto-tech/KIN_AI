
import os
import re
import tempfile

import sounddevice as sd
import soundfile as sf
import win32com.client

from dotenv import load_dotenv
from groq import Groq


# ==========================================
# KIN AI - PLUTO-TECH
# ==========================================

load_dotenv()

api_key = os.getenv("GROQ_API_KEY")

if not api_key:
    raise RuntimeError("Groq API key missing. Check your .env file.")

client = Groq(api_key=api_key)

CHAT_MODEL = "openai/gpt-oss-20b"
WHISPER_MODEL = "whisper-large-v3-turbo"

SAMPLE_RATE = 16000
RECORD_SECONDS = 6


# ==========================================
# WINDOWS SPEECH ENGINE
# ==========================================

speaker = win32com.client.Dispatch("SAPI.SpVoice")
speaker.Rate = 1
speaker.Volume = 100


# ==========================================
# CLEAN AI RESPONSES FOR SPEECH
# ==========================================

def clean_for_speech(text):

    text = str(text)

    # Remove code blocks
    text = re.sub(r"```.*?```", " ", text, flags=re.S)

    # Remove inline code formatting
    text = re.sub(r"`([^`]*)`", r"\1", text)

    # Remove Markdown links, keeping their labels
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)

    # Remove Markdown headings
    text = re.sub(r"(?m)^\s{0,3}#{1,6}\s*", "", text)

    # Remove bold, italic and strikethrough markers
    text = re.sub(r"[*_~]", "", text)

    # Remove blockquote and list formatting
    text = re.sub(r"(?m)^\s*[>|]+\s*", "", text)
    text = re.sub(r"(?m)^\s*[-+]\s+", "", text)

    # Replace common technical symbols with spoken words
    replacements = {
        "&": " and ",
        "@": " at ",
        "%": " percent ",
        "$": " dollars ",
        "+": " plus ",
        "=": " equals ",
        "<": " less than ",
        ">": " greater than ",
        "/": " ",
        "\\": " ",
        "#": " ",
        "|": " ",
        "~": " ",
        "^": " ",
        "*": " ",
        "_": " ",
    }

    for symbol, replacement in replacements.items():
        text = text.replace(symbol, replacement)

    # Remove remaining unusual decorative symbols
    text = re.sub(r"[^\w\s.,!?':;()-]", " ", text)

    # Remove repeated punctuation
    text = re.sub(r"[.,!?;:]{2,}", ".", text)

    # Remove excessive spaces
    text = re.sub(r"\s+", " ", text)

    # Fix spaces before punctuation
    text = re.sub(r"\s+([.,!?;:])", r"\1", text)

    return text.strip()


def speak(text):

    clean_text = clean_for_speech(text)

    if not clean_text:
        return

    print("\nKIN:", clean_text)

    try:
        speaker.Speak(clean_text)
    except Exception as error:
        print("SPEAKER ERROR:", error)


# ==========================================
# MICROPHONE RECORDING
# ==========================================

def record_audio():

    print("\nRecording... Speak now!")

    recording = sd.rec(
        int(RECORD_SECONDS * SAMPLE_RATE),
        samplerate=SAMPLE_RATE,
        channels=1,
        dtype="float32"
    )

    sd.wait()

    temp_path = os.path.join(
        tempfile.gettempdir(),
        "kin_recording.wav"
    )

    sf.write(temp_path, recording, SAMPLE_RATE)

    return temp_path


# ==========================================
# GROQ SPEECH RECOGNITION
# ==========================================

def transcribe_audio(filename):

    print("KIN is listening...")

    with open(filename, "rb") as audio:

        result = client.audio.transcriptions.create(
            file=(filename, audio.read()),
            model=WHISPER_MODEL,
            language="en",
            response_format="json"
        )

    return result.text.strip()


# ==========================================
# KIN PERSONALITY
# ==========================================

messages = [
    {
        "role": "system",
        "content": """
You are KIN, an intelligent multipurpose robot
developed by Pluto-Tech.

Your identity:
- Your name is KIN.
- You are a robotics assistant.
- Speak naturally and confidently.
- Keep spoken responses concise and conversational.
- Avoid Markdown, hashtags, decorative symbols,
  excessive punctuation and code formatting.
- When discussing code, explain it in ordinary
  spoken language unless code is specifically requested.
- Understand engineering, technology and robotics.
- Never claim to perform an action unless the
  connected hardware confirms it.
"""
    }
]


# ==========================================
# GROQ AI BRAIN
# ==========================================

def ask_kin(question):

    messages.append({
        "role": "user",
        "content": question
    })

    response = client.chat.completions.create(
        model=CHAT_MODEL,
        messages=messages,
        temperature=0.7,
        max_completion_tokens=180
    )

    answer = response.choices[0].message.content or "I could not generate a response."

    messages.append({
        "role": "assistant",
        "content": answer
    })

    if len(messages) > 13:
        messages[:] = [messages[0]] + messages[-12:]

    return answer


# ==========================================
# COMMAND PROCESSING
# ==========================================

def process_command(command):

    command = command.lower().strip()

    if not command:
        return

    # Stop request
    if command in ["stop", "kin stop", "emergency stop"]:

        print("[LOCAL SAFETY EVENT] STOP")

        speak("Stop command received.")

        return

    # Movement requests
    if "come to me" in command or "come here" in command:

        print("[ROBOT REQUEST] COME_TO_USER")

        speak(
            "Come to you command received. "
            "Movement is not connected yet."
        )

        return

    if "follow me" in command:

        print("[ROBOT REQUEST] FOLLOW_ME")

        speak(
            "Follow mode requested. "
            "Movement is not connected yet."
        )

        return

    # General conversation
    answer = ask_kin(command)

    speak(answer)


# ==========================================
# MAIN PROGRAM
# ==========================================

def main():

    speak("KIN artificial intelligence is online.")

    print("\n================================")
    print("       KIN AI VOICE SYSTEM")
    print("================================")

    print("Press ENTER to speak.")
    print("Type Q and press ENTER to quit.")

    while True:

        choice = input("\nKIN READY > ").strip().lower()

        if choice == "q":
            break

        try:

            filename = record_audio()

            text = transcribe_audio(filename)

            # Ignore silence and punctuation-only responses
            if not text or not any(
                character.isalnum() for character in text
            ):

                print("No clear speech detected. Try again.")

                continue

            print("\nYOU:", text)

            process_command(text)

        except Exception as error:

            print("\nKIN ERROR:", error)

            speak("I encountered a system problem.")

    speak("KIN shutting down.")


if __name__ == "__main__":
    main()
