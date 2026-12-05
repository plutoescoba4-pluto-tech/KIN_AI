
from dotenv import load_dotenv
from groq import Groq

load_dotenv()

client = Groq()

print("KIN AI is online.")

response = client.chat.completions.create(
    model="openai/gpt-oss-20b",
    messages=[
        {
            "role": "system",
            "content": (
                "You are KIN, an intelligent robot "
                "assistant developed by Pluto-Tech. "
                "Speak naturally and keep responses concise."
            )
        },
        {
            "role": "user",
            "content": "Hey KIN, who created you?"
        }
    ],
    temperature=0.7,
    max_completion_tokens=200
)

print("\nKIN:", response.choices[0].message.content)
