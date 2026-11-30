"""Serve the fridge recipe web app."""

import os

import requests
from flask import Flask, render_template, request


def create_app():
    """Create and configure the Flask app."""
    app = Flask(__name__)
    app.config["ML_DETECT_URL"] = os.environ.get(
        "ML_DETECT_URL", "http://127.0.0.1:5001/detect"
    )

    @app.route("/")
    def show_home():
        """Render the fridge photo upload page."""
        return render_template("index.html")

    @app.post("/scan")
    def scan_fridge():
        """Forward a fridge photo to the ingredient detection service."""
        image = request.files.get("image")
        if image is None or not image.filename:
            message = "Choose a fridge photo."
            return render_template("index.html", error=message), 400

        upload = (image.filename, image.stream, image.mimetype)
        try:
            result = requests.post(
                app.config["ML_DETECT_URL"],
                files={"image": upload},
                timeout=30,
            )
        except requests.RequestException:
            message = "Could not reach ingredient detection. Try again."
            return render_template("index.html", error=message), 502

        if not result.ok:
            service_errors = {
                400: ("Choose a file that contains a valid photo.", 400),
                413: ("That photo is too large. Choose a smaller one.", 413),
            }
            message, status = service_errors.get(
                result.status_code,
                ("Ingredient detection is unavailable. Try again.", 502),
            )
            return render_template("index.html", error=message), status

        try:
            scan = result.json()
        except requests.exceptions.JSONDecodeError:
            message = "Ingredient detection returned an unreadable response."
            return render_template("index.html", error=message), 502

        return render_template("index.html", scan=scan)

    @app.post("/recipe")
    def choose_recipe():
        """Accept corrected ingredients and a recipe mode."""
        mode = request.form.get("mode")
        mode_labels = {
            "good": "Make me dinner",
            "terrible": "Make me regret it",
        }
        if mode not in mode_labels:
            message = "Choose a recipe mode."
            return render_template("index.html", error=message), 400

        ingredients = [
            value.strip()
            for value in request.form.getlist("ingredients")
            if value.strip()
        ]
        if not ingredients:
            message = "Keep at least one ingredient."
            return render_template("index.html", error=message), 400

        return render_template(
            "index.html",
            recipe_mode=mode_labels[mode],
            ingredients=ingredients,
        )

    return app
