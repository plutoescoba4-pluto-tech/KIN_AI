
from pathlib import Path
from datetime import datetime
import json

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(title="KIN Control Center")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
async def home():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/status")
async def status():
    return {
        "system": "KIN Control Center",
        "mode": "Laptop AI mode",
        "brain": "Laptop",
        "hardware_connected": False,
        "status": "online",
        "time": datetime.now().isoformat(timespec="seconds")
    }


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                message = json.loads(raw)
            except json.JSONDecodeError:
                message = {"type": "chat", "text": raw}

            if message.get("type") == "chat":
                user_text = str(message.get("text", "")).strip()
                if not user_text:
                    await websocket.send_json({
                        "type": "error",
                        "text": "Please enter a message."
                    })
                    continue

                # Temporary connection test response.
                # We will connect this handler to your existing KIN AI engine next.
                await websocket.send_json({
                    "type": "reply",
                    "text": (
                        "I received your message: "
                        + user_text
                        + ". The phone-to-laptop connection is working. "
                          "My full AI brain will be connected in the next stage."
                    )
                })
            elif message.get("type") == "ping":
                await websocket.send_json({"type": "pong"})
            else:
                await websocket.send_json({
                    "type": "info",
                    "text": "This Control Center function will be enabled in a later stage."
                })

    except WebSocketDisconnect:
        print("KIN Control Center client disconnected.")
    except Exception as exc:
        print(f"WebSocket error: {exc}")
