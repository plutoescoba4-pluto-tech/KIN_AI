
import webbrowser
import urllib.parse
import ctypes
import time

# KIN MUSIC CONTROL
# Uses the user's existing default browser.

def search_music(query):
    encoded = urllib.parse.quote_plus(query)
    url = f"https://music.youtube.com/search?q={encoded}"

    print(f"KIN: Searching for {query}")

    webbrowser.open_new_tab(url)
    time.sleep(2)

    return True


def press_media_key(key):
    keys = {
        "play_pause": 0xB3,
        "next": 0xB0,
        "previous": 0xB1,
        "mute": 0xAD,
        "volume_up": 0xAF,
        "volume_down": 0xAE
    }

    if key not in keys:
        return False

    code = keys[key]

    ctypes.windll.user32.keybd_event(code, 0, 0, 0)
    ctypes.windll.user32.keybd_event(code, 0, 2, 0)

    return True


def play_pause():
    press_media_key("play_pause")
    print("KIN: Play/Pause command sent.")


def next_track():
    press_media_key("next")
    print("KIN: Next track command sent.")


def previous_track():
    press_media_key("previous")
    print("KIN: Previous track command sent.")


def volume_up():
    press_media_key("volume_up")


def volume_down():
    press_media_key("volume_down")


def mute_volume():
    press_media_key("mute")


def stop_music():
    # Media-key pause is a toggle, not a guaranteed stop.
    play_pause()


if __name__ == "__main__":
    print("KIN MUSIC MODULE READY")
    search_music("instrumental music")
