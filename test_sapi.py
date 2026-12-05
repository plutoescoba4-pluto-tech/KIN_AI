
import win32com.client
import time

voice = win32com.client.Dispatch("SAPI.SpVoice")

sentences = [
    "Hello, I am KIN.",
    "I am your intelligent robotic assistant.",
    "My voice system is working correctly."
]

for sentence in sentences:
    print("Speaking:", sentence)
    voice.Speak(sentence)
    time.sleep(0.5)

print("Test completed.")
