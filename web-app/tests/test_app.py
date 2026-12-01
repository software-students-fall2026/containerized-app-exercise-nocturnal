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


def make_scan_response():
    """Make a successful response from the ML service."""
    return make_response(
        payload={
            "scan_id": str(ObjectId()),
            "detections": [{"name": "apple", "confidence": 0.9}],
        }
    )


def submit_photo(client):
    """Submit a sample fridge photo."""
    return client.post(
        "/scans",
        data={"image": (BytesIO(b"photo"), "fridge.jpg")},
        content_type="multipart/form-data",
    )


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


def test_upload_generates_recipe_without_saving_it(client, db):
    """Send the scan ID to the LLM and display its recipe."""
    ml_response = make_scan_response()
    scan_id = ml_response.json.return_value["scan_id"]
    llm_response = make_response(
        payload={
            "status": "ready",
            "recipe": {"title": "Apple salad"},
            "leftovers": [],
        }
    )

    with patch(
        "app.requests.post",
        side_effect=[ml_response, llm_response],
    ) as post:
        response = submit_photo(client)

    assert response.status_code == 200
    assert b"Apple salad" in response.data
    assert post.call_count == 2
    assert post.call_args_list[1].kwargs["json"] == {"scan_id": scan_id}
    assert db.recipes.count_documents({}) == 0


@pytest.mark.parametrize(
    ("status", "expected_status", "message"),
    [
        (400, 400, b"Choose a file that contains a valid photo."),
        (413, 413, b"That photo is too large. Choose a smaller one."),
        (503, 502, b"Ingredient detection is unavailable. Try again."),
    ],
)
def test_upload_handles_ml_status(client, status, expected_status, message):
    """Show an error when the ML service returns an error status."""
    with patch("app.requests.post", return_value=make_response(status)):
        response = submit_photo(client)

    assert response.status_code == expected_status
    assert message in response.data


def test_upload_handles_ml_connection_error(client):
    """Handle an unavailable ML service."""
    with patch("app.requests.post", side_effect=requests.Timeout):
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
    """Reject malformed data from the ML service."""
    with patch("app.requests.post", return_value=make_response(payload=payload)):
        response = submit_photo(client)

    assert response.status_code == 502
    assert b"invalid scan" in response.data


def test_upload_handles_llm_connection_error(client):
    """Handle an unavailable LLM service after a successful scan."""
    with patch(
        "app.requests.post",
        side_effect=[make_scan_response(), requests.Timeout],
    ):
        response = submit_photo(client)

    assert response.status_code == 502
    assert b"Could not reach recipe generation." in response.data


@pytest.mark.parametrize(
    ("status", "expected_status", "message"),
    [
        (404, 404, b"That scan could not be found."),
        (503, 502, b"Recipe generation failed."),
    ],
)
def test_upload_handles_llm_status(client, status, expected_status, message):
    """Show an error when the LLM service returns an error status."""
    with patch(
        "app.requests.post",
        side_effect=[
            make_scan_response(),
            make_response(status),
        ],
    ):
        response = submit_photo(client)

    assert response.status_code == expected_status
    assert message in response.data


def test_upload_handles_unreadable_llm_response(client):
    """Handle invalid JSON from the LLM service."""
    llm_response = make_response()
    llm_response.json.side_effect = ValueError

    with patch(
        "app.requests.post",
        side_effect=[make_scan_response(), llm_response],
    ):
        response = submit_photo(client)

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
def test_upload_handles_invalid_llm_result(client, payload):
    """Reject malformed recipe data from the LLM service."""
    with patch(
        "app.requests.post",
        side_effect=[
            make_scan_response(),
            make_response(payload=payload),
        ],
    ):
        response = submit_photo(client)

    assert response.status_code == 502
    assert b"invalid" in response.data


def test_upload_handles_no_ingredients(client):
    """Show feedback when the LLM finds no ingredients."""
    llm_response = make_response(payload={"status": "no_ingredients"})

    with patch(
        "app.requests.post",
        side_effect=[make_scan_response(), llm_response],
    ):
        response = submit_photo(client)

    assert response.status_code == 200
    assert b"No ingredients were available" in response.data


def test_history_page_shows_saved_recipe(client, db):
    """Show recipes already present in Mongo."""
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
