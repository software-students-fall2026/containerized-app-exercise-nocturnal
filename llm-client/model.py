"""generate a recipe from detected ingredients"""

import json
import os
from http.client import HTTPException
from urllib.request import Request, urlopen

from jsonschema import ValidationError, validate


class RecipeError(ValueError):
    """the model could not produce a valid card"""


def ingredient_names(detections):
    """keep the highest-confidence occurrence first"""
    ranked = sorted(detections, key=lambda item: item["confidence"], reverse=True)
    names = [item["name"] for item in ranked]
    return list(dict.fromkeys(names))


def prompt_names(names):
    """leave room for the chef prompt"""
    selected = []
    length = 2  # json brackets

    for name in names:
        separator = 2 if selected else 0
        length += separator + len(json.dumps(name))
        if length > 2048:  # ingredient text budget
            break
        selected.append(name)

    return selected


def recipe_schema(names):
    text = {"type": "string", "pattern": r"\S", "maxLength": 200}
    fields = dict.fromkeys(
        ("title", "description", "presentation_note", "serving_note"), text
    )
    fields["steps"] = {"type": "array", "items": text, "minItems": 1, "maxItems": 6}
    fields["ingredients_used"] = {
        "type": "array",
        "items": {"enum": names},
        "uniqueItems": True,
        "minItems": 1,
        "maxItems": min(8, len(names)),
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
        "model": os.environ["CHEF_MODEL"],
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


def generate_recipe(names):
    selected = prompt_names(names)
    if not selected:
        raise RecipeError("no ingredients fit the prompt")

    schema = recipe_schema(selected)
    try:
        result = request_recipe(selected, schema)
        if not isinstance(result, dict) or result.get("done_reason") != "stop":
            raise ValueError("incomplete generation")

        recipe = json.loads(result["response"])
        validate(recipe, schema)
    except (
        OSError,
        HTTPException,
        ValueError,
        TypeError,
        KeyError,
        ValidationError,
    ) as error:
        raise RecipeError("could not generate recipe") from error

    return recipe
