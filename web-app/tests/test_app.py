"""Tests for the fridge recipe web app."""

from io import BytesIO
from unittest.mock import Mock, patch

import mongomock
import pytest
import requests
from bson import ObjectId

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
    return app.test_client()


def make_response(status=200, payload=None):
    """Make a simple mock response from a service."""
    response = Mock()
    response.status_code = status
    response.ok = 200 <= status < 400
    response.json.return_value = payload
    return response


def submit_photo(client):
    """Submit a sample fridge photo."""
    return client.post(
        "/scans",
        data={"image": (BytesIO(b"photo"), "fridge.jpg")},
        content_type="multipart/form-data",
    )


def submit_recipe(client, scan_id, data=None):
    """Submit recipe preferences for a scan."""
    if data is None:
        data = {
            "mode": "good",
            "ingredients": ["apple", "cheese"],
        }
    return client.post(f"/scans/{scan_id}/recipe", data=data)


def test_home_page_loads(client):
    """Show the upload form."""
    response = client.get("/")

    assert response.status_code == 200
    assert b'name="image"' in response.data
    assert b'action="/scans"' in response.data


def test_upload_requires_photo(client):
    """Reject an upload without a photo."""
    response = client.post("/scans", data={})

    assert response.status_code == 400
    assert b"Choose a fridge photo." in response.data


def test_upload_displays_scan(client):
    """Show ingredients returned by the ML service."""
    scan_id = str(ObjectId())
    ml_response = make_response(
        payload={
            "scan_id": scan_id,
            "detections": [{"name": "apple", "confidence": 0.9}],
        }
    )

    with patch("app.requests.post", return_value=ml_response) as post:
        response = submit_photo(client)

    assert response.status_code == 200
    assert b"apple" in response.data
    assert f"/scans/{scan_id}/recipe".encode() in response.data
    post.assert_called_once()


@pytest.mark.parametrize(
    ("status", "expected_status", "message"),
    [
        (400, 400, b"Choose a file that contains a valid photo."),
        (413, 413, b"That photo is too large."),
        (503, 502, b"Ingredient detection is unavailable."),
    ],
)
def test_upload_handles_ml_status(client, status, expected_status, message):
    """Show a useful message for ML service errors."""
    with patch("app.requests.post", return_value=make_response(status)):
        response = submit_photo(client)

    assert response.status_code == expected_status
    assert message in response.data


def test_upload_handles_ml_connection_error(client):
    """Handle an unavailable ML service."""
    with patch(
        "app.requests.post",
        side_effect=requests.Timeout,
    ):
        response = submit_photo(client)

    assert response.status_code == 502
    assert b"Could not reach ingredient detection." in response.data


def test_upload_handles_unreadable_ml_response(client):
    """Handle invalid JSON from the ML service."""
    ml_response = make_response()
    ml_response.json.side_effect = ValueError

    with patch("app.requests.post", return_value=ml_response):
        response = submit_photo(client)

    assert response.status_code == 502
    assert b"unreadable response" in response.data


@pytest.mark.parametrize(
    "payload",
    [
        [],
        {"scan_id": "invalid", "detections": []},
        {"scan_id": str(ObjectId()), "detections": "apple"},
    ],
)
def test_upload_rejects_invalid_scan(client, payload):
    """Reject malformed ML scan data."""
    ml_response = make_response(payload=payload)

    with patch("app.requests.post", return_value=ml_response):
        response = submit_photo(client)

    assert response.status_code == 502
    assert b"invalid scan" in response.data


@pytest.mark.parametrize(
    ("scan_id", "data", "message"),
    [
        (
            "invalid",
            {"mode": "good", "ingredients": ["apple"]},
            b"scan could not be found",
        ),
        (str(ObjectId()), {"ingredients": ["apple"]}, b"Choose a recipe mode."),
        (
            str(ObjectId()),
            {"mode": "good", "ingredients": [" "]},
            b"Keep at least one ingredient.",
        ),
    ],
)
def test_recipe_rejects_invalid_input(client, scan_id, data, message):
    """Require a valid scan, mode, and ingredient."""
    response = submit_recipe(client, scan_id, data)

    assert response.status_code == 400
    assert message in response.data


def test_recipe_displays_result(client, db):
    """Show a recipe returned by the LLM service."""
    recipe = {
        "title": "Apple salad",
        "description": "A simple salad.",
        "ingredients_used": ["apple", "cheese"],
        "steps": ["Cut the apple.", "Add the cheese."],
        "presentation_note": "Serve in a bowl.",
        "serving_note": "Serve cold.",
    }
    llm_response = make_response(
        payload={"status": "ready", "recipe": recipe, "leftovers": []}
    )
    scan_id = str(ObjectId())

    with patch("app.requests.post", return_value=llm_response) as post:
        response = submit_recipe(client, scan_id)

    assert response.status_code == 200
    assert b"Apple salad" in response.data
    assert b"Cut the apple." in response.data
    assert post.call_args.kwargs["json"] == {
        "scan_id": scan_id,
        "ingredients": ["apple", "cheese"],
        "mode": "good",
    }

    history_response = client.get("/history")
    assert history_response.status_code == 200
    assert b"Apple salad" in history_response.data
    
    assert db.recipes.count_documents({}) == 1


def test_recipe_handles_llm_connection_error(client):
    """Handle an unavailable LLM service."""
    with patch(
        "app.requests.post",
        side_effect=requests.Timeout,
    ):
        response = submit_recipe(client, str(ObjectId()))

    assert response.status_code == 502
    assert b"Could not reach recipe generation." in response.data


@pytest.mark.parametrize(
    ("service_response", "expected_status", "message"),
    [
        (make_response(404), 404, b"scan could not be found"),
        (make_response(503), 502, b"Recipe generation failed."),
    ],
)
def test_recipe_handles_llm_status(client, service_response, expected_status, message):
    """Show an error when the LLM service returns an error status."""
    with patch("app.requests.post", return_value=service_response):
        response = submit_recipe(client, str(ObjectId()))

    assert response.status_code == expected_status
    assert message in response.data


def test_recipe_handles_unreadable_llm_response(client):
    """Handle invalid JSON from the LLM service."""
    llm_response = make_response()
    llm_response.json.side_effect = ValueError

    with patch("app.requests.post", return_value=llm_response):
        response = submit_recipe(client, str(ObjectId()))

    assert response.status_code == 502
    assert b"unreadable response" in response.data


@pytest.mark.parametrize(
    "payload",
    [
        [],
        {"status": "not_ready"},
        {"status": "ready", "recipe": []},
    ],
)
def test_recipe_rejects_invalid_llm_result(client, payload):
    """Reject malformed LLM results."""
    llm_response = make_response(payload=payload)

    with patch("app.requests.post", return_value=llm_response):
        response = submit_recipe(client, str(ObjectId()))

    assert response.status_code == 502
    assert b"invalid" in response.data


def test_recipe_handles_no_ingredients(client):
    """Show feedback when the scan has no ingredients."""
    llm_response = make_response(payload={"status": "no_ingredients"})

    with patch("app.requests.post", return_value=llm_response):
        response = submit_recipe(client, str(ObjectId()))

    assert response.status_code == 200
    assert b"No ingredients were available" in response.data


def test_history_page_shows_saved_recipe(client, db):
    """Show saved recipes from Mongo."""
    db.recipes.insert_one(
        {
            "recipe": {"title": "Apple salad"},
            "scan_id": str(ObjectId()),
        }
    )

    response = client.get("/history")

    assert response.status_code == 200
    assert b"Apple salad" in response.data


def test_create_app_uses_default_database(monkeypatch):
    """Create a Mongo client when no database is passed in."""
    mongo_client = Mock()
    mongo_client.fridge = Mock()
    mongo_constructor = Mock(return_value=mongo_client)
    monkeypatch.setattr("app.MongoClient", mongo_constructor)
    monkeypatch.setenv("MONGO_URI", "mongodb://example.test:27017")

    create_app()

    mongo_constructor.assert_called_once_with("mongodb://example.test:27017")
