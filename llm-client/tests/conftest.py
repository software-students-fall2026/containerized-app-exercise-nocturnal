from unittest.mock import Mock

import mongomock
import pytest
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
