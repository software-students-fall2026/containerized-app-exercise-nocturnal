"""Local registration and login for the web app."""

from bson import ObjectId
from flask import Blueprint, current_app, redirect, render_template, request, url_for
from flask_login import (
    LoginManager,
    UserMixin,
    login_required,
    login_user,
    logout_user,
)
from pymongo.errors import DuplicateKeyError
from werkzeug.security import check_password_hash, generate_password_hash

auth = Blueprint("auth", __name__)
login_manager = LoginManager()
login_manager.login_view = "auth.login"


class User(UserMixin):
    """Represent one account stored in MongoDB."""

    def __init__(self, account):
        self.id = str(account["_id"])
        self.username = account["username"]


@login_manager.user_loader
def load_user(user_id):
    """Load the logged-in account from the local database."""
    if not ObjectId.is_valid(user_id):
        return None

    account = current_app.config["DB"].users.find_one({"_id": ObjectId(user_id)})
    if account is None:
        return None

    return User(account)


@auth.route("/register", methods=["GET", "POST"])
def register():
    """Create a local account and log it in."""
    if request.method == "POST":
        username = request.form.get("username", "").strip().lower()
        password = request.form.get("password", "")

        if not username or len(username) > 40 or len(password) < 8:
            return (
                render_template(
                    "register.html",
                    error="Enter a username and a password of at least 8 characters.",
                ),
                400,
            )

        account = {
            "username": username,
            "password_hash": generate_password_hash(password),
        }

        try:
            result = current_app.config["DB"].users.insert_one(account)
        except DuplicateKeyError:
            return (
                render_template(
                    "register.html",
                    error="That username is already taken.",
                ),
                400,
            )

        account["_id"] = result.inserted_id
        login_user(User(account))
        return redirect(url_for("home"))

    return render_template("register.html")


@auth.route("/login", methods=["GET", "POST"])
def login():
    """Check the local account credentials and start a session."""
    if request.method == "POST":
        username = request.form.get("username", "").strip().lower()
        password = request.form.get("password", "")

        account = current_app.config["DB"].users.find_one({"username": username})

        if account and check_password_hash(account["password_hash"], password):
            login_user(User(account))
            return redirect(url_for("home"))

        return (
            render_template(
                "login.html",
                error="Username or password is incorrect.",
            ),
            400,
        )

    return render_template("login.html")


@auth.post("/logout")
@login_required
def logout():
    """Log out."""
    logout_user()
    return redirect(url_for("auth.login"))
