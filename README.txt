KIN INTELLIGENCE 1.1
====================

Contents
- kin_intelligence.py
- knowledge/KIN_user_biography.txt
- knowledge/KIN_personal_memory.txt
- knowledge/KIN_projects_and_company.txt
- knowledge/KIN_dreams_and_vision.txt

INSTALLATION
1. Close the older KIN script.
2. Back up your existing KIN_AI folder before replacing anything.
3. Copy kin_intelligence.py into:
   C:\Users\PLUTO-TECH\KIN_AI
4. Copy the complete knowledge folder into:
   C:\Users\PLUTO-TECH\KIN_AI\knowledge
5. Keep your existing .env file in KIN_AI. Do not share or upload it.
6. Open Command Prompt and run:

   cd C:\Users\PLUTO-TECH\KIN_AI
   python kin_intelligence.py

IMPORTANT
- This version does not contain Arduino/serial control.
- Ghana date/time is supplied to the AI on every conversation turn.
- The four knowledge files are searched for relevant sections as needed.
- Restart KIN after editing a knowledge file.
- SQLite stores conversation history and image history. It does not yet automatically
  convert every new personal detail into an approved permanent memory.
- Relevant biography/project excerpts are sent to Groq as part of the AI request.
  Do not add passwords, API keys, home addresses, private access codes or other secrets.
- An uploaded photograph is not included in this package. Image-based identity
  recognition is not implemented; KIN can only describe what is visibly present
  in an image that is deliberately captured for a vision request.
