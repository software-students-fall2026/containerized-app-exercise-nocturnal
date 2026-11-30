"""Tests for the fridge recipe web app."""

from io import BytesIO
from unittest.mock import patch

import pytest
import requests

from app import create_app


def submit_photo():
    """Submit a sample upload through the Flask test client."""
    with create_app().test_client() as client:
        return client.post(
            "/scan",
            data={"image": (BytesIO(b"test photo"), "fridge.jpg")},
            content_type="multipart/form-data",
        )


class Tests:
    """Test the Flask page, photo upload, and recipe choice."""

    def test_home_page_loads(self):
        """Show the fridge photo upload form."""
        with create_app().test_client() as client:
            response = client.get("/")

        assert response.status_code == 200
        assert b'action="/scan"' in response.data
        assert b'name="image"' in response.data

    def test_unknown_page_with_invalid_route(self):
        """Return 404 for an unknown route."""
        with create_app().test_client() as client:
            response = client.get("/no-such-page")

        assert response.status_code == 404

    def test_scan_requires_photo(self):
        """Show an error when no photo is submitted."""
        with create_app().test_client() as client:
            response = client.post("/scan", data={})

        assert response.status_code == 400
        assert b"Choose a fridge photo." in response.data

    def test_scan_displays_detected_ingredients(self):
        """Display editable ingredients returned by the ML service."""
        with patch("app.requests.post") as mock_post:
            mock_post.return_value.status_code = 200
            mock_post.return_value.ok = True
            mock_post.return_value.json.return_value = {
                "scan_id": "test-scan",
                "detections": [{"name": "apple", "confidence": 0.95}],
            }

            response = submit_photo()

        assert response.status_code == 200
        assert b'name="ingredients"' in response.data
        assert b'value="apple"' in response.data

        mock_post.assert_called_once()
        forwarded_files = mock_post.call_args.kwargs["files"]
        assert forwarded_files["image"][0] == "fridge.jpg"

    @pytest.mark.parametrize(
        ("service_status", "expected_status", "message"),
        [
            (400, 400, b"Choose a file that contains a valid photo."),
            (413, 413, b"That photo is too large."),
            (503, 502, b"Ingredient detection is unavailable."),
        ],
    )
    def test_scan_displays_service_error(
        self, service_status, expected_status, message
    ):
        """Translate detection service errors into page feedback."""
        with patch("app.requests.post") as mock_post:
            mock_post.return_value.status_code = service_status
            mock_post.return_value.ok = False

            response = submit_photo()

        assert response.status_code == expected_status
        assert message in response.data

    def test_scan_handles_service_timeout(self):
        """Show an error when the detection service times out."""
        with patch("app.requests.post", side_effect=requests.Timeout):
            response = submit_photo()

        assert response.status_code == 502
        assert b"Could not reach ingredient detection." in response.data

    def test_scan_handles_unreadable_service_response(self):
        """Show an error when the service response is invalid JSON."""
        with patch("app.requests.post") as mock_post:
            mock_post.return_value.status_code = 200
            mock_post.return_value.ok = True
            mock_post.return_value.json.side_effect = (
                requests.exceptions.JSONDecodeError("Invalid JSON", "", 0)
            )

            response = submit_photo()

        assert response.status_code == 502
        assert b"Ingredient detection returned an unreadable response." in (
            response.data
        )

    def test_recipe_displays_mode_and_corrected_ingredients(self):
        """Keep edited ingredients and discard cleared entries."""
        with create_app().test_client() as client:
            response = client.post(
                "/recipe",
                data={
                    "mode": "terrible",
                    "ingredients": [" apple ", "", "pickle"],
                },
            )

        assert response.status_code == 200
        assert b"Make me regret it" in response.data
        assert b"Selected ingredients: apple, pickle" in response.data

    @pytest.mark.parametrize(
        ("data", "message"),
        [
            ({"ingredients": ["apple"]}, b"Choose a recipe mode."),
            (
                {"mode": "good", "ingredients": ["", " "]},
                b"Keep at least one ingredient.",
            ),
        ],
    )
    def test_recipe_rejects_incomplete_submission(self, data, message):
        """Require a recipe mode and at least one nonblank ingredient."""
        with create_app().test_client() as client:
            response = client.post("/recipe", data=data)

        assert response.status_code == 400
        assert message in response.data
