const recipeForm = document.getElementById("recipe-form");
const recipeStatus = document.getElementById("recipe-status");
const recipeButton = recipeForm.querySelector('button[type="submit"]');
let submitting = false;

recipeForm.addEventListener("submit", (event) => {
  if (submitting) {
    event.preventDefault();
    return;
  }

  submitting = true;
  recipeButton.disabled = true;
  recipeStatus.textContent = "Generating your recipe…";
});

window.addEventListener("pageshow", () => {
  submitting = false;
  recipeButton.disabled = false;
  recipeStatus.textContent = "";
});