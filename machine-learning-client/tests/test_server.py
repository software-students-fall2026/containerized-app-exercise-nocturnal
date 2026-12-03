"""tests for the image endpoint"""

from io import BytesIO

from PIL import Image
from pymongo import MongoClient

from server import create_app


def test_returns_detections(client, photo):
    """check the detected ingredients"""
    response = client.post("/detect", data={"image": (BytesIO(photo), "fridge.jpg")})

    assert response.status_code == 200

    names = []
    for detection in response.get_json()["detections"]:
        names.append(detection["name"])

    assert {"apple", "carrot", "orange"} <= set(names)


def test_saves_image(client, scans, photo):
    """check the saved image"""
    response = client.post("/detect", data={"image": (BytesIO(photo), "fridge.jpg")})

    assert response.status_code == 200

    scan = scans.find_one()

    assert scan["image"] == photo


def test_saves_detections(client, scans, photo):
    """check the saved detections"""
    response = client.post("/detect", data={"image": (BytesIO(photo), "fridge.jpg")})

    assert response.status_code == 200

    body = response.get_json()
    scan = scans.find_one()

    assert str(scan["_id"]) == body["scan_id"]
    assert scan["detections"] == body["detections"]
    assert scan["image_type"] == "image/jpeg"


def test_requires_image(client, scans):
    """check that an image is required"""
    response = client.post("/detect", data={})

    assert response.status_code == 400
    assert response.get_json()["error"] == "an image is required"

    assert scans.count_documents({}) == 0


def test_rejects_invalid_image(client, scans):
    """check that invalid images are rejected"""
    for data in (b"", b"invalid", b"\xff\xd8\xff"):
        response = client.post("/detect", data={"image": (BytesIO(data), "bad.jpg")})

        assert response.status_code == 400
        assert response.get_json()["error"] == "invalid image"

    assert scans.count_documents({}) == 0


def test_photo_format(client, scans):
    """check the photo format"""
    photo = BytesIO()
    Image.new("RGB", (4, 4)).save(photo, "GIF")
    heic = b"\x00\x00\x00\x18ftypheic"

    for data in (photo.getvalue(), heic):
        response = client.post("/detect", data={"image": (BytesIO(data), "fridge.jpg")})

        assert response.status_code == 415

    assert scans.count_documents({}) == 0


def test_pixel_limit(client, photo, monkeypatch):
    """reject oversized dimensions"""
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 100)

    response = client.post("/detect", data={"image": (BytesIO(photo), "fridge.jpg")})

    assert response.status_code == 400


def test_rejects_large_image(client, scans):
    """check that large uploads are rejected"""
    image = BytesIO(b"x" * (11 * 1024 * 1024))  # 11 mb
    response = client.post("/detect", data={"image": (image, "big.jpg")})

    assert response.status_code == 413
    assert response.get_json()["error"] == "image is too large"

    assert scans.count_documents({}) == 0


def test_failed_save_returns_503(kitchen_model, photo):
    """check that failed saves are reported"""
    scans = MongoClient("mongodb://localhost:1", serverSelectionTimeoutMS=50).db.scans
    client = create_app(kitchen_model, scans).test_client()

    response = client.post("/detect", data={"image": (BytesIO(photo), "fridge.jpg")})

    assert response.status_code == 503
    assert response.get_json()["error"] == "could not save scan"


def test_default_app_requires_image():
    """check the default service setup"""
    client = create_app().test_client()

    assert client.post("/detect", data={}).status_code == 400
