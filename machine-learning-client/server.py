"""receive photos and save ingredient detections"""

import struct
from io import BytesIO

from flask import Flask, jsonify, request
from PIL import Image, UnidentifiedImageError
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from model import detect_ingredients, load_model


def photo_reader(data):
    """check the photo header"""
    header = data[:16]
    if header[4:8] == b"ftyp":
        return None

    # skip yolo's decoder installer
    Image.init()
    for name, (reader, accepts) in Image.OPEN.items():
        if accepts and accepts(header) is True:
            return reader if name in ("JPEG", "PNG") else None

    raise UnidentifiedImageError("unknown photo format")


def read_photo(data, model):
    """find food in a photo"""
    reader = photo_reader(data)
    if reader is None:
        return None

    with reader(BytesIO(data)) as photo:
        limit = Image.MAX_IMAGE_PIXELS
        if limit is not None and photo.width * photo.height > 2 * limit:
            raise ValueError("too many pixels")

        return {
            "image": data,
            "image_type": photo.get_format_mimetype(),
            "detections": detect_ingredients(model, photo),
        }


def create_app(model=None, scans=None):
    """create the image detection service"""
    if model is None:
        model = load_model()

    if scans is None:
        client = MongoClient(
            "mongodb://db:27017",
            serverSelectionTimeoutMS=5000,
        )
        scans = client["fridge"]["scans"]

    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

    @app.errorhandler(413)
    def reject_large_upload(_error):
        """reject uploads larger than the limit"""
        return jsonify({"error": "image is too large"}), 413

    @app.post("/detect")
    def scan_photo():
        """detect ingredients in an uploaded photo"""
        image = request.files.get("image")

        if image is None or not image.filename:
            return jsonify({"error": "an image is required"}), 400

        image_bytes = image.stream.read()

        try:
            scan = read_photo(image_bytes, model)
        except (
            Image.DecompressionBombError,
            IndexError,
            struct.error,
            SyntaxError,
            OSError,
            ValueError,
        ):
            return jsonify({"error": "invalid image"}), 400

        if scan is None:
            return jsonify({"error": "choose a JPEG or PNG photo"}), 415

        try:
            result = scans.insert_one(scan)
        except PyMongoError:
            return jsonify({"error": "could not save scan"}), 503

        return jsonify(
            {"scan_id": str(result.inserted_id), "detections": scan["detections"]}
        )

    return app
