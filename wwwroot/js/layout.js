// Page layout helpers: the sticky step bar (1 · 2 · 3 · 4) on "Make a video" and the height of the status strip,
// so sticky parts sit right under it.
(() => {
  const root = document.documentElement;
  const bar = document.getElementById("statusBar");
  const setSb = () => root.style.setProperty("--sbh", (bar ? bar.offsetHeight : 0) + "px");
  setSb();
  if (bar && "ResizeObserver" in window) new ResizeObserver(setSb).observe(bar);
  window.addEventListener("resize", setSb);

  const nav = document.getElementById("stepNav");
  if (!nav) return;
  const btns = [...nav.querySelectorAll("button[data-jump]")];
  for (const b of btns) {
    b.addEventListener("click", () => {
      const el = document.getElementById(b.dataset.jump);
      if (!el) return;
      el.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
      if (b.dataset.jump === "submitBtn") el.focus({ preventScroll: true });
    });
  }
  // highlight the step that is on screen
  const steps = btns.filter((b) => !b.classList.contains("sn-go")).map((b) => [b, document.getElementById(b.dataset.jump)]).filter(([, s]) => s);
  const mark = () => {
    const line = (parseFloat(getComputedStyle(root).getPropertyValue("--sbh")) || 0) + nav.offsetHeight + 40;
    let cur = steps[0];
    for (const st of steps) if (st[1].getBoundingClientRect().top <= line) cur = st;
    for (const [b] of steps) b.classList.toggle("on", b === cur?.[0]);
  };
  window.addEventListener("scroll", mark, { passive: true });
  mark();
})();
