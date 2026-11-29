llm client

this client uses gemma 3 270m to generate a recipe from ingredients list. saves the recipe to mongodb by scan_id.

setup

1. from llm-client directory, build image.
    ```docker build -t llm-client .```
2. start client on same docker network as machine-learning-client and mongodb. here's an example:
    ```docker run --rm --name llm-client --network fridge -v chef-models:/root/.ollama -e MONGO_URI=mongodb://mongodb:27017 llm-client```
3. send a scan id from the machine-learning-client to /recipes.
    ```curl -H 'Content-Type: application/json' -d '{"scan_id":"665112233445566778899aab"}' http://llm-client:5002/recipes```
4. run tests.
    ```docker run --rm llm-client python -m pytest```

return shape

/recipes returns recipe and unused ingredients.

{
  "status": "ready",
  "scan_id": "665112233445566778899aab",
  "recipe": {
    "title": "salted cucumber",
    "description": "sliced cucumber with salt.",
    "ingredients_used": ["cucumber"],
    "steps": ["slice the cucumber and sprinkle with salt."],
    "presentation_note": "arrange slices on a plate.",
    "serving_note": "serve cold."
  },
  "leftovers": ["lime"]
}

an empty scan returns {"status": "no_ingredients"}.

each recipe creates a document in fridge.recipes. scan_id refers to the original scan in fridge.scans.

{
  _id: ObjectId("665112233445566778899aac"),
  scan_id: ObjectId("665112233445566778899aab"),
  "recipe": {
    "title": "salted cucumber",
    "description": "sliced cucumber with salt.",
    "ingredients_used": ["cucumber"],
    "steps": ["slice the cucumber and sprinkle with salt."],
    "presentation_note": "arrange slices on a plate.",
    "serving_note": "serve cold."
  }
}
