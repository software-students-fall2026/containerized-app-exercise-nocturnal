"""generate and store recipes for completed scans"""

from bson import ObjectId
from flask import Flask, request
from pymongo import MongoClient
from pymongo.errors import PyMongoError
from werkzeug.exceptions import BadRequest, HTTPException, InternalServerError, NotFound

from model import RecipeError, detected_counts, generate_recipe


def read_scan_id(body):
    if not isinstance(body, dict) or not ObjectId.is_valid(body.get("scan_id")):
        raise BadRequest("invalid scan id")

    return ObjectId(body["scan_id"])


def load_ingredients(scans, scan_id, body):
    # skip the stored photo
    scan = scans.find_one(
        {"_id": scan_id},
        {
            "detections": 1,
            "confirmed_ingredients": 1,
            "ingredient_counts": 1,
            "user_id": 1,
        },
    )
    if scan is None or scan.get("user_id") is None:
        raise NotFound("scan not found")

    rows = body.get("ingredients", scan.get("ingredient_counts"))
    if "ingredients" in body or rows is not None:
        try:
            if not isinstance(rows, list):
                raise ValueError
            counts = {}
            for row in rows:
                name, quantity = row["name"], row["quantity"]
                if not isinstance(name, str) or not name.strip():
                    raise ValueError("missing ingredient")
                if type(quantity) is not int or quantity < 1:
                    raise ValueError("invalid quantity")
                counts[name] = counts.get(name, 0) + quantity
                if counts[name] > 2**63 - 1:
                    raise ValueError
            return counts, scan["user_id"]
        except (KeyError, TypeError, ValueError) as error:
            if "ingredients" in body:
                raise BadRequest("invalid ingredients") from error
            raise InternalServerError("invalid confirmed ingredients") from error

    confirmed = scan.get("confirmed_ingredients")
    if confirmed is not None:
        if not isinstance(confirmed, list) or not all(
            isinstance(name, str) for name in confirmed
        ):
            raise InternalServerError("invalid confirmed ingredients")
        return dict.fromkeys(confirmed, 1), scan["user_id"]
    try:
        return detected_counts(scan["detections"]), scan["user_id"]
    except (KeyError, TypeError) as error:
        raise InternalServerError("invalid saved detections") from error


def create_app(db=None, generate=generate_recipe):
    app = Flask(__name__)
    if db is None:
        uri = "mongodb://db:27017"
        db = MongoClient(uri, serverSelectionTimeoutMS=5000).fridge

    @app.errorhandler(HTTPException)
    def request_error(error):
        return {"status": "error", "error": error.description}, error.code

    @app.errorhandler(PyMongoError)
    def database_error(_error):
        return {"status": "error", "error": "database unavailable"}, 503

    @app.errorhandler(RecipeError)
    def generation_error(_error):
        return {"status": "error", "error": "could not generate recipe"}, 502

    @app.post("/recipes")
    def create_recipe():
        body = request.get_json(silent=True)
        scan_id = read_scan_id(body)
        counts, user_id = load_ingredients(db.scans, scan_id, body)
        if not counts:
            return {"status": "no_ingredients"}

        recipe = generate(counts)
        leftovers = [name for name in counts if name not in recipe["ingredients_used"]]
        saved = db.recipes.insert_one(
            {
                "scan_id": scan_id,
                "user_id": user_id,
                "ingredients": [
                    {"name": name, "quantity": qty} for name, qty in counts.items()
                ],
                "recipe": recipe,
                "leftovers": leftovers,
            }
        )
        return {"status": "ready", "recipe_id": str(saved.inserted_id)}

    return app
