
import cv2
import numpy as np

MODEL = "models/yolov8n.onnx"

print("KIN YOLO TEST")
print("Loading model...")

net = cv2.dnn.readNetFromONNX(MODEL)

print("Model loaded.")

# Create a test image.
image = np.zeros((640, 640, 3), dtype=np.uint8)

# Convert image into neural-network input.
blob = cv2.dnn.blobFromImage(
    image,
    1 / 255.0,
    (640, 640),
    swapRB=True,
    crop=False
)

net.setInput(blob)

print("Running neural network inference...")

output = net.forward()

print("INFERENCE SUCCESSFUL")
print("Output shape:", output.shape)
print("Output data type:", output.dtype)

print("KIN YOLO TEST COMPLETE")
