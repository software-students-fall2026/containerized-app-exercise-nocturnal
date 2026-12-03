import json
from io import BytesIO
from unittest.mock import patch

import pytest

from model import RecipeError, generate_recipe, detected_counts, options, prompt_counts


def test_ranked_names():
    detections = [
        {"name": "lime", "confidence": 0.4},
        {"name": "apple", "confidence": 0.8},
        {"name": "lime", "confidence": 0.9},
    ]
    counts = detected_counts(detections)
    assert list(counts) == ["lime", "apple"]
    assert counts["lime"] == 2


def test_prompt_limit():
    assert prompt_counts({"apple": 2, "x" * 2048: 1}) == {"apple": 2}


def test_oversized_name():
    with pytest.raises(ValueError, match="no ingredients"):
        generate_recipe({"x" * 2048: 1})


def reply(card, reason="stop"):
    return BytesIO(
        json.dumps({"done_reason": reason, "response": json.dumps(card)}).encode()
    )


@pytest.fixture
def plan():
    return {
        "title": "Lunch Under Protest",
        "steps": [{"method": "grate", "ingredient": "yogurt"}],
        "presentation_note": options["plating"][0],
        "serving_note": "You did ask for a side.",
    }


def test_complete_card(plan):
    plan["steps"].append({"method": "grate", "ingredient": "milk bottle"})
    with patch("model.urlopen", return_value=reply(plan)) as send:
        counts = {"yogurt": 3, "milk bottle": 1, "lime": 1}
        recipe = generate_recipe(counts)

    assert recipe["ingredients_used"] == ["yogurt", "milk bottle"]
    assert len(recipe["steps"]) == 1
    assert recipe["steps"][0].startswith("Grate the yogurt and milk")
    assert recipe["description"] == "On the menu today: yogurt, milk."

    payload = json.loads(send.call_args.args[0].data)
    assert json.loads(payload["prompt"]) == counts


def test_truncated_card(card):
    with patch("model.urlopen", return_value=reply(card, "length")), pytest.raises(
        ValueError
    ):
        generate_recipe({"cucumber": 1})


@pytest.mark.parametrize(
    "change",
    [
        {"title": ""},
        {"title": " "},
        {"extra": True},
        {"steps": [{"method": "grate", "ingredient": "lime"}]},
        {"steps": []},
        {"steps": ["Cucumber Salad."]},
    ],
)
def test_invalid_card(plan, change):
    with patch("model.urlopen", return_value=reply({**plan, **change})), pytest.raises(
        RecipeError
    ):
        generate_recipe({"yogurt": 1})


@pytest.mark.parametrize("response", [b"[]", b"null", b"{", b'{"done_reason":"stop"}'])
def test_malformed_reply(response):
    with patch("model.urlopen", return_value=BytesIO(response)), pytest.raises(
        RecipeError
    ):
        generate_recipe({"apple": 1})


def test_model_timeout():
    with patch("model.urlopen", side_effect=TimeoutError), pytest.raises(RecipeError):
        generate_recipe({"apple": 1})
