// 👄 Mouth timing by hand (server: Services/MouthEdit.cs). Opened from 🎞 Scenes of a finished video. Shows one scene:
// its lines, the loudness of the voices and every mouth shape on a time line. Listen (also slowly), drag a shape's
// start, change a shape, add or remove one - then only that scene is drawn again as a new video. The voices are
// never changed. The studio's own timing stays the standard; this is for the places where it is not right.
(() => {
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const COLOURS = { X: "#b9b3c9", A: "#e4572e", B: "#f3a712", C: "#29a36a", D: "#1f7a8c", E: "#7b5ea7", F: "#c2408c", G: "#8d6a3f", H: "#4a6fa5" };
  const MIN_GAP = 0.02;                 // two mouth shapes are at least this far apart (seconds)
  const ROWS = { ruler: 22, lines: 30, loud: 70, cues: 46 };
  const H = ROWS.ruler + ROWS.lines + ROWS.loud + ROWS.cues;

  const dlg = document.createElement("dialog");
  dlg.className = "chardialog mouthdialog";
  dlg.innerHTML = `<form method="dialog" id="mouthForm">
      <h3 id="mouthTitle">👄 Mouth timing</h3>
      <p class="muted">The studio times every mouth shape from the words and the voice by itself. Where a mouth opens late, closes early or
        makes the wrong shape, set it here: <b>listen</b>, <b>drag</b> the left edge of a coloured block to move where that shape starts,
        <b>click</b> a block and choose another shape, <b>double-click</b> to add a shape, then draw the scene again. The voice is not changed.</p>
      <div class="mouthbar">
        <canvas id="mouthFace" width="132" height="100" aria-label="The mouth shape at the playhead"></canvas>
        <div class="mouthctl">
          <div class="row wrap">
            <button type="button" class="primary small" id="mouthPlay">▶ Play</button>
            <button type="button" class="small ghost" id="mouthPlayLine">▶ This line</button>
            <label class="small-text">Speed <select id="mouthSpeed"><option value="1">normal</option><option value="0.5">half</option><option value="0.25">quarter</option></select></label>
            <label class="small-text">Zoom <input type="range" id="mouthZoom" min="80" max="900" step="10" value="260" /></label>
            <span class="muted small-text" id="mouthClock"></span>
          </div>
          <div class="row wrap" id="mouthShapes" role="group" aria-label="Mouth shape of the chosen block"></div>
          <div class="row wrap">
            <button type="button" class="small ghost" id="mouthEarlier" title="The chosen shape starts 20 ms earlier">◀ 20 ms</button>
            <button type="button" class="small ghost" id="mouthLater" title="The chosen shape starts 20 ms later">20 ms ▶</button>
            <button type="button" class="small ghost" id="mouthAdd" title="A new shape at the playhead (also: double-click on the blocks)">＋ Add at the playhead</button>
            <button type="button" class="small ghost" id="mouthDel" title="Remove the chosen shape: the one before it lasts longer (also: the Delete key)">🗑 Remove</button>
            <span class="muted small-text">Whole line:</span>
            <button type="button" class="small ghost" id="mouthLineEarlier" title="Every shape of the line at the playhead 20 ms earlier">◀ 20 ms</button>
            <button type="button" class="small ghost" id="mouthLineLater" title="Every shape of the line at the playhead 20 ms later">20 ms ▶</button>
          </div>
        </div>
      </div>
      <div class="mouthscroll" id="mouthScroll" tabindex="0"><div id="mouthSpacer"></div><canvas id="mouthLine" height="${H}"></canvas></div>
      <p class="muted small-text" id="mouthSel"></p>
      <p id="mouthMsg" class="muted" role="status"></p>
      <div class="actions">
        <button type="button" class="primary" id="mouthSave">🎬 Draw this scene again with this mouth timing</button>
        <button type="button" class="ghost" id="mouthReset">↺ Back to how the video is now</button>
        <button class="ghost">Close</button>
      </div>
    </form>`;
  document.body.appendChild(dlg);
  const $ = (id) => dlg.querySelector(id);
  const scroll = $("#mouthScroll"), cv = $("#mouthLine"), face = $("#mouthFace");
  const st = { job: "", n: 0, d: null, cues: [], sel: -1, pps: 260, t: 0, playing: false, stopAt: 0, drag: null, dirty: false, audio: null };

  // ------------------------------------------------------------------ the mouth pictures (the studio's nine shapes)
  function drawMouth(g, v, w, h) {
    g.clearRect(0, 0, w, h);
    g.fillStyle = "#e9b98a";
    g.fillRect(0, 0, w, h);
    const cx = w / 2, cy = h * 0.52, u = w / 132;
    const lip = "#a8483c", dark = "#4a1a1a", teeth = "#fbf7ee", tongue = "#d9706b";
    const oval = (rx, ry, fill) => { g.beginPath(); g.ellipse(cx, cy, rx * u, ry * u, 0, 0, Math.PI * 2); g.fillStyle = fill; g.fill(); g.lineWidth = 5 * u; g.strokeStyle = lip; g.stroke(); };
    g.lineCap = "round";
    if (v === "X" || v === "A") {
      g.beginPath();
      g.moveTo(cx - 34 * u, cy);
      g.quadraticCurveTo(cx, cy + (v === "X" ? 7 : 0) * u, cx + 34 * u, cy);
      g.lineWidth = (v === "A" ? 9 : 6) * u; g.strokeStyle = lip; g.stroke();
    } else if (v === "B") {
      oval(36, 10, teeth);
      g.beginPath(); g.moveTo(cx - 30 * u, cy); g.lineTo(cx + 30 * u, cy); g.lineWidth = 2 * u; g.strokeStyle = "#c9c2b2"; g.stroke();
    } else if (v === "C") {
      oval(32, 17, dark);
      g.fillStyle = teeth; g.fillRect(cx - 22 * u, cy - 15 * u, 44 * u, 7 * u);
    } else if (v === "D") {
      oval(34, 30, dark);
      g.fillStyle = teeth; g.fillRect(cx - 22 * u, cy - 27 * u, 44 * u, 8 * u);
      g.beginPath(); g.ellipse(cx, cy + 17 * u, 20 * u, 10 * u, 0, 0, Math.PI * 2); g.fillStyle = tongue; g.fill();
    } else if (v === "E") {
      oval(22, 20, dark);
    } else if (v === "F") {
      oval(11, 11, dark);
    } else if (v === "G") {
      oval(30, 13, dark);
      g.fillStyle = teeth; g.fillRect(cx - 22 * u, cy - 11 * u, 44 * u, 12 * u);
      g.beginPath(); g.moveTo(cx - 28 * u, cy + 6 * u); g.quadraticCurveTo(cx, cy + 16 * u, cx + 28 * u, cy + 6 * u); g.lineWidth = 7 * u; g.strokeStyle = lip; g.stroke();
    } else if (v === "H") {
      oval(30, 22, dark);
      g.fillStyle = teeth; g.fillRect(cx - 20 * u, cy - 19 * u, 40 * u, 7 * u);
      g.beginPath(); g.ellipse(cx, cy - 6 * u, 15 * u, 9 * u, 0, 0, Math.PI * 2); g.fillStyle = tongue; g.fill();
    }
    g.fillStyle = "#3a2a22"; g.font = `bold ${15 * u}px sans-serif`; g.textAlign = "left"; g.textBaseline = "top";
    g.fillText(v, 6 * u, 5 * u);
  }

  // ------------------------------------------------------------------ helpers
  const cueAt = (t) => { let i = -1; for (let k = 0; k < st.cues.length; k++) { if (st.cues[k].start <= t + 1e-6) i = k; else break; } return i; };
  const endOf = (i) => (i + 1 < st.cues.length ? st.cues[i + 1].start : st.d.end);
  const lineAt = (t) => st.d.lines.find((l) => t >= l.start - 0.05 && t <= l.end + 0.25) || null;
  const xOf = (t) => (t - st.d.start) * st.pps - scroll.scrollLeft;
  const tOf = (x) => st.d.start + (x + scroll.scrollLeft) / st.pps;
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const fmt = (t) => `${Math.floor(t / 60)}:${(t % 60).toFixed(2).padStart(5, "0")}`;
  const msg = (t) => { $("#mouthMsg").textContent = t || ""; };

  function changed() { st.dirty = true; draw(); }

  // ------------------------------------------------------------------ drawing the time line
  function draw() {
    if (!st.d) return;
    const dpr = window.devicePixelRatio || 1;
    const W = scroll.clientWidth;
    if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) { cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); cv.style.width = W + "px"; cv.style.height = H + "px"; }
    const g = cv.getContext("2d");
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, W, H);
    g.fillStyle = "#faf8ff"; g.fillRect(0, 0, W, H);
    const t0 = tOf(0), t1 = tOf(W);
    // ruler: every 0.1 s a tick, every second a number
    g.fillStyle = "#7a7290"; g.strokeStyle = "#d6cfe6"; g.lineWidth = 1; g.font = "11px sans-serif"; g.textBaseline = "top"; g.textAlign = "left";
    const tick = st.pps >= 300 ? 0.1 : st.pps >= 140 ? 0.5 : 1;
    for (let t = Math.floor(t0 / tick) * tick; t <= t1; t += tick) {
      const x = Math.round(xOf(t)) + 0.5, whole = Math.abs(t - Math.round(t)) < 1e-6;
      g.beginPath(); g.moveTo(x, whole ? 0 : 14); g.lineTo(x, ROWS.ruler); g.stroke();
      if (whole) g.fillText(fmt(t), x + 3, 2);
    }
    // the lines of the scene
    let y = ROWS.ruler;
    for (const l of st.d.lines) {
      const a = xOf(l.start), b = xOf(l.end);
      if (b < 0 || a > W) continue;
      g.fillStyle = l.onScreen ? "#ece6fa" : "#f1f1f1"; g.fillRect(a, y + 2, b - a, ROWS.lines - 4);
      g.save(); g.beginPath(); g.rect(Math.max(0, a), y, Math.min(W, b) - Math.max(0, a), ROWS.lines); g.clip();
      g.fillStyle = "#221b33"; g.font = "12px sans-serif"; g.textBaseline = "middle";
      g.fillText(`${l.speaker}: ${l.text}`, Math.max(a, 0) + 5, y + ROWS.lines / 2);
      g.restore();
    }
    // how loud the voices are
    y += ROWS.lines;
    const env = st.d.loudness, step = st.d.step;
    g.fillStyle = "#c9bfe6";
    const i0 = Math.max(0, Math.floor((t0 - st.d.start) / step)), i1 = Math.min(env.length - 1, Math.ceil((t1 - st.d.start) / step));
    g.beginPath(); g.moveTo(xOf(st.d.start + i0 * step), y + ROWS.loud);
    for (let i = i0; i <= i1; i++) g.lineTo(xOf(st.d.start + i * step), y + ROWS.loud - 2 - env[i] * (ROWS.loud - 6));
    g.lineTo(xOf(st.d.start + i1 * step), y + ROWS.loud); g.closePath(); g.fill();
    // the mouth shapes
    y += ROWS.loud;
    g.font = "bold 13px sans-serif"; g.textBaseline = "middle"; g.textAlign = "center";
    st.cues.forEach((c, i) => {
      const a = xOf(c.start), b = xOf(endOf(i));
      if (b < 0 || a > W) return;
      g.fillStyle = COLOURS[c.value] || "#999"; g.globalAlpha = c.value === "X" ? 0.45 : 1;
      g.fillRect(a, y + 4, Math.max(1, b - a - 1), ROWS.cues - 8);
      g.globalAlpha = 1;
      if (i === st.sel) { g.strokeStyle = "#221b33"; g.lineWidth = 2.5; g.strokeRect(a + 1, y + 4, Math.max(2, b - a - 3), ROWS.cues - 8); }
      if (b - a > 13) { g.fillStyle = c.value === "X" ? "#4a4458" : "#fff"; g.fillText(c.value, (Math.max(a, 0) + Math.min(b, W)) / 2, y + ROWS.cues / 2); }
      // the edge that can be dragged
      g.fillStyle = "#221b33"; g.fillRect(a - 1, y + 2, 2, ROWS.cues - 4);
    });
    // the playhead
    const px = Math.round(xOf(st.t)) + 0.5;
    g.strokeStyle = "#ff3d7f"; g.lineWidth = 2; g.beginPath(); g.moveTo(px, 0); g.lineTo(px, H); g.stroke();
    const now = cueAt(st.t);
    drawMouth(face.getContext("2d"), now >= 0 ? st.cues[now].value : "X", face.width, face.height);
    const ln = lineAt(st.t);
    $("#mouthClock").textContent = `${fmt(st.t)}${ln ? " · " + ln.speaker : ""}`;
    const s = st.cues[st.sel];
    $("#mouthSel").textContent = s
      ? `Chosen: ${st.d.shapes.find((x) => x.id === s.value)?.label || s.value}, from ${fmt(s.start)} for ${Math.round((endOf(st.sel) - s.start) * 1000)} ms.`
      : "Click a coloured block to choose it.";
    dlg.querySelectorAll("[data-shape]").forEach((b) => b.classList.toggle("sel", !!s && b.dataset.shape === s.value));
  }

  function setZoom(pps) {
    const mid = tOf(scroll.clientWidth / 2);
    st.pps = pps;
    $("#mouthSpacer").style.width = Math.ceil((st.d.end - st.d.start) * st.pps) + "px";
    scroll.scrollLeft = Math.max(0, (mid - st.d.start) * st.pps - scroll.clientWidth / 2);
    draw();
  }

  // ------------------------------------------------------------------ listening
  function stop() {
    st.playing = false;
    if (st.audio) st.audio.pause();
    $("#mouthPlay").textContent = "▶ Play";
  }
  function tickPlay() {
    if (!st.playing) return;
    st.t = st.audio.currentTime;
    if (st.t >= st.stopAt || st.audio.ended) { st.t = Math.min(st.t, st.stopAt); stop(); draw(); return; }
    const x = xOf(st.t);
    if (x > scroll.clientWidth * 0.85 || x < 0) scroll.scrollLeft = Math.max(0, (st.t - st.d.start) * st.pps - scroll.clientWidth * 0.2);
    draw();
    requestAnimationFrame(tickPlay);
  }
  async function play(from, to) {
    stop();
    try {
      st.audio.playbackRate = parseFloat($("#mouthSpeed").value) || 1;
      st.audio.currentTime = from;
      st.stopAt = to;
      st.t = from;
      await st.audio.play();
      st.playing = true;
      $("#mouthPlay").textContent = "⏸ Stop";
      requestAnimationFrame(tickPlay);
    } catch { msg("⚠ The voices could not be played."); }
  }

  // ------------------------------------------------------------------ changing the shapes
  function moveStart(i, t) {
    if (i <= 0) return;                                        // the first block starts with the scene
    const lo = st.cues[i - 1].start + MIN_GAP, hi = endOf(i) - MIN_GAP;
    if (hi < lo) return;
    st.cues[i].start = Math.round(clamp(t, lo, hi) * 1000) / 1000;
    changed();
  }
  function addAt(t) {
    const i = cueAt(t);
    if (i < 0 || t - st.cues[i].start < MIN_GAP || endOf(i) - t < MIN_GAP) { msg("There is no room for another shape here – zoom in, or move a neighbour first."); return; }
    const was = st.cues[i].value;
    st.cues.splice(i + 1, 0, { start: Math.round(t * 1000) / 1000, value: was === "X" ? "C" : "X" });
    st.sel = i + 1;
    msg("Added – now choose its shape above.");
    changed();
  }
  function removeSel() {
    if (st.sel <= 0) { if (st.sel === 0) msg("The first block starts with the scene – change its shape instead."); return; }
    st.cues.splice(st.sel, 1);
    // (two equal neighbours are one shape)
    if (st.sel < st.cues.length && st.cues[st.sel].value === st.cues[st.sel - 1].value) st.cues.splice(st.sel, 1);
    st.sel = Math.min(st.sel - 1, st.cues.length - 1);
    changed();
  }
  function shiftLine(dt) {
    const l = lineAt(st.t) || (st.sel >= 0 ? lineAt(st.cues[st.sel].start) : null);
    if (!l) { msg("Put the playhead on a line first (click on the time line)."); return; }
    const idx = st.cues.map((c, i) => i).filter((i) => i > 0 && st.cues[i].start >= l.start - 0.02 && st.cues[i].start <= l.end + 0.25);
    if (!idx.length) return;
    const lo = st.cues[idx[0] - 1].start + MIN_GAP, hi = endOf(idx[idx.length - 1]) - MIN_GAP;
    if (st.cues[idx[0]].start + dt < lo || st.cues[idx[idx.length - 1]].start + dt > hi) { msg("The line's shapes cannot go further that way."); return; }
    for (const i of idx) st.cues[i].start = Math.round((st.cues[i].start + dt) * 1000) / 1000;
    msg(`The mouth of “${l.speaker}” moved ${dt < 0 ? "earlier" : "later"} by 20 ms.`);
    changed();
  }

  const posOf = (e) => { const r = cv.getBoundingClientRect(); return { x: e.clientX - r.left, y: e.clientY - r.top }; };
  const inCues = (y) => y >= H - ROWS.cues;
  function edgeNear(x) {
    let best = -1, d = 6;
    for (let i = 1; i < st.cues.length; i++) { const dx = Math.abs(xOf(st.cues[i].start) - x); if (dx < d) { d = dx; best = i; } }
    return best;
  }
  cv.addEventListener("pointerdown", (e) => {
    if (!st.d) return;
    const { x, y } = posOf(e);
    if (inCues(y)) {
      const edge = edgeNear(x);
      if (edge > 0) { st.drag = { i: edge }; st.sel = edge; cv.setPointerCapture(e.pointerId); draw(); return; }
      st.sel = cueAt(tOf(x));
    }
    if (!st.playing) st.t = clamp(tOf(x), st.d.start, st.d.end);
    draw();
  });
  cv.addEventListener("pointermove", (e) => {
    if (!st.d) return;
    const { x, y } = posOf(e);
    if (st.drag) { moveStart(st.drag.i, tOf(x)); if (!st.playing) st.t = st.cues[st.drag.i].start; return; }
    cv.style.cursor = inCues(y) && edgeNear(x) > 0 ? "ew-resize" : inCues(y) ? "pointer" : "text";
  });
  const endDrag = () => { st.drag = null; };
  cv.addEventListener("pointerup", endDrag);
  cv.addEventListener("pointercancel", endDrag);
  cv.addEventListener("dblclick", (e) => { const { x, y } = posOf(e); if (st.d && inCues(y)) addAt(tOf(x)); });
  scroll.addEventListener("scroll", draw);
  window.addEventListener("resize", () => { if (dlg.open) draw(); });
  dlg.addEventListener("keydown", (e) => {
    if (!st.d || /^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName)) return;
    if (e.key === " ") { e.preventDefault(); $("#mouthPlay").click(); }
    else if (e.key === "Delete") { e.preventDefault(); removeSel(); }
    else if (e.key === "ArrowLeft" && st.sel > 0) { e.preventDefault(); moveStart(st.sel, st.cues[st.sel].start - 0.02); }
    else if (e.key === "ArrowRight" && st.sel > 0) { e.preventDefault(); moveStart(st.sel, st.cues[st.sel].start + 0.02); }
  });

  $("#mouthPlay").addEventListener("click", () => {
    if (st.playing) { stop(); return; }
    play(st.t >= st.d.end - 0.05 ? st.d.start : st.t, st.d.end);
  });
  $("#mouthPlayLine").addEventListener("click", () => {
    const l = lineAt(st.t) || st.d.lines[0];
    if (l) play(Math.max(st.d.start, l.start - 0.15), Math.min(st.d.end, l.end + 0.3));
  });
  $("#mouthSpeed").addEventListener("change", (e) => { if (st.audio) st.audio.playbackRate = parseFloat(e.target.value) || 1; });
  $("#mouthZoom").addEventListener("input", (e) => setZoom(+e.target.value));
  $("#mouthEarlier").addEventListener("click", () => { if (st.sel > 0) moveStart(st.sel, st.cues[st.sel].start - 0.02); else msg("Click a coloured block first."); });
  $("#mouthLater").addEventListener("click", () => { if (st.sel > 0) moveStart(st.sel, st.cues[st.sel].start + 0.02); else msg("Click a coloured block first."); });
  $("#mouthAdd").addEventListener("click", () => addAt(st.t));
  $("#mouthDel").addEventListener("click", removeSel);
  $("#mouthLineEarlier").addEventListener("click", () => shiftLine(-0.02));
  $("#mouthLineLater").addEventListener("click", () => shiftLine(0.02));
  $("#mouthShapes").addEventListener("click", (e) => {
    const b = e.target.closest("[data-shape]");
    if (!b) return;
    if (st.sel < 0) { msg("Click a coloured block first, then its shape."); return; }
    st.cues[st.sel].value = b.dataset.shape;
    changed();
  });
  $("#mouthReset").addEventListener("click", () => { if (!st.dirty || confirm("Throw away what you changed here?")) open(st.job, st.n); });
  dlg.addEventListener("close", stop);
  dlg.addEventListener("cancel", (e) => { if (st.dirty && !confirm("Close without drawing the scene again? What you changed here is lost.")) e.preventDefault(); });

  $("#mouthSave").addEventListener("click", async () => {
    if (!st.d) return;
    const btn = $("#mouthSave");
    btn.disabled = true;
    stop();
    msg("Sending…");
    try {
      const r = await fetch(`api/jobs/${encodeURIComponent(st.job)}/scenes/${st.n}/rerender`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mouth: st.cues.map((c) => ({ start: c.start, value: c.value })) }),
      });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.error || r.status);
      st.dirty = false;
      msg("✅ Added to the list as a new video: only this scene is drawn again, with your mouth timing. The video you opened stays as it is.");
      document.dispatchEvent(new CustomEvent("jobs:changed"));
    } catch (err) {
      msg("⚠ " + err.message);
    } finally {
      btn.disabled = false;
    }
  });

  // ------------------------------------------------------------------ opening
  async function open(job, n) {
    stop();
    Object.assign(st, { job, n, d: null, cues: [], sel: -1, dirty: false });
    $("#mouthTitle").textContent = `👄 Mouth timing – scene ${n}`;
    msg("Loading the scene…");
    if (!dlg.open) dlg.showModal();
    try {
      const r = await fetch(`api/jobs/${encodeURIComponent(job)}/scenes/${n}/mouth`);
      const d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(d.error || r.status);
      st.d = d;
      st.cues = d.cues.map((c) => ({ start: c.start, value: c.value }));
      if (!st.cues.length || st.cues[0].start > d.start + 0.001) st.cues.unshift({ start: d.start, value: "X" });
      st.t = d.lines.length ? Math.max(d.start, d.lines[0].start - 0.1) : d.start;
      st.audio = new Audio(d.audio);
      st.audio.preload = "auto";
      $("#mouthShapes").innerHTML = d.shapes.map((s) => `<button type="button" class="mouthshape" data-shape="${esc(s.id)}" title="${esc(s.label)}">
          <canvas width="66" height="50" data-face="${esc(s.id)}"></canvas><span>${esc(s.id)} · ${esc(s.label.split("–")[0].trim())}</span></button>`).join("");
      dlg.querySelectorAll("[data-face]").forEach((c) => drawMouth(c.getContext("2d"), c.dataset.face, c.width, c.height));
      msg(d.lines.length ? "" : "Nobody speaks in this scene.");
      $("#mouthZoom").value = String(st.pps);
      $("#mouthSpacer").style.width = Math.ceil((d.end - d.start) * st.pps) + "px";
      scroll.scrollLeft = Math.max(0, (st.t - d.start) * st.pps - 40);
      draw();
    } catch (err) {
      msg("⚠ " + err.message);
    }
  }

  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-mouth-job]");
    if (b) open(b.dataset.mouthJob, Number(b.dataset.mouthN));
  });
})();
