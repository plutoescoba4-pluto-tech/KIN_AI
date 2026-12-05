
from pathlib import Path
from playwright.sync_api import sync_playwright

PROFILE = Path(__file__).resolve().parent / "kin_music_profile"

print("Starting KIN Music Browser...")

with sync_playwright() as p:
    try:
        browser = p.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE),
            channel="chrome",
            headless=False,
            no_viewport=True
        )

        page = browser.pages[0] if browser.pages else browser.new_page()

        print("Opening YouTube Music...")
        page.goto(
            "https://music.youtube.com",
            wait_until="domcontentloaded",
            timeout=60000
        )

        print("KIN MUSIC BROWSER READY")
        print("Browser title:", page.title())

        input("Sign in if needed. Press ENTER to close...")

        browser.close()

    except Exception as error:
        print("KIN BROWSER ERROR:", error)
