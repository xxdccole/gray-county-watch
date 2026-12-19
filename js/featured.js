// Keep the first preview and the permanent section links usable without JavaScript.
(() => {
  const card = document.getElementById("featured");
  if (!card) return;
  const pages = card.querySelector(".preview-pages");
  const panels = [...pages.querySelectorAll("[data-panel]")];
  const buttons = [...card.querySelectorAll("[data-pick]")];
  const toggle = card.querySelector("[data-rotate]");
  const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
  let paused = motion.matches;
  let hovering = false;
  let current = 0;
  let timer;

  function show(index) {
    current = index;
    panels.forEach((panel, i) => {
      panel.toggleAttribute("data-active", i === index);
      buttons[i].setAttribute("aria-pressed", String(i === index));
    });
  }

  function refresh() {
    clearInterval(timer);
    const label = paused ? "Play previews" : "Pause previews";
    toggle.setAttribute("aria-label", label);
    toggle.title = label;
    toggle.toggleAttribute("data-paused", paused);
    pages.setAttribute("aria-live", paused ? "polite" : "off");
    if (!paused && !hovering && !document.hidden) {
      timer = setInterval(() => show((current + 1) % panels.length), 9000);
    }
  }

  function pause() {
    paused = true;
    refresh();
  }
  buttons.forEach((button, i) => button.addEventListener("click", () => {
    pause();
    show(i);
  }));
  toggle.addEventListener("click", () => {
    paused = !paused;
    refresh();
  });
  card.addEventListener("focusin", event => {
    // Do not change the play button's action between pointer down and click.
    if (event.target !== toggle || toggle.matches(":focus-visible")) pause();
  });
  card.addEventListener("pointerenter", event => {
    hovering = event.pointerType === "mouse";
    refresh();
  });
  card.addEventListener("pointerleave", () => {
    hovering = false;
    refresh();
  });
  document.addEventListener("visibilitychange", refresh);
  motion.addEventListener("change", () => { if (motion.matches) pause(); });
  refresh();
  card.querySelector(".preview-controls").hidden = false;
})();
