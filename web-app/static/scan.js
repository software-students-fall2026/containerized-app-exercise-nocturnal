const form = document.querySelector("form[data-status]");
const status = document.querySelector('[role="status"]');
const button = form.querySelector('button[type="submit"]');

form.addEventListener("submit", (event) => {
  if (button.disabled) {
    event.preventDefault();
    return;
  }

  if (event.submitter?.value === "add") return;

  button.disabled = true;
  status.textContent = form.dataset.status;
});

window.addEventListener("pageshow", () => {
  button.disabled = false;
  status.textContent = "";
});
