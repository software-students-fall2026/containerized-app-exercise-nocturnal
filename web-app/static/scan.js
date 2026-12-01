const recipeForm = document.getElementById("recipe-form");
const recipeStatus = document.getElementById("recipe-status");
const recipeButtons = recipeForm.querySelectorAll('button[name="mode"]');

const recipeMode = document.createElement("input");
recipeMode.type = "hidden";
recipeMode.name = "mode";
recipeMode.disabled = true;
recipeForm.append(recipeMode);

let submitting = false;

recipeForm.addEventListener("submit", (event) => {
  if (submitting) {
    event.preventDefault();
    return;
  }

  const selectedButton = event.submitter ?? recipeButtons[0];
  recipeMode.value = selectedButton.value;
  recipeMode.disabled = false;

  submitting = true;
  recipeStatus.textContent = "Generating your recipe…";

  for (const button of recipeButtons) {
    button.disabled = true;
  }
});

window.addEventListener("pageshow", () => {
  submitting = false;
  recipeMode.disabled = true;
  recipeStatus.textContent = "";

  for (const button of recipeButtons) {
    button.disabled = false;
  }
});