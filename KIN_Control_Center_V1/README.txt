KIN CONTROL CENTER V1 — CONNECTION TEST

1. Extract the KIN_Control_Center_V1 folder into:
   C:\Users\PLUTO-TECH\KIN_AI

2. Open Command Prompt and run:
   cd /d C:\Users\PLUTO-TECH\KIN_AI\KIN_Control_Center_V1

3. Install the server packages:
   python -m pip install fastapi uvicorn

4. Start the server:
   python -m uvicorn server:app --host 0.0.0.0 --port 8000

5. On the laptop, open:
   http://127.0.0.1:8000

6. On your phone, connected to the SAME phone hotspot, open:
   http://10.89.81.47:8000

If Windows Firewall asks, allow Python on Private networks only.
Do not expose this development server to the public internet.

This V1 is a connection-test foundation. The chat response is temporary.
The next stage connects the existing KIN AI engine; voice and ESP32 control
are added after that integration is tested.
