// ⏳ The header tray: everything the website is working on right now (videos being made, a copied video, clips,
// improved copies, Editing Studio exports …), asked from the server - so nothing disappears when the page is refreshed
// or the website restarts. Click a task to go to its tab; ✕ stops that one task (also when its own page with the
// Cancel button is not open any more); ⏹ Stop everything ends all work and every tool (Blender, ffmpeg, Python), so
// the processor and the graphics card are free.
(() => {
  const tray = document.getElementById("runTray");
  if (!tray) return;
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  let last = "", timer = 0, offline = false, note = "", noteTimer = 0;

  async function tick() {
    clearTimeout(timer);
    let list = null;
    try {
      const r = await fetch("api/running", { cache: "no-store" });
      if (r.ok) list = await r.json();
      offline = false;
    } catch {
      offline = true;
    }
    render(list || []);
    timer = setTimeout(tick, document.hidden ? 8000 : list && list.length ? 2000 : 5000);
  }

  function render(list) {
    const items = offline
      ? `<span class="rt-item rt-off" title="The website is restarting – running work carries on by itself when it is back">⏳ Reconnecting…</span>`
      : list.map((t) => `
        <span class="rt-wrap">
          <button type="button" class="rt-item" data-tab="${esc(t.tab)}" title="${esc(t.title + " – " + (t.message || ""))}">
            <span class="rt-name">${esc(t.title)}</span>
            <span class="rt-bar"><i style="width:${Math.max(3, Math.min(100, t.percent | 0))}%"></i></span>
            <b>${t.percent | 0}%</b>
          </button>
          <button type="button" class="rt-x" data-stop-kind="${esc(t.kind)}" data-stop-id="${esc(t.id)}" data-stop-title="${esc(t.title)}"
            title="Stop this task" aria-label="Stop ${esc(t.title)}">✕</button>
        </span>`).join("");
    const stopAll = offline ? "" : `<button type="button" class="rt-stopall ${list.length ? "" : "idle"}" id="rtStopAll"
      title="Stops every video being made (also paused ones), every copy, clip and export, and ends every tool the website started (Blender, ffmpeg, Python) – the processor and the graphics card are free again. Finished videos are not touched.">⏹ Stop everything</button>`;
    const html = items + stopAll + (note ? `<span class="rt-note">${esc(note)}</span>` : "");
    if (html === last) return;
    last = html;
    tray.innerHTML = html;
  }

  function say(text) {
    note = text;
    clearTimeout(noteTimer);
    noteTimer = setTimeout(() => { note = ""; tick(); }, 8000);
    tick();
  }

  tray.addEventListener("click", async (e) => {
    const x = e.target.closest("[data-stop-kind]");
    if (x) {
      if (!confirm(`Stop “${x.dataset.stopTitle}”? What it made so far is not kept.`)) return;
      x.disabled = true;
      try {
        const r = await fetch(`api/running/${encodeURIComponent(x.dataset.stopKind)}/${encodeURIComponent(x.dataset.stopId)}/stop`, { method: "POST" });
        const d = r.ok ? {} : await r.json().catch(() => ({}));
        say(r.ok ? "⏹ Stopped." : "⚠ " + (d.error || "Could not stop it."));
      } catch { say("⚠ The website did not answer."); }
      return;
    }
    if (e.target.closest("#rtStopAll")) {
      if (!confirm("Stop EVERYTHING the website is working on now?\n\nEvery video being made (also paused ones), copied video, clip and export is stopped and every tool (Blender, ffmpeg, Python) is ended, so the processor and the graphics card are free. Finished videos are not touched.")) return;
      try {
        const r = await fetch("api/running/stop-all", { method: "POST" });
        const d = await r.json().catch(() => ({}));
        say(r.ok ? "⏹ " + (d.message || "Everything is stopped.") : "⚠ " + (d.error || "Could not stop everything."));
      } catch { say("⚠ The website did not answer."); }
      return;
    }
    const b = e.target.closest("[data-tab]");
    if (!b) return;
    document.querySelector(`.tab[data-tab="${CSS.escape(b.dataset.tab)}"]`)?.click();
    if (b.dataset.tab === "studio") (document.getElementById("importBox")?.classList.contains("hidden") ? document.getElementById("jobs") : document.getElementById("importBox"))
      ?.scrollIntoView({ behavior: "smooth", block: "center" });
  });
  document.addEventListener("visibilitychange", () => { if (!document.hidden) tick(); });
  tick();
})();
