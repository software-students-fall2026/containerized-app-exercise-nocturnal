"""Tests for the fridge recipe web app."""

from io import BytesIO
from unittest.mock import Mock, patch

import mongomock
import pytest
import requests
from bson import ObjectId
from pymongo.errors import PyMongoError

from app import combine_ingredients, create_app


@pytest.fixture(name="db")
def database_fixture():
    """Provide an isolated fake database."""
    return mongomock.MongoClient().fridge


@pytest.fixture(name="client")
def client_fixture(db):
    """Create a Flask client with test service addresses."""
    app = create_app(
        db=db,
        ml_client_url="http://ml-test:5001",
        llm_client_url="http://llm-test:5002",
    )
    app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    client = app.test_client()
    credentials = {
        "username": "test-user",
        "password": "test-password",
    }
    client.post("/register", data=credentials)
    client.post("/login", data=credentials)

    return client


@pytest.fixture(name="user_id")
def user_id_fixture(db):
    """Return the logged-in test user's ID."""
    return db.users.find_one({"username": "test-user"})["_id"]


@pytest.fixture(name="scan_id")
def scan_fixture(db, user_id):
    """Store a scan with the original YOLO results."""
    scan = {
        "image": b"\xff\xd8\xfforiginal photo",
        "user_id": user_id,
        "detections": [
            {"name": "apple", "confidence": 0.95},
            {"name": "carrot", "confidence": 0.87},
        ],
    }
    return str(db.scans.insert_one(scan).inserted_id)


def service_response(status=200, payload=None):
    """Return a mock HTTP response from a service."""
    response = Mock(ok=status < 400, status_code=status)
    response.json.return_value = payload
    return response


def submit_photo(client):
    """Upload a photo to the Flask route."""
    return client.post(
        "/scans",
        data={"image": (BytesIO(b"test photo"), "fridge.jpg")},
        content_type="multipart/form-data",
    )


def submit_recipe(client, scan_id, ingredients, quantities=None):
    """Submit the ingredient review form."""
    data = {"ingredients": ingredients}
    if quantities is not None:
        data["quantities"] = quantities
    return client.post(f"/scans/{scan_id}/recipe", data=data)


def save_recipe(db, scan_id):
    """Store a saved recipe."""
    scan = db.scans.find_one({"_id": ObjectId(scan_id)})
    recipe = {
        "scan_id": ObjectId(scan_id),
        "user_id": scan["user_id"],
        "recipe": {"title": "Egg Regret", "ingredients_used": ["egg"]},
    }
    return db.recipes.insert_one(recipe).inserted_id


def test_home_page_loads(client):
    """Show the photo form and history link."""
    response = client.get("/")

    assert response.status_code == 200
    assert b'action="/scans"' in response.data
    assert b'name="image"' in response.data
    assert b'href="/history"' in response.data


def test_upload_requires_photo(client):
    """Return an error when the photo field is missing."""
    response = client.post("/scans")

    assert response.status_code == 400
    assert b"Choose a fridge photo." in response.data


@pytest.mark.parametrize(
    "detected",
    [[], [{"name": "apple", "confidence": 0.95}]],
)
def test_upload_displays_scan(client, db, scan_id, detected, user_id):
    """Show the review form after a successful photo scan."""
    db.scans.update_one(
        {"_id": ObjectId(scan_id)},
        {"$unset": {"user_id": ""}, "$set": {"detections": detected}},
    )
    ml_response = service_response(payload={"scan_id": scan_id, "detections": detected})

    with patch("app.requests.post", return_value=ml_response) as post:
        response = submit_photo(client)

    assert response.status_code == 303

    response = client.get(response.location)

    assert response.status_code == 200
    assert f'action="/scans/{scan_id}/recipe"'.encode() in response.data
    assert b'name="ingredients"' in response.data
    assert b"Generate dubious recipe" in response.data
    assert db.scans.find_one({"_id": ObjectId(scan_id)})["user_id"] == user_id

    expected_value = b'value="apple"' if detected else b'value=""'
    assert expected_value in response.data

    post.assert_called_once()
    assert post.call_args.args == ("http://ml-test:5001/detect",)
    assert post.call_args.kwargs["files"]["image"][0] == "fridge.jpg"


@pytest.mark.parametrize(
    ("status", "expected", "message"),
    [
        (400, 400, b"Choose a file that contains a valid photo."),
        (415, 415, b"Please choose a JPEG or PNG photo."),
        (413, 413, b"That photo is too large."),
        (503, 502, b"Ingredient detection is unavailable."),
    ],
)
def test_upload_handles_service_errors(client, status, expected, message):
    """Translate detection-service failures into page feedback."""
    with patch("app.requests.post", return_value=service_response(status)):
        response = submit_photo(client)

    assert response.status_code == expected
    assert message in response.data


def test_upload_handles_timeout(client):
    """Show an error when ingredient detection cannot be reached."""
    with patch("app.requests.post", side_effect=requests.Timeout):
        response = submit_photo(client)

    assert response.status_code == 502
    assert b"Could not reach ingredient detection." in response.data


def test_upload_handles_unreadable_response(client):
    """Reject an unreadable detection-service reply."""
    ml_response = service_response()
    ml_response.json.side_effect = ValueError("invalid JSON")

    with patch("app.requests.post", return_value=ml_response):
        response = submit_photo(client)

    assert response.status_code == 502
    message = b"Ingredient detection returned an unreadable response."
    assert message in response.data


@pytest.mark.parametrize(
    "payload",
    [
        [],
        {"scan_id": "invalid", "detections": []},
        {"scan_id": "507f1f77bcf86cd799439011", "detections": None},
    ],
)
def test_upload_rejects_invalid_scan(client, payload):
    """Require a valid scan ID and a list of detections."""
    ml_response = service_response(payload=payload)

    with patch("app.requests.post", return_value=ml_response):
        response = submit_photo(client)

    assert response.status_code == 502
    assert b"Ingredient detection returned an invalid scan." in response.data


def test_recipe_rejects_invalid_scan_id(client):
    """Reject an invalid scan ID before requesting a recipe."""
    with patch("app.requests.post") as post:
        response = submit_recipe(client, "invalid", ["pear"])

    assert response.status_code == 400
    post.assert_not_called()


def test_recipe_requires_an_ingredient(client, scan_id):
    """Leave a blank field available when the user clears every food."""
    with patch("app.requests.post") as post:
        response = submit_recipe(client, scan_id, ["", " "])

    assert response.status_code == 400
    assert b"Keep at least one ingredient." in response.data
    assert b'name="ingredients"' in response.data
    assert b'value=""' in response.data
    post.assert_not_called()


def test_recipe_rejects_missing_scan(client):
    """Stop when MongoDB has no matching scan."""
    with patch("app.requests.post") as post:
        response = submit_recipe(client, str(ObjectId()), ["pear"])

    assert response.status_code == 404
    assert b"That scan could not be found." in response.data
    post.assert_not_called()


def test_recipe_handles_database_error(client, db, scan_id):
    """Keep the edits available if MongoDB cannot save them."""
    with (
        patch.object(
            type(db.scans),
            "update_one",
            side_effect=PyMongoError("database unavailable"),
        ),
        patch("app.requests.post") as post,
    ):
        response = submit_recipe(client, scan_id, ["pear"])

    assert response.status_code == 503
    assert b"Could not save your ingredient edits." in response.data
    assert b'value="pear"' in response.data
    post.assert_not_called()


def test_recipe_saves_edits_before_calling_service(client, db, scan_id):
    """Save the final list and pass those edits to the chef."""
    recipe_id = str(ObjectId())
    rows = [{"name": "carrot", "quantity": 1}, {"name": "pear", "quantity": 2}]

    def generate(_url, *, json, **_kwargs):
        assert db.scans.find_one()["ingredient_counts"] == json["ingredients"] == rows
        assert json["scan_id"] == scan_id
        return service_response(payload={"status": "ready", "recipe_id": recipe_id})

    with patch("app.requests.post", side_effect=generate):
        response = submit_recipe(
            client, scan_id, ["carrot", "", " pear "], ["1", "", "2"]
        )

    assert response.status_code == 303
    assert response.location == f"/recipes/{recipe_id}"


def test_recipe_handles_timeout(client, scan_id):
    """Show a retry message and preserve the user's edits."""
    with patch("app.requests.post", side_effect=requests.Timeout):
        response = submit_recipe(client, scan_id, ["pear"])

    assert response.status_code == 502
    assert b"Could not reach recipe generation." in response.data
    assert b'value="pear"' in response.data


@pytest.mark.parametrize(
    ("service_reply", "expected", "message"),
    [
        ((404, None), 404, b"That scan could not be found."),
        ((503, None), 502, b"Recipe generation failed."),
        (
            (200, {"status": "no_ingredients"}),
            200,
            b"No ingredients were available for this scan.",
        ),
        ((200, []), 502, b"Recipe generation returned an invalid response."),
        (
            (200, {"status": "not_ready"}),
            502,
            b"Recipe generation returned an invalid recipe.",
        ),
        (
            (200, {"status": "ready", "recipe": []}),
            502,
            b"Recipe generation returned an invalid recipe.",
        ),
    ],
)
def test_recipe_handles_service_response(
    client, scan_id, service_reply, expected, message
):
    """Show the correct page feedback for recipe-service failures."""
    llm_response = service_response(*service_reply)

    with patch("app.requests.post", return_value=llm_response):
        response = submit_recipe(client, scan_id, ["pear"])

    assert response.status_code == expected
    assert message in response.data


def test_recipe_handles_unreadable_response(client, scan_id):
    """Show an error when the recipe service returns unreadable JSON."""
    llm_response = service_response()
    llm_response.json.side_effect = ValueError("invalid JSON")

    with patch("app.requests.post", return_value=llm_response):
        response = submit_recipe(client, scan_id, ["pear"])

    assert response.status_code == 502
    assert b"Recipe generation returned an unreadable response." in response.data


def test_history_shows_saved_recipe(client, db, scan_id, user_id):
    """Display the title of a recipe saved by the recipe service."""
    db.recipes.insert_one(
        {
            "scan_id": ObjectId(scan_id),
            "user_id": user_id,
            "recipe": {"title": "Pear and Carrot Surprise"},
        }
    )

    db.recipes.insert_one({"user_id": user_id, "recipe": {"title": "Chilled pears"}})
    response = client.get("/history")

    assert response.status_code == 200
    assert response.data.index(b"Chilled pears") < response.data.index(
        b"Pear and Carrot Surprise"
    )


def test_create_app_uses_configured_database(client, db):
    """Create a MongoDB client when no test database is injected."""
    with patch("app.MongoClient", return_value=db.client) as mongo:
        restarted = create_app().test_client()

    mongo.assert_called_once_with("mongodb://db:27017")
    restarted.set_cookie("session", client.get_cookie("session").value)
    assert restarted.get("/history").status_code == 200


def test_stats_page_with_no_data(client):
    """Show zero totals and an empty state."""
    response = client.get("/stats")

    assert response.status_code == 200
    assert b"Fridges scanned: 0" in response.data
    assert b"Recipes made: 0" in response.data
    assert b"Confirm some ingredients to see them here." in response.data


def test_stats_page_counts_and_ranks_ingredients(client, db, user_id):
    """Count scans and recipes and rank confirmed ingredients."""
    db.scans.insert_many(
        [
            {"confirmed_ingredients": ["egg", "milk"], "user_id": user_id},
            {
                "ingredient_counts": [
                    {"name": "egg", "quantity": 2},
                    {"name": "apple", "quantity": 1},
                ],
                "user_id": user_id,
            },
            {"confirmed_ingredients": ["egg", "milk"], "user_id": user_id},
            {"detections": [{"name": "pear"}], "user_id": user_id},
        ]
    )
    db.recipes.insert_one({"recipe": {"title": "Egg Test"}, "user_id": user_id})

    response = client.get("/stats")
    page = response.data

    assert response.status_code == 200
    assert b"Fridges scanned: 4" in page
    assert b"Recipes made: 1" in page
    assert b"egg (3)" in page
    assert b"milk (2)" in page
    assert b"apple (1)" in page
    assert b"pear" not in page
    assert page.index(b"egg (3)") < page.index(b"milk (2)") < page.index(b"apple (1)")


def test_stats_page_shows_top_ten_only(client, db, user_id):
    """Limit the ranking to ten ingredients."""
    names = [f"food{number:02d}" for number in range(12)]
    db.scans.insert_one({"confirmed_ingredients": names, "user_id": user_id})

    response = client.get("/stats")

    assert response.data.count(b"<li>") == 10
    assert b"food09 (1)" in response.data
    assert b"food10" not in response.data


def test_home_page_links_to_stats(client):
    """Link to the stats page from the home page."""
    response = client.get("/")

    assert b'href="/stats"' in response.data


def test_recipe_detail_shows_saved_recipe(client, db, user_id):
    """Show a saved recipe detail page."""
    recipe = {
        "recipe": {"title": "Egg Regret", "steps": ["Crack the egg."]},
        "user_id": user_id,
    }
    recipe_id = db.recipes.insert_one(recipe).inserted_id

    response = client.get(f"/recipes/{recipe_id}")

    assert response.status_code == 200
    assert b"Egg Regret" in response.data
    assert b"Crack the egg." in response.data


def test_recipe_detail_bad_id(client):
    """Return 404 for a invalid recipe ID."""
    response = client.get("/recipes/invalid")

    assert response.status_code == 404


def test_recipe_detail_unknown_id(client):
    """Return 404 when no recipe has that ID."""
    response = client.get(f"/recipes/{ObjectId()}")

    assert response.status_code == 404


def test_history_links_to_recipe_detail(client, db, user_id):
    """Link each history entry to its detail page."""
    recipe_id = db.recipes.insert_one(
        {
            "recipe": {"title": "Egg Regret"},
            "user_id": user_id,
        }
    ).inserted_id

    response = client.get("/history")

    assert f'href="/recipes/{recipe_id}"'.encode() in response.data


def test_recipe_detail_has_delete_button(client, db, user_id):
    """Show a delete button on a saved recipe."""
    recipe_id = db.recipes.insert_one(
        {"recipe": {"title": "Egg Regret"}, "user_id": user_id}
    ).inserted_id

    response = client.get(f"/recipes/{recipe_id}")

    assert f'action="/recipes/{recipe_id}/delete"'.encode() in response.data


def test_delete_recipe_removes_it(client, db, user_id):
    """Delete the recipe and send the user back to history."""
    recipe_id = db.recipes.insert_one(
        {"recipe": {"title": "Egg Regret"}, "user_id": user_id}
    ).inserted_id

    response = client.post(f"/recipes/{recipe_id}/delete")

    assert response.status_code == 302
    assert response.headers["Location"] == "/history"
    assert db.recipes.count_documents({}) == 0


def test_delete_recipe_bad_id(client):
    """Return 404 for a junk recipe ID."""
    response = client.post("/recipes/invalid/delete")

    assert response.status_code == 404


def test_combine_ingredients_addition():
    """Combine detections with same name and total quantity"""
    actual = combine_ingredients(
        [
            {"name": "apple", "confidence": 0.82},
            {"name": "apple", "quantity": 4},
            {"name": "banana", "quantity": 2},
        ]
    )
    expected = [
        {"name": "apple", "quantity": 5},
        {"name": "banana", "quantity": 2},
    ]

    assert actual == expected, "Expected repeated names to be added together"


def test_combine_ingredients_no_detection():
    """Return empty list if nothing was detected"""
    actual = combine_ingredients([])
    assert actual == [], "Expected nothing when nothing was detected"


def test_read_ingredients_combines_quantities(client, db, scan_id):
    """Repeated names are merged and quantities correct"""
    llm_response = service_response(payload={"status": "no_ingredients"})
    names = ["apple", "banana", "apple", "egg", "milk"]

    with patch("app.requests.post", return_value=llm_response):
        submit_recipe(client, scan_id, names, ["2", "1", "1", "1"])

    scan = db.scans.find_one({"_id": ObjectId(scan_id)})
    expected = [
        {"name": "apple", "quantity": 3},
        {"name": "banana", "quantity": 1},
        {"name": "egg", "quantity": 1},
        {"name": "milk", "quantity": 1},
    ]
    assert (
        scan["ingredient_counts"] == expected
    ), "Expected repeated names and quantities are merged"


def test_generate_recipe_add_ingredient_blank_row(client, scan_id):
    """Add blank row when user wants to add ingredient"""
    with patch("app.requests.post") as post:
        response = client.post(
            f"/scans/{scan_id}/recipe", data={"ingredients": ["apple"], "action": "add"}
        )
    assert (
        response.data.count(b'name="ingredients"') == 2
    ), "Expected typed ingredient plus one blank row"
    post.assert_not_called()


@pytest.mark.parametrize(
    "data, mime",
    [(b"\xff\xd8\xffphoto", "image/jpeg"), (b"\x89PNG\r\n\x1a\nphoto", "image/png")],
)
def test_scan_image_returns_photo(client, db, scan_id, data, mime):
    """Serve the saved fridge photo."""
    db.scans.update_one({}, {"$set": {"image": data}})
    response = client.get(f"/scans/{scan_id}/image")

    assert response.data == data
    assert response.mimetype == mime


def test_scan_image_bad_id(client):
    """Return 404 for a invalid scan ID."""
    response = client.get("/scans/invalid/image")

    assert response.status_code == 404


def test_scan_image_unknown_id(client):
    """Return 404 when no scan has ID."""
    response = client.get(f"/scans/{ObjectId()}/image")

    assert response.status_code == 404


def test_recipe_detail_shows_scan(client, db, scan_id, user_id):
    """Show fridge photo and detections on a recipe."""
    recipe = {
        "scan_id": ObjectId(scan_id),
        "recipe": {"title": "Egg Regret"},
        "user_id": user_id,
    }
    recipe_id = db.recipes.insert_one(recipe).inserted_id

    response = client.get(f"/recipes/{recipe_id}")

    assert f'src="/scans/{scan_id}/image"'.encode() in response.data
    assert b"apple (95% sure)" in response.data


def test_retry_recipe_handles_timeout(client, db, scan_id):
    """Keep the old recipe on screen when the service isn't reachable."""
    recipe_id = save_recipe(db, scan_id)

    with patch("app.requests.post", side_effect=requests.Timeout):
        response = client.post(f"/recipes/{recipe_id}/retry")

    assert response.status_code == 502
    assert b"Could not reach recipe generation." in response.data
    assert b"Egg Regret" in response.data


def test_retry_recipe_handles_service_error(client, db, scan_id):
    """Show an error when the recipe fails."""
    recipe_id = save_recipe(db, scan_id)

    with patch("app.requests.post", return_value=service_response(503)):
        response = client.post(f"/recipes/{recipe_id}/retry")

    assert response.status_code == 502
    assert b"Recipe generation failed." in response.data


def test_retry_recipe_bad_id(client):
    """Return 404 for a invalid recipe ID."""
    response = client.post("/recipes/invalid/retry")

    assert response.status_code == 404


def test_retry_recipe_unknown_id(client):
    """Return 404 for a recipe that doesn't exist."""
    with patch("app.requests.post") as post:
        response = client.post(f"/recipes/{ObjectId()}/retry")

    assert response.status_code == 404
    post.assert_not_called()


def test_retry_recipe_opens_new_recipe(client, db, scan_id):
    """Open the newest recipe for the scan after trying again."""
    recipe_id = save_recipe(db, scan_id)
    rows = [{"name": "pear", "quantity": 3}]
    db.recipes.update_one({"_id": recipe_id}, {"$set": {"ingredients": rows}})
    new_id = save_recipe(db, scan_id)
    llm_response = service_response(
        payload={"status": "ready", "recipe_id": str(new_id)}
    )

    with patch("app.requests.post", return_value=llm_response) as post:
        response = client.post(f"/recipes/{recipe_id}/retry")

    assert response.status_code == 303
    assert response.headers["Location"] == f"/recipes/{new_id}"
    post.assert_called_once_with(
        "http://llm-test:5002/recipes",
        json={"scan_id": scan_id, "ingredients": rows},
        timeout=130,
    )


def test_history_requires_login(db):
    """Redirect unlogged-in visitors to login."""
    app = create_app(db=db, secret_key="test-secret-key")
    app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)

    response = app.test_client().get("/history")

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_history_only_shows_current_users_recipes(client, db):
    """Hide another user's recipe from history."""
    test_user_id = db.users.find_one({"username": "test-user"})["_id"]
    other_user_id = db.users.insert_one(
        {
            "username": "other-user",
            "password": "unused",
        }
    ).inserted_id

    db.recipes.insert_many(
        [
            {
                "user_id": test_user_id,
                "recipe": {"title": "My recipe"},
            },
            {
                "user_id": other_user_id,
                "recipe": {"title": "Other user's recipe"},
            },
        ]
    )

    response = client.get("/history")

    assert response.status_code == 200
    assert b"My recipe" in response.data
    assert b"Other user's recipe" not in response.data


def test_upload_handles_database_error(client, db, scan_id):
    """Show an error if MongoDB cannot assign the scan to the user."""
    ml_response = service_response(payload={"scan_id": scan_id, "detections": []})

    with (
        patch("app.requests.post", return_value=ml_response),
        patch.object(
            type(db.scans),
            "update_one",
            side_effect=PyMongoError("database unavailable"),
        ),
    ):
        response = submit_photo(client)

    assert response.status_code == 503
    assert b"Could not save your scan. Try again." in response.data


def test_upload_handles_unmatched_scan(client, db, scan_id):
    """Show an error if MongoDB does not match the scan."""
    ml_response = service_response(payload={"scan_id": scan_id, "detections": []})

    with (
        patch("app.requests.post", return_value=ml_response),
        patch.object(
            type(db.scans),
            "update_one",
            return_value=Mock(matched_count=0),
        ),
    ):
        response = submit_photo(client)

    assert response.status_code == 503
    assert b"Could not save your scan. Upload the photo again." in response.data


@pytest.mark.parametrize("quantity", ["0", "1.5", str(2**63)])
def test_invalid_quantity(client, db, scan_id, quantity):
    """reject invalid quantities"""
    page = submit_recipe(client, scan_id, ["apple"], [quantity])

    assert page.status_code == 400
    assert "ingredient_counts" not in db.scans.find_one()


def test_private_records(client, db, scan_id):
    """keep each account's records private"""
    recipe_id = save_recipe(db, scan_id)
    client.post("/logout")
    client.post(
        "/register", data={"username": "other-cook", "password": "other-password"}
    )

    assert client.get(f"/scans/{scan_id}/recipe").status_code == 404
    assert client.get(f"/scans/{scan_id}/image").status_code == 404
    assert client.get(f"/recipes/{recipe_id}").status_code == 404
    assert client.post(f"/recipes/{recipe_id}/retry").status_code == 404

    client.post(f"/recipes/{recipe_id}/delete")
    assert db.recipes.find_one({"_id": recipe_id}) is not None


def test_login_and_logout(client):
    """restore access after login"""
    credentials = {"username": "test-user", "password": "test-password"}

    assert client.post("/logout", follow_redirects=True).request.path == "/login"
    assert "/login" in client.get("/history").location

    wrong = {**credentials, "password": "incorrect"}
    assert client.post("/login", data=wrong).status_code == 400

    home = client.post("/login", data=credentials, follow_redirects=True)

    assert home.request.path == "/"
    assert b'action="/scans"' in home.data


def test_short_password(client):
    """show minimum password length"""
    client.post("/logout")
    assert client.get("/register").status_code == 200

    page = client.post("/register", data={"username": "chef", "password": "short"})

    assert page.status_code == 400
    assert b"at least 8 characters" in page.data


def test_duplicate_username(client):
    """reject duplicate usernames"""
    page = client.post(
        "/register", data={"username": "TEST-USER", "password": "other-password"}
    )
    assert b"already taken" in page.data


@pytest.mark.parametrize("user_id", ["invalid", str(ObjectId())])
def test_stale_session(client, user_id):
    """redirect to login"""
    with client.session_transaction() as session:
        session["_user_id"] = user_id

    assert "/login" in client.get("/history").location


def test_old_photo_download(client, db, scan_id):
    """download older formats"""
    db.scans.update_one({}, {"$set": {"image": b"old format"}})
    photo = client.get(f"/scans/{scan_id}/image")
    card = client.get(f"/recipes/{save_recipe(db, scan_id)}")

    assert photo.headers["Content-Disposition"] == "attachment"
    assert b"Download original photo" in card.data


def test_reopen_review(client, db, scan_id):
    """show the saved amounts"""
    scan = {"_id": ObjectId(scan_id)}
    db.scans.update_one(scan, {"$set": {"confirmed_ingredients": ["pear"]}})
    path = f"/scans/{scan_id}/recipe"

    assert b'value="pear"' in client.get(path).data

    rows = [{"name": "lime", "quantity": 4}]
    db.scans.update_one(scan, {"$set": {"ingredient_counts": rows}})
    page = client.get(path)

    assert b'value="lime"' in page.data
    assert b'value="4"' in page.data

    assert client.get("/scans/bad/recipe").status_code == 404


def test_incomplete_old_card(client, db, scan_id):
    """explain the missing groceries"""
    recipe_id = save_recipe(db, scan_id)
    db.recipes.update_one({}, {"$unset": {"recipe.ingredients_used": ""}})

    assert client.post(f"/recipes/{recipe_id}/retry").status_code == 422


def test_long_ingredient(client, scan_id):
    """explain the name limit"""
    response = client.post(f"/scans/{scan_id}/recipe", data={"ingredients": "x" * 81})

    assert response.status_code == 400
    assert b"80 characters" in response.data
