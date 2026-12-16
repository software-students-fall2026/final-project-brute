document.querySelectorAll(".timer").forEach((timer) => {
  const total = Number(timer.dataset.total) || 1;
  const deadline = Date.now() + Number(timer.dataset.seconds) * 1000;
  const count = timer.querySelector(".timer-count");
  const fill = timer.querySelector(".timer-fill");

  const update = () => {
    const left = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
    count.textContent = left;
    fill.style.width = `${Math.min(100, (left / total) * 100)}%`;
    timer.classList.toggle("timer-warning", left > 0 && left <= 5);
    if (left === 0) {
      timer.classList.add("timer-done");
      document.querySelectorAll(".option").forEach((button) => {
        button.disabled = true;
      });
      return;
    }
    setTimeout(update, 250);
  };

  update();
});
