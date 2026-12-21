// Tooltip for the dashboard charts: shows the text in data-tip on hover.
const tooltip = document.getElementById("tooltip");

if (tooltip) {
  document.querySelectorAll("[data-tip]").forEach((el) => {
    el.addEventListener("mousemove", (event) => {
      tooltip.textContent = el.dataset.tip;   // textContent: never runs as HTML
      tooltip.hidden = false;
      const box = tooltip.getBoundingClientRect();
      let x = event.clientX + 14;
      let y = event.clientY + 14;
      if (x + box.width > window.innerWidth - 8) x = event.clientX - box.width - 14;
      if (y + box.height > window.innerHeight - 8) y = event.clientY - box.height - 14;
      tooltip.style.left = `${x}px`;
      tooltip.style.top = `${y}px`;
    });
    el.addEventListener("mouseleave", () => { tooltip.hidden = true; });
  });
}
