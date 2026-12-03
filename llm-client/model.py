"""generate a recipe from detected ingredients"""

import json
from collections import Counter
from http.client import HTTPException
from itertools import groupby
from pathlib import Path
from urllib.request import Request, urlopen

from jsonschema import ValidationError, validate

with Path(__file__).with_name("preparation.json").open(encoding="utf-8") as file:
    options = json.load(file)


class RecipeError(ValueError):
    """the model could not produce a valid card"""


def detected_counts(detections):
    """keep the highest-confidence occurrence first"""
    ranked = sorted(detections, key=lambda item: item["confidence"], reverse=True)
    return dict(Counter(item["name"] for item in ranked))


def prompt_counts(counts):
    """leave room for the chef prompt"""
    selected = {}
    for name, quantity in counts.items():
        candidate = {**selected, name: quantity}
        if (
            len(candidate) > options["max_foods"]
            or len(json.dumps(candidate)) > options["max_characters"]
        ):
            break
        selected = candidate
    return selected


def recipe_schema(names):
    step = {
        "type": "object",
        "properties": {
            "ingredient": {"enum": names},
            "method": {"enum": list(options["methods"])},
        },
        "required": ["ingredient", "method"],
        "additionalProperties": False,
    }
    fields = {
        "steps": {"type": "array", "items": step, "minItems": 1, "maxItems": 6},
        "title": {"type": "string", "minLength": 1, "maxLength": 70},
        "presentation_note": {"enum": options["plating"]},
        "serving_note": {
            "type": "string",
            "pattern": r'^[A-Z][^"\\\r\n.!?]{3,95}[.!?]$',
        },
    }
    return {
        "type": "object",
        "properties": fields,
        "required": list(fields),
        "additionalProperties": False,
    }


def request_recipe(names, schema):
    """send one non-streaming request to ollama"""
    payload = {
        "model": "dubious-chef",
        "prompt": json.dumps(names),
        "format": schema,
        "stream": False,
    }
    message = Request(
        "http://localhost:11434/api/generate",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(message, timeout=120) as response:
        return json.load(response)


def finish_card(recipe):
    """use the foods from the steps"""
    used = {}
    directions = []
    for method, steps in groupby(recipe["steps"], key=lambda step: step["method"]):
        foods = []
        for step in steps:
            name = step["ingredient"]
            food, _, package = name.rpartition(" ")
            used[name] = food if food and package in options["packaging"] else name
            if used[name] not in foods:
                foods.append(used[name])
        directions.append(options["methods"][method].format(food=" and ".join(foods)))

    recipe["ingredients_used"] = list(used)
    recipe["steps"] = directions
    recipe["description"] = "On the menu today: " + ", ".join(used.values()) + "."
    return recipe


def generate_recipe(counts):
    selected = prompt_counts(counts)
    if not selected:
        raise RecipeError("no ingredients fit the prompt")

    schema = recipe_schema(list(selected))
    try:
        result = request_recipe(selected, schema)
        if not isinstance(result, dict) or result.get("done_reason") != "stop":
            raise ValueError("incomplete generation")

        recipe = json.loads(result["response"])
        validate(recipe, schema)
        if any(
            isinstance(value, str) and not value.strip() for value in recipe.values()
        ):
            raise ValueError("empty recipe field")
    except (
        OSError,
        HTTPException,
        ValueError,
        TypeError,
        KeyError,
        ValidationError,
    ) as error:
        raise RecipeError("could not generate recipe") from error

    return finish_card(recipe)
