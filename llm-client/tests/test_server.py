from unittest.mock import patch

import pytest
from bson import ObjectId
from pymongo.errors import PyMongoError

from model import RecipeError
from server import create_app


def test_saved_recipe(client, db, scan, card):
    result = client.post("/recipes", json=scan)
    assert result.json["status"] == "ready"
    assert result.json["leftovers"] == ["lime"]

    saved = db.recipes.find_one({"scan_id": ObjectId(scan["scan_id"])})
    scan_document = db.scans.find_one({"_id": ObjectId(scan["scan_id"])})
    assert saved["user_id"] == scan_document["user_id"]
    assert saved["recipe"] == card


def test_empty_scan(client, db, chef, scan):
    db.scans.update_one({}, {"$set": {"detections": []}})
    assert client.post("/recipes", json=scan).json == {"status": "no_ingredients"}

    chef.assert_not_called()


@pytest.mark.parametrize("body", [[], {"scan_id": "bad"}, {}])
def test_invalid_request(client, body):
    assert client.post("/recipes", json=body).status_code == 400


def test_unknown_scan(client, scan):
    scan["scan_id"] = str(ObjectId())
    assert client.post("/recipes", json=scan).status_code == 404


def test_generation_failure(client, chef, db, scan):
    chef.side_effect = RecipeError("incomplete recipe")
    assert client.post("/recipes", json=scan).status_code == 502

    assert db.recipes.count_documents({}) == 0


def test_database_failure(client, db, scan):
    with patch.object(db.recipes, "insert_one", side_effect=PyMongoError):
        assert client.post("/recipes", json=scan).status_code == 503


def test_default_database():
    with patch("server.MongoClient") as mongo:
        create_app()
    mongo.assert_called_once()


def test_damaged_scan(client, db, scan):
    db.scans.update_one({}, {"$unset": {"detections": ""}})
    response = client.post("/recipes", json=scan)

    assert response.status_code == 500
    assert response.json["error"] == "invalid saved detections"


def test_confirmed_ingredients_are_used(client, db, chef, scan):
    """Generate the recipe from the user's confirmed ingredients."""
    scan_id = ObjectId(scan["scan_id"])
    confirmed = ["pear", "carrot"]
    db.scans.update_one(
        {"_id": scan_id},
        {"$set": {"confirmed_ingredients": confirmed}},
    )

    response = client.post("/recipes", json=scan)

    assert response.status_code == 200
    chef.assert_called_once_with(confirmed)


def test_load_ingredients_use_confirmed_ingredients(client, db, chef, scan):
    scan_id = ObjectId(scan["scan_id"])
    confirmed = ["apple", "banana", "apple"]
    db.scans.update_one(
        {"_id": scan_id}, {"$set": {"confirmed_ingredients": confirmed}}
    )
    response = client.post("/recipes", json=scan)

    assert response.json["status"] == "ready"
    chef.assert_called_once_with(["apple", "banana"])


def test_damaged_confirmed_ingredients(client, db, scan):
    scan_id = ObjectId(scan["scan_id"])
    db.scans.update_one({"_id": scan_id}, {"$set": {"confirmed_ingredients": "apple"}})
    response = client.post("/recipes", json=scan)

    assert response.status_code == 500
    assert response.json["error"] == "invalid confirmed ingredients"
