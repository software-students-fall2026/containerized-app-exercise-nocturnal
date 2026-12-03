import json
import os
from urllib.request import Request, urlopen

from unittest.mock import Mock

import mongomock
import pytest
from pymongo import MongoClient
from bson import ObjectId

from server import create_app


@pytest.fixture
def card():
    return {
        "title": "Lunch",
        "description": "A cucumber in exile.",
        "ingredients_used": ["cucumber"],
        "steps": ["Slice the cucumber."],
        "presentation_note": "Arrange in a queue.",
        "serving_note": "Next, please.",
    }


@pytest.fixture
def db():
    return mongomock.MongoClient().fridge


@pytest.fixture
def chef(card):
    return Mock(return_value=card)


@pytest.fixture
def client(db, chef):
    return create_app(db, chef).test_client()


@pytest.fixture
def scan(db):
    detections = [
        {"name": "lime", "confidence": 0.8},
        {"name": "cucumber", "confidence": 0.9},
    ]
    scan_id = db.scans.insert_one(
        {
            "detections": detections,
            "user_id": ObjectId(),
        }
    ).inserted_id
    return {"scan_id": str(scan_id)}


@pytest.fixture(scope="module")
def live_db():
    with MongoClient(os.environ["MONGO_URI"]) as mongo:
        yield mongo.fridge


@pytest.fixture(scope="module")
def apple_scan_id(live_db):
    scan = {
        "detections": [
            {
                "name": "apple",
                "confidence": 0.9,
            }
        ],
        "user_id": ObjectId(),
    }
    scan_id = live_db.scans.insert_one(scan).inserted_id

    yield scan_id

    live_db.recipes.delete_many({"scan_id": scan_id})
    live_db.scans.delete_one({"_id": scan_id})


@pytest.fixture(scope="module")
def recipe_response(apple_scan_id):
    body = {"scan_id": str(apple_scan_id)}
    request = Request(
        os.environ["TEST_RECIPE_URL"],
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )

    with urlopen(request, timeout=150) as response:
        return json.load(response)
