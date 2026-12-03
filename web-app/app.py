"""Web app for fridge recipe generation."""

import os

import requests
from bson import ObjectId
from flask import (
    Flask,
    Response,
    abort,
    current_app,
    redirect,
    render_template,
    request,
    url_for,
)
from pymongo import MongoClient
from pymongo.errors import PyMongoError
from flask_login import login_required, current_user
from flask_wtf.csrf import CSRFProtect
from auth import auth, login_manager

csrf = CSRFProtect()


def current_owner_id():
    """Return the logged-in user's MongoDB ID."""
    return ObjectId(current_user.get_id())


@login_required
def home():
    """Show the photo upload page."""
    return render_template("upload.html")


def detect_scan(image):
    """Send a photo to ML and validate the returned scan."""
    if image is None or not image.filename:
        return None, "Choose a fridge photo.", 400

    ml_url = current_app.config["ML_CLIENT_URL"]
    upload = (image.filename, image.stream, image.mimetype)

    try:
        response = requests.post(
            f"{ml_url}/detect",
            files={"image": upload},
            timeout=30,
        )
    except requests.RequestException:
        return None, "Could not reach ingredient detection. Try again.", 502

    if not response.ok:
        messages = {
            400: ("Choose a file that contains a valid photo.", 400),
            413: ("That photo is too large. Choose a smaller one.", 413),
        }
        message, status = messages.get(
            response.status_code,
            ("Ingredient detection is unavailable. Try again.", 502),
        )
        return None, message, status

    try:
        scan = response.json()
    except ValueError:
        message = "Ingredient detection returned an unreadable response."
        return None, message, 502

    if (
        not isinstance(scan, dict)
        or not ObjectId.is_valid(scan.get("scan_id"))
        or not isinstance(scan.get("detections"), list)
    ):
        return None, "Ingredient detection returned an invalid scan.", 502

    return scan, None, 200


def combine_ingredients(detections):
    """Counts repeated detections into one entry per ingredient."""
    counts = {}
    for detection in detections:
        name = detection["name"]
        counts[name] = counts.get(name, 0) + detection.get("quantity", 1)
    return [{"name": name, "quantity": quantity} for name, quantity in counts.items()]


def read_ingredients(form):
    """Read the submitted names and quantities into one entry per ingredient."""
    quantities = form.getlist("quantities")
    rows = []
    position = 0
    for value in form.getlist("ingredients"):
        name = value.strip()
        if name:
            try:
                quantity = int(quantities[position])
            except (IndexError, ValueError):
                quantity = 1
            quantity = max(quantity, 1)
            rows.append({"name": name, "quantity": quantity})
        position += 1
    return combine_ingredients(rows)


@login_required
def upload_scan():
    """Scan the photo and let the user review the detected ingredients."""
    scan, error, status = detect_scan(request.files.get("image"))

    if error:
        return render_template("upload.html", error=error), status

    try:
        owner_id = current_owner_id()
        update = current_app.config["DB"].scans.update_one(
            {
                "_id": ObjectId(scan["scan_id"]),
                "$or": [
                    {"user_id": {"$exists": False}},
                    {"user_id": owner_id},
                ],
            },
            {"$set": {"user_id": owner_id}},
        )
    except PyMongoError:
        current_app.logger.exception("Could not assign scan to user")
        return (
            render_template(
                "upload.html",
                error="Could not save your scan. Try again.",
            ),
            503,
        )

    if update.matched_count == 0:
        return (
            render_template(
                "upload.html",
                error="Could not save your scan. Upload the photo again.",
            ),
            503,
        )

    return render_template(
        "scan.html",
        scan_id=scan["scan_id"],
        detections=combine_ingredients(scan["detections"]),
    )


def save_confirmed_ingredients(scan_id, ingredients):
    """Save the final ingredient list on the existing scan."""
    scans = current_app.config["DB"].scans

    try:
        update = scans.update_one(
            {"_id": ObjectId(scan_id), "user_id": current_owner_id()},
            {
                "$set": {
                    "confirmed_ingredients": [
                        ingredient["name"] for ingredient in ingredients
                    ],
                    "ingredient_counts": ingredients,
                }
            },
        )
    except PyMongoError:
        current_app.logger.exception("Could not save confirmed ingredients")
        return "Could not save your ingredient edits. Try again.", 503

    if update.matched_count == 0:
        return "That scan could not be found. Upload the photo again.", 404

    return None, 200


def recipe_response(response):
    """Validate the recipe service reply."""
    if not response.ok:
        if response.status_code == 404:
            message = "That scan could not be found. Upload the photo again."
            return None, message, 404

        return None, "Recipe generation failed. Please try again.", 502

    try:
        result = response.json()
    except ValueError:
        message = "Recipe generation returned an unreadable response."
        return None, message, 502

    if isinstance(result, dict) and result.get("status") == "no_ingredients":
        return None, "No ingredients were available for this scan.", 200

    if (
        isinstance(result, dict)
        and result.get("status") == "ready"
        and isinstance(result.get("recipe"), dict)
    ):
        return result, None, 200

    message = (
        "Recipe generation returned an invalid recipe."
        if isinstance(result, dict)
        else "Recipe generation returned an invalid response."
    )
    return None, message, 502


def request_recipe(scan_id):
    """Ask for a recipe"""
    llm_url = current_app.config["LLM_CLIENT_URL"]
    try:
        response = requests.post(
            f"{llm_url}/recipes",
            json={"scan_id": scan_id},
            timeout=130,
        )
    except requests.RequestException:
        message = "Could not reach recipe generation. Try again."
        return None, message, 502

    return recipe_response(response)

  
@login_required
def generate_recipe(scan_id):
    """Save the confirmed ingredients and request a dubious recipe."""
    if not ObjectId.is_valid(scan_id):
        message = "The scan could not be found. Upload the photo again."
        return render_template("upload.html", error=message), 400

    ingredients = read_ingredients(request.form)
    review = {
        "scan_id": scan_id,
        "detections": ingredients,
    }

    if request.form.get("action") == "add":
        ingredients.append({"name": ""})
        return render_template("scan.html", **review)

    if not ingredients:
        message = "Keep at least one ingredient."
        return render_template("scan.html", error=message, **review), 400

    error, status = save_confirmed_ingredients(scan_id, ingredients)
    if error:
        template = "upload.html" if status == 404 else "scan.html"
        return render_template(template, error=error, **review), status

    result, error, status = request_recipe(scan_id)
    if error:
        template = "upload.html" if status == 404 else "scan.html"
        return render_template(template, error=error, **review), status

    return render_template("recipe.html", result=result)


@login_required
def history():
    """Show saved recipes."""
    recipes = list(
        current_app.config["DB"]
        .recipes.find({"user_id": current_owner_id()}, {"recipe": 1, "scan_id": 1})
        .sort("_id", -1)
    )
    for entry in recipes:
        entry["detail_url"] = url_for("recipe_detail", recipe_id=entry["_id"])
    return render_template("history.html", recipes=recipes)


@login_required
def scan_image(scan_id):
    """Serve the fridge photo saved with a scan."""
    if not ObjectId.is_valid(scan_id):
        abort(404)
    scan = current_app.config["DB"].scans.find_one(
        {"_id": ObjectId(scan_id), "user_id": current_owner_id()}
    )
    if scan is None or not scan.get("image"):
        abort(404)
    return Response(scan["image"], mimetype="image/jpeg")


@login_required
def recipe_detail(recipe_id, error=None):
    """Show one saved recipe with fridge photo and buttons."""
    if not ObjectId.is_valid(recipe_id):
        abort(404)
    db = current_app.config["DB"]
    entry = db.recipes.find_one(
        {"_id": ObjectId(recipe_id), "user_id": current_owner_id()}
    )

    if entry is None:
        abort(404)

    scan = db.scans.find_one(
        {
            "_id": entry.get("scan_id"),
            "user_id": current_owner_id(),
        },
        {"image": 0},
    )

    return render_template(
        "recipe.html",
        result=entry,
        scan=scan,
        delete_url=url_for("delete_recipe", recipe_id=recipe_id),
        retry_url=url_for("retry_recipe", recipe_id=recipe_id),
        error=error,
    )


@login_required
def retry_recipe(recipe_id):
    """Ask for a new recipe from the same scan."""
    if not ObjectId.is_valid(recipe_id):
        abort(404)
    entry = current_app.config["DB"].recipes.find_one(
        {"_id": ObjectId(recipe_id), "user_id": current_owner_id()}
    )
    if entry is None:
        abort(404)

    llm_url = current_app.config["LLM_CLIENT_URL"]
    try:
        response = requests.post(
            f"{llm_url}/recipes",
            json={"scan_id": str(entry.get("scan_id"))},
            timeout=130,
        )
    except requests.RequestException:
        message = "Could not reach recipe generation. Try again."
        return recipe_detail(recipe_id, message), 502

    _, error, status = recipe_response(response)
    if error:
        return recipe_detail(recipe_id, error), status

    newest = current_app.config["DB"].recipes.find_one(
        {
            "scan_id": entry.get("scan_id"),
            "user_id": current_owner_id(),
        },
        sort=[("_id", -1)],
    )
    return redirect(url_for("recipe_detail", recipe_id=newest["_id"]))


@login_required
def delete_recipe(recipe_id):
    """Delete one saved recipe and go back to history."""
    if not ObjectId.is_valid(recipe_id):
        abort(404)
    current_app.config["DB"].recipes.delete_one(
        {"_id": ObjectId(recipe_id), "user_id": current_owner_id()}
    )
    return redirect(url_for("history"))


@login_required
def stats():
    """Show totals and the most common ingredients"""
    db = current_app.config["DB"]
    top_ingredients = list(
        db.scans.aggregate(
            [
                {"$match": {"user_id": current_owner_id()}},
                {"$unwind": "$confirmed_ingredients"},
                {"$group": {"_id": "$confirmed_ingredients", "count": {"$sum": 1}}},
                {"$sort": {"count": -1, "_id": 1}},
                {"$limit": 10},
            ]
        )
    )
    return render_template(
        "stats.html",
        scan_count=db.scans.count_documents({"user_id": current_owner_id()}),
        recipe_count=db.recipes.count_documents({"user_id": current_owner_id()}),
        top_ingredients=top_ingredients,
    )


def create_app(db=None, ml_client_url=None, llm_client_url=None, secret_key=None):
    """Create and configure the Flask app."""
    app = Flask(__name__)

    if db is None:
        mongo_uri = os.environ.get("MONGO_URI", "mongodb://127.0.0.1:27017")
        db = MongoClient(mongo_uri).fridge

    app.config["SECRET_KEY"] = secret_key or os.environ.get("SECRET_KEY")
    if not app.config["SECRET_KEY"]:
        raise RuntimeError("Set SECRET_KEY before starting the web app.")

    app.config["DB"] = db
    db.users.create_index("username", unique=True)

    login_manager.init_app(app)
    csrf.init_app(app)
    app.register_blueprint(auth)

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
    app.add_url_rule("/stats", endpoint="stats", view_func=stats)
    app.add_url_rule(
        "/recipes/<recipe_id>", endpoint="recipe_detail", view_func=recipe_detail
    )
    app.add_url_rule(
        "/recipes/<recipe_id>/delete",
        endpoint="delete_recipe",
        view_func=delete_recipe,
        methods=["POST"],
    )
    app.add_url_rule(
        "/recipes/<recipe_id>/retry",
        endpoint="retry_recipe",
        view_func=retry_recipe,
        methods=["POST"],
    )
    app.add_url_rule(
        "/scans/<scan_id>/image", endpoint="scan_image", view_func=scan_image
    )
    return app
