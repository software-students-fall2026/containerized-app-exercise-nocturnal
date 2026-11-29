"""web app"""

import os
import requests
from bson import ObjectId
from flask import Flask, redirect, render_template, request, url_for
from pymongo import MongoClient


def create_app(db=None):
    """Set up the Flask app and  routes"""
    app = Flask(__name__)

    if db is None:
        mongo_uri = os.getenv("MONGO_URI", "mongodb://mongodb:27017")
        db = MongoClient(mongo_uri).fridge

    ml_url = os.getenv("ML_CLIENT_URL", "http://machine-learning-client:5001")
    llm_url = os.getenv("LLM_CLIENT_URL", "http://llm-client:5002")

    @app.get("/")
    def home():
        return render_template("upload.html")

    @app.post("/scans")
    def upload_scan():
        image = request.files.get("image")

        if image is None or image.filename == "":
            return (
                render_template(
                    "upload.html",
                    error="Choose an image to upload.",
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
                timeout=60,
            )
            response.raise_for_status()
            scan_id = response.json().get("scan_id")

        except (requests.RequestException, ValueError):
            return (
                render_template(
                    "upload.html",
                    error="The ingredient scan failed. Please try again.",
                ),
                502,
            )

        if not scan_id:
            return (
                render_template(
                    "upload.html",
                    error="The scan service did not return a scan ID.",
                ),
                502,
            )

        return redirect(url_for("show_scan", scan_id=scan_id))

    @app.get("/scans/<scan_id>")
    def show_scan(scan_id):
        if not ObjectId.is_valid(scan_id):
            return "Invalid scan ID", 400

        scan = db.scans.find_one(
            {"_id": ObjectId(scan_id)},
            {"image": 0},
        )

        if scan is None:
            return "Scan not found", 404

        return render_template(
            "scan.html",
            scan_id=scan_id,
            detections=scan.get("detections", []),
        )

    @app.post("/scans/<scan_id>/recipe")
    def generate_recipe(scan_id):
        if not ObjectId.is_valid(scan_id):
            return "Invalid scan ID", 400

        try:
            response = requests.post(
                f"{llm_url}/recipes",
                json={"scan_id": scan_id},
                timeout=130,
            )
            response.raise_for_status()
            result = response.json()

        except (requests.RequestException, ValueError):
            return (
                render_template(
                    "scan.html",
                    scan_id=scan_id,
                    detections=[],
                    error="Recipe generation failed. Please try again.",
                ),
                502,
            )

        if result.get("status") == "no_ingredients":
            return render_template(
                "scan.html",
                scan_id=scan_id,
                detections=[],
                error="No ingredients were detected for this scan.",
            )

        return render_template("recipe.html", result=result)

    @app.get("/history")
    def history():
        recipes = list(
            db.recipes.find(
                {},
                {"recipe": 1, "scan_id": 1},
            ).sort("_id", -1)
        )
        return render_template("history.html", recipes=recipes)

    @app.get("/profile")
    def profile():
        return render_template("profile.html")

    return app
