const recipeForm = document.getElementById("recipe-form");
const recipeStatus = document.getElementById("recipe-status");

recipeForm.addEventListener("submit", () => {
  recipeStatus.textContent = "Generating your recipe…";
});

window.addEventListener("pageshow", () => {
  recipeStatus.textContent = "";
});