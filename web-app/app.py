"""Web app for fridge recipe generation."""

import os
import requests
from bson import ObjectId
from flask import Flask, current_app, render_template, request
from pymongo import MongoClient


def home():
    """Show the photo upload page."""
    return render_template("upload.html")


def upload_scan():
    """Send a fridge photo to the ingredient detection service."""
    image = request.files.get("image")
    ml_url = current_app.config["ML_CLIENT_URL"]

    if image is None or not image.filename:
        return (
            render_template(
                "upload.html",
                error="Choose a fridge photo.",
            ),
            400,
        )

    try:
        response = requests.post(
            f"{ml_url}/detect",
            files={
                "image": (
                    image.filename,
                    image.stream,
                    image.mimetype,
                )
            },
            timeout=30,
        )
    except requests.RequestException:
        return (
            render_template(
                "upload.html",
                error="Could not reach ingredient detection. Try again.",
            ),
            502,
        )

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
        return (
            render_template(
                "upload.html",
                error="Ingredient detection returned an unreadable response.",
            ),
            502,
        )

    if (
        not isinstance(scan, dict)
        or not ObjectId.is_valid(scan.get("scan_id"))
        or not isinstance(scan.get("detections"), list)
    ):
        return (
            render_template(
                "upload.html",
                error="Ingredient detection returned an invalid scan.",
            ),
            502,
        )

    return render_template(
        "scan.html",
        scan_id=scan["scan_id"],
        detections=scan["detections"],
    )


def recipe_form_error(mode, ingredients):
    """Return a message when recipe form data is invalid."""
    if mode not in {"good", "terrible"}:
        return "Choose a recipe mode."
    if not ingredients:
        return "Keep at least one ingredient."
    return None


def recipe_response(response):
    """Check the LLM response and return its result or error."""
    result = None
    error = None
    status = 200
    template = None

    if not response.ok:
        if response.status_code == 404:
            template = "upload.html"
            error = "That scan could not be found. Please upload the photo again."
            status = 404
        else:
            template = "scan.html"
            error = "Recipe generation failed. Please try again."
            status = 502
    else:
        try:
            result = response.json()
        except ValueError:
            error = "Recipe generation returned an unreadable response."
            status = 502

        if error is None:
            if not isinstance(result, dict):
                error = "Recipe generation returned an invalid response."
                status = 502
            elif result.get("status") == "no_ingredients":
                error = "No ingredients were available for this scan."
            elif result.get("status") != "ready" or not isinstance(
                result.get("recipe"), dict
            ):
                error = "Recipe generation returned an invalid recipe."
                status = 502

        if error:
            template = "scan.html"

    return result, error, status, template


def generate_recipe(scan_id):
    """Send corrected ingredients and the selected mode to the LLM."""
    if not ObjectId.is_valid(scan_id):
        return (
            render_template(
                "upload.html",
                error="The scan could not be found. Please upload the photo again.",
            ),
            400,
        )

    mode = request.form.get("mode")
    ingredients = [
        value.strip() for value in request.form.getlist("ingredients") if value.strip()
    ]
    detections = [{"name": name} for name in ingredients]

    mode = request.form.get("mode")
    ingredients = [
        value.strip() for value in request.form.getlist("ingredients") if value.strip()
    ]
    detections = [{"name": name} for name in ingredients]

    error = recipe_form_error(mode, ingredients)
    if error:
        return (
            render_template(
                "scan.html",
                scan_id=scan_id,
                detections=detections,
                error=error,
            ),
            400,
        )

    llm_url = current_app.config["LLM_CLIENT_URL"]
    try:
        response = requests.post(
            f"{llm_url}/recipes",
            json={
                "scan_id": scan_id,
                "ingredients": ingredients,
                "mode": mode,
            },
            timeout=130,
        )
    except requests.RequestException:
        return (
            render_template(
                "scan.html",
                scan_id=scan_id,
                detections=detections,
                error="Could not reach recipe generation. Try again.",
            ),
            502,
        )

    result, error, status, template = recipe_response(response)
    if error:
        return (
            render_template(
                template,
                scan_id=scan_id,
                detections=detections,
                error=error,
            ),
            status,
        )

    current_app.config["DB"].recipes.insert_one(
        {
            "recipe": result["recipe"],
            "scan_id": scan_id,
        }
    )

    return render_template("recipe.html", result=result)


def history():
    """Show saved recipes."""
    recipes = list(
        current_app.config["DB"]
        .recipes.find(
            {},
            {"recipe": 1, "scan_id": 1},
        )
        .sort("_id", -1)
    )
    return render_template("history.html", recipes=recipes)


def create_app(db=None, ml_client_url=None, llm_client_url=None):
    """Create and configure the Flask app."""
    app = Flask(__name__)

    if db is None:
        mongo_uri = os.environ.get(
            "MONGO_URI",
            "mongodb://127.0.0.1:27017",
        )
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
