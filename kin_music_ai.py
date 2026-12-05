
import os
import json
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

api_key = os.getenv("GROQ_API_KEY")

if not api_key:
    raise RuntimeError("GROQ_API_KEY is missing from .env")

client = Groq(api_key=api_key)

MODEL = "openai/gpt-oss-20b"

def understand_music_request(text):

    prompt = f"""
You are the music command interpreter for KIN,
a robotic AI assistant.

Interpret the user's request and return ONLY valid JSON.

Available actions:
search, pause, resume, next, previous,
volume_up, volume_down, mute, stop, open, unknown.

Rules:
- For song, artist, genre or mood searches, use search.
- Put the search phrase in query.
- Do not invent song titles or artists.
- If the user wants music but gives no preference,
  return unknown.
- Return JSON with exactly these fields:
  action and query.

User request: {text}

Example:
{{"action":"search","query":"relaxing instrumental music"}}
"""

    response = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.1
    )

    result = response.choices[0].message.content.strip()

    # Remove possible Markdown code fences.
    result = result.replace("```json", "").replace("```", "").strip()

    return json.loads(result)

def execute_music_request(request):

    action = request.get("action", "unknown")
    query = request.get("query", "")

    actions = {
        "search": lambda: search_music(query),
        "pause": play_pause,
        "resume": play_pause,
        "next": next_track,
        "previous": previous_track,
        "volume_up": volume_up,
        "volume_down": volume_down,
        "mute": mute_volume,
        "stop": stop_music,
        "open": lambda: search_music("")
    }

    if action == "open":
        import webbrowser
        webbrowser.open("https://music.youtube.com/")
        return

    function = actions.get(action)

    if function:
        function()
    else:
        print("KIN: What kind of music would you like?")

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
            request = understand_music_request(text)
            print("KIN AI:", request)
            execute_music_request(request)

        except json.JSONDecodeError:
            print("KIN: I couldn't understand that music request.")

        except Exception as error:
            print("KIN ERROR:", error)

if __name__ == "__main__":
    main()