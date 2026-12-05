
import os
import json
import re
from pathlib import Path

from dotenv import load_dotenv
from groq import Groq

from kin_music import (
    search_music,
    play_pause,
    next_track,
    previous_track,
    volume_up,
    volume_down,
    mute_volume,
    stop_music
)

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

API_KEY = os.getenv("GROQ_API_KEY")

if not API_KEY:
    raise RuntimeError("GROQ_API_KEY is missing from .env")

client = Groq(api_key=API_KEY)
MODEL = "openai/gpt-oss-20b"


def is_music_command(text):
    """Only send likely music requests to the music interpreter."""

    text = text.lower()

    music_terms = (
        "music", "song", "songs", "track", "playlist",
        "youtube music", "spotify", "instrumental",
        "beat", "melody", "album", "artist", "sing",
        "play some", "play me", "play the song",
        "pause the", "resume the", "stop the music",
        "next song", "previous song",
        "turn the volume", "volume up", "volume down"
    )

    return any(term in text for term in music_terms)


def understand_music_request(text):

    prompt = f"""
You are KIN's music command interpreter.

Return ONLY valid JSON with exactly two fields:
action and query.

Available actions:
search, pause, resume, next, previous,
volume_up, volume_down, mute, stop, open, unknown.

Rules:
- Song, artist, genre, mood or playlist requests use search.
- Put the requested music description in query.
- If the user says play music without a preference,
  search for "popular music".
- Pause means pause.
- Resume or continue means resume.
- Next and previous refer to music tracks.
- Do not invent a specific artist or song.
- For non-music requests, use unknown.

Examples:
{{"action":"search","query":"relaxing instrumental music"}}
{{"action":"pause","query":""}}
{{"action":"next","query":""}}
{{"action":"resume","query":""}}

User request: {text}
"""

    response = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.1,
        max_completion_tokens=150
    )

    result = response.choices[0].message.content.strip()
    result = re.sub(r"^```(?:json)?\s*|\s*```$", "", result)

    return json.loads(result)


def execute_music_request(request):

    action = request.get("action", "unknown")
    query = request.get("query", "").strip()

    if action == "search":
        if not query:
            query = "popular music"
        search_music(query)
        return f"I'm opening YouTube Music and searching for {query}."

    elif action == "pause":
        play_pause()
        return "I've sent the pause command."

    elif action == "resume":
        play_pause()
        return "I've sent the playback command."

    elif action == "next":
        next_track()
        return "Moving to the next track."

    elif action == "previous":
        previous_track()
        return "Going to the previous track."

    elif action == "volume_up":
        volume_up()
        return "Increasing the volume."

    elif action == "volume_down":
        volume_down()
        return "Reducing the volume."

    elif action == "mute":
        mute_volume()
        return "I've sent the mute command."

    elif action == "stop":
        stop_music()
        return "I've sent the pause command."

    elif action == "open":
        search_music("popular music")
        return "Opening YouTube Music."

    return None


def handle_music_command(text):
    """
    Returns a spoken response if this is a music command.
    Returns None if the main KIN intelligence should handle it.
    """

    if not is_music_command(text):
        return None

    request = understand_music_request(text)
    print("KIN MUSIC INTENT:", request)

    response = execute_music_request(request)

    if response:
        return response

    return "What kind of music would you like me to find?"


def main():

    print("=" * 48)
    print("       KIN AI MUSIC INTELLIGENCE")
    print("=" * 48)

    while True:

        text = input("\nYOU: ").strip()

        if text.lower() in ("exit", "quit"):
            break

        if not text:
            continue

        try:
            response = handle_music_command(text)

            if response:
                print("KIN:", response)
            else:
                print("KIN: That does not appear to be a music command.")

        except Exception as error:
            print("KIN MUSIC ERROR:", error)


if __name__ == "__main__":
    main()
