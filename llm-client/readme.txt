llm client

gemma picks the groceries, cooking methods and plating, then writes the menu name and parting remark. the client builds the directions from those choices and saves the recipe to mongodb by scan_id.

return shape

/recipes saves the recipe and returns its id.

{
  "status": "ready",
  "recipe_id": "665112233445566778899aac"
}

an empty scan returns {"status": "no_ingredients"}.

each recipe creates a document in fridge.recipes. scan_id refers to the original scan in fridge.scans.

{
  _id: ObjectId("665112233445566778899aac"),
  scan_id: ObjectId("665112233445566778899aab"),
  user_id: ObjectId("665112233445566778899aad"),
  ingredients: [{name: "cucumber", quantity: 1}, {name: "lime", quantity: 1}],
  leftovers: ["lime"],
  recipe: {
    "title": "salted cucumber",
    "description": "sliced cucumber with salt.",
    "ingredients_used": ["cucumber"],
    "steps": ["slice the cucumber and sprinkle with salt."],
    "presentation_note": "arrange slices on a plate.",
    "serving_note": "serve cold."
  }
}
