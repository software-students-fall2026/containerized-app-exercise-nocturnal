"""detect kitchen ingredients with yolo world"""

from ultralytics import YOLOWorld


def load_model():
    """load the configured model"""
    return YOLOWorld("kitchen-world.pt")


def detect_ingredients(model, image):
    """return detected labels and confidence scores"""
    results = model.predict(image.convert("RGB"), verbose=False)

    detections = []

    for result in results:
        for box in result.boxes:
            label = result.names[int(box.cls.item())]
            confidence = float(box.conf.item())

            detections.append({"name": label, "confidence": confidence})

    return detections
