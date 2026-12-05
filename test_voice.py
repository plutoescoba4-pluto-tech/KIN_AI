
import pyttsx3
import time

engine = pyttsx3.init("sapi5")

engine.setProperty("rate", 155)
engine.setProperty("volume", 1.0)

sentences = [
    "Hello! I am KIN.",
    "I am your intelligent robotic assistant.",
    "My voice system is working."
]

for sentence in sentences:
    print("Speaking:", sentence)
    engine.say(sentence)
    engine.runAndWait()
    engine.stop()
    time.sleep(0.5)

print("Test completed.")
