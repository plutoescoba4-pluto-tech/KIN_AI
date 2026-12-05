
import serial
import time

PORT = "COM3"
BAUD_RATE = 9600

arduino = None

def connect_arduino():
    global arduino

    try:
        arduino = serial.Serial(
            PORT,
            BAUD_RATE,
            timeout=2
        )

        time.sleep(2)

        print("KIN: Arduino connected on COM3")

        while arduino.in_waiting:
            print("UNO:", arduino.readline().decode(
                errors="ignore"
            ).strip())

        return True

    except serial.SerialException as error:
        print("KIN: Arduino connection failed:", error)
        arduino = None
        return False


def send_command(command):
    global arduino

    if arduino is None or not arduino.is_open:
        print("KIN: Arduino is not connected")
        return

    allowed_commands = [
        "LED_ON",
        "LED_OFF",
        "LOOK_LEFT",
        "LOOK_STRAIGHT",
        "LOOK_RIGHT",
        "STATUS"
    ]

    if command not in allowed_commands:
        print("KIN: Invalid Arduino command")
        return

    arduino.write((command + "\n").encode())

    time.sleep(0.15)

    if arduino.in_waiting:
        response = arduino.readline().decode(
            errors="ignore"
        ).strip()

        print("UNO:", response)


if __name__ == "__main__":
    if connect_arduino():
        send_command("STATUS")
        send_command("LED_ON")
        time.sleep(1)
        send_command("LOOK_LEFT")
        time.sleep(1)
        send_command("LOOK_STRAIGHT")
        time.sleep(1)
        send_command("LED_OFF")

        arduino.close()
        print("KIN: Serial test completed")
