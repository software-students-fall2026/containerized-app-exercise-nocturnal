"""Tests for web app routes."""

from io import BytesIO
from unittest.mock import Mock

import mongomock
import pytest
from bson import ObjectId
from jinja2 import DictLoader

from app import create_app


@pytest.fixture
def db():
    return mongomock.MongoClient().fridge


@pytest.fixture
def client(db):
    app = create_app(db)
    app.config["TESTING"] = True

    # Simple templates let us test routes without the real HTML files.
    app.jinja_loader = DictLoader(
        {
            "upload.html": "{{ error or 'Upload page' }}",
            "scan.html": "{{ error or 'Scan page' }}",
            "recipe.html": "{{ result.recipe.title }}",
            "history.html": "History page",
            "profile.html": "Profile page",
        }
    )

    return app.test_client()


def test_home_page(client):
    response = client.get("/")

    assert response.status_code == 200
    assert b"Upload page" in response.data


def test_upload_without_image(client):
    response = client.post("/scans", data={})

    assert response.status_code == 400
    assert b"Choose an image" in response.data


def test_upload_image(client, monkeypatch):
    ml_response = Mock()
    ml_response.json.return_value = {"scan_id": str(ObjectId())}
    ml_response.raise_for_status.return_value = None

    monkeypatch.setattr("app.requests.post", Mock(return_value=ml_response))

    response = client.post(
        "/scans",
        data={"image": (BytesIO(b"image data"), "fridge.jpg")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 302
    assert "/scans/" in response.location


def test_show_scan(client, db):
    scan_id = db.scans.insert_one(
        {"detections": [{"name": "apple", "confidence": 0.9}]}
    ).inserted_id

    response = client.get(f"/scans/{scan_id}")

    assert response.status_code == 200


def test_generate_recipe(client, monkeypatch):
    llm_response = Mock()
    llm_response.json.return_value = {
        "status": "ready",
        "recipe": {"title": "Apple salad"},
    }
    llm_response.raise_for_status.return_value = None

    monkeypatch.setattr("app.requests.post", Mock(return_value=llm_response))

    response = client.post(f"/scans/{ObjectId()}/recipe")

    assert response.status_code == 200
    assert b"Apple salad" in response.data


def test_history_page(client):
    response = client.get("/history")

    assert response.status_code == 200


def test_profile_page(client):
    response = client.get("/profile")

    assert response.status_code == 200