"""check recipe generation against the running service"""

import os

import pytest

pytestmark = pytest.mark.skipif(
    not os.getenv("TEST_RECIPE_URL"), reason="requires a running recipe service"
)


def test_returns_apple_recipe(recipe_response):
    assert recipe_response["status"] == "ready"
    assert recipe_response["recipe"]["ingredients_used"] == ["apple"]


def test_saves_recipe_for_scan(live_db, apple_scan_id, recipe_response):
    saved = live_db.recipes.find_one({"scan_id": apple_scan_id})

    assert saved is not None
    assert saved["recipe"] == recipe_response["recipe"]
