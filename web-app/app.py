"""Web app for fridge recipe generation."""

import secrets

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
from pymongo import MongoClient, ReturnDocument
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

    ml_url = current_app.config["ml_client_url"]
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
            400: ("Choose a file that contains a valid photo. Use JPEG or PNG.", 400),
            413: ("That photo is too large. Choose a smaller one.", 413),
            415: ("Please choose a JPEG or PNG photo.", 415),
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
    for index, value in enumerate(form.getlist("ingredients")):
        name = value.strip()
        if name:
            quantity = quantities[index] if index < len(quantities) else "1"
            rows.append({"name": name, "quantity": quantity})
    return rows


def counted_ingredients(rows):
    """validate positive whole quantities before saving"""
    counted = []
    for row in rows:
        quantity = int(row["quantity"])
        if quantity < 1:
            raise ValueError
        counted.append({"name": row["name"], "quantity": quantity})
    ingredients = combine_ingredients(counted)
    if any(item["quantity"] > 2**63 - 1 for item in ingredients):
        raise ValueError
    return ingredients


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

    return redirect(url_for("review_scan", scan_id=scan["scan_id"]), code=303)


@login_required
def review_scan(scan_id):
    """reopen an ingredient review"""
    if not ObjectId.is_valid(scan_id):
        abort(404)
    scan = current_app.config["DB"].scans.find_one(
        {"_id": ObjectId(scan_id), "user_id": current_owner_id()},
        {"ingredient_counts": 1, "confirmed_ingredients": 1, "detections": 1},
    )
    if scan is None:
        abort(404)

    rows = scan.get("ingredient_counts")
    if rows is None:
        if "confirmed_ingredients" in scan:
            rows = [
                {"name": name, "quantity": 1} for name in scan["confirmed_ingredients"]
            ]
        else:
            rows = combine_ingredients(scan["detections"])
    return render_template("scan.html", scan_id=scan_id, detections=rows)


def save_confirmed_ingredients(scan_id, ingredients):
    """Save the final ingredient list on the existing scan."""
    scans = current_app.config["DB"].scans

    try:
        update = scans.update_one(
            {"_id": ObjectId(scan_id), "user_id": current_owner_id()},
            {
                "$set": {"ingredient_counts": ingredients},
                "$unset": {"confirmed_ingredients": ""},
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
        and ObjectId.is_valid(result.get("recipe_id"))
    ):
        return result["recipe_id"], None, 200

    message = (
        "Recipe generation returned an invalid recipe."
        if isinstance(result, dict)
        else "Recipe generation returned an invalid response."
    )
    return None, message, 502


def request_recipe(scan_id, ingredients):
    """Ask for a recipe"""
    llm_url = current_app.config["llm_client_url"]
    try:
        response = requests.post(
            f"{llm_url}/recipes",
            json={"scan_id": scan_id, "ingredients": ingredients},
            timeout=130,
        )
    except requests.RequestException:
        message = "Could not reach recipe generation. The chef may still be starting. Try again shortly."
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

    if any(len(row["name"]) > 80 for row in ingredients):
        return (
            render_template(
                "scan.html", error="Keep ingredient names to 80 characters.", **review
            ),
            400,
        )

    try:
        counted = counted_ingredients(ingredients)
    except ValueError:
        message = "Enter a positive whole quantity for each ingredient."
        return render_template("scan.html", error=message, **review), 400

    error, status = save_confirmed_ingredients(scan_id, counted)
    if not error:
        recipe_id, error, status = request_recipe(scan_id, counted)
        if recipe_id:
            return redirect(url_for("recipe_detail", recipe_id=recipe_id), code=303)

    template = "upload.html" if status == 404 else "scan.html"
    return render_template(template, error=error, **review), status


@login_required
def history():
    """Show saved recipes."""
    recipes = (
        current_app.config["DB"]
        .recipes.find(
            {"user_id": current_owner_id()},
            {"recipe.title": 1, "recipe.description": 1},
        )
        .sort("_id", -1)
    )
    return render_template("history.html", recipes=list(recipes))


def photo_type(data):
    """identify older photos from their bytes"""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    return "application/octet-stream"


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
    mime = photo_type(scan["image"])
    response = Response(scan["image"], mimetype=mime)
    response.headers["X-Content-Type-Options"] = "nosniff"
    if mime == "application/octet-stream":
        response.headers["Content-Disposition"] = "attachment"
    return response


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

    if scan and "image_type" not in scan:
        # older scans stored bytes only
        original = db.scans.find_one(
            {"_id": scan["_id"], "user_id": current_owner_id()}, {"image": 1}
        )
        data = (original or {}).get("image", b"")
        scan["image_type"] = photo_type(data) if data else None

    return render_template(
        "recipe.html",
        result=entry,
        quantities={
            row["name"]: row["quantity"] for row in entry.get("ingredients", [])
        },
        scan=scan,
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

    ingredients = entry.get("ingredients")
    if ingredients is None:
        # older cards lack counts
        names = entry["recipe"].get("ingredients_used", []) + entry.get("leftovers", [])
        ingredients = [{"name": name, "quantity": 1} for name in dict.fromkeys(names)]
    if not ingredients:
        message = "This recipe has no saved ingredients. Start a new scan."
        return recipe_detail(recipe_id, message), 422

    new_id, error, status = request_recipe(str(entry["scan_id"]), ingredients)
    if error:
        return recipe_detail(recipe_id, error), status

    return redirect(url_for("recipe_detail", recipe_id=new_id), code=303)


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
                {
                    "$project": {
                        "names": {
                            "$ifNull": [
                                "$ingredient_counts.name",
                                "$confirmed_ingredients",
                            ]
                        }
                    }
                },
                {"$unwind": "$names"},
                {"$group": {"_id": "$names", "count": {"$sum": 1}}},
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


def load_session_key(db):
    """Create one signing key for this database."""
    session = db.settings.find_one_and_update(
        {"_id": "session"},
        {"$setOnInsert": {"key": secrets.token_hex(32)}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return session["key"]


def create_app(db=None, ml_client_url=None, llm_client_url=None, secret_key=None):
    """Create and configure the Flask app."""
    app = Flask(__name__)

    if db is None:
        db = MongoClient("mongodb://db:27017").fridge

    app.secret_key = secret_key or load_session_key(db)

    app.config["DB"] = db
    db.users.create_index("username", unique=True)

    login_manager.init_app(app)
    csrf.init_app(app)
    app.register_blueprint(auth)

    app.config["ml_client_url"] = (ml_client_url or "http://ml-client:5000").rstrip("/")
    app.config["llm_client_url"] = (llm_client_url or "http://llm-client:5000").rstrip(
        "/"
    )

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
    app.add_url_rule(
        "/scans/<scan_id>/recipe", endpoint="review_scan", view_func=review_scan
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
