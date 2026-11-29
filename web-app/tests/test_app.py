"""Tests for web app routes."""

from io import BytesIO
from unittest.mock import Mock

import mongomock
import pytest
from bson import ObjectId
from jinja2 import DictLoader

from app import create_app


@pytest.fixture(name="db")
def database():
    """Create a temporary database."""
    return mongomock.MongoClient().fridge


@pytest.fixture(name="client")
def flask_client(db):
    """Create a Flask test client."""
    app = create_app(db)
    app.config["TESTING"] = True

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
    """The home page displays the upload page."""
    response = client.get("/")

    assert response.status_code == 200
    assert b"Upload page" in response.data


def test_upload_without_image(client):
    """An upload without an image is rejected."""
    response = client.post("/scans", data={})

    assert response.status_code == 400
    assert b"Choose an image" in response.data


def test_upload_image(client, monkeypatch):
    """A valid image is sent to the ML service."""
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
    """A saved scan page loads successfully."""
    scan_id = db.scans.insert_one(
        {"detections": [{"name": "apple", "confidence": 0.9}]}
    ).inserted_id

    response = client.get(f"/scans/{scan_id}")

    assert response.status_code == 200


def test_generate_recipe(client, monkeypatch):
    """A generated recipe is displayed."""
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
    """The history page loads successfully."""
    response = client.get("/history")

    assert response.status_code == 200


def test_profile_page(client):
    """The profile page loads successfully."""
    response = client.get("/profile")

    assert response.status_code == 200


def test_default_database_setup(monkeypatch, db):
    """The app creates a Mongo client when no database is passed in."""
    mongo_client = Mock()
    mongo_client.fridge = db
    mongo_constructor = Mock(return_value=mongo_client)
    monkeypatch.setattr("app.MongoClient", mongo_constructor)

    create_app()

    mongo_constructor.assert_called_once()


def test_upload_handles_ml_error(client, monkeypatch):
    """An ML request error returns 502."""
    monkeypatch.setattr("app.requests.post", Mock(side_effect=ValueError))

    response = client.post(
        "/scans",
        data={"image": (BytesIO(b"image data"), "fridge.jpg")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 502


def test_upload_without_scan_id(client, monkeypatch):
    """An ML response without a scan ID returns 502."""
    ml_response = Mock()
    ml_response.json.return_value = {}
    ml_response.raise_for_status.return_value = None
    monkeypatch.setattr("app.requests.post", Mock(return_value=ml_response))

    response = client.post(
        "/scans",
        data={"image": (BytesIO(b"image data"), "fridge.jpg")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 502


def test_show_scan_with_invalid_id(client):
    """An invalid scan ID returns 400."""
    response = client.get("/scans/not-an-id")

    assert response.status_code == 400


def test_show_missing_scan(client):
    """A valid ID with no saved scan returns 404."""
    response = client.get(f"/scans/{ObjectId()}")

    assert response.status_code == 404


def test_recipe_with_invalid_id(client):
    """An invalid scan ID cannot request a recipe."""
    response = client.post("/scans/not-an-id/recipe")

    assert response.status_code == 400


def test_recipe_handles_llm_error(client, monkeypatch):
    """An LLM request error returns 502."""
    monkeypatch.setattr("app.requests.post", Mock(side_effect=ValueError))

    response = client.post(f"/scans/{ObjectId()}/recipe")

    assert response.status_code == 502


def test_recipe_with_no_ingredients(client, monkeypatch):
    """The app handles scans with no detected ingredients."""
    llm_response = Mock()
    llm_response.json.return_value = {"status": "no_ingredients"}
    llm_response.raise_for_status.return_value = None
    monkeypatch.setattr("app.requests.post", Mock(return_value=llm_response))

    response = client.post(f"/scans/{ObjectId()}/recipe")

    assert response.status_code == 200
    assert b"No ingredients were detected" in response.data
