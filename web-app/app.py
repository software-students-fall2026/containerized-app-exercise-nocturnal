"""Web app for fridge recipe generation."""

import os

import requests
from bson import ObjectId
from flask import Flask, current_app, render_template, request
from pymongo import MongoClient
from pymongo.errors import PyMongoError


def home():
    """Show the photo upload page."""
    return render_template("upload.html")


def upload_scan():
    """Send a fridge photo to the ingredient detection service."""
    image = request.files.get("image")
    ml_url = current_app.config["ML_CLIENT_URL"]

    if image is None or not image.filename:
        message = "Choose a fridge photo."
        return render_template("upload.html", error=message), 400

    upload = (image.filename, image.stream, image.mimetype)
    try:
        response = requests.post(
            f"{ml_url}/detect",
            files={"image": upload},
            timeout=30,
        )
    except requests.RequestException:
        message = "Could not reach ingredient detection. Try again."
        return render_template("upload.html", error=message), 502

    if not response.ok:
        messages = {
            400: ("Choose a file that contains a valid photo.", 400),
            413: ("That photo is too large. Choose a smaller one.", 413),
        }
        message, status = messages.get(
            response.status_code,
            ("Ingredient detection is unavailable. Try again.", 502),
        )
        return render_template("upload.html", error=message), status

    try:
        scan = response.json()
    except ValueError:
        message = "Ingredient detection returned an unreadable response."
        return render_template("upload.html", error=message), 502

    if (
        not isinstance(scan, dict)
        or not ObjectId.is_valid(scan.get("scan_id"))
        or not isinstance(scan.get("detections"), list)
    ):
        message = "Ingredient detection returned an invalid scan."
        return render_template("upload.html", error=message), 502

    return render_template(
        "scan.html",
        scan_id=scan["scan_id"],
        detections=scan["detections"],
    )


def save_confirmed_ingredients(scan_id, ingredients):
    """Save the user's ingredient list on the existing scan."""
    scans = current_app.config["DB"].scans

    try:
        update = scans.update_one(
            {"_id": ObjectId(scan_id)},
            {"$set": {"confirmed_ingredients": ingredients}},
        )
    except PyMongoError:
        current_app.logger.exception("Could not save confirmed ingredients")
        return "Could not save your ingredient edits. Try again.", 503

    if update.matched_count == 0:
        return "That scan could not be found. Upload the photo again.", 404

    return None, 200


def recipe_response(response):
    """Read the recipe service reply and determine what page to show."""
    if not response.ok:
        if response.status_code == 404:
            message = "That scan could not be found. Upload the photo again."
            return None, message, 404, "upload.html"

        message = "Recipe generation failed. Please try again."
        return None, message, 502, "scan.html"

    try:
        result = response.json()
    except ValueError:
        message = "Recipe generation returned an unreadable response."
        return None, message, 502, "scan.html"

    if isinstance(result, dict) and result.get("status") == "no_ingredients":
        message = "No ingredients were available for this scan."
        return None, message, 200, "scan.html"

    if (
        isinstance(result, dict)
        and result.get("status") == "ready"
        and isinstance(result.get("recipe"), dict)
    ):
        return result, None, 200, "recipe.html"

    message = (
        "Recipe generation returned an invalid recipe."
        if isinstance(result, dict)
        else "Recipe generation returned an invalid response."
    )
    return None, message, 502, "scan.html"


def generate_recipe(scan_id):
    """Save the confirmed ingredients and request a dubious recipe."""
    if not ObjectId.is_valid(scan_id):
        message = "The scan could not be found. Upload the photo again."
        return render_template("upload.html", error=message), 400

    ingredients = [
        value.strip()
        for value in request.form.getlist("ingredients")
        if value.strip()
    ]
    review = {
        "scan_id": scan_id,
        "detections": [{"name": name} for name in ingredients],
    }

    if not ingredients:
        message = "Keep at least one ingredient."
        return render_template("scan.html", error=message, **review), 400

    error, status = save_confirmed_ingredients(scan_id, ingredients)
    if error:
        template = "upload.html" if status == 404 else "scan.html"
        return render_template(template, error=error, **review), status

    llm_url = current_app.config["LLM_CLIENT_URL"]
    try:
        response = requests.post(
            f"{llm_url}/recipes",
            json={"scan_id": scan_id},
            timeout=130,
        )
    except requests.RequestException:
        message = "Could not reach recipe generation. Try again."
        return render_template("scan.html", error=message, **review), 502

    result, error, status, template = recipe_response(response)
    if error:
        return render_template(template, error=error, **review), status

    return render_template("recipe.html", result=result)


def history():
    """Show saved recipes."""
    recipes = list(
        current_app.config["DB"]
        .recipes.find({}, {"recipe": 1, "scan_id": 1})
        .sort("_id", -1)
    )
    return render_template("history.html", recipes=recipes)


def create_app(db=None, ml_client_url=None, llm_client_url=None):
    """Create and configure the Flask app."""
    app = Flask(__name__)

    if db is None:
        mongo_uri = os.environ.get("MONGO_URI", "mongodb://127.0.0.1:27017")
        db = MongoClient(mongo_uri).fridge

    app.config["DB"] = db
    app.config["ML_CLIENT_URL"] = (
        ml_client_url or os.environ.get("ML_CLIENT_URL", "http://127.0.0.1:5001")
    ).rstrip("/")
    app.config["LLM_CLIENT_URL"] = (
        llm_client_url or os.environ.get("LLM_CLIENT_URL", "http://127.0.0.1:5002")
    ).rstrip("/")

    app.add_url_rule("/", endpoint="home", view_func=home)
    app.add_url_rule(
        "/scans",
        endpoint="upload_scan",
        view_func=upload_scan,
        methods=["POST"],
    )
    app.add_url_rule(
        "/scans/<scan_id>/recipe",
        endpoint="generate_recipe",
        view_func=generate_recipe,
        methods=["POST"],
    )
    app.add_url_rule("/history", endpoint="history", view_func=history)

    return app