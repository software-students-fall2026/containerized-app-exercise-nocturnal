"""generate and store recipes for completed scans"""

import os

from bson import ObjectId
from flask import Flask, request
from pymongo import MongoClient
from pymongo.errors import PyMongoError
from werkzeug.exceptions import BadRequest, HTTPException, InternalServerError, NotFound

from model import RecipeError, generate_recipe, ingredient_names


def read_scan_id(body):
    if not isinstance(body, dict) or not ObjectId.is_valid(body.get("scan_id")):
        raise BadRequest("invalid scan id")

    return ObjectId(body["scan_id"])


def load_ingredients(scans, scan_id):
    # skip the stored photo
    scan = scans.find_one(
        {"_id": scan_id}, {"detections": 1, "confirmed_ingredients": 1, "user_id": 1}
    )
    if scan is None or scan.get("user_id") is None:
        raise NotFound("scan not found")

    # reviewed ingredient list
    confirmed = scan.get("confirmed_ingredients")
    if confirmed is not None:
        if not isinstance(confirmed, list) or not all(
            isinstance(name, str) for name in confirmed
        ):
            raise InternalServerError("invalid confirmed ingredients")
        return list(dict.fromkeys(confirmed))
    try:
        if "confirmed_ingredients" in scan:
            names = list(dict.fromkeys(scan["confirmed_ingredients"]))
        else:
            names = ingredient_names(scan["detections"])
        return names, scan["user_id"]
    except (KeyError, TypeError) as error:
        raise InternalServerError("invalid saved detections") from error


def create_app(db=None, generate=generate_recipe):
    app = Flask(__name__)
    if db is None:
        uri = os.getenv("MONGO_URI", "mongodb://mongodb:27017")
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
        scan_id = read_scan_id(request.get_json(silent=True))
        names, user_id = load_ingredients(db.scans, scan_id)
        if not names:
            return {"status": "no_ingredients"}

        recipe = generate(names)
        db.recipes.insert_one(
            {
                "scan_id": scan_id,
                "user_id": user_id,
                "recipe": recipe,
            }
        )

        leftovers = [name for name in names if name not in recipe["ingredients_used"]]
        return {
            "status": "ready",
            "scan_id": str(scan_id),
            "recipe": recipe,
            "leftovers": leftovers,
        }

    return app
