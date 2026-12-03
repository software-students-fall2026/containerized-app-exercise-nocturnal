"""prepare grocery weights during the image build"""

import json
from pathlib import Path

from ultralytics import YOLOWorld


def prepare_model(output_path="kitchen-world.pt"):
    """download yolo and configure ingredient labels"""
    grocery_file = Path(__file__).with_name("groceries.json")

    with grocery_file.open(encoding="utf-8") as file:
        categories = json.load(file)

    ingredients = []

    for labels in categories.values():
        ingredients.extend(labels)

    model = YOLOWorld("yolov8s-worldv2.pt")
    model.set_classes(ingredients)
    model.save(output_path)
