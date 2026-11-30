// 👁 Live preview: look at a video while it is being made (server: Services/LivePreview.cs).
// The video list is redrawn whenever a progress number changes, so each running video's preview box lives in its own
// element that is kept here and put back into the card's slot (data-live="<job id>") after every redraw - the picture
// does not flicker and a clip that is playing keeps playing. The page never reloads.
(() => {
  const boxes = new Map();     // job id -> { el, img, info, runs, clip, last, newest, runsKey, busy }

  const clock = (sec) => {
    sec = Math.max(0, Math.floor(sec));
    return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`;
  };

  function make(id) {
    const el = document.createElement("div");
    el.className = "live";
    el.innerHTML = `<div class="livehead">👁 <b>Live preview</b> – <span class="liveinfo">the first picture appears when the drawing starts…</span></div>
      <img class="liveimg hidden" alt="The newest picture of this video">
      <div class="liveruns"></div>
      <video class="liveclip hidden" controls playsinline></video>`;
    const b = { el, img: el.querySelector(".liveimg"), info: el.querySelector(".liveinfo"), runs: el.querySelector(".liveruns"),
      clip: el.querySelector(".liveclip"), last: 0, newest: 0, runsKey: "", busy: false };
    b.runs.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-from]");
      if (!btn) return;
      b.clip.classList.remove("hidden");
      b.info.textContent = "making the clip of what is drawn so far…";
      b.clip.src = `api/jobs/${encodeURIComponent(id)}/live/clip?from=${btn.dataset.from}&upto=${btn.dataset.to}`;
      b.clip.play().catch(() => { /* the browser wants a click on ▶ first */ });
    });
    b.clip.addEventListener("error", () => { if (b.clip.getAttribute("src")) b.info.textContent = "that clip could not be made – try again in a moment"; });
    boxes.set(id, b);
    return b;
  }

  async function update(id, b) {
    if (b.busy || Date.now() - b.last < 3000) return;
    b.busy = true;
    b.last = Date.now();
    try {
      const r = await fetch(`api/jobs/${encodeURIComponent(id)}/live`);
      if (!r.ok) return;
      const d = await r.json();
      if (!d.count) return;
      if (d.newest !== b.newest) {
        b.newest = d.newest;
        b.img.src = `api/jobs/${encodeURIComponent(id)}/live/frame/${d.newest}`;
        b.img.classList.remove("hidden");
      }
      // while a clip is being made / played the line above it is left alone
      if (b.clip.classList.contains("hidden") || b.clip.readyState >= 2)
        b.info.textContent = `picture ${d.newest} (at ${clock((d.newest - 1) / d.fps)} of the video) · ${d.count} drawn`;
      // every drawn stretch of at least a second can be played${""}
      const runs = (d.runs || []).filter((x) => x.to - x.from + 1 >= d.fps);
      const key = runs.map((x) => `${x.from}-${x.to}`).join(",");
      if (key !== b.runsKey && (b.clip.paused || b.clip.ended)) {
        b.runsKey = key;
        b.runs.innerHTML = runs.length
          ? `<span class="muted">Play what is drawn so far${d.sound ? " (with the voices)" : ""}:</span> ` + runs.map((x) =>
              `<button type="button" class="ghost small" data-from="${x.from}" data-to="${x.to}" title="Plays this part as a small clip – at most a minute at a time">▶ ${clock((x.from - 1) / d.fps)}–${clock(x.to / d.fps)}</button>`).join(" ")
          : "";
      }
    } catch { /* the server is busy or restarting: the next round tries again */ }
    finally { b.busy = false; }
  }

  function round() {
    const slots = [...document.querySelectorAll("[data-live]")];
    const seen = new Set();
    for (const slot of slots) {
      const id = slot.dataset.live;
      seen.add(id);
      const b = boxes.get(id) || make(id);
      if (b.el.parentElement !== slot) slot.appendChild(b.el);
      update(id, b);
    }
    for (const id of [...boxes.keys()]) if (!seen.has(id)) boxes.delete(id);   // finished / deleted videos
  }

  document.addEventListener("jobs:drawn", round);
  setInterval(round, 3000);
})();
