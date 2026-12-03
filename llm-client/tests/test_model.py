import json
from io import BytesIO
from unittest.mock import patch

import pytest

from model import RecipeError, generate_recipe, ingredient_names, prompt_names


def test_ranked_names():
    detections = [
        {"name": "lime", "confidence": 0.4},
        {"name": "apple", "confidence": 0.8},
        {"name": "lime", "confidence": 0.9},
    ]
    assert ingredient_names(detections) == ["lime", "apple"]


def test_prompt_limit():
    assert prompt_names(["apple", "x" * 2048, "lime"]) == ["apple"]


def test_oversized_name():
    with pytest.raises(ValueError, match="no ingredients"):
        generate_recipe(["x" * 2048])


def reply(card, reason="stop"):
    return BytesIO(
        json.dumps({"done_reason": reason, "response": json.dumps(card)}).encode()
    )


def test_complete_card(card, monkeypatch):
    monkeypatch.setenv("CHEF_MODEL", "test-model")

    with patch("model.urlopen", return_value=reply(card)):
        assert generate_recipe(["cucumber"]) == card


def test_truncated_card(card):
    with patch("model.urlopen", return_value=reply(card, "length")), pytest.raises(
        ValueError
    ):
        generate_recipe(["cucumber"])


@pytest.mark.parametrize(
    "change",
    [
        {"title": ""},
        {"extra": True},
        {"ingredients_used": ["lime"]},
        {"ingredients_used": ["cucumber", "cucumber"]},
        {"steps": []},
    ],
)
def test_invalid_card(card, change):
    with patch("model.urlopen", return_value=reply({**card, **change})), pytest.raises(
        RecipeError
    ):
        generate_recipe(["cucumber"])


@pytest.mark.parametrize("response", [b"[]", b"null", b"{", b'{"done_reason":"stop"}'])
def test_malformed_reply(response):
    with patch("model.urlopen", return_value=BytesIO(response)), pytest.raises(
        RecipeError
    ):
        generate_recipe(["apple"])


def test_model_timeout():
    with patch("model.urlopen", side_effect=TimeoutError), pytest.raises(RecipeError):
        generate_recipe(["apple"])
