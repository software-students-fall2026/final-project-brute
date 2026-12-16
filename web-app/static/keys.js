const KEYS = { a: 0, b: 1, c: 2, d: 3, 1: 0, 2: 1, 3: 2, 4: 3 };

document.addEventListener("keydown", (event) => {
  if (event.altKey || event.ctrlKey || event.metaKey || event.repeat) {
    return;
  }
  const index = KEYS[event.key.toLowerCase()];
  const button = document.querySelectorAll(".options .option")[index];
  if (index === undefined || !button || button.disabled) {
    return;
  }
  event.preventDefault();
  button.click();
});
