document.querySelectorAll(".timer").forEach((timer) => {
  const total = Number(timer.dataset.total) || 1;
  const end = Date.now() + Number(timer.dataset.seconds) * 1000;
  const count = timer.querySelector(".timer-count");
  const fill = timer.querySelector(".timer-fill");

  const tick = () => {
    const left = Math.max(0, Math.ceil((end - Date.now()) / 1000));
    count.textContent = left;
    fill.style.width = `${Math.min(100, (left / total) * 100)}%`;
    if (left > 0) {
      setTimeout(tick, 250);
      return;
    }
    timer.classList.add("timer-done");
    document.querySelectorAll(".option").forEach((button) => {
      button.disabled = true;
    });
  };

  tick();
});
