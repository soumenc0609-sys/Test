// 🎞 Editing Studio: a multi-track editor inside the website. The project (tracks, clips, keyframes, colour, effects,
// text, audio, camera) is data saved on the server; the preview pictures and the exported video are made from that data
// by the same engine (Renderer2D/studio_engine.py), so the export contains exactly what the preview shows. Original
// files are never changed. Undo / redo here, autosave + version history on the server.
(() => {
  "use strict";
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
  const r3 = (v) => Math.round(v * 1000) / 1000;
  const uid = (p) => p + Math.random().toString(16).slice(2, 10).padEnd(8, "0");
  const HEAD = 176;            // width of the track headers (px)

  const S = {
    catalog: null, pid: null, P: null, media: [], undo: [], redo: [], sel: new Set(), primary: null,
    t: 0, pps: 60, snap: true, view: "edited", adv: false, libTab: "media", inspTab: null, clip: null,
    saveTimer: 0, stillTimer: 0, stillBusy: false, stillAgain: false, stillUrl: null, origUrl: null,
    preview: { hash: null, url: null, task: null }, peaks: {}, pendingSnap: null, playing: false, boxMode: null,
  };
  try { S.adv = localStorage.getItem("avs-ed-adv") === "1"; } catch { /* private */ }

  // ------------------------------------------------------------------------------------------- server
  async function api(url, opt = {}) {
    const o = { ...opt };
    if (o.json !== undefined) {
      o.method = o.method || "POST";
      o.headers = { "Content-Type": "application/json", ...(o.headers || {}) };
      o.body = JSON.stringify(o.json);
      delete o.json;
    }
    const r = await fetch(url, o);
    const ct = r.headers.get("content-type") || "";
    const data = ct.includes("json") ? await r.json() : null;
    if (!r.ok) throw new Error((data && (data.error || data.title)) || `HTTP ${r.status}`);
    return data;
  }
  const toast = (msg, bad) => {
    let el = $("#edToast");
    if (!el) { el = document.createElement("div"); el.id = "edToast"; el.className = "edtoast"; document.body.append(el); }
    el.textContent = msg;
    el.classList.toggle("bad", !!bad);
    el.classList.add("show");
    clearTimeout(el._t);
    el._t = setTimeout(() => el.classList.remove("show"), bad ? 6500 : 3200);
  };
  async function pollTask(task, onTick) {
    let t = task;
    while (t && (t.status === "queued" || t.status === "running")) {
      onTick?.(t);
      await new Promise((r) => setTimeout(r, 700));
      t = await api(`api/edit/tasks/${t.id}`);
    }
    onTick?.(t);
    if (t.status === "failed") throw new Error(t.error || "Failed");
    if (t.status === "cancelled") throw new Error("Stopped.");
    return t;
  }

  // ------------------------------------------------------------------------------------------- project helpers
  const P = () => S.P;
  const media = (id) => S.media.find((m) => m.id === id);
  const clipById = (id) => S.P?.clips.find((c) => c.id === id);
  const trackById = (id) => S.P?.tracks.find((t) => t.id === id);
  const end = (c) => (+c.start || 0) + (+c.dur || 0);
  const duration = () => Math.max(0, ...(S.P?.clips || []).filter((c) => !c.disabled).map(end));
  const fps = () => +S.P?.settings?.fps || 30;
  const W = () => +S.P?.settings?.width || 1920;
  const H = () => +S.P?.settings?.height || 1080;
  const fmt = (t) => {
    t = Math.max(0, t || 0);
    const m = Math.floor(t / 60), s = t - m * 60;
    return `${String(m).padStart(2, "0")}:${s.toFixed(2).padStart(5, "0")}`;
  };
  const visualTypes = ["video", "image", "text", "color"];
  const isVisual = (c) => c && visualTypes.includes(c.type) && trackById(c.track)?.kind !== "audio";
  const selected = () => [...S.sel].map(clipById).filter(Boolean);

  function ensure(o, k, v) { if (o[k] === undefined || o[k] === null) o[k] = v; return o[k]; }
  function normClip(c) {
    ensure(c, "id", uid("c"));
    ensure(c, "start", 0); ensure(c, "dur", 1); ensure(c, "in", 0); ensure(c, "speed", 1);
    ensure(c, "keyframes", {}); ensure(c, "fx", []);
    if (["video", "image", "text", "color"].includes(c.type)) ensure(c, "transform", { x: 0.5, y: 0.5, scale: 1, rotation: 0, opacity: 1 });
    if (["video", "image", "color", "adjust"].includes(c.type)) ensure(c, "color", {});
    if (["video", "audio"].includes(c.type)) ensure(c, "audio", { gain: 0 });
    return c;
  }

  // ---- keyframes (the same maths as the engine)
  function ease(u, k) {
    u = clamp(u, 0, 1);
    if (k === "linear") return u;
    if (k === "in") return u * u;
    if (k === "out") return 1 - (1 - u) * (1 - u);
    if (k === "hold") return 0;
    if (k === "back") { const c = 1.7; u -= 1; return 1 + u * u * ((c + 1) * u + c); }
    return u * u * (3 - 2 * u);
  }
  function kfValue(ks, lt, def) {
    if (!ks || !ks.length) return def;
    ks = [...ks].sort((a, b) => a.t - b.t);
    if (lt <= ks[0].t) return ks[0].v;
    if (lt >= ks[ks.length - 1].t) return ks[ks.length - 1].v;
    for (let i = 0; i < ks.length - 1; i++) {
      const a = ks[i], b = ks[i + 1];
      if (a.t <= lt && lt <= b.t) return a.v + (b.v - a.v) * ease((lt - a.t) / Math.max(1e-6, b.t - a.t), a.ease || "inout");
    }
    return def;
  }
  // ⏱ speed: a clip's plain speed, or its speed curve (keyframed "speed", clip-local time). srcMap(c)(lt) = the source
  // seconds played by clip-local time lt, added up in 1/120 s steps exactly like src_used in studio_engine.py.
  const SPD_STEP = 1 / 120;
  const hasCurve = (c) => (c?.keyframes?.speed?.length || 0) > 0;
  function srcMap(c, ks = c?.keyframes?.speed, upTo = +c?.dur || 0) {
    const sp = +c?.speed || 1;
    if (!ks?.length) return (lt) => lt * sp;
    const sorted = [...ks].sort((a, b) => a.t - b.t);
    const n = Math.ceil(Math.max(upTo, 0) / SPD_STEP) + 2;
    const cum = new Float64Array(n + 1);
    let prev = kfValue(sorted, 0, sp);
    for (let i = 1; i <= n; i++) { const cur = Math.max(0, kfValue(sorted, i * SPD_STEP, sp)); cum[i] = cum[i - 1] + ((prev + cur) / 2) * SPD_STEP; prev = cur; }
    return (lt) => {
      if (lt <= 0) return 0;
      const u = lt / SPD_STEP, i = Math.min(Math.floor(u), n - 1);
      return cum[i] + (cum[i + 1] - cum[i]) * (u - i);
    };
  }
  /** clip-local time at which the clip has played `src` seconds of its source (∞ if never) */
  function timeForSrc(c, src, maxT = 3600) {
    if (!hasCurve(c)) return src / (+c.speed || 1);
    const f = srcMap(c, undefined, Math.min(maxT, Math.max(+c.dur || 0, 1) * 4 + 10));
    let lo = 0, hi = Math.min(maxT, Math.max(+c.dur || 0, 1) * 4 + 10);
    if (f(hi) < src) return Infinity;
    for (let k = 0; k < 40; k++) { const m = (lo + hi) / 2; if (f(m) < src) lo = m; else hi = m; }
    return hi;
  }
  /** cuts a speed curve at clip-local time `at`: [keys of the first part, keys of the second part (from 0)] */
  function cutCurve(c, at) {
    const ks = c.keyframes?.speed;
    if (!ks?.length) return null;
    const v = r3(kfValue(ks, at, +c.speed || 1));
    const a = ks.filter((k) => k.t < at - 1e-4).map((k) => ({ ...k })), b = ks.filter((k) => k.t > at + 1e-4).map((k) => ({ ...k, t: r3(k.t - at) }));
    const ease = [...ks].sort((x, y) => x.t - y.t).filter((k) => k.t <= at).pop()?.ease || "inout";
    a.push({ t: r3(at), v, ease });
    b.unshift({ t: 0, v, ease });
    return [a, b];
  }
  function getPath(obj, path) { return path.split(".").reduce((o, k) => (o == null ? undefined : o[k]), obj); }
  function setPath(obj, path, v) {
    const ks = path.split(".");
    let o = obj;
    // a numeric next step makes a list (colour wheels: balance.shadows.0 → [r, g, b])
    for (let i = 0; i < ks.length - 1; i++) { if (o[ks[i]] == null || typeof o[ks[i]] !== "object") o[ks[i]] = /^\d+$/.test(ks[i + 1]) ? [0, 0, 0] : {}; o = o[ks[i]]; }
    o[ks[ks.length - 1]] = v;
  }
  /** the thing a control edits: "c:<clip>", "t:<track>", "P" (project), "cam" */
  function root(ref) {
    if (ref === "P") return S.P;
    if (ref === "cam") return ensure(S.P, "camera", { zoom: 1, x: 0.5, y: 0.5, rotation: 0, keyframes: {} });
    if (ref.startsWith("c:")) return clipById(ref.slice(2));
    if (ref.startsWith("t:")) return trackById(ref.slice(2));
    return null;
  }
  const localT = (ref) => (ref === "cam" ? S.t : S.t - (+root(ref)?.start || 0));
  /** the value shown in a control (keyframed properties show their value at the playhead) */
  function readCtl(ref, path, kfProp, def) {
    const o = root(ref);
    if (!o) return def;
    if (kfProp && o.keyframes?.[kfProp]?.length) return kfValue(o.keyframes[kfProp], localT(ref), def);
    const v = getPath(o, path);
    return v === undefined || v === null || v === "" ? def : v;
  }
  function writeCtl(ref, path, kfProp, v) {
    const o = root(ref);
    if (!o) return;
    const ks = kfProp && o.keyframes?.[kfProp];
    if (ks && ks.length) { upsertKf(ks, localT(ref), v); return; }
    setPath(o, path, v);
  }
  function upsertKf(ks, lt, v, easeKind) {
    lt = r3(Math.max(0, lt));
    const k = ks.find((x) => Math.abs(x.t - lt) < 0.5 / fps());
    if (k) { k.v = v; if (easeKind) k.ease = easeKind; } else ks.push({ t: lt, v, ease: easeKind || "inout" });
    ks.sort((a, b) => a.t - b.t);
  }

  // ------------------------------------------------------------------------------------------- undo / save
  function snapshot() { return JSON.stringify(S.P); }
  /** one undoable change: fn mutates the project */
  function commit(label, fn) {
    const before = S.pendingSnap || snapshot();
    S.pendingSnap = null;
    if (fn) fn();
    if (snapshot() === before) { refreshAll(); return; }
    S.undo.push({ label, json: before });
    if (S.undo.length > 150) S.undo.shift();
    S.redo = [];
    changed();
  }
  function changed() {
    refreshAll();
    scheduleSave();
    scheduleStill();
  }
  function refreshAll() {
    for (const id of [...S.sel]) if (!clipById(id)) S.sel.delete(id);
    if (S.primary && !clipById(S.primary)) S.primary = [...S.sel].pop() || null;
    renderTimeline();
    renderInspector();
    updateButtons();
  }
  function undo() {
    const u = S.undo.pop();
    if (!u) return;
    S.redo.push({ label: u.label, json: snapshot() });
    S.P = JSON.parse(u.json);
    toast(`↶ Undone: ${u.label}`);
    changed();
  }
  function redo() {
    const r = S.redo.pop();
    if (!r) return;
    S.undo.push({ label: r.label, json: snapshot() });
    S.P = JSON.parse(r.json);
    toast(`↷ Redone: ${r.label}`);
    changed();
  }
  function updateButtons() {
    const u = $("[data-ed='undo']"), r = $("[data-ed='redo']");
    if (u) { u.disabled = !S.undo.length; u.title = S.undo.length ? `Undo: ${S.undo[S.undo.length - 1].label} (Ctrl+Z)` : "Nothing to undo"; }
    if (r) { r.disabled = !S.redo.length; r.title = S.redo.length ? `Redo: ${S.redo[S.redo.length - 1].label} (Ctrl+Y)` : "Nothing to redo"; }
  }
  function scheduleSave(label, snapshotNow) {
    clearTimeout(S.saveTimer);
    $("#edSaved").textContent = "● Unsaved changes";
    S.saveTimer = setTimeout(() => save(label, snapshotNow), snapshotNow ? 0 : 1200);
  }
  async function save(label, snapshotNow) {
    if (!S.pid || !S.P) return;
    try {
      const r = await api(`api/edit/projects/${S.pid}`, { method: "PUT", json: { project: S.P, label, snapshot: !!snapshotNow } });
      $("#edSaved").textContent = `✔ Saved ${new Date(r.saved).toLocaleTimeString()}${r.version ? ` · version ${r.version}` : ""}`;
    } catch (e) {
      $("#edSaved").textContent = "⚠ Not saved: " + e.message;
    }
  }

  // ------------------------------------------------------------------------------------------- preview monitor
  function scheduleStill(delay = 160) {
    clearTimeout(S.stillTimer);
    S.stillTimer = setTimeout(fetchStill, delay);
  }
  async function stillBlob(project, t, mode, w) {
    const r = await fetch(`api/edit/projects/${S.pid}/still`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ project, t, w: w || +$("#edQuality").value || 640, mode }),
    });
    if (!r.ok) { let m = `HTTP ${r.status}`; try { m = (await r.json()).error || m; } catch { /* */ } throw new Error(m); }
    return URL.createObjectURL(await r.blob());
  }
  async function fetchStill() {
    if (!S.pid || !S.P || S.playing) return;
    if (S.stillBusy) { S.stillAgain = true; return; }
    S.stillBusy = true;
    $("#edBusy").classList.remove("hidden");
    try {
      const t = Math.min(S.t, Math.max(0, duration() - 0.5 / fps()));
      if (S.view !== "original") {
        const u = await stillBlob(S.P, t, "edited");
        if (S.stillUrl) URL.revokeObjectURL(S.stillUrl);
        S.stillUrl = u;
        $("#edStill").src = u;
      }
      if (S.view !== "edited") {
        const u = await stillBlob(S.P, t, "original");
        if (S.origUrl) URL.revokeObjectURL(S.origUrl);
        S.origUrl = u;
        (S.view === "original" ? $("#edStill") : $("#edOrig")).src = u;
      }
      $("#edStill").classList.remove("stale");
    } catch (e) {
      toast("Preview: " + e.message, true);
    } finally {
      S.stillBusy = false;
      $("#edBusy").classList.add("hidden");
      if (S.stillAgain) { S.stillAgain = false; fetchStill(); }
    }
    drawBox();
  }
  function setTime(t, still = true) {
    S.t = clamp(t, 0, Math.max(duration(), 0));
    $("#edTime").textContent = `${fmt(S.t)} / ${fmt(duration())}`;
    const ph = $("#edPlayhead");
    if (ph) ph.style.left = HEAD + S.t * S.pps + "px";
    if (still) { scheduleStill(90); renderInspectorValues(); }
  }
  function setView(v) {
    S.view = v;
    $$("[data-ed^='view-']").forEach((b) => b.classList.toggle("on", b.dataset.ed === "view-" + v));
    $("#edOrig").classList.toggle("hidden", v !== "split");
    $("#edSplit").classList.toggle("hidden", v !== "split");
    $("#edSplitLine").classList.toggle("hidden", v !== "split");
    applySplit();
    scheduleStill(0);
  }
  function applySplit() {
    const x = +$("#edSplit").value;
    $("#edOrig").style.clipPath = `inset(0 ${100 - x}% 0 0)`;
    $("#edSplitLine").style.left = x + "%";
  }

  // play = a quick preview video of the edit (made when the edit changed), played from the playhead
  async function play() {
    const v = $("#edVideo");
    if (S.playing) { stopPlay(); return; }
    if (!duration()) return toast("The timeline is empty.");
    const hash = snapshot();
    const btn = $("[data-ed='play']");
    if (S.preview.hash !== hash || !S.preview.url) {
      btn.disabled = true;
      try {
        const task = await api(`api/edit/projects/${S.pid}/render`, { json: { project: S.P, mode: "preview" } });
        const done = await pollTask(task, (t) => { btn.textContent = `⏳ ${t.progress || 0}%`; });
        S.preview = { hash, url: done.result.url };
      } catch (e) {
        toast("Preview video: " + e.message, true);
        return;
      } finally {
        btn.disabled = false;
        btn.textContent = "▶ Play";
      }
    }
    v.src = S.preview.url;
    v.classList.remove("hidden");
    $("#edStill").classList.add("hidden");
    v.currentTime = S.t >= duration() - 0.05 ? 0 : S.t;
    S.playing = true;
    btn.textContent = "⏸ Pause";
    try { await v.play(); } catch { /* user gesture */ }
    const tick = () => {
      if (!S.playing) return;
      setTime(v.currentTime, false);
      if (v.ended) { stopPlay(); return; }
      requestAnimationFrame(tick);
    };
    tick();
  }
  function stopPlay() {
    const v = $("#edVideo");
    S.playing = false;
    v.pause();
    v.classList.add("hidden");
    $("#edStill").classList.remove("hidden");
    $("[data-ed='play']").textContent = "▶ Play";
    setTime(v.currentTime || S.t);
  }

  // the selected picture's frame on the monitor (drag = move, corner = size)
  function screenRect() {
    const scr = $("#edScreen").getBoundingClientRect();
    const ar = W() / H();
    let w = scr.width, h = w / ar;
    if (h > scr.height) { h = scr.height; w = h * ar; }
    return { x: (scr.width - w) / 2, y: (scr.height - h) / 2, w, h };
  }
  function clipBox(c) {
    const lt = S.t - c.start;
    const tr = c.transform || {};
    const x = kfValue(c.keyframes?.x, lt, tr.x ?? 0.5), y = kfValue(c.keyframes?.y, lt, tr.y ?? 0.5);
    const sc = kfValue(c.keyframes?.scale, lt, tr.scale ?? 1), rot = kfValue(c.keyframes?.rotation, lt, tr.rotation ?? 0);
    let sw, sh, base;
    if (c.type === "text") {
      const t = c.text || {};
      const lines = String(t.text || "").split("\n");
      sh = lines.length * (t.size || 64) * 1.35 * H() / 1080;
      sw = Math.max(...lines.map((l) => l.length)) * (t.size || 64) * 0.52 * H() / 1080;
      base = 1;
    } else {
      const m = media(c.media);
      sw = m?.width || W(); sh = m?.height || H();
      base = c.fit === "fill" ? Math.max(W() / sw, H() / sh) : c.fit === "none" ? H() / 1080 : Math.min(W() / sw, H() / sh);
      if (c.type === "color") { sw = W(); sh = H(); base = 1; }
    }
    return { x, y, w: sw * base * sc / W(), h: sh * base * sc / H(), rot };
  }
  function drawBox() {
    const box = $("#edBox");
    const c = S.primary && clipById(S.primary);
    const scr = screenRect();
    if (S.boxMode === "track") { drawNodeOv(); return; }      // the box being drawn for tracking
    // a mask / merge / move node is being placed on the monitor: its handles instead of the clip's frame
    if (drawNodeOv()) { box.classList.add("hidden"); return; }
    if (!c || S.view !== "edited" || S.playing || !(isVisual(c) || (c.type === "effect" && fxDef(c.effect?.name)?.positioned)) || !(S.t >= c.start && S.t < end(c))) {
      box.classList.add("hidden");
      return;
    }
    box.classList.remove("hidden");
    if (c.type === "effect") {
      const e = c.effect || {};
      const s = 26;
      Object.assign(box.style, { left: scr.x + (e.x ?? 0.5) * scr.w - s / 2 + "px", top: scr.y + (e.y ?? 0.5) * scr.h - s / 2 + "px", width: s + "px", height: s + "px", transform: "" });
      box.className = "edbox dot";
      return;
    }
    const b = clipBox(c);
    box.className = "edbox";
    Object.assign(box.style, {
      left: scr.x + (b.x - b.w / 2) * scr.w + "px", top: scr.y + (b.y - b.h / 2) * scr.h + "px",
      // the engine turns + anticlockwise (place_matrix), CSS turns + clockwise
      width: b.w * scr.w + "px", height: b.h * scr.h + "px", transform: `rotate(${-b.rot}deg)`,
    });
  }
  function monitorDrag(e) {
    const c = S.primary && clipById(S.primary);
    const box = $("#edBox");
    if (S.boxMode === "track") return trackBoxDraw(e);
    if (!c || box.classList.contains("hidden") || trackById(c.track)?.locked) return;
    const scr = screenRect();
    const sr = $("#edScreen").getBoundingClientRect();
    const corner = e.target.classList.contains("edbox") && (e.offsetX > box.clientWidth - 16 && e.offsetY > box.clientHeight - 16);
    const x0 = e.clientX, y0 = e.clientY;
    if (e.target !== box) return;           // only when the picture's frame (or the effect's dot) is grabbed
    S.pendingSnap = snapshot();
    const ref = "c:" + c.id;
    const isFx = c.type === "effect";
    const sx = isFx ? (c.effect.x ?? 0.5) : readCtl(ref, "transform.x", "x", 0.5);
    const sy = isFx ? (c.effect.y ?? 0.5) : readCtl(ref, "transform.y", "y", 0.5);
    const ss = isFx ? 0 : readCtl(ref, "transform.scale", "scale", 1);
    const bx = isFx ? null : clipBox(c);
    const cx = sr.left + scr.x + sx * scr.w, cy = sr.top + scr.y + sy * scr.h;
    const d0 = Math.hypot(x0 - cx, y0 - cy) || 1;
    const move = (ev) => {
      const dx = (ev.clientX - x0) / scr.w, dy = (ev.clientY - y0) / scr.h;
      if (isFx) { c.effect.x = r3(clamp(sx + dx, -0.2, 1.2)); c.effect.y = r3(clamp(sy + dy, -0.2, 1.2)); }
      else if (corner) writeCtl(ref, "transform.scale", "scale", r3(clamp(ss * Math.hypot(ev.clientX - cx, ev.clientY - cy) / d0, 0.02, 20)));
      else { writeCtl(ref, "transform.x", "x", r3(sx + dx)); writeCtl(ref, "transform.y", "y", r3(sy + dy)); }
      drawBox();
      renderInspectorValues();
    };
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      commit(corner ? "Resize" : "Move on the picture");
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    e.preventDefault();
  }

  // 🔗 the selected node's shape on the monitor: drag a mask's middle / edges / turn / soft edge,
  // a merge's or move node's frame (middle, corner = size, top = turn), an effect node's dot.
  // Node settings are in the clip's own picture (0..1 of it), so the handles follow the clip's place, size, turn and mirror.
  const OV_TYPES = ["mask", "merge", "transform", "fx"];
  function nodeOvTarget() {
    const c = S.primary && clipById(S.primary);
    if (!c || S.inspTab !== "nodes" || S.view !== "edited" || S.playing || S.boxMode === "track") return null;
    if (!(isVisual(c) || c.type === "text") || !(S.t >= c.start && S.t < end(c))) return null;
    const comp = compOf(c);
    if (!comp || comp.on === false) return null;
    const i = comp.nodes.findIndex((n) => n.id === S.node);
    const n = comp.nodes[i];
    if (!n || !OV_TYPES.includes(n.type)) return null;
    const ref = "c:" + c.id;
    const defs = Object.fromEntries((nodeDef(n.type)?.params || []).map((q) => [q.key, q.def]));
    const val = (k, d) => +readCtl(ref, `comp.nodes.${i}.p.${k}`, `n.${n.id}.${k}`, defs[k] ?? d);
    const set = (k, v) => writeCtl(ref, `comp.nodes.${i}.p.${k}`, `n.${n.id}.${k}`, v);
    return { c, n, i, ref, val, set, shape: n.p?.shape || defs.shape || "ellipse" };
  }
  /** clip picture pixels ↔ monitor pixels (relative to #edScreen) */
  function nodeGeo(c) {
    const scr = screenRect(), b = clipBox(c), tr = c.transform || {};
    const g = { scr, k: scr.w / W(), fw: b.w * W(), fh: b.h * H(), cx: b.x * W(), cy: b.y * H(), th: (-b.rot * Math.PI) / 180,
      fx: tr.flipH ? -1 : 1, fy: tr.flipV ? -1 : 1 };
    g.toS = (px, py) => {
      const lx = (px - g.fw / 2) * g.fx, ly = (py - g.fh / 2) * g.fy;
      const co = Math.cos(g.th), si = Math.sin(g.th);
      return [scr.x + (g.cx + lx * co - ly * si) * g.k, scr.y + (g.cy + lx * si + ly * co) * g.k];
    };
    g.fromS = (sx, sy) => {
      const X = (sx - scr.x) / g.k - g.cx, Y = (sy - scr.y) / g.k - g.cy;
      const co = Math.cos(g.th), si = Math.sin(g.th);
      return [(X * co + Y * si) * g.fx + g.fw / 2, (-X * si + Y * co) * g.fy + g.fh / 2];
    };
    return g;
  }
  /** the shape's points in clip-picture pixels: { C, U, V, … } */
  function nodeShape(t, g) {
    const { n, val } = t;
    const C = [val("x", 0.5) * g.fw, val("y", 0.5) * g.fh];
    if (n.type === "mask") {
      const a = (val("angle", 0) * Math.PI) / 180;
      return { C, U: [Math.cos(a), Math.sin(a)], V: [-Math.sin(a), Math.cos(a)], rx: Math.max(1, (val("w", 0.5) * g.fw) / 2),
        ry: Math.max(1, (val("h", 0.5) * g.fh) / 2), soft: clamp(val("soft", 0.2), 0, 1), M: Math.max(g.fw, g.fh) };
    }
    // merge / move: cv2 turns + anticlockwise
    const r = (val("rotation", 0) * Math.PI) / 180, sc = val("scale", 1);
    return { C, U: [Math.cos(r), -Math.sin(r)], V: [Math.sin(r), Math.cos(r)], rx: (sc * g.fw) / 2, ry: (sc * g.fh) / 2, sc };
  }
  const at2 = (s, u, v) => [s.C[0] + u * s.U[0] + v * s.V[0], s.C[1] + u * s.U[1] + v * s.V[1]];
  function drawNodeOv() {
    let ov = $("#edNodeOv");
    if (!ov) {
      ov = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      ov.id = "edNodeOv";
      ov.setAttribute("class", "ednodeov hidden");
      $("#edScreen")?.appendChild(ov);
    }
    const t = nodeOvTarget();
    ov.classList.toggle("hidden", !t);
    if (!t) { ov.innerHTML = ""; return false; }
    const g = nodeGeo(t.c), s = nodeShape(t, g);
    const P = (p) => g.toS(p[0], p[1]).map((v) => v.toFixed(1)).join(",");
    const poly = (pts, cls, extra = "") => `<polygon class="${cls}" points="${pts.map(P).join(" ")}" ${extra}/>`;
    const line = (a, b, cls) => { const [x1, y1] = g.toS(...a), [x2, y2] = g.toS(...b); return `<line class="${cls}" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}"/>`; };
    // ● move / turn / width / height, ■ size, ◆ soft edge
    const dot = (p, kind, title, cls = "") => {
      const [x, y] = g.toS(...p), a = `class="mh ${cls}" data-mh="${kind}"`, tt = `<title>${title}</title>`;
      if (cls === "sq") return `<rect ${a} x="${x - 6}" y="${y - 6}" width="12" height="12">${tt}</rect>`;
      if (cls === "soft") return `<polygon ${a} points="${x},${y - 8} ${x + 8},${y} ${x},${y + 8} ${x - 8},${y}">${tt}</polygon>`;
      return `<circle ${a} cx="${x}" cy="${y}" r="${cls === "big" ? 8 : 6}">${tt}</circle>`;
    };
    const ring = (r, rect) => rect ? [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([u, v]) => at2(s, u * r * s.rx, v * r * s.ry))
      : Array.from({ length: 72 }, (_, j) => { const a = (j / 72) * Math.PI * 2; return at2(s, Math.cos(a) * r * s.rx, Math.sin(a) * r * s.ry); });
    const off = 28 / g.k;       // the turn handle sits this far out (28 monitor pixels)
    const frame = [[0, 0], [g.fw, 0], [g.fw, g.fh], [0, g.fh]];
    let h = poly(frame, "mframe");
    if (t.n.type === "mask" && t.shape === "linear") {
      const L = s.M * 3, e = 0.5 * Math.max(0.01, s.soft) * s.M;
      h += line(at2(s, 0, -L), at2(s, 0, L), "mline") + line(at2(s, -e, -L), at2(s, -e, L), "mline soft") + line(at2(s, e, -L), at2(s, e, L), "mline soft");
      h += line(s.C, at2(s, -Math.max(e, 40 / g.k), 0), "mline arrow");     // points to the side the mask covers
      const rh = at2(s, 0, -Math.max(off * 2, s.M * 0.15));
      h += line(s.C, rh, "mline thin") + dot(rh, "rot", "Turn") + dot(at2(s, e, 0), "soft", "Soft edge", "soft") + dot(s.C, "move", "Move", "big");
    } else if (t.n.type === "mask") {
      const rect = t.shape === "rect";
      h += poly(ring(1, rect), "mshape mbody", `data-mh="move"`) + poly(ring(Math.max(0.001, 1 - s.soft), rect), "mshape soft");
      const rh = at2(s, 0, -(s.ry + off));
      h += line(at2(s, 0, -s.ry), rh, "mline thin") + dot(rh, "rot", "Turn");
      h += dot(at2(s, s.rx, 0), "w", "Width") + dot(at2(s, 0, s.ry), "h", "Height") + dot(at2(s, s.rx, s.ry), "wh", "Width and height", "sq");
      h += dot(at2(s, -Math.max(0.001, 1 - s.soft) * s.rx, 0), "soft", "Soft edge", "soft") + dot(s.C, "move", "Move", "big");
    } else if (t.n.type === "fx") {
      h += dot(s.C, "move", "Place the effect", "big");
    } else {
      h += poly(ring(1, true), "mshape mbody", `data-mh="move"`);
      const rh = at2(s, 0, -(s.ry + off));
      h += line(at2(s, 0, -s.ry), rh, "mline thin") + dot(rh, "rot", "Turn") + dot(at2(s, s.rx, s.ry), "scale", "Size", "sq") + dot(s.C, "move", "Move", "big");
    }
    ov.innerHTML = h;
    return true;
  }
  function nodeOvDrag(e) {
    const t = nodeOvTarget();
    const kind = e.target.closest("[data-mh]")?.dataset.mh;
    if (!t || !kind || e.button !== 0 || trackById(t.c.track)?.locked) return;
    e.preventDefault();
    S.pendingSnap = snapshot();
    const sr = $("#edScreen").getBoundingClientRect();
    const g = nodeGeo(t.c);
    const fp = (ev) => g.fromS(ev.clientX - sr.left, ev.clientY - sr.top);
    const p0 = fp(e), x0 = t.val("x", 0.5), y0 = t.val("y", 0.5);
    const lin = t.n.type === "mask" && t.shape === "linear", isMask = t.n.type === "mask";
    const norm = (a, snap) => { a = ((((a + 180) % 360) + 360) % 360) - 180; return snap ? Math.round(a / 15) * 15 : Math.round(a * 2) / 2; };
    const move = (ev) => {
      const p = fp(ev), s = nodeShape(t, g);
      const d = [p[0] - s.C[0], p[1] - s.C[1]];
      const pu = d[0] * s.U[0] + d[1] * s.U[1], pv = d[0] * s.V[0] + d[1] * s.V[1];
      const deg = (Math.atan2(d[1], d[0]) * 180) / Math.PI;
      if (kind === "move") {
        t.set("x", r3(clamp(x0 + (p[0] - p0[0]) / g.fw, t.n.type === "fx" ? 0 : -0.5, t.n.type === "fx" ? 1 : 1.5)));
        t.set("y", r3(clamp(y0 + (p[1] - p0[1]) / g.fh, t.n.type === "fx" ? 0 : -0.5, t.n.type === "fx" ? 1 : 1.5)));
      } else if (kind === "w" || kind === "wh") t.set("w", Math.round(clamp((2 * Math.abs(pu)) / g.fw, 0.01, 2) * 100) / 100);
      if (kind === "h" || kind === "wh") t.set("h", Math.round(clamp((2 * Math.abs(pv)) / g.fh, 0.01, 2) * 100) / 100);
      if (kind === "rot") {
        if (isMask) t.set("angle", norm(lin ? deg - 90 : deg + 90, ev.shiftKey));
        else t.set("rotation", norm((Math.atan2(-d[0], -d[1]) * 180) / Math.PI, ev.shiftKey));
      }
      if (kind === "soft") {
        const v = lin ? (2 * Math.max(0, pu)) / s.M : 1 - Math.max(0, -pu) / s.rx;
        t.set("soft", Math.round(clamp(v, lin ? 0.01 : 0, 1) * 100) / 100);
      }
      if (kind === "scale") t.set("scale", Math.round(clamp(Math.hypot(d[0], d[1]) / (0.5 * Math.hypot(g.fw, g.fh)), 0.02, 4) * 100) / 100);
      drawNodeOv();
      renderInspectorValues();
      scheduleStill(140);
    };
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      const what = { move: "Move", w: "Width", h: "Height", wh: "Size", rot: "Turn", soft: "Soft edge", scale: "Size" }[kind];
      commit(`${nodeDef(t.n.type)?.easy || "Node"}: ${what} on the picture`);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  }

  // ------------------------------------------------------------------------------------------- tracks & clips
  const roleName = { video: "Video", background: "Background", characters: "Characters", overlay: "Objects", effects: "Effects", adjust: "Adjustment",
    text: "Text", subtitle: "Subtitles", dialogue: "Dialogue", music: "Music", sfx: "Sound effects", audio: "Audio", narration: "Narration" };
  function addTrack(kind, role, name, belowRoles) {
    const id = uid(kind === "audio" ? "a" : "v").slice(0, 7);
    const t = { id, kind, role, name: name || roleName[role] || role, hidden: false, locked: false, muted: false, volume: 0, duck: role === "music" };
    const tr = S.P.tracks;
    if (kind === "audio") tr.push(t);
    else {
      // new picture tracks go above the existing pictures but under text / subtitles
      const i = tr.findIndex((x) => x.kind === "video" && (belowRoles || ["text", "subtitle"]).includes(x.role));
      const firstAudio = tr.findIndex((x) => x.kind === "audio");
      tr.splice(i >= 0 ? i : firstAudio >= 0 ? firstAudio : tr.length, 0, t);
    }
    return t;
  }
  function free(track, start, dur, except) {
    return !S.P.clips.some((c) => c.track === track.id && c.id !== except && c.start < start + dur - 1e-3 && end(c) > start + 1e-3);
  }
  /** a track of this role with room at [start, start+dur), or a new one */
  function trackFor(kind, role, start, dur) {
    const cand = S.P.tracks.filter((t) => t.kind === kind && t.role === role && !t.locked);
    for (const t of cand) if (free(t, start, dur)) return t;
    const n = S.P.tracks.filter((t) => t.kind === kind && t.role === role).length;
    return addTrack(kind, role, (roleName[role] || role) + (n ? " " + (n + 1) : ""));
  }
  function defaultTrackRole(m) {
    if (m.kind === "audio") return /music|song|bgm/i.test(m.name) ? "music" : m.source === "recording" || /voice|record|dialog/i.test(m.name) ? "dialogue" : "sfx";
    if (m.source === "character" || m.role === "characters") return "characters";
    if (m.kind === "image" && m.role === "environment") return "background";
    if (m.kind === "image") return "overlay";
    return S.P.clips.some((c) => trackById(c.track)?.role === "video" || trackById(c.track)?.role === "background") ? "overlay" : "video";
  }
  /** a media item → a new clip at time `at` */
  function clipFromMedia(m, at, opts = {}) {
    const role = opts.role || defaultTrackRole(m);
    const kind = m.kind === "audio" || ["dialogue", "music", "sfx", "audio", "narration"].includes(role) ? "audio" : "video";
    let dur = opts.dur || (m.kind === "image" ? 5 : m.duration || 5);
    // background music longer than the picture ends with the picture (it fades out there)
    const picEnd = Math.max(0, ...S.P.clips.filter((c) => ["video", "image"].includes(c.type) && trackById(c.track)?.kind === "video" && !trackById(c.track)?.hidden).map(end));
    const fitMusic = role === "music" && m.kind === "audio" && picEnd > at + 1 && dur > picEnd - at;
    if (fitMusic) dur = r3(picEnd - at);
    const t = opts.track ? trackById(opts.track) : trackFor(kind, role, at, dur);
    const c = normClip({
      id: uid("c"), track: t.id, type: kind === "audio" ? "audio" : m.kind === "image" ? "image" : "video", media: m.id, name: m.name,
      start: r3(at), dur: r3(dur), in: 0, speed: 1,
      fit: role === "background" || role === "video" ? (m.kind === "image" ? "fill" : "fit") : "fit",
      transform: { x: 0.5, y: 0.5, scale: role === "overlay" ? 0.4 : 1, rotation: 0, opacity: 1, ...(opts.transform || {}) },
      loop: !!opts.loop,
    });
    if (kind === "audio" && m.kind === "video") c.type = "video";      // the sound of a video, on an audio track
    if (fitMusic) { c.audio.fadeOut = 2; toast("The music was shortened to the end of the picture (it fades out there) – drag its end to change that."); }
    S.P.clips.push(c);
    return c;
  }
  function select(id, add) {
    if (!add) S.sel.clear();
    if (id) {
      if (add && S.sel.has(id)) S.sel.delete(id); else S.sel.add(id);
      // grouped clips are selected together
      const g = clipById(id)?.group;
      if (g) S.P.clips.filter((c) => c.group === g).forEach((c) => S.sel.add(c.id));
    }
    S.primary = id && S.sel.has(id) ? id : [...S.sel].pop() || null;
    // the 🔗 node panel stays open from clip to clip (like the Fusion page); other tabs start at the first one
    if (S.inspTab !== "nodes") S.inspTab = null;
    S.spdPt = null;
    renderTimeline();
    renderInspector();
    drawBox();
  }

  // edit operations
  function splitAt(t) {
    const targets = (S.sel.size ? selected() : S.P.clips.filter((c) => !trackById(c.track)?.locked)).filter((c) => c.start < t - 1e-3 && end(c) > t + 1e-3);
    if (!targets.length) return toast("Put the playhead over a clip to cut it there.");
    commit("Split", () => {
      for (const c of targets) {
        const b = JSON.parse(JSON.stringify(c));
        b.id = uid("c");
        const cut = t - c.start;
        b.start = r3(t);
        b.dur = r3(c.dur - cut);
        // source used before the cut (with a ⏱ speed curve: added up along the curve)
        const f = srcMap(c), used = f(cut), all = f(c.dur);
        b.in = r3((+c.in || 0) + (c.reverse ? 0 : used));
        if (c.reverse) c.in = r3((+c.in || 0) + all - used);
        b.transition = null;
        const curve = cutCurve(c, cut);
        // keyframes: each part keeps its own (times are relative to the part)
        for (const [k, ks] of Object.entries(b.keyframes || {})) b.keyframes[k] = ks.filter((x) => x.t >= cut).map((x) => ({ ...x, t: r3(x.t - cut) }));
        for (const [k, ks] of Object.entries(c.keyframes || {})) c.keyframes[k] = ks.filter((x) => x.t <= cut);
        if (curve) { c.keyframes.speed = curve[0]; b.keyframes.speed = curve[1]; }
        c.dur = r3(cut);
        S.P.clips.push(b);
      }
    });
  }
  function deleteSel(ripple) {
    const cs = selected();
    if (!cs.length) return;
    commit(ripple ? "Ripple delete" : "Delete", () => {
      for (const c of cs) {
        S.P.clips = S.P.clips.filter((x) => x.id !== c.id);
        if (ripple) for (const x of S.P.clips) if (x.track === c.track && x.start >= end(c) - 1e-3) x.start = r3(x.start - c.dur);
      }
      S.sel.clear();
    });
  }
  function duplicateSel() {
    const cs = selected();
    if (!cs.length) return;
    commit("Duplicate", () => {
      S.sel.clear();
      const span = Math.max(...cs.map(end)) - Math.min(...cs.map((c) => c.start));
      for (const c of cs) {
        const d = JSON.parse(JSON.stringify(c));
        d.id = uid("c");
        d.start = r3(c.start + span);
        const t = trackById(c.track);
        if (!free(t, d.start, d.dur)) d.track = trackFor(t.kind, t.role, d.start, d.dur).id;
        S.P.clips.push(d);
        S.sel.add(d.id);
      }
      S.primary = [...S.sel].pop();
    });
  }
  function copySel() {
    const cs = selected();
    if (!cs.length) return;
    S.clipboard = JSON.parse(JSON.stringify(cs));
    toast(`${cs.length} clip(s) copied`);
  }
  function paste() {
    if (!S.clipboard?.length) return toast("Nothing copied yet.");
    commit("Paste", () => {
      const t0 = Math.min(...S.clipboard.map((c) => c.start));
      S.sel.clear();
      for (const c0 of S.clipboard) {
        const c = JSON.parse(JSON.stringify(c0));
        c.id = uid("c");
        c.start = r3(S.t + (c0.start - t0));
        let t = trackById(c.track);
        if (!t) t = trackFor(c.type === "audio" ? "audio" : "video", c.type === "audio" ? "sfx" : "overlay", c.start, c.dur);
        if (!free(t, c.start, c.dur)) t = trackFor(t.kind, t.role, c.start, c.dur);
        c.track = t.id;
        S.P.clips.push(c);
        S.sel.add(c.id);
      }
      S.primary = [...S.sel].pop();
    });
  }
  function groupSel() {
    const cs = selected();
    if (cs.length < 1) return;
    const grouped = cs.every((c) => c.group && c.group === cs[0].group);
    commit(grouped ? "Ungroup" : "Group", () => {
      const g = grouped ? null : uid("g");
      cs.forEach((c) => { c.group = g; });
    });
    toast(grouped ? "Ungrouped" : `${cs.length} clips grouped – they move together`);
  }
  function freezeFrame() {
    const c = selected().find((x) => x.type === "video" && S.t >= x.start && S.t < end(x))
      || S.P.clips.find((x) => x.type === "video" && trackById(x.track)?.kind === "video" && !trackById(x.track)?.hidden && S.t >= x.start && S.t < end(x));
    if (!c) return toast("Put the playhead over a video clip.");
    commit("Freeze frame", () => {
      const at = S.t - c.start;
      const f = srcMap(c);
      const src = (+c.in || 0) + (c.reverse ? f(c.dur) - f(at) : f(at));
      const curve = cutCurve(c, at);
      // cut, hold 2 s of the picture at the playhead, then the rest continues
      const rest = JSON.parse(JSON.stringify(c));
      rest.id = uid("c");
      rest.start = r3(S.t + 2);
      rest.dur = r3(c.dur - at);
      rest.in = r3(c.reverse ? +c.in || 0 : src);
      rest.transition = null;
      // keyframes: each part keeps its own (times relative to the part), like Split
      for (const [k, ks] of Object.entries(rest.keyframes || {})) rest.keyframes[k] = ks.filter((x) => x.t >= at).map((x) => ({ ...x, t: r3(x.t - at) }));
      if (curve) rest.keyframes.speed = curve[1];
      const hold = JSON.parse(JSON.stringify(c));
      hold.id = uid("c");
      hold.start = r3(S.t);
      hold.dur = 2;
      hold.in = r3(src);
      hold.freeze = true;
      hold.transition = null;
      hold.name = (c.name || "Clip") + " (freeze)";
      if (hold.keyframes) delete hold.keyframes.speed;
      if (c.reverse) c.in = r3(src);
      for (const [k, ks] of Object.entries(c.keyframes || {})) c.keyframes[k] = ks.filter((x) => x.t <= at);
      if (curve) c.keyframes.speed = curve[0];
      c.dur = r3(at);
      for (const x of S.P.clips) if (x.track === c.track && x.start >= S.t - 1e-3 && x !== c) x.start = r3(x.start + 2);
      S.P.clips.push(hold, rest);
    });
  }
  function addMarker() {
    commit("Marker", () => {
      ensure(S.P, "markers", []).push({ t: r3(S.t), name: `Marker ${S.P.markers.length + 1}`, color: "#4fc3f7" });
    });
  }

  // ------------------------------------------------------------------------------------------- timeline
  function rowHeight(t) { return t.kind === "audio" ? 48 : ["text", "subtitle", "effects", "adjust"].includes(t.role) ? 36 : 56; }
  function displayTracks() {
    const v = S.P.tracks.filter((t) => t.kind !== "audio").slice().reverse();
    const a = S.P.tracks.filter((t) => t.kind === "audio");
    return [...v, ...a];
  }
  function renderTimeline() {
    const box = $("#edTimeline");
    if (!S.P) { box.innerHTML = ""; return; }
    const total = Math.max(duration() + 8, 20);
    const width = total * S.pps;
    const step = [0.5, 1, 2, 5, 10, 15, 30, 60, 120].find((s) => s * S.pps >= 70) || 300;
    let ruler = "";
    for (let t = 0; t <= total; t += step) ruler += `<span class="tick" style="left:${t * S.pps}px">${fmt(t).replace(/\.00$/, "")}</span>`;
    for (const m of S.P.markers || [])
      ruler += `<span class="mark" style="left:${m.t * S.pps}px;border-color:${esc(m.color || "#f5b301")}" title="${esc(m.name)}${m.note ? " – " + esc(m.note) : ""}" data-marker="${m.t}"></span>`;
    const rows = displayTracks().map((t) => {
      const h = rowHeight(t);
      const clips = S.P.clips.filter((c) => c.track === t.id).map((c) => clipHtml(c, t)).join("");
      const vIdx = S.P.tracks.filter((x) => x.kind === t.kind).indexOf(t) + 1;
      return `<div class="row ${t.kind} ${t.hidden ? "off" : ""} ${t.locked ? "locked" : ""}" style="height:${h}px" data-track="${t.id}">
        <div class="thead" style="width:${HEAD}px" title="${esc(roleName[t.role] || t.role)} track">
          <span class="tname" data-trename="${t.id}">${t.kind === "audio" ? "A" : "V"}${vIdx} · ${esc(t.name || roleName[t.role])}</span>
          <span class="tbtns">
            ${t.kind === "audio"
              ? `<button type="button" class="${t.muted ? "on" : ""}" data-tmute="${t.id}" title="Mute">🔇</button><button type="button" class="${t.solo ? "on" : ""}" data-tsolo="${t.id}" title="Solo (only this track is heard)">S</button>`
              : `<button type="button" class="${t.hidden ? "on" : ""}" data-thide="${t.id}" title="Hide">👁</button>`}
            <button type="button" class="${t.locked ? "on" : ""}" data-tlock="${t.id}" title="Lock">🔒</button>
            <button type="button" data-tmenu="${t.id}" title="Track options">⋯</button>
          </span>
        </div>
        <div class="lane" style="width:${width}px" data-lane="${t.id}">${clips}</div>
      </div>`;
    }).join("");
    box.innerHTML = `<div class="tlin" style="width:${HEAD + width}px">
      <div class="ruler" style="padding-left:${HEAD}px"><div class="rin" style="width:${width}px" data-ruler>${ruler}</div></div>
      ${rows}
      <div id="edPlayhead" class="playhead" style="left:${HEAD + S.t * S.pps}px"></div>
    </div>`;
    $$(".clip canvas", box).forEach(drawWave);
    $("#edTime").textContent = `${fmt(S.t)} / ${fmt(duration())}`;
  }
  function clipHtml(c, t) {
    const m = media(c.media);
    const sel = S.sel.has(c.id);
    const kfs = Object.values(c.keyframes || {}).flat().map((k) => k.t);
    const diamonds = [...new Set(kfs.map((x) => r3(x)))].filter((x) => x <= c.dur).map((x) => `<i class="kf" style="left:${x * S.pps}px"></i>`).join("");
    const icon = { video: "🎬", image: "🖼", audio: "🔊", text: "🔤", effect: "✨", adjust: "🎨", color: "🟪" }[c.type] || "▪";
    const badges = [
      hasCurve(c) ? "⏱" : c.speed && c.speed !== 1 ? `${c.speed}×` : "", c.matte?.key && c.matte.on !== false ? "🪄" : "", c.reverse ? "⇆" : "", c.freeze ? "❄" : "", c.loop ? "↻" : "",
      (c.fx || []).length ? "fx" : "", c.key?.type && c.key.type !== "none" ? "key" : "", c.audio?.mute ? "🔇" : "",
      c.color && Object.keys(c.color).length ? "🎨" : "", c.comp?.nodes?.length && c.comp.on !== false ? "🔗" : "",
    ].filter(Boolean).join(" ");
    const label = c.type === "text" ? (c.text?.text || "").replace(/\n/g, " ") : c.type === "effect" ? fxDef(c.effect?.name)?.easy || c.effect?.name : c.name || m?.name || c.type;
    const wave = (c.type === "audio" || (c.type === "video" && t.kind === "audio")) && m?.hasAudio ? `<canvas data-wave="${c.media}" data-cid="${c.id}"></canvas>` : "";
    const trans = c.transition?.type && c.transition.type !== "none" ? `<i class="tr" style="width:${(c.transition.dur || 0.8) * S.pps}px" title="Transition: ${esc(c.transition.type)}"></i>` : "";
    const missing = c.media && !m ? " missing" : "";
    return `<div class="clip ${c.type}${sel ? " sel" : ""}${c.disabled ? " dis" : ""}${missing}" data-cid="${c.id}" style="left:${c.start * S.pps}px;width:${Math.max(4, c.dur * S.pps)}px" title="${esc(label)} · ${fmt(c.start)} → ${fmt(end(c))}">
      ${trans}${wave}<span class="cl">${icon} ${esc(label)}</span>${badges ? `<span class="cb">${esc(badges)}</span>` : ""}${diamonds}
      <i class="h-l" data-trim="l"></i><i class="h-r" data-trim="r"></i></div>`;
  }
  async function drawWave(cv) {
    const id = cv.dataset.wave;
    const c = clipById(cv.dataset.cid);
    if (!c) return;
    if (!S.peaks[id]) {
      S.peaks[id] = api(`api/edit/projects/${S.pid}/media/${id}/peaks`).catch(() => null);
    }
    const pk = await S.peaks[id];
    if (!pk || !cv.isConnected) return;
    const w = Math.max(4, Math.round(c.dur * S.pps)), h = cv.parentElement.clientHeight - 4;
    cv.width = Math.min(w, 16000);
    cv.height = h;
    const g = cv.getContext("2d");
    g.fillStyle = "rgba(255,255,255,.55)";
    const per = pk.perSecond, vals = pk.values, f = srcMap(c), all = f(c.dur);
    for (let x = 0; x < cv.width; x++) {
      const lt = (x * c.dur) / cv.width;
      const t = (+c.in || 0) + (c.reverse ? all - f(lt) : f(lt));
      const v = vals[Math.floor(t * per)] || 0;
      const vh = (v / 100) * (h - 2);
      g.fillRect(x, (h - vh) / 2, 1, Math.max(1, vh));
    }
  }

  // pointer: select, move, trim, scrub
  function tlPointer(e) {
    if (e.button !== 0) return;
    const box = $("#edTimeline");
    const rect = box.querySelector(".tlin").getBoundingClientRect();
    const xToT = (cx) => (cx - rect.left - HEAD) / S.pps;
    if (e.target.closest("[data-ruler]") || (e.target.closest(".lane") && !e.target.closest(".clip"))) {
      if (!e.target.closest(".clip") && !e.shiftKey) select(null);
      const scrub = (ev) => setTime(xToT(ev.clientX));
      scrub(e);
      const up = () => { window.removeEventListener("pointermove", scrub); window.removeEventListener("pointerup", up); };
      window.addEventListener("pointermove", scrub);
      window.addEventListener("pointerup", up);
      return;
    }
    const el = e.target.closest(".clip");
    if (!el) return;
    const c = clipById(el.dataset.cid);
    if (!c) return;
    if (!S.sel.has(c.id) || e.shiftKey || e.ctrlKey) select(c.id, e.shiftKey || e.ctrlKey);
    if (trackById(c.track)?.locked) return toast("This track is locked 🔒");
    const trim = e.target.dataset.trim;
    const x0 = e.clientX, y0 = e.clientY;
    const moving = trim ? [c] : selected().filter((x) => !trackById(x.track)?.locked);
    const orig = moving.map((x) => ({ c: x, start: x.start, dur: x.dur, in: +x.in || 0, track: x.track }));
    const before = snapshot();
    let changedAny = false;
    const snaps = () => {
      const pts = [0, S.t, ...(S.P.markers || []).map((m) => m.t)];
      for (const x of S.P.clips) if (!moving.includes(x)) pts.push(x.start, end(x));
      return pts;
    };
    const pts = snaps();
    const snapT = (t) => {
      if (!S.snap) return t;
      const th = 8 / S.pps;
      let best = t, bd = th;
      for (const p of pts) if (Math.abs(p - t) < bd) { bd = Math.abs(p - t); best = p; }
      return best;
    };
    const mdur = (x) => (media(x.media)?.duration || 0);
    const move = (ev) => {
      const dt = (ev.clientX - x0) / S.pps;
      if (Math.abs(ev.clientX - x0) + Math.abs(ev.clientY - y0) > 3) changedAny = true;
      if (!changedAny) return;
      if (trim === "l") {
        const o = orig[0];
        // ⏱ with a speed curve the curve stays on the same picture: it moves with the cut, and the cut part is added up along it
        const ks0 = o.speedKs || (o.speedKs = hasCurve(c) ? JSON.parse(JSON.stringify(c.keyframes.speed)) : null);
        const sp0 = ks0 ? +kfValue(ks0, 0, +c.speed || 1) : +c.speed || 1;
        let ns = snapT(o.start + dt);
        ns = clamp(ns, Math.max(0, o.start - (c.loop || c.type !== "video" && c.type !== "audio" ? 1e9 : o.in / sp0)), o.start + o.dur - 0.05);
        const d = ns - o.start;
        c.start = r3(ns); c.dur = r3(o.dur - d);
        if (ks0) {
          if (d >= 0) { const cut = cutCurve({ ...c, keyframes: { speed: ks0 } }, d); c.keyframes.speed = cut[1]; }
          else c.keyframes.speed = [{ t: 0, v: r3(sp0), ease: "linear" }, ...ks0.map((k) => ({ ...k, t: r3(k.t - d) }))];
        }
        const used = d >= 0 ? (ks0 ? srcMap({ ...c, keyframes: { speed: ks0 } }, ks0, d)(d) : d * (c.speed || 1)) : d * sp0;
        if (c.type === "video" || c.type === "audio") c.in = r3(Math.max(0, o.in + (c.reverse ? 0 : used)));
      } else if (trim === "r") {
        const o = orig[0];
        let ne = snapT(o.start + o.dur + dt);
        const limit = (c.type === "video" || c.type === "audio") && !c.loop && !c.freeze && mdur(c) ? o.start + timeForSrc({ ...c, dur: o.dur }, mdur(c) - o.in) : 1e9;
        ne = clamp(ne, o.start + 0.05, limit);
        c.dur = r3(ne - o.start);
        // played backwards: the end of the clip is the start of the source, so the cut moves the source in point
        if (c.reverse && (c.type === "video" || c.type === "audio")) { const f = srcMap(c, undefined, Math.max(o.dur, c.dur)); c.in = r3(Math.max(0, o.in + f(o.dur) - f(c.dur))); }
      } else {
        // the lead clip snaps; the others follow
        const lead = orig.find((o) => o.c === c);
        let ns = Math.max(0, lead.start + dt);
        const s1 = snapT(ns), s2 = snapT(ns + lead.dur) - lead.dur;
        ns = Math.abs(s1 - ns) <= Math.abs(s2 - ns) ? s1 : s2;
        const d = ns - lead.start;
        // vertical: to another track of the same kind
        const row = document.elementFromPoint(ev.clientX, ev.clientY)?.closest(".row");
        const target = row && trackById(row.dataset.track);
        for (const o of orig) {
          o.c.start = r3(Math.max(0, o.start + d));
          if (moving.length === 1 && target && target.kind === trackById(o.track).kind && !target.locked) o.c.track = target.id;
        }
      }
      // fast visual update without rebuilding everything
      for (const o of orig) {
        const ce = $(`.clip[data-cid="${o.c.id}"]`);
        if (ce && ce.parentElement.dataset.lane === o.c.track) { ce.style.left = o.c.start * S.pps + "px"; ce.style.width = Math.max(4, o.c.dur * S.pps) + "px"; }
        else renderTimeline();
      }
    };
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      if (!changedAny) return;
      // no overlaps on one track: a clip dropped on another one goes to a free track of its kind
      for (const o of orig) {
        const t = trackById(o.c.track);
        if (!free(t, o.c.start, o.c.dur, o.c.id) && !trim) o.c.track = trackFor(t.kind, t.role, o.c.start, o.c.dur).id;
        else if (!free(t, o.c.start, o.c.dur, o.c.id) && trim) Object.assign(o.c, { start: o.start, dur: o.dur, in: o.in });
      }
      S.pendingSnap = before;
      commit(trim ? "Trim" : "Move");
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    e.preventDefault();
  }

  // ------------------------------------------------------------------------------------------- inspector
  const fxDef = (id) => S.catalog?.effects.find((e) => e.id === id);
  function tabsFor(c) {
    if (!c) return [["project", "🎞 Project"], ["color", "🎨 Whole video"], ["camera", "🎥 Camera"], ["sound", "🔊 Master sound"]];
    const t = trackById(c.track);
    if (c.type === "effect") return [["effect", "✨ Effect"], ["motion", "🎯 Animate"]];
    if (c.type === "adjust") return [["color", "🎨 Colour"], ["layerfx", "✨ Effects"]];
    if (c.type === "text") return [["text", "🔤 Text"], ["motion", "🎯 Motion"], ["layerfx", "✨ Effects"], ["nodes", "🔗 Nodes"], ["trans", "🔀 Transition"]];
    if (c.type === "audio" || t?.kind === "audio") return [["audio", "🔊 Audio"], ["clip", "✂ Clip"]];
    const tabs = [["clip", "✂ Clip"], ["color", "🎨 Colour"], ["layerfx", "✨ Effects"], ["bg", "🏞 Background"], ["motion", "🎯 Motion"], ["nodes", "🔗 Nodes"]];
    if (c.type === "video" && media(c.media)?.hasAudio) tabs.push(["audio", "🔊 Audio"]);
    tabs.push(["trans", "🔀 Transition"]);
    return tabs;
  }

  // ------------------------------------------------------------------------------------------- 🔗 node compositor
  // The clip's picture is built by a small node graph (Renderer2D/studio_nodes.py), shown in the panel over the
  // timeline: drag a node to move it, drag from a node's ● output to another node's input to connect them, click a
  // connected input to disconnect it. The selected node's settings are in the inspector (◆ animates them).
  const nodeDef = (type) => S.catalog?.nodes?.find((n) => n.id === type);
  const NODE_W = 150, PORT_COL = { img: "#e8b931", bg: "#e8b931", fg: "#3fc46b", mask: "#a66cff" };
  const PORT_NAME = { img: "picture", bg: "back", fg: "front", mask: "mask" };
  const nodeH = (n) => 34 + Math.max(1, (nodeDef(n.type)?.inputs || []).length) * 18;
  function compOf(c) { return c?.comp?.nodes?.length ? c.comp : null; }
  function newNode(type, x, y, p = {}, ins = {}, id = null) {
    const d = nodeDef(type);
    const def = {};
    for (const q of d?.params || []) if (q.def !== null && q.def !== "" && q.def !== false) def[q.key] = q.def;
    return { id: id || (type === "in" || type === "out" ? type : uid("n")), type, x, y, p: { ...def, ...p }, in: ins };
  }
  /** a template's node: named after its type, so the template can wire them by name ("key" → "merge") */
  const T = (type, x, y, p, ins) => newNode(type, x, y, p, ins, type);
  /** ready-made graphs: [easy name, tip, builder(clip) → nodes] */
  const NODE_TEMPLATES = [
    ["empty", "⬜ Start empty", "Only this clip → result: add nodes yourself", () => [T("in", 20, 60), T("out", 420, 60, {}, { img: "in" })]],
    ["green", "🟩 Green screen + new background", "Removes the green and puts a picture behind", (bgId) => [
      T("in", 20, 20), T("key", 200, 20, { type: "chroma" }, { img: "in" }), bgSource(bgId, 200, 130),
      T("merge", 380, 70, {}, { bg: "bg", fg: "key" }), T("out", 560, 70, {}, { img: "merge" })]],
    ["sky", "🌄 Replace the sky", "Takes out the sky colour and puts a new sky behind", (bgId) => [
      T("in", 20, 20), T("key", 200, 20, { type: "color", color: "#6fa8dc", similarity: 0.3 }, { img: "in" }), bgSource(bgId, 200, 130),
      T("merge", 380, 70, {}, { bg: "bg", fg: "key" }), T("out", 560, 70, {}, { img: "merge" })]],
    ["spot", "🔦 Spotlight", "Darker outside a soft circle", () => [
      T("in", 20, 20), T("mask", 20, 120, { shape: "ellipse", w: 0.6, h: 0.75, soft: 0.6, invert: true }),
      T("grade", 220, 50, { exposure: -1.2, saturation: -0.3 }, { img: "in", mask: "mask" }), T("out", 420, 50, {}, { img: "grade" })]],
    ["focus", "🎯 Blur around the middle", "Sharp in a circle, blurred outside it", () => [
      T("in", 20, 20), T("mask", 20, 120, { shape: "ellipse", w: 0.55, h: 0.7, soft: 0.5, invert: true }),
      T("blur", 220, 50, { size: 0.35 }, { img: "in", mask: "mask" }), T("out", 420, 50, {}, { img: "blur" })]],
    ["pip", "📺 Picture in picture", "The clip small, over a colour or another picture", (bgId) => [
      T("in", 20, 20), bgSource(bgId, 20, 120, true), T("merge", 220, 60, { scale: 0.42, x: 0.72, y: 0.32 }, { bg: "bg", fg: "in" }),
      T("glow", 400, 60, { threshold: 0.75, strength: 0.4 }, { img: "merge" }), T("out", 580, 60, {}, { img: "glow" })]],
    ["fogbottom", "🌫 Fog only low down", "A library effect limited by a mask", () => [
      T("in", 20, 20), T("mask", 20, 120, { shape: "linear", angle: -90, y: 0.55, soft: 0.35 }),
      T("fx", 220, 50, { name: "fog", intensity: 0.8 }, { img: "in", mask: "mask" }), T("out", 420, 50, {}, { img: "fx" })]],
    ["dream", "✨ Dreamy glow", "Bright parts shine softly", () => [
      T("in", 20, 40), T("glow", 200, 40, { threshold: 0.55, size: 0.5, strength: 1 }, { img: "in" }), T("out", 380, 40, {}, { img: "glow" })]],
    ["cut", "⬭ Cut out a shape", "Only a soft oval of the clip stays", () => [
      T("in", 20, 20), T("mask", 20, 120, { shape: "ellipse", w: 0.5, h: 0.8, soft: 0.15 }),
      T("matte", 220, 50, {}, { img: "in", mask: "mask" }), T("out", 420, 50, {}, { img: "matte" })]],
  ];
  function bgSource(bgId, x, y, gradient) {
    const n = bgId ? newNode("media", x, y, { media: bgId, fit: "fill" }) : newNode("solid", x, y, gradient ? { color: "#1e2a4a", color2: "#6c7fb8" } : { color: "#2f6fb0", color2: "#bfe0ff" });
    n.id = "bg";
    return n;
  }
  function nodesPanel(c, ref) {
    const comp = compOf(c);
    const tpl = `<div class="looks">${NODE_TEMPLATES.map(([k, l, tip]) => `<button type="button" class="look" data-ntpl="${k}" title="${esc(tip)}">${esc(l)}</button>`).join("")}</div>`;
    const pics = S.media.filter((m) => m.kind !== "audio" && m.id !== c.media);
    if (!comp) {
      return sec("🔗 Build this clip with nodes", `<p class="muted">Nodes are small steps joined by wires – like the Fusion page of DaVinci Resolve. Pick a start:</p>${tpl}
        ${pics.length ? `<label class="sel"><span class="lbl">Picture for “new background / sky / picture in picture”<small class="pro">Background source</small></span><select id="edNodeBg">${pics.map((m) => `<option value="${m.id}">${esc(m.name)}</option>`).join("")}</select></label>` : `<p class="muted">Tip: add a picture in 📁 Media first to use it as the new background.</p>`}`);
    }
    const i = comp.nodes.findIndex((n) => n.id === S.node);
    const n = comp.nodes[i];
    const d = n && nodeDef(n.type);
    const cats = {};
    for (const x of S.catalog?.nodes || []) if (x.id !== "out" && x.id !== "in") (cats[x.category] ||= []).push(x);
    const add = `<label class="sel"><span class="lbl">＋ Add a node<small class="pro">Tool</small></span><select data-nadd>
      <option value="">— choose —</option>${Object.entries(cats).map(([k, xs]) => `<optgroup label="${esc(k)}">${xs.map((x) => `<option value="${x.id}">${x.icon} ${esc(x.easy)} (${esc(x.pro)})</option>`).join("")}</optgroup>`).join("")}
      ${comp.nodes.some((x) => x.type === "in") ? "" : `<option value="in">🎬 This clip</option>`}</select></label>`;
    let body = "";
    if (n && d) {
      const base = `comp.nodes.${i}.p.`;
      body = (d.params || []).map((q) => {
        if (q.kind === "num") return slider(ref, base + q.key, q.easy, q.pro, q.min, q.max, q.step, q.def ?? 0, { kf: q.animate ? `n.${n.id}.${q.key}` : null, unit: q.unit });
        if (q.kind === "bool") return check(ref, base + q.key, q.easy, q.pro);
        if (q.kind === "choice") return choose(ref, base + q.key, q.easy, q.pro, q.choices.map((o) => [o.id, o.easy]), q.def);
        if (q.kind === "color") {
          const set = !!n.p?.[q.key];
          return colorPick(ref, base + q.key, q.easy + (set || q.def ? "" : " (off)"), q.def || "#7fb3e6") + (!q.def && set ? `<button type="button" class="x" data-nclr="${q.key}" title="Switch off">✕</button>` : "");
        }
        if (q.kind === "media") return choose(ref, base + q.key, q.easy, q.pro, [["", "— choose —"], ...S.media.filter((m) => m.kind !== "audio").map((m) => [m.id, m.name])], "");
        if (q.kind === "effect") return choose(ref, base + q.key, q.easy, q.pro, (S.catalog?.effects || []).map((e) => [e.id, e.easy]), q.def);
        return "";
      }).join("");
      const ports = (d.inputs || []).map((p) => `<span style="color:${PORT_COL[p]}">●</span> ${PORT_NAME[p]}: ${esc(n.in?.[p] ? nodeLabel(comp, n.in[p]) : "—")}`).join(" · ");
      const onMon = { mask: n.p?.shape === "linear" ? "On the picture: drag ● to move, the top dot to turn, ◆ for the soft edge." : "On the picture: drag ● to move, the side dots for width / height, ■ for both, the top dot to turn, ◆ for the soft edge. Shift while turning = 15° steps.",
        merge: "On the picture: drag ● or the frame to move, ■ for size, the top dot to turn.", transform: "On the picture: drag ● or the frame to move, ■ for size, the top dot to turn.",
        fx: "On the picture: drag ● to place the effect." }[n.type];
      body = `${d.tip ? `<p class="muted">${esc(d.tip)}</p>` : ""}${onMon ? `<p class="muted">🖱 ${onMon}</p>` : ""}${ports ? `<p class="muted">${ports}</p>` : ""}${body || `<p class="muted">No settings.</p>`}
        ${n.type !== "out" ? `<div class="btns"><button type="button" class="edb" data-ndel="${n.id}">🗑 Delete this node</button><button type="button" class="edb" data-ndup="${n.id}">⧉ Duplicate</button></div>` : ""}`;
    }
    return sec("🔗 Nodes", `${check(ref, "comp.on", "Use the nodes", "Composition enabled")}${add}
      <p class="muted">Drag from a node's ● output to an input of another node. Click a connected input to unplug it. Del removes the selected node.</p>`) +
      (n && d ? sec(`${d.icon} ${esc(d.easy)} <small class="pro">${esc(d.pro)}</small>`, body) : sec("Settings", `<p class="muted">Click a node in the panel under the picture.</p>`)) +
      sec("Start again from a template", tpl + `<div class="btns"><button type="button" class="edb" data-nclear="1">✕ Remove all nodes</button></div>`, { closed: true });
  }
  function nodeLabel(comp, id) {
    const n = comp.nodes.find((x) => x.id === id);
    if (!n) return "—";
    const d = nodeDef(n.type);
    const same = comp.nodes.filter((x) => x.type === n.type);
    return `${d?.icon || ""} ${d?.easy || n.type}${same.length > 1 ? " " + (same.indexOf(n) + 1) : ""}`;
  }
  function portPos(n, port) {
    const d = nodeDef(n.type);
    if (port === "out") return [n.x + NODE_W, n.y + 17];
    const k = (d?.inputs || []).indexOf(port);
    return [n.x, n.y + 34 + k * 18 + 9];
  }
  function renderNodes() {
    const box = $("#edNodes");
    if (!box) return;
    const c = S.primary && clipById(S.primary);
    const show = !!(c && S.inspTab === "nodes" && compOf(c));
    box.classList.toggle("hidden", !show);
    if (!show) return;
    const comp = c.comp;
    if (S.node && !comp.nodes.some((n) => n.id === S.node)) S.node = null;
    const v = S.nview || (S.nview = { x: 10, y: 10 });
    const wires = [];
    for (const n of comp.nodes) for (const [port, src] of Object.entries(n.in || {})) {
      const s = comp.nodes.find((x) => x.id === src);
      if (!s || !(nodeDef(n.type)?.inputs || []).includes(port)) continue;
      const [x1, y1] = portPos(s, "out"), [x2, y2] = portPos(n, port);
      const dx = Math.max(40, Math.abs(x2 - x1) / 2);
      wires.push(`<path class="nw" d="M${x1},${y1} C${x1 + dx},${y1} ${x2 - dx},${y2} ${x2},${y2}" stroke="${PORT_COL[port]}" />`);
    }
    const nodes = comp.nodes.map((n) => {
      const d = nodeDef(n.type) || { inputs: [], icon: "?", easy: n.type, pro: "" };
      const h = nodeH(n);
      const ins = (d.inputs || []).map((p, k) => `<g class="npin" data-pin="${n.id}|${p}"><circle cx="0" cy="${43 + k * 18}" r="6" fill="${n.in?.[p] ? PORT_COL[p] : "var(--ed-bg, #111)"}" stroke="${PORT_COL[p]}" stroke-width="2"/>
        <text x="11" y="${47 + k * 18}">${PORT_NAME[p]}${p === "mask" ? " (optional)" : ""}</text></g>`).join("");
      const out = n.type === "out" ? "" : `<circle class="nout" data-pout="${n.id}" cx="${NODE_W}" cy="17" r="7" />`;
      return `<g class="nd${n.id === S.node ? " sel" : ""}${n.type === "out" ? " res" : ""}" data-node="${n.id}" transform="translate(${n.x},${n.y})">
        <rect width="${NODE_W}" height="${h}" rx="8" /><text class="nt" x="10" y="22">${d.icon} ${esc(nodeLabel(comp, n.id).replace(d.icon, "").trim())}</text>${ins}${out}</g>`;
    }).join("");
    box.innerHTML = `<div class="ndbar"><b>🔗 Nodes of “${esc(c.name || media(c.media)?.name || c.type)}”</b><span class="muted">${comp.on === false ? "⏸ switched off – the clip shows without them" : "drag ● output → input · click an input to unplug · Del deletes"}</span>
      <button type="button" class="edb" data-nfit="1" title="Show every node">⇔ Fit</button><button type="button" class="edb" data-ntab="close" title="Back to the timeline">✕</button></div>
      <svg class="ndsvg" id="edNodeSvg"><g id="edNodeView" transform="translate(${v.x},${v.y})">${wires.join("")}<path id="edNodeTmp" class="nw tmp" d="" />${nodes}</g></svg>`;
  }
  function fitNodes() {
    const c = clipById(S.primary), comp = compOf(c);
    if (!comp) return;
    const minX = Math.min(...comp.nodes.map((n) => n.x)), minY = Math.min(...comp.nodes.map((n) => n.y));
    S.nview = { x: 14 - minX, y: 10 - minY };
    renderNodes();
  }
  /** pointer work in the node panel: move nodes, pan, connect */
  function nodesPointer(e) {
    const c = clipById(S.primary), comp = compOf(c);
    if (!comp || e.button !== 0) return;
    const svg = $("#edNodeSvg");
    const r = svg.getBoundingClientRect();
    const v = S.nview;
    const at = (ev) => [ev.clientX - r.left - v.x, ev.clientY - r.top - v.y];
    const pin = e.target.closest("[data-pin]"), pout = e.target.closest("[data-pout]"), nd = e.target.closest("[data-node]");
    if (pin) {        // unplug
      const [nid, port] = pin.dataset.pin.split("|");
      const n = comp.nodes.find((x) => x.id === nid);
      if (n?.in?.[port]) commit("Unplug " + PORT_NAME[port], () => { delete n.in[port]; });
      return;
    }
    e.preventDefault();
    if (pout) {       // drag a wire
      const src = comp.nodes.find((x) => x.id === pout.dataset.pout);
      const [x1, y1] = portPos(src, "out");
      const tmp = $("#edNodeTmp");
      const mv = (ev) => { const [x2, y2] = at(ev); const dx = Math.max(40, Math.abs(x2 - x1) / 2); tmp.setAttribute("d", `M${x1},${y1} C${x1 + dx},${y1} ${x2 - dx},${y2} ${x2},${y2}`); };
      const up = (ev) => {
        removeEventListener("pointermove", mv); removeEventListener("pointerup", up);
        tmp.setAttribute("d", "");
        const hit = document.elementFromPoint(ev.clientX, ev.clientY);
        let target = hit?.closest?.("[data-pin]")?.dataset.pin;
        if (!target) {   // dropped on a node body: its first free input (or its picture input)
          const tn = hit?.closest?.("[data-node]") && comp.nodes.find((x) => x.id === hit.closest("[data-node]").dataset.node);
          const ins = tn && (nodeDef(tn.type)?.inputs || []);
          if (ins?.length) target = `${tn.id}|${ins.find((p) => !tn.in?.[p] && p !== "mask") || ins.find((p) => !tn.in?.[p]) || ins[0]}`;
        }
        if (!target) return;
        const [nid, port] = target.split("|");
        if (nid === src.id) return;
        if (feeds(comp, nid, src.id)) return toast("That would make a loop.", true);
        commit("Connect " + PORT_NAME[port], () => { const n = comp.nodes.find((x) => x.id === nid); ensure(n, "in", {})[port] = src.id; S.node = nid; });
      };
      addEventListener("pointermove", mv); addEventListener("pointerup", up);
      return;
    }
    if (nd) {         // select + move
      const n = comp.nodes.find((x) => x.id === nd.dataset.node);
      if (S.node !== n.id) { S.node = n.id; renderInspector(); }
      const [sx, sy] = [e.clientX, e.clientY], [ox, oy] = [n.x, n.y];
      const before = snapshot();
      const g = $(`[data-node="${n.id}"]`);
      const mv = (ev) => { n.x = Math.round(ox + ev.clientX - sx); n.y = Math.round(oy + ev.clientY - sy); renderNodes(); };
      const up = () => {
        removeEventListener("pointermove", mv); removeEventListener("pointerup", up);
        if (n.x !== ox || n.y !== oy) { S.pendingSnap = before; commit("Move node"); }
      };
      void g;
      addEventListener("pointermove", mv); addEventListener("pointerup", up);
      return;
    }
    // empty space: pan
    const [sx, sy, ox, oy] = [e.clientX, e.clientY, v.x, v.y];
    const mv = (ev) => { v.x = ox + ev.clientX - sx; v.y = oy + ev.clientY - sy; $("#edNodeView")?.setAttribute("transform", `translate(${v.x},${v.y})`); };
    const up = () => { removeEventListener("pointermove", mv); removeEventListener("pointerup", up); };
    addEventListener("pointermove", mv); addEventListener("pointerup", up);
  }
  /** does node a (eventually) take its picture from node b? */
  function feeds(comp, a, b, seen = new Set()) {
    if (a === b) return true;
    if (seen.has(b)) return false;
    seen.add(b);
    const nb = comp.nodes.find((x) => x.id === b);
    return Object.values(nb?.in || {}).some((src) => feeds(comp, a, src, seen));
  }
  function nodeAction(d) {
    const c = clipById(S.primary);
    if (!c) return false;
    if (d.ntpl) {
      const t = NODE_TEMPLATES.find((x) => x[0] === d.ntpl);
      const bg = $("#edNodeBg")?.value || null;
      commit("Nodes: " + t[1].replace(/^\S+\s/, ""), () => { c.comp = { on: true, nodes: t[3](bg) }; S.node = c.comp.nodes.find((n) => !["in", "out", "bg"].includes(n.id))?.id || "out"; });
      S.nview = { x: 10, y: 10 };
      return true;
    }
    if (d.nclear) { commit("Remove nodes", () => { delete c.comp; Object.keys(c.keyframes || {}).filter((k) => k.startsWith("n.")).forEach((k) => delete c.keyframes[k]); }); return true; }
    if (d.ndel) {
      commit("Delete node", () => {
        const comp = c.comp;
        const gone = comp.nodes.find((n) => n.id === d.ndel);
        // what it took its picture from goes on to where it went (the chain stays joined)
        const through = gone?.type !== "mask" ? gone?.in?.img || gone?.in?.bg || null : null;
        comp.nodes = comp.nodes.filter((n) => n.id !== d.ndel);
        for (const n of comp.nodes) for (const [p, s] of Object.entries(n.in || {})) {
          if (s !== d.ndel) continue;
          if (through && p !== "mask") n.in[p] = through; else delete n.in[p];
        }
        Object.keys(c.keyframes || {}).filter((k) => k.startsWith(`n.${d.ndel}.`)).forEach((k) => delete c.keyframes[k]);
        S.node = null;
      });
      return true;
    }
    if (d.ndup) {
      commit("Duplicate node", () => {
        const n = c.comp.nodes.find((x) => x.id === d.ndup);
        const m = JSON.parse(JSON.stringify(n));
        m.id = uid("n"); m.x += 30; m.y += 30;
        c.comp.nodes.push(m);
        S.node = m.id;
      });
      return true;
    }
    if (d.nclr) {
      const i = c.comp.nodes.findIndex((x) => x.id === S.node);
      if (i >= 0) commit("Colour off", () => { delete c.comp.nodes[i].p[d.nclr]; });
      return true;
    }
    if (d.nfit) { fitNodes(); return true; }
    if (d.ntab === "close") { S.inspTab = tabsFor(c)[0][0]; renderInspector(); return true; }
    return false;
  }
  /** a new node goes right of the selected one and takes its picture */
  function addNode(type) {
    const c = clipById(S.primary), comp = compOf(c);
    if (!comp) return;
    commit("Add node", () => {
      const sel = comp.nodes.find((x) => x.id === S.node && x.type !== "out");
      const n = newNode(type, sel ? sel.x + 30 : 200, sel ? sel.y + nodeH(sel) + 20 : 160);
      const ins = nodeDef(type)?.inputs || [];
      if (type === "mask") {
        // a new mask limits the selected node (when it has a free mask input)
        if (sel && (nodeDef(sel.type)?.inputs || []).includes("mask") && !sel.in?.mask) ensure(sel, "in", {}).mask = n.id;
      } else if (sel && ins.length) {
        // put it between the selected node and what it fed (e.g. the result)
        for (const o of comp.nodes) for (const [p, s] of Object.entries(o.in || {})) if (s === sel.id) o.in[p] = n.id;
        n.in[ins.includes("img") ? "img" : ins.includes("fg") ? "fg" : ins[0]] = sel.id;
      }
      comp.nodes.push(n);
      S.node = n.id;
    });
  }
  function renderInspector() {
    const box = $("#edInsp");
    if (!S.P) { box.innerHTML = ""; return; }
    const c = S.primary && clipById(S.primary);
    const tabs = tabsFor(c);
    if (!S.inspTab || !tabs.some(([k]) => k === S.inspTab)) S.inspTab = tabs[0][0];
    $("#edInspTabs").innerHTML = tabs.map(([k, l]) => `<button type="button" class="${k === S.inspTab ? "on" : ""}" data-insp="${k}">${l}</button>`).join("");
    const ref = c ? "c:" + c.id : "P";
    let h = "";
    const head = c ? `<div class="ihead"><b>${esc(c.type === "text" ? "Text" : c.type === "effect" ? fxDef(c.effect?.name)?.easy || "Effect" : c.name || media(c.media)?.name || c.type)}</b>
       <span class="muted">${fmt(c.start)} → ${fmt(end(c))} · ${esc(trackById(c.track)?.name || "")}${S.sel.size > 1 ? ` · ${S.sel.size} selected` : ""}</span></div>` : "";
    switch (S.inspTab) {
      case "project": h = projectPanel(); break;
      case "camera": h = cameraPanel(); break;
      case "sound": h = masterSoundPanel(); break;
      case "color": h = colorPanel(c ? ref : "P", c ? "color" : "color"); break;
      case "clip": h = clipPanel(c, ref); break;
      case "layerfx": h = layerFxPanel(c, ref); break;
      case "bg": h = bgPanel(c, ref); break;
      case "motion": h = motionPanel(c, ref); break;
      case "audio": h = audioPanel(c, ref); break;
      case "trans": h = transPanel(c, ref); break;
      case "text": h = textPanel(c, ref); break;
      case "effect": h = effectPanel(c, ref); break;
      case "nodes": h = nodesPanel(c, ref); break;
    }
    box.innerHTML = head + h;
    $("#tab-editor").classList.toggle("ed-adv", S.adv);
    renderNodes();
    drawBox();
  }
  /** after the playhead moved: keyframed values in the sliders follow */
  function renderInspectorValues() {
    $$("#edInsp [data-ref]").forEach((el) => {
      if (el === document.activeElement) return;
      const v = readCtl(el.dataset.ref, el.dataset.path, el.dataset.kf || null, +el.dataset.def || 0);
      if (el.type === "range" || el.type === "number") {
        el.value = v;
        const out = el.parentElement.querySelector("output");
        if (out) out.textContent = fmtVal(v, el.dataset.unit);
      }
      const kb = el.parentElement.querySelector("[data-kfbtn]");
      if (kb) kb.classList.toggle("here", hasKfHere(el.dataset.ref, el.dataset.kf));
    });
    drawSpeed();      // the playhead line in the ⏱ speed curve
  }
  function fmtVal(v, unit) {
    v = +v;
    if (unit === "%") return Math.round(v * 100) + "%";
    if (unit === "dB") return (v > 0 ? "+" : "") + v.toFixed(1) + " dB";
    if (unit === "°") return Math.round(v) + "°";
    if (unit === "s") return v.toFixed(2) + " s";
    if (unit === "×") return v.toFixed(2) + "×";
    if (unit === "±") return (v > 0 ? "+" : "") + v.toFixed(2);
    return Number.isInteger(v) ? String(v) : v.toFixed(2);
  }
  function hasKfHere(ref, prop) {
    const o = ref && root(ref);
    const ks = o?.keyframes?.[prop];
    return !!ks?.some((k) => Math.abs(k.t - localT(ref)) < 0.5 / fps());
  }
  /** one slider: easy name (professional name underneath in Advanced mode, and as the tooltip) */
  function slider(ref, path, label, pro, min, max, step, def, o = {}) {
    const v = readCtl(ref, path, o.kf || null, def);
    const kfBtn = o.kf ? `<button type="button" class="kfb${hasKfHere(ref, o.kf) ? " here" : ""}${root(ref)?.keyframes?.[o.kf]?.length ? " has" : ""}" data-kfbtn="${ref}|${o.kf}|${path}" title="Keyframe at the playhead (◆ = this property is animated)">◆</button>` : "";
    return `<div class="ctl${o.adv ? " adv" : ""}" title="${esc(pro)}">
      <span class="lbl">${esc(label)}<small class="pro">${esc(pro)}</small></span>
      <input type="range" min="${min}" max="${max}" step="${step}" value="${v}" data-ref="${ref}" data-path="${path}" data-def="${def}" ${o.kf ? `data-kf="${o.kf}"` : ""} data-unit="${o.unit || ""}" />
      <output>${fmtVal(v, o.unit)}</output>
      <input type="number" class="adv num" step="${step}" value="${v}" data-ref="${ref}" data-path="${path}" data-def="${def}" ${o.kf ? `data-kf="${o.kf}"` : ""} aria-label="${esc(label)} value" />
      ${kfBtn}<button type="button" class="rst" data-reset="${ref}|${path}|${def}|${o.kf || ""}" title="Back to ${def}">↺</button></div>`;
  }
  function check(ref, path, label, pro, o = {}) {
    const v = !!getPath(root(ref) || {}, path);
    return `<label class="chk${o.adv ? " adv" : ""}" title="${esc(pro)}"><input type="checkbox" ${v ? "checked" : ""} data-ref="${ref}" data-path="${path}" data-bool="1" /> ${esc(label)} <small class="pro">${esc(pro)}</small></label>`;
  }
  function choose(ref, path, label, pro, opts, def, o = {}) {
    const v = getPath(root(ref) || {}, path) ?? def;
    return `<label class="sel${o.adv ? " adv" : ""}" title="${esc(pro)}"><span class="lbl">${esc(label)}<small class="pro">${esc(pro)}</small></span>
      <select data-ref="${ref}" data-path="${path}" data-str="1">${opts.map(([k, l]) => `<option value="${esc(k)}" ${String(k) === String(v) ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>`;
  }
  function colorPick(ref, path, label, def, o = {}) {
    const v = getPath(root(ref) || {}, path) || def;
    return `<label class="colp${o.adv ? " adv" : ""}">${esc(label)} <input type="color" value="${esc(v)}" data-ref="${ref}" data-path="${path}" data-str="1" /></label>`;
  }
  const sec = (title, body, o = {}) => `<details class="isec${o.adv ? " adv" : ""}" ${o.closed ? "" : "open"}><summary>${title}</summary>${body}</details>`;

  function projectPanel() {
    const s = S.P.settings;
    const sizes = [[1280, 720, "720p HD"], [1920, 1080, "1080p Full HD"], [2560, 1440, "1440p"], [3840, 2160, "4K UHD"], [1080, 1920, "Vertical 1080×1920 (Shorts / Reels)"], [1080, 1080, "Square 1080"]];
    return sec("Project", `
      <label class="sel"><span class="lbl">Picture size<small class="pro">Timeline resolution</small></span><select data-projsize>
        ${sizes.map(([w, h, l]) => `<option value="${w}x${h}" ${w === s.width && h === s.height ? "selected" : ""}>${l} (${w}×${h})</option>`).join("")}
        ${sizes.some(([w, h]) => w === s.width && h === s.height) ? "" : `<option selected>${s.width}×${s.height}</option>`}</select></label>
      ${choose("P", "settings.fps", "Frames per second", "Timeline frame rate", [[24, "24"], [25, "25"], [30, "30"], [60, "60"]], 30)}
      ${colorPick("P", "settings.background", "Background colour (under everything)", "#000000")}
      <p class="muted">Changing the size keeps every clip where it is (positions are relative). Aspect ratio changes crop or letterbox.</p>`) +
      sec("Scene markers", (S.P.markers || []).length ? `<ul class="marks">${S.P.markers.map((m, i) => `<li><button type="button" class="linkb" data-gomark="${m.t}">${fmt(m.t)}</button> ${esc(m.name)} <button type="button" class="x" data-delmark="${i}" title="Remove">✕</button></li>`).join("")}</ul>` : `<p class="muted">📍 Marker (M) adds one at the playhead.</p>`) +
      sec("Tips", `<p class="muted">Click a clip to edit it. Drag clips to move, drag their edges to trim. Space plays, S splits, Del deletes, Ctrl+Z undoes. In 🎛 Advanced every professional parameter is shown.</p>`);
  }
  function cameraPanel() {
    const kfNote = `<p class="muted">◆ makes a keyframe at the playhead – set different values at two moments and the camera moves between them.</p>`;
    return sec("Camera (moves the whole picture, not the text)", `
      ${slider("cam", "zoom", "Zoom", "Camera scale", 0.5, 3, 0.01, 1, { kf: "zoom", unit: "×" })}
      ${slider("cam", "x", "Look left ↔ right", "Pan (X)", 0, 1, 0.001, 0.5, { kf: "x" })}
      ${slider("cam", "y", "Look up ↕ down", "Tilt (Y)", 0, 1, 0.001, 0.5, { kf: "y" })}
      ${slider("cam", "rotation", "Tilt the camera", "Roll", -30, 30, 0.1, 0, { kf: "rotation", unit: "°" })}
      ${slider("cam", "shake", "Camera shake", "Shake amplitude", 0, 1, 0.01, 0)}
      ${kfNote}
      <div class="btns">${[["cin", "🎬 Cinematic zoom in"], ["out", "↩ Zoom out"], ["panl", "⬅ Smooth pan left"], ["panr", "➡ Smooth pan right"], ["tiltu", "⬆ Tilt up"], ["tiltd", "⬇ Tilt down"], ["clear", "✕ Remove camera moves"]]
        .map(([k, l]) => `<button type="button" class="edb" data-campreset="${k}">${l}</button>`).join("")}</div>
      <p class="muted">The camera presets move over the selected clip's time, or the whole video when nothing is selected.</p>`);
  }
  function masterSoundPanel() {
    const m = S.P.master || {};
    const cur = m.normalize === false ? "off" : String(m.loudness ?? -14);
    const louds = [["-14", "YouTube / Facebook / Instagram (−14)"], ["-16", "Podcast / phone (−16)"], ["-23", "TV broadcast EBU R128 (−23)"], ["-24", "US TV ATSC A/85 (−24)"], ["off", "Leave as mixed"]];
    return sec("Loudness target", `<div class="looks">${louds.map(([v, l]) => `<button type="button" class="look${cur === v ? " on" : ""}" data-loud="${v}">${esc(l)}</button>`).join("")}</div>
      <p class="muted">The whole mix is measured and brought to this loudness (LUFS) at export, with a limiter against crackling peaks.</p>`) + sec("Master sound", `
      ${check("P", "master.normalize", "Even loudness (YouTube level)", "Loudness normalisation, EBU R128 → −14 LUFS")}
      ${slider("P", "master.loudness", "Target loudness", "Integrated LUFS", -24, -9, 0.5, -14, { adv: true, unit: "" })}
      ${slider("P", "master.gain", "Master volume", "Master gain", -20, 12, 0.5, 0, { unit: "dB" })}
      <p class="muted">Each track has its own volume, mute and solo (⋯ on the track). Music tracks with “duck” go quieter while someone speaks.</p>`) +
      sec("Tracks", S.P.tracks.filter((t) => t.kind === "audio").map((t) => `<div class="trk"><b>${esc(t.name)}</b>
        ${slider("t:" + t.id, "volume", "Volume", "Track gain", -40, 12, 0.5, 0, { unit: "dB" })}
        ${t.role !== "dialogue" ? check("t:" + t.id, "duck", "Quieter while someone speaks", "Ducking (side-chain compression)") : ""}
        ${t.duck ? slider("t:" + t.id, "duckAmount", "How much quieter", "Ducking ratio", 0, 1, 0.05, 0.6, { adv: true }) : ""}</div>`).join(""));
  }
  function colorPanel(ref, path) {
    const p = path;
    const target = ref === "P" ? "the whole video" : "this clip";
    const presets = Object.entries(S.catalog?.presets || {});
    const wheels = ["shadows", "mids", "highs"].map((w, i) => `<div class="wheel"><b>${["Shadows (lift)", "Mid-tones (gamma)", "Highlights (gain)"][i]}</b>
      ${["R", "G", "B"].map((ch, j) => slider(ref, `${p}.balance.${w}.${j}`, ch === "R" ? "Red" : ch === "G" ? "Green" : "Blue", `${["Lift", "Gamma", "Gain"][i]} ${ch}`, -1, 1, 0.01, 0, { unit: "±" })).join("")}</div>`).join("");
    return `<p class="muted">Colour for ${target}. ${ref === "P" ? "Select a clip to colour only that clip." : ""}</p>` +
      sec("One-click looks", `<div class="looks">${presets.map(([k, v]) => `<button type="button" class="look" data-look="${k}" data-lookref="${ref}">${esc(v.name)}</button>`).join("")}</div>
        <p class="muted">A look fills in the sliders below – change anything after.</p>`) +
      sec("Light", `
        ${slider(ref, p + ".exposure", "Brightness", "Exposure (stops)", -2, 2, 0.01, 0, { kf: ref === "P" ? null : "color.exposure", unit: "±" })}
        ${slider(ref, p + ".brightness", "Lift everything", "Brightness offset", -1, 1, 0.01, 0, { unit: "±", adv: true })}
        ${slider(ref, p + ".contrast", "Contrast", "Contrast", -1, 1, 0.01, 0, { kf: ref === "P" ? null : "color.contrast", unit: "±" })}
        ${slider(ref, p + ".highlights", "Bright parts", "Highlights", -1, 1, 0.01, 0, { unit: "±" })}
        ${slider(ref, p + ".shadows", "Dark parts", "Shadows", -1, 1, 0.01, 0, { unit: "±" })}
        ${slider(ref, p + ".whites", "Whites", "White point", -1, 1, 0.01, 0, { unit: "±", adv: true })}
        ${slider(ref, p + ".blacks", "Blacks", "Black point", -1, 1, 0.01, 0, { unit: "±", adv: true })}
        ${slider(ref, p + ".gamma", "Mid-tones", "Gamma", -1, 1, 0.01, 0, { unit: "±", adv: true })}`) +
      sec("Colour", `
        ${slider(ref, p + ".saturation", "Make colours richer", "Saturation", -1, 1, 0.01, 0, { kf: ref === "P" ? null : "color.saturation", unit: "±" })}
        ${slider(ref, p + ".vibrance", "Gentle colour boost", "Vibrance", -1, 1, 0.01, 0, { unit: "±", adv: true })}
        ${slider(ref, p + ".temperature", "Warm ↔ cool", "Temperature (white balance)", -1, 1, 0.01, 0, { kf: ref === "P" ? null : "color.temperature", unit: "±" })}
        ${slider(ref, p + ".tint", "Green ↔ pink", "Tint", -1, 1, 0.01, 0, { unit: "±" })}
        ${slider(ref, p + ".hue", "Change colour", "Hue rotation", -180, 180, 1, 0, { unit: "°", adv: true })}`) +
      sec("Finish", `
        ${slider(ref, p + ".sharpness", "Sharpness", "Unsharp mask (− = soften)", -1, 1, 0.01, 0, { unit: "±" })}
        ${slider(ref, p + ".vignette", "Dark edges", "Vignette", 0, 1, 0.01, 0, { unit: "%" })}
        ${slider(ref, p + ".grain", "Film texture", "Film grain", 0, 1, 0.01, 0, { unit: "%" })}
        ${slider(ref, p + ".fade", "Faded look", "Lifted blacks / fade", 0, 1, 0.01, 0, { unit: "%" })}`) +
      sec("Colour wheels", wheels, { adv: true, closed: true }) +
      sec("Curves", curvesHtml(ref, p), { adv: true, closed: true }) +
      `<div class="btns"><button type="button" class="edb" data-colreset="${ref}">↺ Reset colour</button>${ref !== "P" ? `<button type="button" class="edb" data-colcopy="${ref}" title="Use the same colour on every clip of this track">⇉ Same on the whole track</button>` : ""}</div>`;
  }
  function curvesHtml(ref, p) {
    const cu = getPath(root(ref) || {}, p + ".curves") || {};
    return `<div class="curves"><div class="crvtabs">${["master", "r", "g", "b"].map((k) => `<button type="button" data-crvch="${k}" class="${(S.crv || "master") === k ? "on" : ""}">${{ master: "All", r: "Red", g: "Green", b: "Blue" }[k]}</button>`).join("")}</div>
      <canvas class="crv" width="240" height="240" data-crv="${ref}|${p}"></canvas>
      <p class="muted">Click to add a point, drag to move, double-click a point to remove it. ${Object.values(cu).some((x) => x?.length) ? "" : "(straight = unchanged)"}</p></div>`;
  }
  function clipPanel(c, ref) {
    const m = media(c.media);
    const others = S.media.filter((x) => x.id !== c.media && (c.type === "audio" ? x.hasAudio : x.kind !== "audio"));
    return sec("Time", `
      ${numBox(ref, "start", "Starts at", "Timeline in", 0.01, "s")}
      ${numBox(ref, "dur", "Length", "Duration", 0.01, "s")}
      ${c.type === "video" || c.type === "audio" ? numBox(ref, "in", "From the source at", "Source in point", 0.01, "s", true) : ""}
      ${c.type === "video" || c.type === "audio" ? `
        ${hasCurve(c) ? `<p class="muted">⏱ The speed changes along a curve – see <b>Speed curve</b> below. A button here makes it one speed again.</p>` : slider(ref, "speed", "Change video speed", "Playback speed", 0.1, 4, 0.05, 1, { unit: "×" })}
        <div class="btns">${[[0.25, "Very slow"], [0.5, "Slow motion"], [1, "Normal"], [1.5, "Fast"], [2, "2× fast"]].map(([v, l]) => `<button type="button" class="edb" data-speed="${v}">${l}</button>`).join("")}</div>
        ${check(ref, "smooth", "Smooth slow motion", "Optical-flow frame interpolation")}
        ${check(ref, "reverse", "Play backwards", "Reverse")}
        ${check(ref, "loop", "Repeat to fill the length", "Loop")}` : ""}
      ${c.type === "video" ? check(ref, "freeze", "Hold one picture", "Freeze frame") : ""}
      ${c.type === "color" ? colorPick(ref, "fill", "Colour (top)", "#1e3c72") + colorPick(ref, "fill2", "Colour (bottom) – a gradient", "#7fb3e6") : ""}
      ${check(ref, "disabled", "Switch this clip off", "Disable clip", { adv: true })}`) +
      ((c.type === "video" || c.type === "audio") && !c.freeze ? speedCurveSec(c, ref) : "") +
      (isVisual(c) ? sec("Size & place", `
        ${choose(ref, "fit", "Fill the frame", "Scaling mode", [["fit", "Fit (whole picture)"], ["fill", "Fill (crop the edges)"], ["none", "Original size"]], "fit")}
        ${slider(ref, "transform.scale", "Size", "Scale", 0.02, 4, 0.01, 1, { kf: "scale", unit: "×" })}
        ${slider(ref, "transform.x", "Left ↔ right", "Position X", -0.5, 1.5, 0.001, 0.5, { kf: "x" })}
        ${slider(ref, "transform.y", "Up ↕ down", "Position Y", -0.5, 1.5, 0.001, 0.5, { kf: "y" })}
        ${slider(ref, "transform.rotation", "Rotate", "Rotation", -180, 180, 0.5, 0, { kf: "rotation", unit: "°" })}
        ${slider(ref, "transform.opacity", "See-through", "Opacity", 0, 1, 0.01, 1, { kf: "opacity", unit: "%" })}
        ${check(ref, "transform.flipH", "Mirror", "Flip horizontal")} ${check(ref, "transform.flipV", "Upside down", "Flip vertical", { adv: true })}
        <div class="btns"><button type="button" class="edb" data-rot="90">⟳ Rotate 90°</button><button type="button" class="edb" data-center="1">⊕ Centre</button><button type="button" class="edb" data-fullframe="1">⛶ Full frame</button></div>
        <p class="muted">Tip: drag the picture on the monitor to move it, its corner to resize it.</p>`) : "") +
      (isVisual(c) && c.type !== "text" ? sec("Crop", `
        ${slider(ref, "transform.crop.l", "Left", "Crop left", 0, 0.9, 0.005, 0, { unit: "%" })}
        ${slider(ref, "transform.crop.r", "Right", "Crop right", 0, 0.9, 0.005, 0, { unit: "%" })}
        ${slider(ref, "transform.crop.t", "Top", "Crop top", 0, 0.9, 0.005, 0, { unit: "%" })}
        ${slider(ref, "transform.crop.b", "Bottom", "Crop bottom", 0, 0.9, 0.005, 0, { unit: "%" })}`, { closed: true }) : "") +
      (isVisual(c) ? sec("Blend", `${choose(ref, "blend", "Mix with the tracks below", "Blend mode", (S.catalog?.blendModes || []).map((b) => [b.id, b.easy]), "normal")}`, { adv: true, closed: true }) : "") +
      sec("Clip", `<div class="btns">
        <button type="button" class="edb" data-ed="split">✂ Split at playhead</button><button type="button" class="edb" data-ed="duplicate">⧉ Duplicate</button>
        <button type="button" class="edb" data-ed="delete">🗑 Delete</button>
        ${others.length ? `<label class="sel"><span class="lbl">Replace with<small class="pro">Replace edit (keeps time, colour, effects)</small></span><select data-replace="${c.id}"><option value="">—</option>${others.map((x) => `<option value="${x.id}">${esc(x.name)}</option>`).join("")}</select></label>` : ""}
        </div>${m ? `<p class="muted">Source: ${esc(m.name)} · ${m.width ? m.width + "×" + m.height + " · " : ""}${m.duration ? fmt(m.duration) : "picture"}${m.alpha ? " · see-through" : ""}</p>` : ""}`);
  }
  function numBox(ref, path, label, pro, step, unit, adv) {
    const v = getPath(root(ref) || {}, path) ?? 0;
    return `<label class="nb${adv ? " adv" : ""}" title="${esc(pro)}"><span class="lbl">${esc(label)}<small class="pro">${esc(pro)}</small></span>
      <input type="number" step="${step}" value="${r3(+v)}" data-ref="${ref}" data-path="${path}" data-num="1" /> ${unit}</label>`;
  }
  function layerFxPanel(c, ref) {
    const fxs = c.fx || [];
    const kinds = [["blur", "Blur", "Gaussian blur"], ["shadow", "Add shadow", "Drop shadow"], ["glow", "Add glow", "Outer glow"], ["outline", "Outline", "Stroke"],
      ["reflection", "Reflection below", "Mirror reflection"], ["bw", "Black & white", "Desaturate"], ["haze", "Far away (haze)", "Atmospheric haze"]];
    const list = fxs.map((e, i) => {
      const k = kinds.find((x) => x[0] === e.type) || [e.type, e.type, e.type];
      const r = `${ref}`;
      const base = `fx.${i}`;
      return `<div class="fxitem"><div class="fxh"><b>${esc(k[1])}</b> <small class="pro">${esc(k[2])}</small><button type="button" class="x" data-delfx="${i}" title="Remove">✕</button></div>
        ${slider(r, base + ".intensity", "Strength", "Amount", 0, 1, 0.01, 0.6, { unit: "%" })}
        ${["glow", "outline"].includes(e.type) ? slider(r, base + ".size", "Size", "Radius", 0, 1, 0.01, 0.5, { unit: "%" }) : ""}
        ${e.type === "shadow" ? slider(r, base + ".dx", "Shadow right ↔ left", "Offset X", -0.05, 0.05, 0.001, 0.012, {}) + slider(r, base + ".dy", "Shadow down ↕ up", "Offset Y", -0.05, 0.08, 0.001, 0.02, {}) + slider(r, base + ".blur", "Softness", "Blur", 0, 1, 0.01, 0.5, { unit: "%" }) : ""}
        ${["glow", "outline", "shadow", "haze"].includes(e.type) ? colorPick(r, base + ".color", "Colour", { glow: "#ffe9a8", outline: "#ffffff", shadow: "#000000", haze: "#c9d6e6" }[e.type]) : ""}</div>`;
    }).join("");
    return sec("Effects on this " + (c.type === "adjust" ? "adjustment" : "clip"), `${list || `<p class="muted">No effects yet.</p>`}
      <div class="btns">${kinds.map(([k, l, p]) => `<button type="button" class="edb" data-addfx="${k}" title="${esc(p)}">＋ ${esc(l)}</button>`).join("")}</div>
      <p class="muted">Weather, light, fire, smoke, magic … are in the ✨ Effects library on the left – they go on the Effects track over the picture.</p>`);
  }
  function bgPanel(c, ref) {
    const key = c.key || {};
    const t = trackById(c.track);
    const k = key.type || "none";
    const bgMedia = S.media.filter((m) => m.kind !== "audio" && m.id !== c.media);
    return (t?.role === "background" || t?.role === "video" ? sec("Change background", `
      <p class="muted">${t.role === "background" ? "This is the place behind the characters – replace it, blur it, light it or move it. The characters stay as they are." : "To change only the background, open a generated video made with layers (the place and the characters arrive on separate tracks) – or remove a colour below."}</p>
      ${bgMedia.length ? `<label class="sel"><span class="lbl">Use this as the background<small class="pro">Background replacement</small></span><select data-replace="${c.id}" data-fill="1"><option value="">— choose a picture or video —</option>${bgMedia.map((x) => `<option value="${x.id}">${esc(x.name)}</option>`).join("")}</select></label>` : `<p class="muted">Add a picture or video in 📁 Media (or a place from 📚 Library) first.</p>`}
      <div class="btns"><button type="button" class="edb" data-bgblur="1">🌫 Blur background</button><button type="button" class="edb" data-bgdepth="1">🏔 Make it look deeper</button>
      <button type="button" class="edb" data-bgpan="1">🎞 Slow background movement</button><button type="button" class="edb" data-tabgo="color">💡 Background light &amp; colour</button></div>`) : "") +
      sec("Remove a background", `
      ${choose(ref, "key.type", "Make see-through", "Keyer", [["none", "Nothing"], ["chroma", "Green / blue screen"], ["color", "One colour (e.g. the sky)"], ["luma", "By brightness"]], "none")}
      ${k === "chroma" || k === "color" ? colorPick(ref, "key.color", "Colour to remove", k === "chroma" ? "#00ff00" : "#6fa8dc") + `<button type="button" class="edb" data-pickcolor="1" title="Click on the monitor to take the colour">🎯 Pick from the picture</button>` : ""}
      ${k !== "none" ? slider(ref, "key.similarity", "How much", "Similarity / tolerance", 0, 1, 0.01, 0.25, { unit: "%" }) + slider(ref, "key.smooth", "Soft edges", "Edge softness", 0.01, 0.6, 0.01, 0.1, { unit: "%" }) : ""}
      ${k === "chroma" ? slider(ref, "key.spill", "Remove green fringes", "Spill suppression", 0, 1, 0.01, 0.5, { unit: "%" }) : ""}
      ${k === "color" ? slider(ref, "key.limitY", "Only above this line (sky)", "Garbage matte: bottom", 0, 1, 0.01, 1, { unit: "%" }) : ""}
      ${k === "luma" ? slider(ref, "key.low", "Remove darker than", "Luma low", 0, 1, 0.01, 0.1, { unit: "%" }) + check(ref, "key.invert", "Remove the bright parts instead", "Invert") : ""}
      ${c.type === "image" ? `<label class="sel"><span class="lbl">How<small class="pro">Segmentation</small></span><select id="edRbModel">
          <option value="">✂ Plain background (by its colour) – instant</option>${MATTE_MODELS.map(([k, l]) => `<option value="${k}" ${k === "people" ? "selected" : ""}>🪄 ${esc(l)}</option>`).join("")}</select></label>
        <div class="btns"><button type="button" class="edb" data-removebg="${c.media}">✂ Remove picture background (cut out the subject)</button></div><p class="muted">Makes a new see-through copy of the picture (the original stays) and puts it in this clip.</p>` : ""}
      <p class="muted">Sky replacement: put the new sky on a track below, then remove the sky's colour here with “only above this line”.</p>`) +
      (c.type === "video" ? sec("🪄 Cut out people / things (AI on this PC)", matteHtml(c, ref), { closed: !c.matte }) : "");
  }
  // ------------------------------------------------------------------------------------------- 🪄 AI background removal
  // Free models that run on this PC (Renderer2D/studio_matte.py) – no internet service: the cut-out of the clip's part of
  // the video is made once (a small grey video in the project), then the export and the preview use it like a key.
  const MATTE_MODELS = [["people", "People & characters – fast"], ["object", "Main object (a 4 MB model, downloaded once)"],
    ["detail", "Detailed objects – slow (a 170 MB model, once)"], ["both", "People and objects together"]];
  const MATTE_COST = { people: 0.09, object: 0.25, detail: 1.0, both: 0.28 };     // seconds a frame on this project's PC (480p)
  /** the part of the source file a clip shows: [from, to] seconds */
  function clipSrcRange(c) {
    const a = +c.in || 0, used = c.freeze ? 0.05 : srcMap(c)(c.dur);
    return [a, a + Math.max(0.05, used)];
  }
  function matteCovers(c) {
    const info = c.matte?.key && S.mattes?.[c.matte.key];
    if (!info) return null;
    const [a, b] = clipSrcRange(c);
    return { info, whole: info.t0 <= a + 0.05 && info.t0 + info.frames / (info.fps || 30) >= b - 0.05 };
  }
  function matteHtml(c, ref) {
    const m = media(c.media), cov = matteCovers(c);
    const [a, b] = clipSrcRange(c);
    const model = S.matteModel || c.matte?.model || "people";
    const frames = Math.ceil((b - a) * (m?.fps || 30));
    const est = frames * (MATTE_COST[model] || 0.3) * Math.max(0.6, Math.pow((m?.height || 480) / 480, 0.8));
    const estTxt = est < 90 ? `about ${Math.max(5, Math.round(est / 5) * 5)} seconds` : `about ${Math.round(est / 60)} minutes`;
    const made = cov ? `<p>✔ Cut out with “${esc((MATTE_MODELS.find((x) => x[0] === cov.info.model) || [0, cov.info.model])[1])}” – ${cov.info.frames} frames.${cov.whole ? "" : " <b>⚠ The clip now shows more of the video than was cut out – make it again.</b>"}</p>
        ${check(ref, "matte.on", "Background removed", "Matte enabled")}
        ${slider(ref, "matte.hard", "Hard edge", "Matte choke (edge hardness)", 0, 1, 0.01, 0, { unit: "%" })}
        ${slider(ref, "matte.grow", "Bigger ↔ smaller", "Matte grow / shrink", -1, 1, 0.01, 0, { unit: "±" })}
        ${slider(ref, "matte.soft", "Soft edge", "Matte feather", 0, 1, 0.01, 0, { unit: "%" })}
        ${check(ref, "matte.invert", "Keep the background instead (remove the people / things)", "Invert matte")}`
      : c.matte?.key ? `<p class="muted">⚠ The cut-out of this clip is missing (a restored or copied project) – make it again.</p>` : "";
    return `<p class="muted">Finds the people, characters or the main thing in this video and makes everything else see-through –
        then put a new background on a track below (or use 🔗 Nodes). It runs on this PC with free models: nothing is sent anywhere.</p>
      ${made}
      <label class="sel"><span class="lbl">Model<small class="pro">Segmentation model</small></span><select id="edMatteModel">${MATTE_MODELS.map(([k, l]) => `<option value="${k}" ${k === model ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>
      <div class="btns"><button type="button" class="edb edgo" data-matte="${c.id}">🪄 ${cov || c.matte?.key ? "Cut out again" : "Cut out"}</button>
      ${c.matte ? `<button type="button" class="edb" data-matteoff="${c.id}">✕ Remove the cut-out</button>` : ""}</div>
      <p class="muted" id="edMatteEst">${fmt(b - a)} of video – ${estTxt} on this PC.</p><div id="edMatteOut"></div>
      <p class="muted">For people and cartoon characters “fast” is usually the best (it also keeps dark hair on a dark sky); “Main object” / “Detailed objects”
        are for animals, carts and other things. Tiny far-away figures are not found – then use a colour key above.</p>`;
  }
  async function loadMattes() {
    if (!S.pid) return;
    const pid = S.pid;
    const d = await api(`api/edit/projects/${pid}/mattes`).catch(() => ({}));
    if (pid !== S.pid) return;
    S.mattes = d || {};
    if (S.inspTab === "bg") renderInspector();
  }
  async function makeMatte(cid) {
    const c = clipById(cid);
    if (!c) return;
    const model = $("#edMatteModel")?.value || "people";
    S.matteModel = model;
    const [a, b] = clipSrcRange(c);
    const out = $("#edMatteOut");
    $$("[data-matte]").forEach((x) => { x.disabled = true; });
    try {
      const task = await api(`api/edit/projects/${S.pid}/media/${c.media}/matte`, { json: { t0: r3(a), t1: r3(b), model } });
      if (out) out.innerHTML = `<div class="bar"><i style="width:0"></i></div><p class="muted" id="edMatteMsg">Starting…</p><button type="button" class="edb" data-cancel="${task.id}">✕ Stop</button>`;
      const done = await pollTask(task, (t) => {
        const bar = $("#edMatteOut .bar i");
        if (bar) bar.style.width = (t.progress || 0) + "%";
        const msg = $("#edMatteMsg");
        if (msg) msg.textContent = `${t.message}${t.secondsLeft ? ` · about ${t.secondsLeft < 90 ? Math.ceil(t.secondsLeft) + " s" : Math.ceil(t.secondsLeft / 60) + " min"} left` : ""}`;
      });
      S.mattes = { ...(S.mattes || {}), [done.result.key]: done.result.info };
      const cc = clipById(cid);
      if (cc) commit("Cut out with AI", () => { cc.matte = { ...(cc.matte || {}), key: done.result.key, model, on: true }; });
      toast("🪄 Cut out – put a new background on a track below");
    } catch (e) {
      if (out) out.innerHTML = `<p class="bad">⚠ ${esc(e.message)}</p>`;
    } finally {
      $$("[data-matte]").forEach((x) => { x.disabled = false; });
    }
  }
  function motionPanel(c, ref) {
    const isFx = c.type === "effect";
    const props = isFx ? [["intensity", "Strength", 0, 1, 0.01, "effect.intensity"]]
      : [["x", "Left ↔ right", -0.5, 1.5, 0.001, "transform.x"], ["y", "Up ↕ down", -0.5, 1.5, 0.001, "transform.y"], ["scale", "Size", 0.02, 4, 0.01, "transform.scale"],
        ["rotation", "Rotate", -180, 180, 0.5, "transform.rotation"], ["opacity", "See-through", 0, 1, 0.01, "transform.opacity"]];
    const kfs = Object.entries(c.keyframes || {}).filter(([, ks]) => ks?.length);
    const list = kfs.map(([prop, ks]) => `<div class="kfrow"><b>${esc(prop)}</b> ${ks.map((k, i) => `<span class="kfp">
        <button type="button" class="linkb" data-gokf="${c.start + k.t}">${fmt(k.t)}</button> = <input type="number" class="kfv" step="0.01" value="${r3(k.v)}" data-kfedit="${prop}|${i}" />
        <select data-kfease="${prop}|${i}" class="adv">${["inout", "linear", "in", "out", "hold", "back"].map((e) => `<option ${e === (k.ease || "inout") ? "selected" : ""}>${e}</option>`).join("")}</select>
        <button type="button" class="x" data-kfdel="${prop}|${i}" title="Remove keyframe">✕</button></span>`).join("")}</div>`).join("");
    return sec("Animate (keyframes)", `
      ${props.map(([k, l, a, b, s, path]) => slider(ref, path, l, `Keyframable: ${k}`, a, b, s, k === "scale" || k === "opacity" ? 1 : k === "intensity" ? 0.6 : k === "rotation" ? 0 : 0.5, { kf: k })).join("")}
      <p class="muted">Move the playhead, press ◆ next to a property, change the value; do the same at another moment – it moves smoothly in between.</p>
      ${list ? `<div class="kflist">${list}</div>` : ""}`) +
      (!isFx ? sec("Easy moves", `<div class="btns">${[["left", "⬅ Move left"], ["right", "➡ Move right"], ["up", "⬆ Move up"], ["down", "⬇ Move down"], ["zin", "🔍 Zoom in"], ["zout", "🔎 Zoom out"],
        ["fin", "🌅 Fade in"], ["fout", "🌇 Fade out"], ["pan", "🎞 Smooth pan"], ["spin", "🌀 Spin"], ["clear", "✕ Remove moves"]].map(([k, l]) => `<button type="button" class="edb" data-move="${k}">${l}</button>`).join("")}</div>`) : "") +
      (c.type === "video" ? sec("Follow something (tracking)", `
        <p class="muted">Draw a box on the monitor around something in this video (a character, a car…); the website follows it. Then the camera can follow it, or another picture can stick to it.</p>
        <div class="btns"><button type="button" class="edb" data-trackstart="${c.id}">🎯 Draw the box to follow</button></div>
        ${S.lastTrack && S.lastTrack.clip === c.id ? `<p>✔ Followed for ${S.lastTrack.points.length} positions.</p><div class="btns">
          <button type="button" class="edb" data-trackuse="camera">🎥 Camera follows it</button>
          ${S.P.clips.filter((x) => x.id !== c.id && isVisual(x)).length ? `<select data-trackattach><option value="">Stick a picture to it…</option>${S.P.clips.filter((x) => x.id !== c.id && isVisual(x)).map((x) => `<option value="${x.id}">${esc(x.type === "text" ? x.text?.text : x.name || media(x.media)?.name || x.type)}</option>`).join("")}</select>` : ""}</div>` : ""}`) : "");
  }
  function audioPanel(c, ref) {
    const isVid = c.type === "video" && trackById(c.track)?.kind !== "audio";
    const presets = (S.deliver?.clipAudioPresets || []).map((p) =>
      `<button type="button" class="look" data-apre="${esc(p.id)}" title="${esc(p.hint)}">${esc(p.name)}</button>`).join("");
    return (isVid ? `<p class="muted">The sound of this video clip.</p>` : "") +
      (presets ? sec("One-click sound", `<div class="looks">${presets}</div><p class="muted">Sets the controls below – change anything after.</p>`) : "") + sec("Volume", `
      ${check(ref, "audio.mute", "Mute this clip", "Mute")}
      ${slider(ref, "audio.gain", "Volume", "Clip gain", -40, 18, 0.5, 0, { unit: "dB" })}
      ${slider(ref, "audio.fadeIn", "Fade in", "Fade-in time", 0, 10, 0.1, 0, { unit: "s" })}
      ${slider(ref, "audio.fadeOut", "Fade out", "Fade-out time", 0, 10, 0.1, 0, { unit: "s" })}
      ${slider(ref, "audio.pan", "Left ↔ right speaker", "Stereo pan", -1, 1, 0.05, 0, { unit: "±" })}`) +
      sec("Make it sound better", `
      ${check(ref, "audio.voiceClear", "Make voice clear", "Voice enhancement: high-pass, presence EQ, compression")}
      ${slider(ref, "audio.denoise", "Remove noise", "FFT noise reduction", 0, 1, 0.01, 0, { unit: "%" })}
      ${check(ref, "audio.isolate", "Keep only the voice", "Dialogue isolation (band-pass + noise reduction)")}
      ${check(ref, "audio.compressor", "Even out loud / quiet", "Compressor")}
      ${slider(ref, "audio.compAmount", "How much", "Compression ratio", 0, 1, 0.05, 0.5, { unit: "%", adv: true })}
      ${check(ref, "audio.limiter", "Stop crackling peaks", "Limiter")}`) +
      sec("Equalizer", `
      ${slider(ref, "audio.eq.low", "Bass", "Low shelf 110 Hz", -12, 12, 0.5, 0, { unit: "dB" })}
      ${slider(ref, "audio.eq.mid", "Middle", "Peak 1.2 kHz", -12, 12, 0.5, 0, { unit: "dB" })}
      ${slider(ref, "audio.eq.high", "Treble", "High shelf 5 kHz", -12, 12, 0.5, 0, { unit: "dB" })}`) +
      sec("Space", `
      ${slider(ref, "audio.reverb", "Room sound", "Reverb", 0, 1, 0.01, 0, { unit: "%" })}
      ${slider(ref, "audio.echo", "Echo", "Delay / echo", 0, 1, 0.01, 0, { unit: "%" })}`, { closed: true });
  }
  function transPanel(c, ref) {
    return sec("Into this clip", `
      ${choose(ref, "transition.type", "Transition", "Transition type", [["none", "Cut (none)"], ...(S.catalog?.transitions || []).map((t) => [t.id, t.easy])], "none")}
      ${slider(ref, "transition.dur", "Length", "Transition duration", 0.1, 3, 0.05, 0.8, { unit: "s" })}
      <p class="muted">Mixes from the clip before it on the same track. Without a clip before it, the picture appears from what is underneath.</p>`) +
      sec("Fade the picture", `${slider(ref, "fade.in", "Fade in", "Opacity ramp in", 0, 5, 0.05, 0, { unit: "s" })}${slider(ref, "fade.out", "Fade out", "Opacity ramp out", 0, 5, 0.05, 0, { unit: "s" })}`);
  }
  function textPanel(c, ref) {
    const fonts = S.catalog?.fonts || ["Nirmala UI"];
    const anims = (S.catalog?.textAnimations || []).map((a) => [a.id, a.easy]);
    return sec("Text", `<textarea rows="3" data-ref="${ref}" data-path="text.text" data-str="1" class="txt" placeholder="Type (Bengali, Hindi and English work)">${esc(c.text?.text || "")}</textarea>
      ${choose(ref, "text.font", "Font", "Typeface", fonts.map((f) => [f, f + (f === "Nirmala UI" ? " (Bengali · Hindi · English)" : "")]), "Nirmala UI")}
      ${slider(ref, "text.size", "Size", "Font size (px at 1080p)", 12, 240, 1, 64)}
      ${colorPick(ref, "text.color", "Colour", "#ffffff")}
      ${choose(ref, "text.align", "Lines", "Alignment", [["center", "Centred"], ["left", "Left"], ["right", "Right"]], "center")}
      <div class="btns">${[["top", "Top", 0.12], ["mid", "Middle", 0.5], ["low", "Lower third", 0.78], ["bot", "Bottom", 0.9]].map(([k, l, y]) => `<button type="button" class="edb" data-texty="${y}">${l}</button>`).join("")}</div>`) +
      sec("Style", `
      ${slider(ref, "text.outline", "Outline", "Stroke width", 0, 20, 0.5, 0)}
      ${colorPick(ref, "text.outlineColor", "Outline colour", "#000000")}
      ${slider(ref, "text.shadow", "Shadow", "Drop shadow distance", 0, 20, 0.5, 0)}
      ${colorPick(ref, "text.shadowColor", "Shadow colour", "#000000", { adv: true })}
      ${check(ref, "text.box", "Background box", "Text background")}
      ${c.text?.box ? colorPick(ref, "text.boxColor", "Box colour", "#000000") + slider(ref, "text.boxOpacity", "Box see-through", "Box opacity", 0, 1, 0.01, 0.6, { unit: "%" }) : ""}
      ${slider(ref, "text.lineSpacing", "Line spacing", "Leading", -20, 60, 1, 0, { adv: true })}`) +
      sec("Animation", `
      ${choose(ref, "text.animIn", "Comes in", "Intro animation", anims, "none")}
      ${choose(ref, "text.animOut", "Goes out", "Outro animation", anims, "none")}
      ${slider(ref, "text.animDur", "Animation length", "Animation duration", 0.1, 3, 0.05, 0.6, { unit: "s" })}
      <p class="muted">For moving text use 🎯 Motion (keyframes) – e.g. rolling credits.</p>`);
  }
  function effectPanel(c, ref) {
    const e = c.effect || {};
    const d = fxDef(e.name) || {};
    const cats = [...new Set((S.catalog?.effects || []).map((x) => x.category))];
    return sec(esc(d.easy || e.name), `
      <label class="sel"><span class="lbl">Effect<small class="pro">${esc(d.pro || "")}</small></span><select data-fxreplace="${c.id}">
        ${cats.map((cat) => `<optgroup label="${esc(cat)}">${S.catalog.effects.filter((x) => x.category === cat).map((x) => `<option value="${x.id}" ${x.id === e.name ? "selected" : ""}>${esc(x.easy)}</option>`).join("")}</optgroup>`).join("")}</select></label>
      ${slider(ref, "effect.intensity", "Strength", "Intensity", 0, 1, 0.01, d.defaults?.intensity ?? 0.6, { kf: "intensity", unit: "%" })}
      ${slider(ref, "effect.opacity", "See-through", "Opacity", 0, 1, 0.01, 1, { unit: "%" })}
      ${d.positioned ? slider(ref, "effect.x", "Where: left ↔ right", "Position X", -0.2, 1.2, 0.001, d.defaults?.x ?? 0.5) + slider(ref, "effect.y", "Where: up ↕ down", "Position Y", -0.2, 1.2, 0.001, d.defaults?.y ?? 0.5) + slider(ref, "effect.size", "Size", "Scale", 0.05, 1.5, 0.01, d.defaults?.size ?? 0.4, { unit: "%" }) : ""}
      ${d.defaults?.color !== null && d.defaults?.color !== undefined ? colorPick(ref, "effect.color", "Colour", d.defaults.color) : ""}
      ${slider(ref, "effect.speed", "Speed", "Animation speed", 0.1, 4, 0.05, 1, { unit: "×", adv: true })}
      ${["rain", "thunderstorm", "smoke", "snow", "leaves"].includes(e.name) ? slider(ref, "effect.wind", "Wind", "Wind drift", -1, 1, 0.05, 0, { adv: true }) : ""}
      ${slider(ref, "effect.fadeIn", "Fade in", "Fade-in", 0, 5, 0.05, 0.25, { unit: "s" })}
      ${slider(ref, "effect.fadeOut", "Fade out", "Fade-out", 0, 5, 0.05, 0.25, { unit: "s" })}
      ${numBox(ref, "start", "Starts at", "Timeline in", 0.01, "s")}${numBox(ref, "dur", "Length", "Duration", 0.01, "s")}
      <p class="muted">${esc(d.tip || "")}${d.positioned ? " Drag the dot on the monitor to place it." : ""}</p>
      <div class="btns"><button type="button" class="edb" data-ed="duplicate">⧉ Duplicate</button><button type="button" class="edb" data-ed="delete">🗑 Delete</button></div>`);
  }

  // curves canvas
  // ------------------------------------------------------------------------------------------- ⏱ speed curve (time remapping)
  // The curve is the clip's keyframed "speed" (clip-local seconds). In the graph its points are kept as parts of the clip
  // (0..1), so the shape stays put while the clip gets longer or shorter: unless "Keep the clip's length" is ticked, the
  // clip's length follows the curve so it still plays the same part of the video (like Premiere's time remapping).
  const SPD_MIN = 0.1, SPD_MAX = 4;
  const SPD_PRESETS = [
    ["up", "↗ Speed up", [[0, 1], [1, 3]]],
    ["down", "↘ Slow down", [[0, 1.5], [1, 0.3]]],
    ["bullet", "🎯 Slow in the middle", [[0, 1.5], [0.35, 1.5], [0.45, 0.25], [0.6, 0.25], [0.7, 1.5], [1, 1.5]]],
    ["burst", "⚡ Fast in the middle", [[0, 1], [0.3, 1], [0.42, 3.5], [0.58, 3.5], [0.7, 1], [1, 1]]],
    ["endslow", "🐢 Slow-motion ending", [[0, 1.5], [0.6, 1.5], [0.75, 0.3], [1, 0.3]]],
  ];
  const SPD_EASE = [["inout", "Smooth"], ["linear", "Straight"], ["in", "Slow start"], ["out", "Slow end"], ["hold", "Jump (hold)"]];
  /** the curve as [[part of the clip 0..1, speed, ease]] (a flat line when the clip has one speed) */
  function speedPts(c) {
    const sp = +c.speed || 1, D = Math.max(1e-3, +c.dur || 1);
    if (!hasCurve(c)) return [[0, sp, "inout"], [1, sp, "inout"]];
    return [...c.keyframes.speed].sort((a, b) => a.t - b.t).map((k) => [k.t / D, +k.v, k.ease || "inout"]);
  }
  /** puts the curve on the clip; unless the length is kept, the clip's length follows so it plays `span` s of source */
  function applySpeed(c, pts, span, D0) {
    const mk = (D) => pts.map(([u, v, e]) => ({ t: r3(u * D), v: Math.round(clamp(v, SPD_MIN, SPD_MAX) * 100) / 100, ease: e || "inout" }));
    let D = D0;
    if (!c.speedFree && span > 0) for (let k = 0; k < 3; k++) D = clamp((D * span) / Math.max(1e-6, srcMap(c, mk(D), D)(D)), 0.1, 3600);
    ensure(c, "keyframes", {}).speed = mk(D);
    c.dur = r3(D);
  }
  function speedCurveSec(c, ref) {
    const ks = hasCurve(c) ? [...c.keyframes.speed].sort((a, b) => a.t - b.t) : null;
    const m = media(c.media);
    const used = srcMap(c)(c.dur), from = +c.in || 0;
    const over = m?.duration && !c.loop && from + used > m.duration + 0.05;
    const i = ks && S.spdPt != null && S.spdPt < ks.length ? S.spdPt : -1;
    const pt = i >= 0 ? `<div class="spdpt"><b>Point ${i + 1}</b> · ${(+ks[i].t).toFixed(2)} s
        <label>Speed <input type="number" min="${SPD_MIN}" max="${SPD_MAX}" step="0.05" value="${(+ks[i].v).toFixed(2)}" data-spdval="${i}" /> ×</label>
        ${i < ks.length - 1 ? `<label>To the next point <select data-spdease="${i}">${SPD_EASE.map(([k, l]) => `<option value="${k}" ${(ks[i].ease || "inout") === k ? "selected" : ""}>${l}</option>`).join("")}</select></label>` : ""}</div>` : "";
    return sec(`⏱ Speed curve <small class="pro">Time remapping</small>`, `
      <div class="looks">${SPD_PRESETS.map(([k, l]) => `<button type="button" class="look" data-spdpre="${k}">${l}</button>`).join("")}${ks ? `<button type="button" class="look" data-spdpre="clear">✕ One speed again</button>` : ""}</div>
      <canvas class="spd" width="300" height="170" data-spd="${c.id}"></canvas>
      <p class="muted">Click to add a point, drag it (up = faster, down = slower; it clicks onto 1×), double-click to remove it. Shift = only up / down.${ks ? "" : " Flat = one speed."}</p>
      ${pt}
      ${check(ref, "speedFree", "Keep the clip's length (the curve then uses more or less of the video)", "Fixed duration")}
      <p class="muted">Plays ${used.toFixed(2)} s of the source from ${from.toFixed(2)} s${m?.duration ? ` (it has ${(+m.duration).toFixed(1)} s)` : ""}.${over ? " <b>⚠ That is more than there is – make it faster or the clip shorter.</b>" : ""}</p>`, { closed: !ks });
  }
  function spdGeom(cv) {
    const w = cv.width, h = cv.height, L = 34, R = 10, T = 8, B = 18, lo = Math.log(SPD_MIN), hi = Math.log(SPD_MAX);
    return { w, h, L, R, T, B, x: (u) => L + u * (w - L - R), y: (v) => T + (1 - (Math.log(clamp(v, SPD_MIN, SPD_MAX)) - lo) / (hi - lo)) * (h - T - B),
      u: (px) => (px - L) / (w - L - R), v: (py) => Math.exp(lo + (1 - (py - T) / (h - T - B)) * (hi - lo)) };
  }
  function drawSpeed() {
    const cv = $("#edInsp canvas.spd");
    const c = cv && clipById(cv.dataset.spd);
    if (!c) return;
    const g = cv.getContext("2d"), G = spdGeom(cv), pts = speedPts(c);
    g.fillStyle = "#15131c"; g.fillRect(0, 0, G.w, G.h);
    g.font = "10px sans-serif"; g.textBaseline = "middle";
    for (const [v, l] of [[0.1, "0.1×"], [0.25, "¼×"], [0.5, "½×"], [1, "1×"], [2, "2×"], [4, "4×"]]) {
      g.strokeStyle = v === 1 ? "#5a5370" : "#2c2838"; g.beginPath(); g.moveTo(G.L, G.y(v)); g.lineTo(G.w - G.R, G.y(v)); g.stroke();
      g.fillStyle = "#8a83a0"; g.fillText(l, 4, G.y(v));
    }
    g.fillText("0 s", G.L, G.h - 8); g.textAlign = "right"; g.fillText((+c.dur).toFixed(2) + " s", G.w - G.R, G.h - 8); g.textAlign = "left";
    const kU = pts.map(([u, v, e]) => ({ t: u, v, ease: e }));
    g.beginPath();
    for (let k = 0; k <= 240; k++) { const u = k / 240, x = G.x(u), y = G.y(kfValue(kU, u, 1)); k ? g.lineTo(x, y) : g.moveTo(x, y); }
    g.strokeStyle = "#4fc3f7"; g.lineWidth = 2; g.stroke(); g.lineWidth = 1;
    g.lineTo(G.x(1), G.h - G.B); g.lineTo(G.x(0), G.h - G.B); g.closePath(); g.fillStyle = "rgba(79,195,247,.12)"; g.fill();
    const lt = S.t - c.start;
    if (lt >= 0 && lt <= c.dur) { g.strokeStyle = "#ff5a5a"; g.beginPath(); g.moveTo(G.x(lt / c.dur), G.T); g.lineTo(G.x(lt / c.dur), G.h - G.B); g.stroke(); }
    if (!hasCurve(c)) return;
    pts.forEach(([u, v], i) => {
      if (u > 1.0001) return;
      g.beginPath(); g.arc(G.x(u), G.y(v), i === S.spdPt ? 6 : 5, 0, Math.PI * 2);
      g.fillStyle = i === S.spdPt ? "#fff" : "#4fc3f7"; g.fill(); g.strokeStyle = "#111"; g.stroke();
    });
  }
  function speedPointer(e) {
    const cv = e.target, c = clipById(cv.dataset.spd);
    if (!c || e.button !== 0) return;
    if (trackById(c.track)?.locked) return toast("This track is locked 🔒");
    e.preventDefault();
    const r = cv.getBoundingClientRect(), G = spdGeom(cv);
    const at = (ev) => [((ev.clientX - r.left) * cv.width) / r.width, ((ev.clientY - r.top) * cv.height) / r.height];
    const D0 = +c.dur, span = srcMap(c)(D0);
    const pts = speedPts(c).map((p) => [...p]);
    const [px, py] = at(e);
    let i = hasCurve(c) ? pts.findIndex(([u, v]) => Math.hypot(G.x(u) - px, G.y(v) - py) < 10) : -1;
    S.pendingSnap = snapshot();
    if (e.detail === 2 && i >= 0) {
      if (i > 0 && i < pts.length - 1) { pts.splice(i, 1); applySpeed(c, pts, span, D0); S.spdPt = null; commit("Speed point removed"); }
      return;
    }
    if (i < 0) {
      const u = clamp(G.u(px), 0, 1);
      if (u < 0.02) i = 0;
      else if (u > 0.98) i = pts.length - 1;
      else {
        const p = [u, clamp(G.v(py), SPD_MIN, SPD_MAX), pts.filter((q) => q[0] <= u).pop()?.[2] || "inout"];
        pts.push(p); pts.sort((a, b) => a[0] - b[0]); i = pts.indexOf(p);
      }
    }
    S.spdPt = i;
    const ends = i === 0 || i === pts.length - 1;
    const move = (ev) => {
      const [x, y] = at(ev);
      let v = G.v(y);
      if (Math.abs(Math.log(v)) < 0.06) v = 1;          // clicks onto normal speed
      pts[i][1] = Math.round(clamp(v, SPD_MIN, SPD_MAX) * 100) / 100;
      if (!ends && !ev.shiftKey) pts[i][0] = clamp(G.u(x), pts[i - 1][0] + 0.01, pts[i + 1][0] - 0.01);
      applySpeed(c, pts, span, D0);
      drawSpeed();
      scheduleStill(160);
    };
    applySpeed(c, pts, span, D0);
    drawSpeed();
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      commit("Speed curve");
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  }
  function speedPointEdit(el) {
    const c = clipById(S.primary);
    if (!c || !hasCurve(c)) return;
    const pts = speedPts(c), i = +(el.dataset.spdval ?? el.dataset.spdease);
    if (!pts[i]) return;
    const D0 = +c.dur, span = srcMap(c)(D0);
    commit("Speed point", () => {
      if (el.dataset.spdval !== undefined) pts[i][1] = clamp(+el.value || 1, SPD_MIN, SPD_MAX); else pts[i][2] = el.value;
      applySpeed(c, pts, span, D0);
    });
  }
  function speedPreset(k) {
    const c = clipById(S.primary);
    if (!c) return;
    const D0 = +c.dur, span = srcMap(c)(D0);
    S.spdPt = null;
    if (k === "clear") {
      commit("One speed", () => {
        const sp = Math.round(clamp(span / D0, SPD_MIN, SPD_MAX) * 100) / 100;
        delete c.keyframes.speed;
        c.speed = sp;
        if (!c.speedFree) c.dur = r3(span / sp);
      });
      return;
    }
    const p = SPD_PRESETS.find((x) => x[0] === k);
    if (p) commit("Speed curve: " + p[1].replace(/^\S+\s/, ""), () => applySpeed(c, p[2].map(([u, v]) => [u, v, "inout"]), span, D0));
  }

  function drawCurves() {
    const cv = $("#edInsp canvas.crv");
    if (!cv) return;
    const [ref, p] = cv.dataset.crv.split("|");
    const ch = S.crv || "master";
    const pts = (getPath(root(ref) || {}, `${p}.curves.${ch}`) || [[0, 0], [1, 1]]).slice().sort((a, b) => a[0] - b[0]);
    const g = cv.getContext("2d");
    const w = cv.width, h = cv.height;
    g.fillStyle = "#15131c"; g.fillRect(0, 0, w, h);
    g.strokeStyle = "#2c2838";
    for (let i = 1; i < 4; i++) { g.beginPath(); g.moveTo(i * w / 4, 0); g.lineTo(i * w / 4, h); g.moveTo(0, i * h / 4); g.lineTo(w, i * h / 4); g.stroke(); }
    g.strokeStyle = { master: "#eee", r: "#ff6b6b", g: "#6bdc6b", b: "#6ba8ff" }[ch];
    g.lineWidth = 2;
    g.beginPath();
    for (let x = 0; x <= w; x++) {
      const u = x / w;
      let y = u;
      if (pts.length >= 2) { y = monotone(pts, u); }
      x === 0 ? g.moveTo(x, h - y * h) : g.lineTo(x, h - y * h);
    }
    g.stroke();
    g.fillStyle = "#fff";
    for (const [x, y] of pts) { g.beginPath(); g.arc(x * w, h - y * h, 4, 0, 7); g.fill(); }
  }
  function monotone(pts, u) {
    if (u <= pts[0][0]) return pts[0][1];
    if (u >= pts[pts.length - 1][0]) return pts[pts.length - 1][1];
    for (let i = 0; i < pts.length - 1; i++) if (u >= pts[i][0] && u <= pts[i + 1][0]) {
      const t = (u - pts[i][0]) / Math.max(1e-6, pts[i + 1][0] - pts[i][0]);
      return pts[i][1] + (pts[i + 1][1] - pts[i][1]) * (t * t * (3 - 2 * t));
    }
    return u;
  }
  function curvesPointer(e) {
    const cv = e.target;
    const [ref, p] = cv.dataset.crv.split("|");
    const ch = S.crv || "master";
    const path = `${p}.curves.${ch}`;
    const o = root(ref);
    let pts = (getPath(o, path) || [[0, 0], [1, 1]]).map((x) => [...x]);
    const r = cv.getBoundingClientRect();
    const at = (ev) => [clamp((ev.clientX - r.left) / r.width, 0, 1), clamp(1 - (ev.clientY - r.top) / r.height, 0, 1)];
    const [x, y] = at(e);
    let i = pts.findIndex(([px, py]) => Math.hypot(px - x, py - y) < 0.05);
    S.pendingSnap = snapshot();
    if (e.detail === 2 && i > 0 && i < pts.length - 1) { pts.splice(i, 1); setPath(o, path, pts); commit("Curve point removed"); drawCurves(); return; }
    if (i < 0) { pts.push([r3(x), r3(y)]); pts.sort((a, b) => a[0] - b[0]); i = pts.findIndex((q) => q[0] === r3(x)); }
    setPath(o, path, pts);
    drawCurves();
    const move = (ev) => { const [nx, ny] = at(ev); pts[i] = [r3(i === 0 ? 0 : i === pts.length - 1 ? 1 : nx), r3(ny)]; setPath(o, path, pts); drawCurves(); scheduleStill(120); };
    const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); commit("Curves"); setTimeout(drawCurves); };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  }

  // ------------------------------------------------------------------------------------------- library panels
  async function renderLib() {
    const box = $("#edLib");
    $$("[data-edlib]").forEach((b) => b.classList.toggle("on", b.dataset.edlib === S.libTab));
    if (!S.P) return;
    if (S.libTab === "media") return mediaPanel(box);
    if (S.libTab === "videos") return videosPanel(box);
    if (S.libTab === "chars") return charsPanel(box);
    if (S.libTab === "library") return libraryPanel(box);
    if (S.libTab === "fx") return fxPanel(box);
    if (S.libTab === "text") return textLibPanel(box);
    if (S.libTab === "trans") return transLibPanel(box);
    if (S.libTab === "looks") return looksLibPanel(box);
  }
  function mediaPanel(box) {
    const groups = [["video", "🎬 Videos"], ["image", "🖼 Pictures"], ["audio", "🔊 Sounds"]];
    box.innerHTML = `<div class="drop" id="edDrop">⬆ Drop videos, pictures (PNG with see-through parts, SVG logos too) or sounds here<br><button type="button" class="edb" data-ed="pick">＋ Add files</button> <button type="button" class="edb" data-ed="record">⏺ Record voice</button>
      <button type="button" class="edb" data-ed="addcolor" title="A plain colour or a sky-like gradient as a background">＋ Colour background</button></div>
      <div id="edUpl"></div>
      ${groups.map(([k, l]) => {
        const list = S.media.filter((m) => m.kind === k);
        return list.length ? `<h4>${l}</h4>${list.map(mediaCard).join("")}` : "";
      }).join("") || `<p class="muted">No media yet.</p>`}`;
  }
  function mediaCard(m) {
    const thumb = m.kind === "image" ? `<img src="${esc(m.url)}" alt="" loading="lazy" />` : m.kind === "video" ? `<video src="${esc(m.proxyUrl || m.url)}#t=0.5" preload="metadata" muted></video>` : `<span class="ic">🔊</span>`;
    if (m.missing) return `<div class="mcard missing" data-media="${m.id}">
      <div class="mth"><span class="ic">⚠</span></div>
      <div class="mtx"><b>${esc(m.name)}</b><span class="bad">The file is missing (moved or deleted). The clips that use it keep their place – give it a file again:</span>
        <span class="mbtns"><button type="button" class="edb" data-relink="${m.id}" title="Choose the file (or a replacement) – every clip using it keeps its time, colour, effects and moves">🔗 Relink</button>
        <button type="button" class="edb" data-delmedia="${m.id}">🗑</button></span></div></div>`;
    return `<div class="mcard" draggable="true" data-media="${m.id}" title="Drag onto the timeline, or press ＋">
      <div class="mth${m.alpha ? " alpha" : ""}">${thumb}</div>
      <div class="mtx"><b>${esc(m.name)}</b><span class="muted">${m.kind === "image" ? `${m.width}×${m.height}` : fmt(m.duration)}${m.alpha ? " · see-through" : ""}${m.role ? " · " + esc(m.role) : ""}</span>
        <span class="mbtns"><button type="button" class="edb" data-addmedia="${m.id}" title="Put it on the timeline at the playhead">＋</button>
        ${m.kind === "audio" ? `<select data-addas="${m.id}" title="Add as…"><option value="">as…</option><option value="dialogue">Dialogue</option><option value="music">Music</option><option value="sfx">Sound effect</option></select>` : ""}
        ${m.kind === "image" ? `<button type="button" class="edb" data-removebg="${m.id}" title="Cut the subject out (new see-through picture)">✂ BG</button><button type="button" class="edb" data-asbg="${m.id}" title="Put it behind everything as the background">🏞</button>` : ""}
        <button type="button" class="edb" data-relink="${m.id}" title="Swap in another file – every clip using it keeps its time, colour, effects and moves">🔗</button>
        <button type="button" class="edb" data-delmedia="${m.id}" title="Remove from the project (the file you uploaded is deleted, generated videos stay)">🗑</button></span></div></div>`;
  }
  async function videosPanel(box) {
    box.innerHTML = `<p class="muted">Loading your videos…</p>`;
    const jobs = (await api("api/jobs").catch(() => [])).filter((j) => j.status === "Completed" && j.videoUrl);
    // each video's improved copies (✨ Improve, 🩺, 🎥 Blender depth & light) can be added too
    const copies = await Promise.all(jobs.map((j) => api(`api/jobs/${encodeURIComponent(j.id)}/versions`).catch(() => [])));
    box.innerHTML = jobs.length ? `<p class="muted">Add a generated video to this project – its picture, background, characters, voices, music and sound effects arrive on their own tracks.</p>` +
      jobs.map((j, i) => `<div class="mcard"><div class="mth"><video src="${esc(j.videoUrl)}#t=1" preload="metadata" muted></video></div>
        <div class="mtx"><b>${esc(j.title)}</b><span class="muted">${fmt(j.durationSeconds)}</span>
        <span class="mbtns"><button type="button" class="edb" data-importjob="${esc(j.id)}">＋ Add at playhead</button><button type="button" class="edb" data-openjob="${esc(j.id)}">Open as new project</button></span>
        ${(copies[i] || []).map((v) => `<span class="mbtns"><button type="button" class="edb" data-addcopy="${esc(j.id)}|${v.n}" title="${esc(v.summary || "")}">＋ ${esc(v.note || "Copy " + v.n)}</button></span>`).join("")}</div></div>`).join("")
      : `<p class="muted">No finished videos yet – make one in 🎬 Make a video.</p>`;
  }
  async function charsPanel(box) {
    const chars = await api("api/characters").catch(() => []);
    const b = S.catalog?.bodies || {};
    const opt = (list) => (list || []).map((o) => `<option value="body:${esc(o.id)}">${esc(o.label)}</option>`).join("");
    box.innerHTML = `<p class="muted">Draw a character with the website's own 2D renderer – the same look as your generated videos – on a see-through background, doing an action. It is placed at the playhead on a Characters track; move and size it on the monitor.</p>
      <label class="sel"><span class="lbl">Who</span><select id="edChar">
        <optgroup label="My characters">${chars.map((c) => `<option value="id:${esc(c.id)}">${esc(c.name)}</option>`).join("")}</optgroup>
        <optgroup label="People">${opt(b.people)}</optgroup><optgroup label="Animals">${opt(b.animals)}</optgroup><optgroup label="Birds">${opt(b.birds)}</optgroup></select></label>
      <label class="sel"><span class="lbl">Doing</span><select id="edCharAct">${(S.catalog?.actions || []).map((a) => `<option value="${esc(a.id)}">${esc(a.label)}</option>`).join("")}</select></label>
      <label class="sel"><span class="lbl">Seconds</span><input id="edCharSec" type="number" min="1" max="30" step="0.5" value="4" /></label>
      <label class="chk"><input id="edCharTalk" type="checkbox" /> Talking (mouth moves)</label>
      <div class="btns"><button type="button" class="edb edgo" data-ed="drawchar">🧍 Draw &amp; add</button></div><div id="edCharOut" class="muted"></div>`;
  }
  async function libraryPanel(box) {
    box.innerHTML = `<div class="row"><select id="edLibType"><option value="prop">Objects</option><option value="environment">Places (backgrounds)</option><option value="animal">Animals</option><option value="bird">Birds</option><option value="character">Characters</option></select>
      <input id="edLibQ" type="search" placeholder="Search…" /></div><div id="edLibList" class="libgrid"><p class="muted">Loading…</p></div>
      <p class="muted">Pictures from the 📚 Asset library. Places go behind everything as a background; objects on the Objects track (✂ BG removes a plain background).</p>`;
    loadLibList();
  }
  async function loadLibList() {
    const type = $("#edLibType")?.value || "prop";
    const q = $("#edLibQ")?.value || "";
    const res = await api(`api/assets?type=${encodeURIComponent(type)}&q=${encodeURIComponent(q)}&limit=60`).catch(() => null);
    const items = (res?.items || res || []).filter((a) => a.thumb);
    const el = $("#edLibList");
    if (!el) return;
    el.innerHTML = items.length ? items.map((a) => `<button type="button" class="libitem" data-libadd="${esc(a.id)}" data-libtype="${esc(a.type)}" title="${esc(a.name)} – add"><img src="${esc(a.thumb)}" alt="" loading="lazy" /><span>${esc(a.name)}</span></button>`).join("")
      : `<p class="muted">Nothing with a picture here yet.</p>`;
  }
  function fxPanel(box) {
    const cats = [...new Set((S.catalog?.effects || []).map((x) => x.category))];
    box.innerHTML = `<p class="muted">👁 shows it on the monitor first; ＋ puts it on the Effects track at the playhead (over the selected clip's time when one is selected). Then set strength, place, colour and length on the right.</p>` +
      cats.map((cat) => `<h4>${esc(cat)}</h4><div class="fxgrid">${S.catalog.effects.filter((e) => e.category === cat).map((e) => `<div class="fxcard" title="${esc(e.pro)}${e.tip ? " – " + esc(e.tip) : ""}">
        <b>${esc(e.easy)}</b><small class="pro">${esc(e.pro)}</small><span><button type="button" class="edb" data-fxprev="${e.id}" title="Preview">👁</button><button type="button" class="edb" data-fxadd="${e.id}" title="Add">＋</button></span></div>`).join("")}</div>`).join("");
  }
  function textLibPanel(box) {
    const presets = [
      ["title", "Title", "Big animated title"], ["opening", "Opening title", "Fades in, centre"], ["chapter", "Chapter title", "Top, slides in"],
      ["lower", "Lower third (name)", "Name strip at the bottom"], ["caption", "Caption", "Small text with a box"], ["subtitle", "Subtitle", "On the subtitle track"],
      ["credits", "Ending credits", "Rolls up"], ["watermark", "Watermark", "Corner, see-through"],
    ];
    box.innerHTML = `<div class="fxgrid">${presets.map(([k, l, d]) => `<div class="fxcard"><b>${esc(l)}</b><small class="pro">${esc(d)}</small><span><button type="button" class="edb" data-addtext="${k}">＋</button></span></div>`).join("")}</div>
      <h4>Logo</h4><p class="muted">Add your logo picture in 📁 Media, then:</p>
      <select id="edLogo"><option value="">— choose the logo picture —</option>${S.media.filter((m) => m.kind === "image").map((m) => `<option value="${m.id}">${esc(m.name)}</option>`).join("")}</select>
      <div class="btns"><button type="button" class="edb" data-ed="addlogo">＋ Logo in the corner (whole video)</button></div>
      <h4>Subtitles</h4><div class="btns"><button type="button" class="edb" data-ed="srtin">⬆ Import .srt</button><button type="button" class="edb" data-ed="srtout">⬇ Download .srt</button></div>
      <input id="edSrt" type="file" accept=".srt,text/plain" class="hidden" />
      <p class="muted">Fonts: Nirmala UI writes Bengali, Hindi and English correctly (joined letters too).</p>`;
  }
  function transLibPanel(box) {
    box.innerHTML = `<p class="muted">Select the clip that comes <b>second</b>, then choose how it comes in.</p><div class="fxgrid">${(S.catalog?.transitions || []).map((t) => `<div class="fxcard"><b>${esc(t.easy)}</b><small class="pro">${esc(t.pro)}</small><span><button type="button" class="edb" data-addtrans="${t.id}">＋</button></span></div>`).join("")}</div>`;
  }
  function looksLibPanel(box) {
    const c = S.primary && clipById(S.primary);
    box.innerHTML = `<p class="muted">For ${c && isVisual(c) ? "the selected clip" : "the whole video"} – the sliders in 🎨 show the result and can be changed after.</p><div class="looks">${Object.entries(S.catalog?.presets || {}).map(([k, v]) => `<button type="button" class="look" data-look="${k}" data-lookref="${c && isVisual(c) ? "c:" + c.id : "P"}">${esc(v.name)}</button>`).join("")}</div>
      <div class="btns"><button type="button" class="edb" data-ed="addadjust" title="A colour layer over everything below it, for a stretch of time">＋ Adjustment layer</button></div>`;
  }

  // ------------------------------------------------------------------------------------------- actions
  function spanForNew(defDur = 5) {
    const c = S.primary && clipById(S.primary);
    if (c && c.type !== "effect") return [c.start, c.dur];
    return [S.t, Math.min(defDur, Math.max(1, (duration() || defDur) - S.t)) || defDur];
  }
  function newEffectClip(id) {
    const d = fxDef(id);
    const [start, dur] = spanForNew();
    const t = trackFor("video", "effects", start, dur);
    const effect = { name: id, intensity: d.defaults.intensity, fadeIn: 0.25, fadeOut: 0.25 };
    if (d.positioned) Object.assign(effect, { x: d.defaults.x, y: d.defaults.y, size: d.defaults.size });
    if (d.defaults.color) effect.color = d.defaults.color;
    return normClip({ id: uid("c"), track: t.id, type: "effect", name: d.easy, start: r3(start), dur: r3(dur), effect });
  }
  async function previewEffect(id) {
    // on a copy of the project (nothing is changed until ＋)
    const tmp = JSON.parse(snapshot());
    const keep = S.P;
    S.P = tmp;
    const c = newEffectClip(id);
    tmp.clips.push(c);
    S.P = keep;
    $("#edBusy").classList.remove("hidden");
    try {
      const u = await stillBlob(tmp, Math.max(S.t, c.start + 0.6), "edited");
      $("#edStill").src = u;
      $("#edStill").classList.add("stale");
      toast(`👁 Preview of ${fxDef(id).easy} – ＋ to keep it`);
    } catch (e) { toast(e.message, true); } finally { $("#edBusy").classList.add("hidden"); }
  }
  function addText(kind) {
    const defs = {
      title: { text: "My Title", size: 96, color: "#ffe9a8", outline: 5, shadow: 4, animIn: "pop", animOut: "fade", y: 0.22, dur: 4 },
      opening: { text: "Once upon a time…", size: 84, color: "#ffffff", outline: 3, shadow: 3, animIn: "fade", animOut: "fade", animDur: 1.2, y: 0.5, dur: 5 },
      chapter: { text: "Chapter 1", size: 64, color: "#ffffff", outline: 3, shadow: 2, animIn: "slideleft", animOut: "fade", y: 0.14, dur: 3 },
      lower: { text: "Name\nRole", size: 46, color: "#ffffff", box: true, boxColor: "#1a1a2e", boxOpacity: 0.75, animIn: "slideright", animOut: "fade", align: "left", y: 0.82, x: 0.25, dur: 4 },
      caption: { text: "Caption", size: 40, color: "#ffffff", box: true, boxColor: "#000000", boxOpacity: 0.55, animIn: "fade", animOut: "fade", y: 0.86, dur: 3 },
      subtitle: { text: "Subtitle text", size: 44, color: "#ffffff", outline: 3, shadow: 2, y: 0.9, dur: 3, track: "subtitle" },
      credits: { text: "THE END\n\nStory\nYour name\n\nMade with Animated Video Studio", size: 54, color: "#ffffff", outline: 2, y: 0.5, dur: 10, roll: true },
      watermark: { text: "© My Channel", size: 34, color: "#ffffff", y: 0.94, x: 0.88, opacity: 0.55, dur: Math.max(5, duration()), atZero: true },
    }[kind];
    commit("Text: " + kind, () => {
      const start = defs.atZero ? 0 : S.t;
      const t = trackFor("video", defs.track || "text", start, defs.dur);
      const c = normClip({
        id: uid("c"), track: t.id, type: "text", name: kind, start: r3(start), dur: defs.dur,
        text: { text: defs.text, font: "Nirmala UI", size: defs.size, color: defs.color, outline: defs.outline || 0, outlineColor: "#000000", shadow: defs.shadow || 0,
          box: !!defs.box, boxColor: defs.boxColor || "#000000", boxOpacity: defs.boxOpacity ?? 0.6, align: defs.align || "center",
          animIn: defs.animIn || "none", animOut: defs.animOut || "none", animDur: defs.animDur || 0.6 },
        transform: { x: defs.x ?? 0.5, y: defs.y, scale: 1, rotation: 0, opacity: defs.opacity ?? 1 },
      });
      if (defs.roll) c.keyframes.y = [{ t: 0, v: 1.35, ease: "linear" }, { t: defs.dur, v: -0.35, ease: "linear" }];
      S.P.clips.push(c);
      select(c.id);
    });
  }
  function applyLook(ref, key) {
    const v = S.catalog.presets[key]?.values;
    if (!v) return;
    commit("Look: " + S.catalog.presets[key].name, () => {
      const o = root(ref);
      const col = ref === "P" ? ensure(S.P, "color", {}) : ensure(o, "color", {});
      const curves = col.curves;
      for (const k of Object.keys(col)) delete col[k];
      Object.assign(col, JSON.parse(JSON.stringify(v)), curves ? { curves } : {}, { preset: key });
    });
    if (ref !== "P") S.inspTab = "color";
    renderInspector();
  }
  function moveCamPreset(k) {
    const c = S.primary && clipById(S.primary);
    const [a, d] = c ? [c.start, c.dur] : [0, Math.max(1, duration())];
    commit("Camera: " + k, () => {
      const cam = root("cam");
      const ks = ensure(cam, "keyframes", {});
      const kf2 = (v0, v1, e = "inout") => [{ t: r3(a), v: v0, ease: e }, { t: r3(a + d), v: v1, ease: e }];
      if (k === "clear") { cam.keyframes = {}; cam.zoom = 1; cam.x = 0.5; cam.y = 0.5; cam.rotation = 0; cam.shake = 0; return; }
      if (k === "cin") ks.zoom = kf2(1, 1.15);
      if (k === "out") ks.zoom = kf2(1.15, 1);
      if (k === "panl" || k === "panr") { ks.zoom = kf2(1.12, 1.12, "linear"); ks.x = kf2(k === "panr" ? 0.45 : 0.55, k === "panr" ? 0.55 : 0.45); }
      if (k === "tiltu" || k === "tiltd") { ks.zoom = kf2(1.12, 1.12, "linear"); ks.y = kf2(k === "tiltu" ? 0.56 : 0.44, k === "tiltu" ? 0.44 : 0.56); }
    });
  }
  function moveClipPreset(c, k) {
    commit("Move: " + k, () => {
      const tr = c.transform;
      const ks = ensure(c, "keyframes", {});
      const d = c.dur;
      const two = (prop, v0, v1, e = "inout") => { ks[prop] = [{ t: 0, v: r3(v0), ease: e }, { t: r3(d), v: r3(v1), ease: e }]; };
      const x = tr.x ?? 0.5, y = tr.y ?? 0.5, s = tr.scale ?? 1;
      if (k === "clear") { c.keyframes = {}; return; }
      if (k === "left") two("x", x + 0.3, x);
      if (k === "right") two("x", x - 0.3, x);
      if (k === "up") two("y", y + 0.25, y);
      if (k === "down") two("y", y - 0.25, y);
      if (k === "zin") two("scale", s, s * 1.3);
      if (k === "zout") two("scale", s * 1.3, s);
      if (k === "fin") ks.opacity = [{ t: 0, v: 0, ease: "inout" }, { t: Math.min(0.8, d / 2), v: tr.opacity ?? 1 }];
      if (k === "fout") ks.opacity = [{ t: r3(Math.max(0, d - 0.8)), v: tr.opacity ?? 1, ease: "inout" }, { t: r3(d), v: 0 }];
      if (k === "pan") { two("x", x - 0.04, x + 0.04); ks.scale = [{ t: 0, v: r3(s * 1.1), ease: "linear" }, { t: r3(d), v: r3(s * 1.1) }]; }
      if (k === "spin") two("rotation", 0, 360, "linear");
    });
  }

  /** an SVG (logo, icon, drawing) → a sharp see-through PNG, drawn by the browser (the server can't draw SVG) */
  async function svgToPng(file) {
    const url = URL.createObjectURL(file);
    try {
      const img = new Image();
      img.src = url;
      await img.decode();
      let w = img.naturalWidth || 1000, h = img.naturalHeight || 1000;
      const k = 2000 / Math.max(w, h);          // drawn big: it stays sharp when placed large
      w = Math.max(1, Math.round(w * k)); h = Math.max(1, Math.round(h * k));
      const cv = document.createElement("canvas");
      cv.width = w; cv.height = h;
      cv.getContext("2d").drawImage(img, 0, 0, w, h);
      const blob = await new Promise((r) => cv.toBlob(r, "image/png"));
      return new File([blob], file.name.replace(/\.svgz?$/i, "") + ".png", { type: "image/png" });
    } finally {
      URL.revokeObjectURL(url);
    }
  }

  async function upload(files) {
    if (!S.pid || !files?.length) return [];
    const out = $("#edUpl");
    const fd = new FormData();
    for (let f of files) {
      if (/\.svg$/i.test(f.name) || f.type === "image/svg+xml") {
        try { f = await svgToPng(f); } catch { toast(`${f.name}: this SVG could not be drawn.`, true); continue; }
      }
      fd.append("files", f, f.name);
    }
    if (!fd.has("files")) return [];
    return new Promise((resolve) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", `api/edit/projects/${S.pid}/media`);
      xhr.upload.onprogress = (e) => { if (out && e.lengthComputable) out.innerHTML = `<div class="bar"><i style="width:${(e.loaded / e.total * 100).toFixed(0)}%"></i></div><p class="muted">Uploading ${(e.loaded / 1048576).toFixed(1)} / ${(e.total / 1048576).toFixed(1)} MB…</p>`; };
      xhr.onload = () => {
        if (out) out.innerHTML = "";
        let d = {};
        try { d = JSON.parse(xhr.responseText); } catch { /* */ }
        if (xhr.status >= 300) { toast(d.error || "Upload failed", true); resolve([]); return; }
        S.media.push(...d.media);
        if (d.errors?.length) toast(d.errors.join(" "), true);
        if (S.libTab === "media") renderLib();
        resolve(d.media);
      };
      xhr.onerror = () => { toast("Upload failed", true); resolve([]); };
      xhr.send(fd);
    });
  }

  let recorder = null;
  async function record() {
    const btns = $$("[data-ed='record']");
    if (recorder) { recorder.stop(); return; }
    let stream;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); }
    catch (e) { return toast("The microphone could not be opened: " + e.message, true); }
    const chunks = [];
    recorder = new MediaRecorder(stream);
    const at = S.t;
    recorder.ondataavailable = (e) => chunks.push(e.data);
    recorder.onstop = async () => {
      stream.getTracks().forEach((t) => t.stop());
      recorder = null;
      btns.forEach((b) => { b.textContent = "⏺ Record"; b.classList.remove("rec"); });
      const blob = new Blob(chunks, { type: chunks[0]?.type || "audio/webm" });
      const file = new File([blob], `Recording ${new Date().toLocaleTimeString().replace(/:/g, "-")}.weba`, { type: blob.type });
      const [m] = await upload([file]);
      if (m) commit("Recorded voice", () => { clipFromMedia({ ...m, source: "recording" }, at, { role: "dialogue" }); });
    };
    recorder.start();
    btns.forEach((b) => { b.textContent = "⏹ Stop recording"; b.classList.add("rec"); });
    toast("⏺ Recording… press Stop when done");
  }

  // subtitles
  function parseSrt(txt) {
    const out = [];
    for (const block of txt.replace(/\r/g, "").trim().split(/\n\s*\n/)) {
      const lines = block.split("\n");
      const i = lines.findIndex((l) => l.includes("-->"));
      if (i < 0) continue;
      const m = lines[i].match(/(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)/);
      if (!m) continue;
      const sec = (a, b, c, d) => +a * 3600 + +b * 60 + +c + +String(d).padEnd(3, "0").slice(0, 3) / 1000;
      const text = lines.slice(i + 1).join("\n").trim();
      if (text) out.push([sec(m[1], m[2], m[3], m[4]), sec(m[5], m[6], m[7], m[8]), text]);
    }
    return out;
  }
  function srtTime(t) {
    const ms = Math.round(t * 1000), h = Math.floor(ms / 3600000), m = Math.floor(ms / 60000) % 60, s = Math.floor(ms / 1000) % 60;
    return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")},${String(ms % 1000).padStart(3, "0")}`;
  }
  function downloadSrt() {
    const ids = S.P.tracks.filter((t) => t.role === "subtitle").map((t) => t.id);
    const items = S.P.clips.filter((c) => ids.includes(c.track) && c.type === "text").sort((a, b) => a.start - b.start);
    if (!items.length) return toast("There are no subtitles (Text › Subtitle, or import an .srt).");
    const srt = items.map((c, i) => `${i + 1}\n${srtTime(c.start)} --> ${srtTime(end(c))}\n${c.text?.text || ""}\n`).join("\n");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([srt], { type: "application/x-subrip" }));
    a.download = (S.P.name || "subtitles") + ".srt";
    a.click();
  }

  // tracking (draw a box on the monitor)
  function trackBoxDraw(e) {
    const box = $("#edBox");
    const sr = $("#edScreen").getBoundingClientRect();
    const x0 = e.clientX - sr.left, y0 = e.clientY - sr.top;
    box.className = "edbox track";
    const move = (ev) => {
      const x1 = ev.clientX - sr.left, y1 = ev.clientY - sr.top;
      Object.assign(box.style, { left: Math.min(x0, x1) + "px", top: Math.min(y0, y1) + "px", width: Math.abs(x1 - x0) + "px", height: Math.abs(y1 - y0) + "px", transform: "" });
    };
    const up = async (ev) => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      S.boxMode = null;
      const scr = screenRect();
      const x1 = ev.clientX - sr.left, y1 = ev.clientY - sr.top;
      const fx = (Math.min(x0, x1) - scr.x) / scr.w, fy = (Math.min(y0, y1) - scr.y) / scr.h;
      const fw = Math.abs(x1 - x0) / scr.w, fh = Math.abs(y1 - y0) / scr.h;
      if (fw < 0.01 || fh < 0.01) { box.classList.add("hidden"); return toast("Draw a bigger box."); }
      const c = clipById(S.trackClip);
      const m = media(c.media);
      // the frame → the video's own picture (the clip shown whole, centred)
      const base = Math.min(W() / m.width, H() / m.height);
      const vw = m.width * base / W(), vh = m.height * base / H();
      const toMedia = (x, y) => [(x - (1 - vw) / 2) / vw, (y - (1 - vh) / 2) / vh];
      const [mx, my] = toMedia(fx, fy);
      const fsrc = srcMap(c);
      const t0 = (+c.in || 0) + fsrc(S.t - c.start);
      const t1 = (+c.in || 0) + fsrc(c.dur);
      toast("🎯 Following… (this can take a little while)");
      try {
        const task = await api(`api/edit/projects/${S.pid}/media/${c.media}/track`, { json: { t0, t1, x: mx, y: my, w: fw / vw, h: fh / vh } });
        const done = await pollTask(task);
        // back to the timeline / frame
        const pts = (done.result.points || []).map(([t, x, y]) => [r3(c.start + timeForSrc(c, t - (+c.in || 0))),r3((1 - vw) / 2 + x * vw), r3((1 - vh) / 2 + y * vh)]);
        S.lastTrack = { clip: c.id, points: pts };
        toast(`✔ Followed ${pts.length} positions${done.result.lostAt ? ` (lost it at ${fmt(done.result.lostAt)})` : ""}`);
        S.inspTab = "motion";
        renderInspector();
      } catch (err) { toast("Tracking: " + err.message, true); }
      box.classList.add("hidden");
      drawBox();
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    e.preventDefault();
  }
  function useTrack(kind, targetId) {
    const tr = S.lastTrack;
    if (!tr) return;
    const thin = tr.points.filter((_, i) => i % 2 === 0 || i === tr.points.length - 1);
    if (kind === "camera") {
      commit("Camera follows", () => {
        const cam = root("cam");
        const ks = ensure(cam, "keyframes", {});
        ks.x = thin.map(([t, x]) => ({ t, v: x, ease: "linear" }));
        ks.y = thin.map(([t, , y]) => ({ t, v: y, ease: "linear" }));
        if (!ks.zoom?.length) ks.zoom = [{ t: thin[0][0], v: 1.3, ease: "linear" }, { t: thin[thin.length - 1][0], v: 1.3 }];
      });
    } else {
      const c = clipById(targetId);
      if (!c) return;
      commit("Stick to the tracked thing", () => {
        const [t0, x0, y0] = thin[0];
        const dx = (c.transform.x ?? 0.5) - x0, dy = (c.transform.y ?? 0.5) - y0;
        c.keyframes.x = thin.filter(([t]) => t >= c.start && t <= end(c)).map(([t, x]) => ({ t: r3(t - c.start), v: r3(x + dx), ease: "linear" }));
        c.keyframes.y = thin.filter(([t]) => t >= c.start && t <= end(c)).map(([t, , y]) => ({ t: r3(t - c.start), v: r3(y + dy), ease: "linear" }));
        void t0;
      });
    }
  }

  // ------------------------------------------------------------------------------------------- modals
  function modal(html) {
    $("#edModalBody").innerHTML = html + `<div class="btns end"><button type="button" class="edb" data-ed="close-modal">Close</button></div>`;
    $("#edModal").classList.remove("hidden");
  }
  const closeModal = () => $("#edModal").classList.add("hidden");
  async function exportDialog() {
    const renders = await api(`api/edit/projects/${S.pid}/renders`).catch(() => []);
    const short = Math.min(W(), H());
    const profs = S.deliver?.profiles || [];
    modal(`<h3>⬇ Export the finished video</h3>
      <label class="sel"><span class="lbl">📤 Deliver profile<small class="pro">sets everything below – change anything after</small></span><select id="exProfile">
        <option value="">— custom —</option>${profs.map((p) => `<option value="${esc(p.id)}">${p.icon} ${esc(p.name)} – ${esc(p.hint)}</option>`).join("")}</select></label>
      <div class="exgrid">
        <label class="sel"><span class="lbl">Resolution</span><select id="exShort">${[[720, "720p HD"], [1080, "1080p Full HD"], [1440, "1440p (2K)"], [2160, "4K Ultra HD"]].map(([v, l]) => `<option value="${v}" ${v === (short >= 1080 ? 1080 : 720) ? "selected" : ""}>${l}${v > short ? ` – stays ${short}p (the project's size; never enlarged)` : ""}</option>`).join("")}</select></label>
        <label class="sel"><span class="lbl">Shape</span><select id="exFrame"><option value="">The project's shape (${W()}×${H()})</option>
          <option value="shorts">9:16 Shorts / Reels – whole picture, blurred sides</option><option value="shorts-fill">9:16 Shorts / Reels – fill (sides cut)</option>
          <option value="square">1:1 square – whole picture</option><option value="square-fill">1:1 square – fill</option></select></label>
        <label class="sel"><span class="lbl">Loudness</span><select id="exLoud"><option value="">The project's (Master sound)</option><option value="-14">YouTube / social (−14 LUFS)</option>
          <option value="-16">Podcast / phone (−16)</option><option value="-23">TV broadcast EBU R128 (−23)</option></select></label>
        <label class="sel"><span class="lbl">Frames per second</span><select id="exFps">${[24, 25, 30, 60].map((f) => `<option ${f === fps() ? "selected" : ""}>${f}</option>`).join("")}</select></label>
        <label class="sel"><span class="lbl">Format</span><select id="exCodec"><option value="h264">MP4 · H.264 (plays everywhere)</option><option value="h265">MP4 · H.265 (smaller file)</option><option value="prores">MOV · ProRes 422 HQ (editing master)</option><option value="dnxhr">MOV · DNxHR HQ (editing master)</option></select></label>
        <label class="sel"><span class="lbl">Quality</span><select id="exQ"><option value="high">High</option><option value="standard">Standard</option><option value="small">Small file</option></select></label>
        <label class="sel"><span class="lbl">Encode with<small class="pro">Hardware encoding</small></span><select id="exEnc">
          <option value="auto">⚡ Automatic – the graphics card when it can</option><option value="gpu">⚡ Graphics card (GPU)</option><option value="cpu">🖥 Processor (CPU) – smallest file</option></select></label>
        <label class="sel"><span class="lbl">File name</span><input id="exName" value="${esc(S.P.name || "My edit")}" /></label>
      </div>
      <p class="muted" id="exGpu">⚡ Looking for the graphics card's video encoder…</p>
      <p class="muted">${fmt(duration())} long · ${W()}×${H()} project. Everything on the timeline is in the export: colour, effects, characters, text, camera moves, transitions and the mixed sound (even loudness at −14 LUFS when switched on).</p>
      <div class="btns"><button type="button" class="edb edgo" data-ed="export-go">⬇ Export</button></div><div id="exOut"></div>
      <h4>Exported videos</h4><div id="exList">${rendersList(renders)}</div>`);
    try { const v = localStorage.getItem("avs.exEnc"); if (v && $("#exEnc").querySelector(`option[value="${v}"]`)) $("#exEnc").value = v; } catch { /* no storage */ }
    gpuHint();
  }
  /** ⚡ what the graphics card can do, under the "Encode with" choice */
  async function gpuHint() {
    const el = $("#exGpu");
    if (!el) return;
    if (!S.gpu) S.gpu = await api("api/edit/gpu").catch(() => ({}));
    const g = S.gpu || {}, h264 = g.h264, h265 = g.h265, codec = $("#exCodec")?.value || "h264", mode = $("#exEnc")?.value || "auto";
    const el2 = $("#exGpu");
    if (!el2) return;
    const found = h264 || h265;
    let msg = found ? `⚡ Graphics card encoder found: <b>${esc((h264 || h265)[1])}</b> (${[h264 && "H.264", h265 && "H.265"].filter(Boolean).join(", ")}).`
      : "🖥 No graphics-card video encoder works on this PC – the processor makes the video.";
    if (mode === "cpu") msg += " The processor is chosen: the smallest file for the same quality.";
    else if (codec === "prores" || codec === "dnxhr") msg += ` ${codec === "prores" ? "ProRes" : "DNxHR"} is always made on the processor.`;
    else if (found && !g[codec]) msg += ` No ${codec.toUpperCase()} on the card – the processor makes this one.`;
    else if (found) msg += " It frees the processor to draw the frames: a faster export, a slightly bigger file. If the card fails, the export is made on the processor by itself.";
    el2.innerHTML = msg;
  }
  function rendersList(list) {
    return list.length ? list.map((r) => `<div class="exitem"><a href="${esc(r.url)}" target="_blank" rel="noopener">▶ ${esc(r.file)}</a> <span class="muted">${(r.bytes / 1048576).toFixed(1)} MB · ${new Date(r.created).toLocaleString()}</span>
      <a class="edb" href="${esc(r.url)}" download>⬇</a> <button type="button" class="edb" data-delrender="${esc(r.file)}">🗑</button></div>`).join("") : `<p class="muted">None yet.</p>`;
  }
  async function exportGo() {
    const out = $("#exOut");
    const prof = (S.deliver?.profiles || []).find((p) => p.id === $("#exProfile").value);
    const body = { project: S.P, mode: "export", short: +$("#exShort").value, fps: +$("#exFps").value, codec: $("#exCodec").value, quality: $("#exQ").value, name: $("#exName").value,
      loudness: $("#exLoud").value ? +$("#exLoud").value : null, frame: $("#exFrame").value || null, profile: prof?.name || null, encoder: $("#exEnc").value };
    try { localStorage.setItem("avs.exEnc", $("#exEnc").value); } catch { /* no storage */ }
    $("[data-ed='export-go']").disabled = true;
    try {
      await save("Before export", true);
      const task = await api(`api/edit/projects/${S.pid}/render`, { json: body });
      out.innerHTML = `<div class="bar"><i style="width:0"></i></div><p class="muted" id="exMsg">Starting…</p><button type="button" class="edb" data-cancel="${task.id}">✕ Stop</button>`;
      const done = await pollTask(task, (t) => {
        const b = $("#exOut .bar i");
        if (b) b.style.width = (t.progress || 0) + "%";
        const m = $("#exMsg");
        if (m) m.textContent = `${t.message}${t.secondsLeft ? ` · about ${Math.ceil(t.secondsLeft / 60)} min left` : ""}`;
      });
      const en = done.result.encoder || {};
      const encTxt = en.kind === "gpu" ? `⚡ encoded on the graphics card (${esc(en.vendor)})` : en.kind === "cpu-fallback" ? "🖥 the graphics card failed – made on the processor" : "🖥 encoded on the processor";
      out.innerHTML = `<p>✔ Exported: <a href="${esc(done.result.url)}" target="_blank" rel="noopener">${esc(done.result.file)}</a> (${done.result.width}×${done.result.height}, ${done.result.fps} fps, ${(done.result.bytes / 1048576).toFixed(1)} MB) · ${encTxt}</p>
        ${done.result.capped ? `<p class="muted">${esc(done.message)}</p>` : ""}
        ${done.result.playable === false ? `<p class="muted">🎞 Editing master (.mov) – opens in DaVinci Resolve, Premiere or VLC, not in the browser. ⬇ download it from the list below.</p>`
          : `<video src="${esc(done.result.url)}" controls style="width:100%;max-height:300px"></video>`}`;
      $("#exList").innerHTML = rendersList(await api(`api/edit/projects/${S.pid}/renders`));
    } catch (e) {
      out.innerHTML = `<p class="bad">⚠ ${esc(e.message)}</p>`;
    } finally {
      const b = $("[data-ed='export-go']");
      if (b) b.disabled = false;
    }
  }
  const backupList = (list) => list.length ? list.map((b) => `<div class="exitem"><a href="${esc(b.url)}" download>⬇ ${esc(b.file)}</a> <span class="muted">${(b.bytes / 1048576).toFixed(1)} MB · ${new Date(b.created).toLocaleString()}</span></div>`).join("")
    : `<p class="muted">None yet.</p>`;
  async function backupDialog() {
    const list = await api(`api/edit/projects/${S.pid}/backups`).catch(() => []);
    modal(`<h3>📦 Project backup</h3>
      <p class="muted">One .zip with the timeline, every saved version and <b>every file the project uses</b> – your uploads and the generated videos,
        voices, music and layers it points to – so it works on its own, also on another PC (Editing Studio › ⬆ Restore a backup).
        Exports and preview files are left out (they can be made again). The last 5 backups are kept here.</p>
      <div class="btns"><button type="button" class="edb edgo" data-ed="backup-go">📦 Make a backup now</button></div><div id="bkOut"></div>
      <h4>Backups</h4><div id="bkList">${backupList(list)}</div>`);
  }
  async function relinkFile(mid, file) {
    const fd = new FormData();
    fd.append("file", file, file.name);
    const r = await fetch(`api/edit/projects/${S.pid}/media/${mid}/relink`, { method: "POST", body: fd });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
    S.media = S.media.map((m) => (m.id === mid ? d : m));
    delete S.peaks[mid];
    toast(`🔗 ${d.name}: relinked – every clip using it shows the new file`);
    renderLib();
    refreshAll();
    scheduleStill(0);
  }

  async function historyDialog() {
    await save("Before opening the history", true);
    const list = await api(`api/edit/projects/${S.pid}/history`);
    modal(`<h3>🕘 Versions</h3><p class="muted">Saved automatically every few minutes and before exports. Opening an old version can be undone (↶).</p>
      <div class="hist">${list.map((h) => `<div class="exitem"><b>#${h.n}</b> ${esc(h.label)} <span class="muted">${new Date(h.saved).toLocaleString()} · ${h.clips} clips</span> <button type="button" class="edb" data-histopen="${h.n}">Open</button></div>`).join("")}</div>`);
  }

  // ------------------------------------------------------------------------------------------- assistant
  async function ask() {
    const text = $("#edAsk").value.trim();
    if (!text || !S.P) return;
    const out = $("#edAssistOut");
    out.classList.remove("hidden");
    out.innerHTML = `<p class="muted">🤖 Working out what to do…</p>`;
    try {
      const r = await api("api/edit/assist", { json: { project: S.P, text, clipId: S.primary, playhead: S.t } });
      if (!r.understood) { out.innerHTML = `<p>🤖 ${esc(r.notes.join(" "))}</p><button type="button" class="edb" data-ed="assist-close">OK</button>`; return; }
      out.innerHTML = `<p><b>🤖 I will:</b></p><ul>${r.done.map((d) => `<li>${esc(d)}</li>`).join("")}</ul>${r.notes.length ? `<p class="muted">${r.notes.map(esc).join("<br>")}</p>` : ""}
        <div class="abefore"><figure><figcaption>Now</figcaption><img id="edAsk1" alt="" /></figure><figure><figcaption>After</figcaption><img id="edAsk2" alt="" /></figure></div>
        <div class="btns"><button type="button" class="edb edgo" data-ed="assist-apply">✔ Apply</button><button type="button" class="edb" data-ed="assist-close">✕ Cancel</button></div>`;
      S.assist = r.project;
      const t = Math.min(S.t, Math.max(0, duration() - 0.1));
      const a = await stillBlob(S.P, t, "edited", 480);
      if ($("#edAsk1")) $("#edAsk1").src = a;
      const b = await stillBlob(r.project, t, "edited", 480);
      if ($("#edAsk2")) $("#edAsk2").src = b;
    } catch (e) {
      out.innerHTML = `<p class="bad">⚠ ${esc(e.message)}</p>`;
    }
  }

  // ------------------------------------------------------------------------------------------- open / start
  async function loadCatalog() {
    if (!S.catalog) S.catalog = await api("api/edit/catalog");
    if (!S.deliver) S.deliver = await api("api/deliver").catch(() => ({ profiles: [], clipAudioPresets: [] }));
  }
  async function refreshProjects() {
    const list = await api("api/edit/projects").catch(() => []);
    $("#edProject").innerHTML = `<option value="">— choose a project —</option>` + list.map((p) => `<option value="${p.id}" ${p.id === S.pid ? "selected" : ""}>${esc(p.name)}</option>`).join("");
    $("#edProjects").innerHTML = list.length ? list.map((p) => `<button type="button" class="jobtile" data-openproj="${p.id}">${p.thumb ? `<img src="${esc(p.thumb)}" alt="" />` : `<span class="ph">🎞</span>`}
      <b>${esc(p.name)}</b><span class="muted">${fmt(p.duration)} · ${p.clips} clips · ${new Date(p.updated).toLocaleString()}</span></button>`).join("") : `<p class="muted">No projects yet.</p>`;
    const jobs = (await api("api/jobs").catch(() => [])).filter((j) => j.status === "Completed" && j.videoUrl);
    $("#edJobsStart").innerHTML = jobs.length ? jobs.slice(0, 12).map((j) => `<button type="button" class="jobtile" data-openjob="${esc(j.id)}"><video src="${esc(j.videoUrl)}#t=1" preload="metadata" muted></video>
      <b>${esc(j.title)}</b><span class="muted">${fmt(j.durationSeconds)}</span></button>`).join("") : `<p class="muted">No finished videos yet.</p>`;
  }
  function showWork(on) {
    $("#edEmpty").classList.toggle("hidden", on);
    $("#edWork").classList.toggle("hidden", !on);
  }
  function load(d) {
    S.pid = d.id;
    S.P = d.project;
    S.P.clips.forEach(normClip);
    S.media = d.media || [];
    S.undo = []; S.redo = []; S.sel.clear(); S.primary = null; S.t = 0; S.peaks = {}; S.preview = { hash: null, url: null };
    S.lastTrack = null;
    S.mattes = {};
    loadMattes();
    try { localStorage.setItem("avs-ed-last", S.pid); } catch { /* */ }
    showWork(true);
    zoomFit();
    refreshAll();
    renderLib();
    setTime(0);
    refreshProjects();
    $("#edSaved").textContent = "✔ Saved";
    const missing = S.media.filter((m) => m.missing);
    if (missing.length) {
      toast(`⚠ ${missing.length} file(s) of this project are missing (${missing.map((m) => m.name).slice(0, 3).join(", ")}) – 🔗 Relink them in 📁 Media.`, true);
      S.libTab = "media";
      renderLib();
    } else if (d.note) toast(d.note);
  }
  async function openProject(pid) {
    if (!pid) { S.pid = null; S.P = null; showWork(false); refreshProjects(); return; }
    await loadCatalog();
    load(await api(`api/edit/projects/${pid}`));
  }
  async function newProject() {
    await loadCatalog();
    const name = prompt("Name of the new project:", "My edit");
    if (name === null) return;
    load(await api("api/edit/projects", { json: { name, width: 1920, height: 1080, fps: 30 } }));
  }
  async function openJob(jobId) {
    await loadCatalog();
    document.querySelector("[data-tab='editor']")?.click();
    toast("Opening the video in the Editing Studio…");
    load(await api("api/edit/projects", { json: { fromJob: jobId } }));
  }
  function zoomFit() {
    const w = ($("#edTimeline")?.clientWidth || 900) - HEAD - 30;
    S.pps = clamp(w / Math.max(10, duration() + 2), 4, 400);
  }

  // ------------------------------------------------------------------------------------------- events
  document.addEventListener("editor:open", async () => {
    await loadCatalog().catch((e) => toast(e.message, true));
    if (S.P) { renderTimeline(); drawBox(); return; }
    let last = null;
    try { last = localStorage.getItem("avs-ed-last"); } catch { /* */ }
    const list = await api("api/edit/projects").catch(() => []);
    if (last && list.some((p) => p.id === last)) openProject(last).catch((e) => toast(e.message, true));
    else { showWork(false); refreshProjects(); }
  });

  // ------------------------------------------------------------------------------------------- 🎥 depth & light (Blender)
  const DEPTH = {};          // jobId → {task, state, percent, message, url, secondsLeft}
  const depthBox = (id) => document.querySelector(`[data-depth-box="${CSS.escape(id)}"]`);
  function depthStatus(id) {
    const d = DEPTH[id];
    const out = depthBox(id)?.querySelector("[data-dp-out]");
    if (!out || !d) return;
    if (d.state === "done") out.innerHTML = `<p>✔ Ready: <a href="${esc(d.url)}" target="_blank" rel="noopener">${esc(d.url.split("/").pop())}</a> (also in ✨ Improve › improved copies)</p><video src="${esc(d.url)}" controls preload="metadata" style="width:100%;max-height:260px"></video>`;
    else if (d.state === "error") out.innerHTML = `<p class="error">⚠ ${esc(d.message)}</p>`;
    else if (d.state === "cancelled") {
      out.innerHTML = `<p class="muted">Stopped – nothing was made.</p>`;
      const go = depthBox(id)?.querySelector("[data-dp-go]");
      if (go) go.disabled = false;
    }
    else out.innerHTML = `<progress max="100" value="${d.percent || 0}" style="width:100%"></progress><p class="muted small-text">${esc(d.message || "")}${d.secondsLeft ? ` · about ${Math.ceil(d.secondsLeft / 60)} min left` : ""} <button type="button" class="ghost small" data-dp-stop="${esc(id)}">Stop</button></p>`;
  }
  async function showDepth(id, box) {
    box.classList.remove("hidden");
    const can = await api(`api/jobs/${encodeURIComponent(id)}/depth`).catch(() => ({ possible: false, why: "?" }));
    const sl = (k, label, v, tip) => `<label title="${esc(tip)}">${esc(label)} <input type="range" min="0" max="1" step="0.05" value="${v}" data-dp="${k}" /></label>`;
    box.innerHTML = `<p class="muted">Blender gives the drawing real depth: every frame becomes a small 3D set – the sky / far wall stays far away, the ground comes towards
        the camera, the characters stand where their feet are. A slow camera move per scene then shows near and far moving differently (parallax).
        Light by the time of day, the painted lamps and fires as real lights on the characters, haze in the air and a soft focus behind the characters.
        The characters and places stay drawn by the 2D renderer. A <b>new copy</b> is made; the original stays.</p>
      ${can.possible ? `<div class="grid">
        <label>Camera <select data-dp="move"><option value="auto">A different slow move per scene</option><option value="push">Slow push in</option><option value="drift">Drift sideways</option><option value="rise">Rise up</option><option value="none">Still (light + haze only)</option></select></label>
        ${sl("strength", "Depth (camera move)", 0.5, "How far the camera moves – more = more parallax")}
        ${sl("haze", "Haze in the air", 0.5, "Far things fade into the air; lights glow in it")}
        ${sl("dof", "Soft focus behind", 0.4, "Depth of field: sharp characters, softer distance")}
        ${sl("light", "3D light", 0.5, "How much the time-of-day light and the lamps shade the drawing")}
        <label class="check"><input type="checkbox" data-dp="lamps" checked /> Painted lamps and fires light the characters</label></div>
        <button type="button" class="primary inline" data-dp-go="${esc(id)}">🎥 Make the depth &amp; light copy</button>` : `<p class="error">${esc(can.why || "")}</p>`}
      <div data-dp-out></div>`;
    depthStatus(id);
  }
  async function depthGo(id) {
    const box = depthBox(id);
    const v = (k) => box.querySelector(`[data-dp="${k}"]`);
    const body = { move: v("move").value, strength: +v("strength").value, haze: +v("haze").value, dof: +v("dof").value, light: +v("light").value, lamps: v("lamps").checked };
    try {
      const r = await api(`api/jobs/${encodeURIComponent(id)}/depth`, { json: body });
      DEPTH[id] = { task: r.id, state: "queued", percent: 0, message: "Starting…" };
      depthStatus(id);
      while (DEPTH[id] && ["queued", "running"].includes(DEPTH[id].state)) {
        await new Promise((res) => setTimeout(res, 1500));
        Object.assign(DEPTH[id], await api(`api/depth/${DEPTH[id].task}`));
        depthStatus(id);
      }
    } catch (e) {
      DEPTH[id] = { state: "error", message: e.message };
      depthStatus(id);
    }
  }

  document.addEventListener("click", async (e) => {
    const edJob = e.target.closest("[data-edit-job]");
    if (edJob) { openJob(edJob.dataset.editJob).catch((er) => toast(er.message, true)); return; }
    const dj = e.target.closest("[data-depth]");
    if (dj) { const box = depthBox(dj.dataset.depth); if (box) box.classList.contains("hidden") ? showDepth(dj.dataset.depth, box) : box.classList.add("hidden"); return; }
    const dg = e.target.closest("[data-dp-go]");
    if (dg) { dg.disabled = true; depthGo(dg.dataset.dpGo); return; }
    const ds = e.target.closest("[data-dp-stop]");
    if (ds) { const d = DEPTH[ds.dataset.dpStop]; if (d?.task) await api(`api/depth/${d.task}/cancel`, { method: "POST" }).catch(() => {}); return; }
    if (!e.target.closest("#tab-editor")) return;
    const b = e.target.closest("button, [data-gomark]");
    if (!b) return;
    const d = b.dataset;
    try {
      if (d.ed) return await edAction(d.ed, b);
      if ((d.ntpl || d.nclear || d.ndel || d.ndup || d.nclr || d.nfit || d.ntab) && nodeAction(d)) return;
      if (d.edlib) { S.libTab = d.edlib; return renderLib(); }
      if (d.insp) { S.inspTab = d.insp; renderInspector(); setTimeout(drawCurves); return; }
      if (d.openproj) return await openProject(d.openproj);
      if (d.openjob) return await openJob(d.openjob);
      if (d.importjob) {
        toast("Adding the video…");
        const imp = await api(`api/edit/projects/${S.pid}/import-job`, { json: { jobId: d.importjob, at: duration() > 0 ? S.t : 0 } });
        S.media.push(...imp.media.filter((m) => !media(m.id)));
        commit("Add generated video", () => {
          // new tracks: pictures above the existing pictures, sound tracks at the end
          for (const t of imp.tracks) {
            if (t.kind === "audio") S.P.tracks.push(t);
            else {
              const i = S.P.tracks.findIndex((x) => x.kind === "video" && ["overlay", "effects", "text", "subtitle"].includes(x.role));
              S.P.tracks.splice(i >= 0 ? i : S.P.tracks.filter((x) => x.kind === "video").length, 0, t);
            }
          }
          imp.clips.forEach((c) => S.P.clips.push(normClip(c)));
          ensure(S.P, "markers", []).push(...imp.markers);
          if (!S.P.clips.some((c) => !imp.clips.includes(c)) || S.P.clips.length === imp.clips.length) {
            S.P.settings.width = imp.settings.width; S.P.settings.height = imp.settings.height;
          }
        });
        zoomFit(); renderTimeline();
        if (imp.note) toast(imp.note);
        return;
      }
      if (d.addcopy) {
        const [jid, n] = d.addcopy.split("|");
        const m = await api(`api/edit/projects/${S.pid}/copy`, { json: { jobId: jid, n: +n } });
        S.media.push(m);
        commit("Add " + m.name, () => { const c = clipFromMedia(m, duration() > 0 ? S.t : 0); select(c.id); });
        return;
      }
      if (d.addmedia) { const m = media(d.addmedia); commit("Add " + m.name, () => { const c = clipFromMedia(m, S.t); select(c.id); }); return; }
      if (d.asbg) { const m = media(d.asbg); commit("Background picture", () => { const c = clipFromMedia(m, 0, { role: "background", dur: Math.max(5, duration()) }); c.fit = "fill"; moveTrackToBottom(c.track); select(c.id); }); return; }
      if (d.delmedia) {
        const used = S.P.clips.filter((c) => c.media === d.delmedia).length;
        if (!confirm(used ? `This is used by ${used} clip(s) – remove it and those clips?` : "Remove this from the project?")) return;
        await api(`api/edit/projects/${S.pid}/media/${d.delmedia}`, { method: "DELETE" });
        S.media = S.media.filter((m) => m.id !== d.delmedia);
        commit("Remove media", () => { S.P.clips = S.P.clips.filter((c) => c.media !== d.delmedia); });
        return renderLib();
      }
      if (d.relink) { S.relinkId = d.relink; $("#edRelink").click(); return; }
      if (d.matte) { makeMatte(d.matte); return; }
      if (d.matteoff) { const c = clipById(d.matteoff); if (c) commit("Cut-out removed", () => { delete c.matte; }); return; }
      if (d.removebg) {
        const model = $("#edRbModel")?.value || "";
        toast(model ? "🪄 Cutting out with the AI model… (the first time it may download the model)" : "✂ Cutting out…");
        const task = await api(`api/edit/projects/${S.pid}/media/${d.removebg}/removebg${model ? `?model=${encodeURIComponent(model)}` : ""}`, { method: "POST" });
        const done = await pollTask(task);
        S.media.push(done.result.media);
        const c = S.primary && clipById(S.primary);
        if (c && c.media === d.removebg) commit("Background removed", () => { c.media = done.result.media.id; });
        toast("✔ Cut out – the new see-through picture is in 📁 Media" + (done.result.detail?.method === "grabcut" ? " (busy background: check the edges)" : ""));
        return renderLib();
      }
      if (d.libadd) {
        const m = await api(`api/edit/projects/${S.pid}/library`, { json: { assetId: d.libadd } });
        S.media.push(m);
        const isPlace = d.libtype === "environment";
        commit("Add " + m.name, () => {
          const c = clipFromMedia(m, isPlace ? 0 : S.t, isPlace ? { role: "background", dur: Math.max(5, duration()) } : { role: "overlay" });
          if (isPlace) { c.fit = "fill"; moveTrackToBottom(c.track); }
          select(c.id);
        });
        return;
      }
      if (d.fxprev) return previewEffect(d.fxprev);
      if (d.fxadd) { commit("Effect: " + fxDef(d.fxadd).easy, () => { const c = newEffectClip(d.fxadd); S.P.clips.push(c); select(c.id); }); return; }
      if (d.addtext) return addText(d.addtext);
      if (d.addtrans) {
        const c = S.primary && clipById(S.primary);
        if (!c || !isVisual(c)) return toast("Select the clip that comes second first.");
        commit("Transition", () => { c.transition = { type: d.addtrans, dur: c.transition?.dur || 0.8 }; });
        S.inspTab = "trans";
        return renderInspector();
      }
      if (d.look) return applyLook(d.lookref, d.look);
      if (d.apre) {
        const p = S.deliver.clipAudioPresets.find((x) => x.id === d.apre);
        const targets = selected().filter((c) => c.audio);
        commit("Sound: " + p.name, () => {
          for (const c of targets) {
            const a = c.audio;
            // the processing goes back to "off", then the preset's (volume / fades only when the preset sets them)
            for (const k of ["voiceClear", "denoise", "isolate", "compressor", "compAmount", "limiter", "eq", "reverb", "echo"]) delete a[k];
            Object.assign(a, JSON.parse(JSON.stringify(p.audio)));
          }
        });
        toast(`🎚 ${p.name} on ${targets.length} clip(s)`);
        return;
      }
      if (d.loud !== undefined) {
        commit("Loudness", () => {
          const m = ensure(S.P, "master", {});
          if (d.loud === "off") m.normalize = false; else { m.normalize = true; m.loudness = +d.loud; }
        });
        return;
      }
      if (d.campreset) return moveCamPreset(d.campreset);
      if (d.move) { const c = clipById(S.primary); if (c) moveClipPreset(c, d.move); return; }
      if (d.kfbtn) {
        const [ref, prop, path] = d.kfbtn.split("|");
        const o = root(ref);
        commit("Keyframe " + prop, () => {
          const ks = ensure(ensure(o, "keyframes", {}), prop, []);
          const lt = localT(ref);
          const here = ks.findIndex((k) => Math.abs(k.t - lt) < 0.5 / fps());
          if (here >= 0) { ks.splice(here, 1); if (!ks.length) delete o.keyframes[prop]; }
          else upsertKf(ks, lt, +readCtl(ref, path, prop, +getPath(o, path) || 0));
        });
        return;
      }
      if (d.reset) {
        const [ref, path, def, kf] = d.reset.split("|");
        commit("Reset", () => { const o = root(ref); if (kf && o.keyframes?.[kf]) delete o.keyframes[kf]; setPath(o, path, +def); });
        return;
      }
      if (d.kfdel) { const [prop, i] = d.kfdel.split("|"); const c = clipById(S.primary); commit("Remove keyframe", () => { c.keyframes[prop].splice(+i, 1); if (!c.keyframes[prop].length) delete c.keyframes[prop]; }); return; }
      if (d.gokf) return setTime(+d.gokf);
      if (d.gomark !== undefined) return setTime(+d.gomark);
      if (d.delmark !== undefined) { commit("Remove marker", () => S.P.markers.splice(+d.delmark, 1)); return; }
      if (d.addfx) { const c = clipById(S.primary); commit("Effect on clip", () => ensure(c, "fx", []).push({ type: d.addfx, intensity: d.addfx === "blur" ? 0.3 : 0.6 })); return; }
      if (d.delfx !== undefined) { const c = clipById(S.primary); commit("Remove effect", () => c.fx.splice(+d.delfx, 1)); return; }
      if (d.speed) {
        // one speed for the whole clip (also ends a ⏱ speed curve): the same part of the video, so the length follows
        const c = clipById(S.primary);
        commit("Speed", () => { const used = srcMap(c)(c.dur); if (c.keyframes) delete c.keyframes.speed; c.speed = +d.speed; c.dur = r3(used / c.speed); });
        S.spdPt = null;
        return;
      }
      if (d.spdpre) { speedPreset(d.spdpre); return; }
      if (d.rot) { const c = clipById(S.primary); commit("Rotate", () => { c.transform.rotation = ((c.transform.rotation || 0) + 90) % 360; }); return; }
      if (d.center) { const c = clipById(S.primary); commit("Centre", () => { c.transform.x = 0.5; c.transform.y = 0.5; delete c.keyframes.x; delete c.keyframes.y; }); return; }
      if (d.fullframe) { const c = clipById(S.primary); commit("Full frame", () => { Object.assign(c.transform, { x: 0.5, y: 0.5, scale: 1, rotation: 0 }); c.fit = "fill"; }); return; }
      if (d.texty) { const c = clipById(S.primary); commit("Text position", () => { c.transform.y = +d.texty; delete c.keyframes.y; }); return; }
      if (d.colreset) { commit("Reset colour", () => { const o = root(d.colreset); if (d.colreset === "P") S.P.color = {}; else o.color = {}; }); return; }
      if (d.colcopy) {
        const c = root(d.colcopy);
        commit("Colour on the whole track", () => S.P.clips.filter((x) => x.track === c.track && x !== c).forEach((x) => { x.color = JSON.parse(JSON.stringify(c.color || {})); }));
        return;
      }
      if (d.bgblur) { const c = clipById(S.primary); commit("Blur background", () => { const f = ensure(c, "fx", []); const b = f.find((x) => x.type === "blur"); if (b) b.intensity = 0.3; else f.push({ type: "blur", intensity: 0.3 }); }); S.inspTab = "layerfx"; return renderInspector(); }
      if (d.bgdepth) { const c = clipById(S.primary); commit("Background depth", () => { const f = ensure(c, "fx", []); f.push({ type: "haze", intensity: 0.25, color: "#c9d6e6" }, { type: "blur", intensity: 0.08 }); }); return; }
      if (d.bgpan) { const c = clipById(S.primary); moveClipPreset(c, "pan"); return; }
      if (d.tabgo) { S.inspTab = d.tabgo; return renderInspector(); }
      if (d.trackstart) { S.boxMode = "track"; S.trackClip = d.trackstart; setView("edited"); $("#edBox").className = "edbox track hidden"; toast("🎯 Draw a box on the monitor around the thing to follow"); return; }
      if (d.trackuse) return useTrack(d.trackuse);
      if (d.pickcolor) { S.pickColor = S.primary; toast("🎯 Click on the monitor where the colour is"); return; }
      if (d.histopen) {
        const v = await api(`api/edit/projects/${S.pid}/history/${d.histopen}`);
        commit("Opened version " + d.histopen, () => { S.P = v; S.P.clips.forEach(normClip); });
        closeModal();
        return;
      }
      if (d.delrender) {
        if (!confirm("Delete this exported file?")) return;
        await api(`api/edit/projects/${S.pid}/renders/${encodeURIComponent(d.delrender)}`, { method: "DELETE" });
        $("#exList").innerHTML = rendersList(await api(`api/edit/projects/${S.pid}/renders`));
        return;
      }
      if (d.cancel) { await api(`api/edit/tasks/${d.cancel}/cancel`, { method: "POST" }); return; }
      if (d.thide) { commit("Hide track", () => { const t = trackById(d.thide); t.hidden = !t.hidden; }); return; }
      if (d.tlock) { commit("Lock track", () => { const t = trackById(d.tlock); t.locked = !t.locked; }); return; }
      if (d.tmute) { commit("Mute track", () => { const t = trackById(d.tmute); t.muted = !t.muted; }); return; }
      if (d.tsolo) { commit("Solo track", () => { const t = trackById(d.tsolo); t.solo = !t.solo; }); return; }
      if (d.tmenu) return trackMenu(d.tmenu);
    } catch (err) {
      toast(err.message, true);
    }
  });
  function moveTrackToBottom(tid) {
    const tr = S.P.tracks;
    const i = tr.findIndex((t) => t.id === tid);
    const [t] = tr.splice(i, 1);
    tr.unshift(t);
  }
  function trackMenu(tid) {
    const t = trackById(tid);
    const sameKind = S.P.tracks.filter((x) => x.kind === t.kind);
    modal(`<h3>Track: ${esc(t.name)}</h3>
      <label class="sel"><span class="lbl">Name</span><input id="trName" value="${esc(t.name)}" /></label>
      <label class="sel"><span class="lbl">Used for</span><select id="trRole">${(t.kind === "audio" ? ["dialogue", "narration", "music", "sfx", "audio"] : ["video", "background", "characters", "overlay", "effects", "adjust", "text", "subtitle"]).map((r) => `<option value="${r}" ${r === t.role ? "selected" : ""}>${roleName[r]}</option>`).join("")}</select></label>
      ${t.kind === "audio" ? `<label class="sel"><span class="lbl">Volume (dB)</span><input id="trVol" type="number" step="0.5" value="${t.volume || 0}" /></label><label class="chk"><input id="trDuck" type="checkbox" ${t.duck ? "checked" : ""}/> Quieter while someone speaks (ducking)</label>` : ""}
      <div class="btns"><button type="button" class="edb" data-trsave="${tid}">✔ Save</button>
        <button type="button" class="edb" data-trmove="${tid}|up" ${sameKind.indexOf(t) === sameKind.length - 1 ? "disabled" : ""}>${t.kind === "audio" ? "↓ Down" : "↑ Higher (in front)"}</button>
        <button type="button" class="edb" data-trmove="${tid}|down" ${sameKind.indexOf(t) === 0 ? "disabled" : ""}>${t.kind === "audio" ? "↑ Up" : "↓ Lower (behind)"}</button>
        <button type="button" class="edb" data-trdel="${tid}">🗑 Delete track</button></div>`);
  }
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-trsave],[data-trmove],[data-trdel]");
    if (!b || !e.target.closest("#edModal")) return;
    const d = b.dataset;
    if (d.trsave) {
      commit("Track settings", () => {
        const t = trackById(d.trsave);
        t.name = $("#trName").value || t.name;
        t.role = $("#trRole").value;
        if ($("#trVol")) t.volume = +$("#trVol").value || 0;
        if ($("#trDuck")) t.duck = $("#trDuck").checked;
      });
      closeModal();
    }
    if (d.trmove) {
      const [tid, dir] = d.trmove.split("|");
      commit("Track order", () => {
        const tr = S.P.tracks;
        const t = trackById(tid);
        const same = tr.filter((x) => x.kind === t.kind);
        const j = same.indexOf(t) + (dir === "up" ? 1 : -1);
        if (j < 0 || j >= same.length) return;
        const a = tr.indexOf(t), b2 = tr.indexOf(same[j]);
        [tr[a], tr[b2]] = [tr[b2], tr[a]];
      });
      closeModal();
    }
    if (d.trdel) {
      const n = S.P.clips.filter((c) => c.track === d.trdel).length;
      if (n && !confirm(`Delete the track and its ${n} clip(s)?`)) return;
      commit("Delete track", () => { S.P.tracks = S.P.tracks.filter((t) => t.id !== d.trdel); S.P.clips = S.P.clips.filter((c) => c.track !== d.trdel); });
      closeModal();
    }
  });

  async function edAction(a, btn) {
    switch (a) {
      case "new": return newProject();
      case "rename": {
        const n = prompt("Project name:", S.P?.name || "");
        if (n) { commit("Rename", () => { S.P.name = n; }); refreshProjects(); }
        return;
      }
      case "delete-project":
        if (!S.pid || !confirm(`Delete the project "${S.P.name}"? Its exports and uploaded files are deleted; your generated videos stay.`)) return;
        await api(`api/edit/projects/${S.pid}`, { method: "DELETE" });
        try { localStorage.removeItem("avs-ed-last"); } catch { /* */ }
        S.pid = null; S.P = null;
        return openProject(null);
      case "undo": return undo();
      case "redo": return redo();
      case "mode-easy": case "mode-adv":
        S.adv = a === "mode-adv";
        try { localStorage.setItem("avs-ed-adv", S.adv ? "1" : "0"); } catch { /* */ }
        $$("[data-ed^='mode-']").forEach((b) => b.classList.toggle("on", b.dataset.ed === a));
        renderInspector();
        setTimeout(drawCurves);
        return;
      case "history": return historyDialog();
      case "backup": return backupDialog();
      case "backup-go": {
        btn.disabled = true;
        const out = $("#bkOut");
        try {
          await save("Before backup", true);
          const task = await api(`api/edit/projects/${S.pid}/backup`, { method: "POST" });
          const done = await pollTask(task, (t) => { out.innerHTML = `<div class="bar"><i style="width:${t.progress || 0}%"></i></div><p class="muted">${esc(t.message)}</p>`; });
          out.innerHTML = `<p>✔ ${esc(done.message)} <a class="edb" href="${esc(done.result.url)}" download>⬇ Download (${(done.result.bytes / 1048576).toFixed(1)} MB)</a></p>`;
          $("#bkList").innerHTML = backupList(await api(`api/edit/projects/${S.pid}/backups`));
        } catch (e) { out.innerHTML = `<p class="bad">⚠ ${esc(e.message)}</p>`; } finally { btn.disabled = false; }
        return;
      }
      case "restore": return $("#edRestore").click();
      case "help": document.querySelector("[data-tab='guide']")?.click(); return;
      case "export": return exportDialog();
      case "export-go": return exportGo();
      case "close-modal": return closeModal();
      case "start": return setTime(0);
      case "end": return setTime(duration());
      case "prev": return setTime(S.t - 1 / fps());
      case "next": return setTime(S.t + 1 / fps());
      case "play": return play();
      case "view-edited": return setView("edited");
      case "view-original": return setView("original");
      case "view-split": return setView("split");
      case "fullscreen": return $("#edScreen").requestFullscreen?.();
      case "ask": return ask();
      case "assist-apply": commit("Assistant: " + $("#edAsk").value.trim().slice(0, 40), () => { S.P = S.assist; S.P.clips.forEach(normClip); }); $("#edAssistOut").classList.add("hidden"); $("#edAsk").value = ""; return;
      case "assist-close": $("#edAssistOut").classList.add("hidden"); return;
      case "split": return splitAt(S.t);
      case "delete": return deleteSel(false);
      case "ripple": return deleteSel(true);
      case "duplicate": return duplicateSel();
      case "copy": return copySel();
      case "paste": return paste();
      case "group": return groupSel();
      case "freeze": return freezeFrame();
      case "marker": return addMarker();
      case "snap": S.snap = !S.snap; btn.classList.toggle("on", S.snap); return;
      case "zoom-in": S.pps = clamp(S.pps * 1.5, 2, 600); return renderTimeline();
      case "zoom-out": S.pps = clamp(S.pps / 1.5, 2, 600); return renderTimeline();
      case "zoom-fit": zoomFit(); return renderTimeline();
      case "add-vtrack": commit("Video track", () => addTrack("video", "overlay", "Video " + (S.P.tracks.filter((t) => t.kind === "video").length + 1))); return;
      case "add-atrack": commit("Audio track", () => addTrack("audio", "sfx", "Audio " + (S.P.tracks.filter((t) => t.kind === "audio").length + 1))); return;
      case "record": return record();
      case "pick": return $("#edFile").click();
      case "drawchar": {
        const who = $("#edChar").value;
        const body = { action: $("#edCharAct").value, seconds: +$("#edCharSec").value || 4, talk: $("#edCharTalk").checked };
        if (who.startsWith("id:")) body.characterId = who.slice(3); else body.body = who.slice(5);
        const out = $("#edCharOut");
        const at = S.t;
        btn.disabled = true;
        try {
          const task = await api(`api/edit/projects/${S.pid}/character`, { json: body });
          const done = await pollTask(task, (t) => { out.textContent = `${t.message} ${t.progress ? t.progress + "%" : ""}`; });
          S.media.push(done.result.media);
          commit("Add character", () => {
            const c = clipFromMedia(done.result.media, at, { role: "characters", transform: done.result.transform, dur: body.seconds, loop: true });
            select(c.id);
          });
          out.textContent = "✔ Added – drag it on the monitor to place it.";
        } catch (e) { out.textContent = "⚠ " + e.message; } finally { btn.disabled = false; }
        return;
      }
      case "addlogo": {
        const id = $("#edLogo").value;
        if (!id) return toast("Choose the logo picture first.");
        commit("Logo", () => {
          const c = clipFromMedia(media(id), 0, { role: "overlay", dur: Math.max(5, duration()), transform: { x: 0.9, y: 0.1, scale: 0.12, opacity: 0.85 } });
          select(c.id);
        });
        return;
      }
      case "addcolor": {
        commit("Colour background", () => {
          const dur = Math.max(5, duration());
          const t = trackFor("video", "background", 0, dur);
          moveTrackToBottom(t.id);
          const c = normClip({ id: uid("c"), track: t.id, type: "color", name: "Colour background", start: 0, dur: r3(dur), fill: "#1e3c72", fill2: "#7fb3e6", fit: "fill" });
          S.P.clips.push(c);
          select(c.id);
        });
        return;
      }
      case "addadjust": {
        const [start, dur] = spanForNew();
        commit("Adjustment layer", () => {
          const t = trackFor("video", "adjust", start, dur);
          const c = normClip({ id: uid("c"), track: t.id, type: "adjust", name: "Adjustment", start: r3(start), dur: r3(dur), color: {}, fx: [] });
          S.P.clips.push(c);
          select(c.id);
        });
        return;
      }
      case "srtin": return $("#edSrt").click();
      case "srtout": return downloadSrt();
    }
  }

  document.addEventListener("input", (e) => {
    const el = e.target;
    if (!el.closest?.("#edInsp") || !el.dataset.ref) return;
    if (!S.pendingSnap) S.pendingSnap = snapshot();
    let v;
    if (el.dataset.bool) v = el.checked;
    else if (el.dataset.str) v = el.value;
    else v = +el.value;
    if (el.dataset.num) return;             // number boxes commit on change
    writeCtl(el.dataset.ref, el.dataset.path, el.dataset.kf || null, v);
    if (el.type === "range") {
      const out = el.parentElement.querySelector("output");
      if (out) out.textContent = fmtVal(v, el.dataset.unit);
      const nb = el.parentElement.querySelector("input.num");
      if (nb) nb.value = v;
    }
    scheduleStill(130);
    drawBox();
  });
  document.addEventListener("change", (e) => {
    const el = e.target;
    if (!el.closest?.("#tab-editor")) return;
    if (el.id === "edProject") return openProject(el.value).catch((er) => toast(er.message, true));
    if (el.dataset.spdval !== undefined || el.dataset.spdease !== undefined) return speedPointEdit(el);
    if (el.id === "exCodec" || el.id === "exEnc") return gpuHint();
    if (el.id === "edMatteModel") { S.matteModel = el.value; return renderInspector(); }
    if (el.id === "exProfile") setTimeout(gpuHint);
    if (el.id === "exProfile") {
      const p = (S.deliver?.profiles || []).find((x) => x.id === el.value);
      if (!p) return;
      const st = p.studio, short = Math.min(W(), H());
      const sizes = [720, 1080, 1440, 2160];
      $("#exShort").value = String(st.short ? sizes.filter((v) => v <= Math.max(st.short, 720)).pop() : sizes.filter((v) => v <= short).pop() || 720);
      $("#exFps").value = String(st.fps || fps());
      $("#exCodec").value = st.codec;
      $("#exQ").value = st.quality;
      $("#exLoud").value = st.loudness === null || st.loudness === undefined ? "" : String(st.loudness);
      $("#exFrame").value = st.frame || "";
      if ($("#exName").value === (S.P.name || "My edit")) $("#exName").value = `${S.P.name || "My edit"} – ${p.name}`;
      return;
    }
    if (el.id === "edSplit") return applySplit();
    if (el.id === "edQuality") return scheduleStill(0);
    if (el.id === "edFile") { upload([...el.files]).then((ms) => { if (ms.length) toast(`${ms.length} file(s) added – press ＋ or drag them onto the timeline`); }); el.value = ""; return; }
    if (el.id === "edLibType") return loadLibList();
    if (el.id === "edRelink") {
      const f = el.files[0];
      el.value = "";
      if (f && S.relinkId) relinkFile(S.relinkId, f).catch((er) => toast("Relink: " + er.message, true));
      return;
    }
    if (el.id === "edRestore") {
      const f = el.files[0];
      el.value = "";
      if (!f) return;
      const fd = new FormData();
      fd.append("file", f, f.name);
      toast("⬆ Restoring the backup…");
      fetch("api/edit/projects/restore", { method: "POST", body: fd }).then(async (r) => {
        const d = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
        await loadCatalog();
        load(d);
        toast(`✔ Restored as “${d.project.name}”`);
      }).catch((er) => toast("Restore: " + er.message, true));
      return;
    }
    if (el.id === "edSrt") {
      const f = el.files[0];
      if (!f) return;
      f.text().then((txt) => {
        const items = parseSrt(txt);
        if (!items.length) return toast("No subtitles found in this file.", true);
        commit("Import subtitles", () => {
          let t = S.P.tracks.find((x) => x.role === "subtitle");
          if (!t) t = addTrack("video", "subtitle", "Subtitles", []);
          t.hidden = false;
          for (const [a, b, text] of items) S.P.clips.push(normClip({ id: uid("c"), track: t.id, type: "text", name: text.slice(0, 30), start: r3(a), dur: r3(Math.max(0.2, b - a)),
            text: { text, font: "Nirmala UI", size: 44, color: "#ffffff", outline: 3, outlineColor: "#000000", shadow: 2, align: "center" }, transform: { x: 0.5, y: 0.9, scale: 1, rotation: 0, opacity: 1 } }));
        });
        toast(`${items.length} subtitles added`);
      });
      el.value = "";
      return;
    }
    if (el.dataset.addas) { const m = media(el.dataset.addas); const role = el.value; el.value = ""; if (role) commit("Add " + m.name, () => { const c = clipFromMedia(m, S.t, { role }); select(c.id); }); return; }
    if (el.dataset.replace) {
      const c = clipById(el.dataset.replace), m = media(el.value);
      if (!c || !m) return;
      commit("Replace with " + m.name, () => {
        c.media = m.id; c.in = 0; c.type = m.kind === "image" ? "image" : "video"; c.name = m.name;
        if (el.dataset.fill) c.fit = "fill";
        if (m.kind === "video" && m.duration && !c.loop && c.dur > m.duration) c.loop = true;
      });
      return;
    }
    if (el.dataset.fxreplace) {
      const c = clipById(el.dataset.fxreplace), d = fxDef(el.value);
      commit("Replace effect", () => {
        c.effect = { name: d.id, intensity: d.defaults.intensity, fadeIn: c.effect?.fadeIn ?? 0.25, fadeOut: c.effect?.fadeOut ?? 0.25, ...(d.positioned ? { x: d.defaults.x, y: d.defaults.y, size: d.defaults.size } : {}), ...(d.defaults.color ? { color: d.defaults.color } : {}) };
        c.name = d.easy;
      });
      return;
    }
    if (el.dataset.trackattach !== undefined && el.value) return useTrack("attach", el.value);
    if (el.dataset.nadd !== undefined) { const t = el.value; el.value = ""; if (t) addNode(t); return; }
    if (el.dataset.kfedit) { const [prop, i] = el.dataset.kfedit.split("|"); const c = clipById(S.primary); commit("Keyframe value", () => { c.keyframes[prop][+i].v = +el.value; }); return; }
    if (el.dataset.kfease) { const [prop, i] = el.dataset.kfease.split("|"); const c = clipById(S.primary); commit("Keyframe easing", () => { c.keyframes[prop][+i].ease = el.value; }); return; }
    if (el.matches("[data-projsize]")) {
      const [w, h] = el.value.split("x").map(Number);
      if (w && h) commit("Picture size", () => { S.P.settings.width = w; S.P.settings.height = h; });
      return;
    }
    if (el.dataset.ref) {
      if (el.dataset.num) {
        const v = +el.value;
        commit("Change", () => {
          const o = root(el.dataset.ref);
          setPath(o, el.dataset.path, r3(Math.max(el.dataset.path === "dur" ? 0.05 : el.dataset.path === "start" || el.dataset.path === "in" ? 0 : -1e9, v)));
        });
        return;
      }
      // (the value is written here too: some controls only send "change" – the undo step starts before it)
      if (!S.pendingSnap) S.pendingSnap = snapshot();
      const v = el.dataset.bool ? el.checked : el.dataset.str ? el.value : +el.value;
      writeCtl(el.dataset.ref, el.dataset.path, el.dataset.kf || null, v);
      commit("Change " + el.dataset.path.split(".").pop());
      // controls that change what is shown (key type, box …)
      if (el.dataset.str || el.dataset.bool) renderInspector();
    }
  });
  document.addEventListener("keydown", (e) => {
    if ($("#tab-editor")?.classList.contains("hidden") || !S.P) return;
    if (e.target.closest?.("input, textarea, select")) { if (e.key === "Enter" && e.target.id === "edAsk") ask(); return; }
    const k = (e.key || "").toLowerCase();
    if ((e.ctrlKey || e.metaKey) && k === "z") { e.preventDefault(); e.shiftKey ? redo() : undo(); return; }
    if ((e.ctrlKey || e.metaKey) && k === "y") { e.preventDefault(); redo(); return; }
    if ((e.ctrlKey || e.metaKey) && k === "c") { copySel(); return; }
    if ((e.ctrlKey || e.metaKey) && k === "v") { e.preventDefault(); paste(); return; }
    if ((e.ctrlKey || e.metaKey) && k === "d") { e.preventDefault(); duplicateSel(); return; }
    if ((e.ctrlKey || e.metaKey) && k === "s") { e.preventDefault(); save("Saved", true); return; }
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if ((k === "delete" || k === "backspace") && S.nodeFocus && S.node && !$("#edNodes").classList.contains("hidden")) {
      e.preventDefault();
      const n = compOf(clipById(S.primary))?.nodes.find((x) => x.id === S.node);
      if (n && n.type !== "out") nodeAction({ ndel: n.id });
      return;
    }
    if (k === " ") { e.preventDefault(); play(); }
    else if (k === "s") splitAt(S.t);
    else if (k === "delete" || k === "backspace") { e.preventDefault(); deleteSel(e.shiftKey); }
    else if (k === "m") addMarker();
    else if (k === "g") groupSel();
    else if (k === "arrowleft") { e.preventDefault(); setTime(S.t - (e.shiftKey ? 1 : 1 / fps())); }
    else if (k === "arrowright") { e.preventDefault(); setTime(S.t + (e.shiftKey ? 1 : 1 / fps())); }
    else if (k === "home") setTime(0);
    else if (k === "end") setTime(duration());
    else if (k === "escape") { select(null); closeModal(); }
  });

  // timeline pointer + media drag and drop
  document.addEventListener("pointerdown", (e) => {
    S.nodeFocus = !!e.target.closest?.("#edNodes");
    if (e.target.closest("#edNodeSvg")) nodesPointer(e);
    else if (e.target.closest("#edTimeline") && !e.target.closest("button")) tlPointer(e);
    else if (e.target.closest("#edScreen")) {
      if (S.pickColor) {
        // take the colour under the click from the preview picture
        const img = $("#edStill");
        const r = img.getBoundingClientRect();
        const cv = document.createElement("canvas");
        cv.width = img.naturalWidth; cv.height = img.naturalHeight;
        const g = cv.getContext("2d");
        g.drawImage(img, 0, 0);
        const scr = screenRect(), sr = $("#edScreen").getBoundingClientRect();
        const fx = (e.clientX - sr.left - scr.x) / scr.w, fy = (e.clientY - sr.top - scr.y) / scr.h;
        void r;
        const p = g.getImageData(clamp(Math.round(fx * cv.width), 0, cv.width - 1), clamp(Math.round(fy * cv.height), 0, cv.height - 1), 1, 1).data;
        const hex = "#" + [p[0], p[1], p[2]].map((v) => v.toString(16).padStart(2, "0")).join("");
        const c = clipById(S.pickColor);
        S.pickColor = null;
        if (c) commit("Key colour", () => { ensure(c, "key", {}).color = hex; });
        toast("Colour " + hex);
        return;
      }
      if (e.target.closest("#edNodeOv [data-mh]")) nodeOvDrag(e);
      else monitorDrag(e);
    } else if (e.target.closest("canvas.crv")) curvesPointer(e);
    else if (e.target.closest("canvas.spd")) speedPointer(e);
    else if (e.target.closest("[data-crvch]")) { S.crv = e.target.closest("[data-crvch]").dataset.crvch; renderInspector(); setTimeout(drawCurves); }
  });
  document.addEventListener("dragstart", (e) => {
    const m = e.target.closest?.("[data-media]");
    if (m) e.dataTransfer.setData("text/avs-media", m.dataset.media);
  });
  document.addEventListener("dragover", (e) => {
    if (e.target.closest?.("#edTimeline, #edDrop, #edLib")) { e.preventDefault(); e.target.closest("#edDrop")?.classList.add("over"); }
  });
  document.addEventListener("dragleave", (e) => { e.target.closest?.("#edDrop")?.classList.remove("over"); });
  document.addEventListener("drop", async (e) => {
    const tl = e.target.closest?.("#edTimeline");
    const lib = e.target.closest?.("#edDrop, #edLib");
    if (!tl && !lib) return;
    e.preventDefault();
    $("#edDrop")?.classList.remove("over");
    const mid = e.dataTransfer.getData("text/avs-media");
    let at = S.t, track = null;
    if (tl) {
      const r = $("#edTimeline .tlin").getBoundingClientRect();
      at = Math.max(0, (e.clientX - r.left - HEAD) / S.pps);
      track = e.target.closest(".row")?.dataset.track || null;
    }
    let ms = mid ? [media(mid)] : [];
    if (!ms.length && e.dataTransfer.files?.length) ms = await upload([...e.dataTransfer.files]);
    if (!tl || !ms.length) return;
    commit("Add to timeline", () => {
      let t0 = at;
      for (const m of ms) {
        const t = track && trackById(track);
        const ok = t && ((m.kind === "audio") === (t.kind === "audio")) && !t.locked && free(t, t0, m.kind === "image" ? 5 : m.duration || 5);
        const c = clipFromMedia(m, t0, ok ? { track: t.id, role: t.role } : {});
        t0 = end(c);
        select(c.id);
      }
    });
  });
  window.addEventListener("resize", () => { if (S.P) drawBox(); });
  document.addEventListener("fullscreenchange", () => setTimeout(drawBox, 100));
  $("#edSplit")?.addEventListener("input", applySplit);
  // curves are drawn after each inspector render
  const mo = new MutationObserver(() => { drawCurves(); drawSpeed(); });
  if ($("#edInsp")) mo.observe($("#edInsp"), { childList: true });

  window.avsEditor = { openJob, openProject, setTime, select, state: S };
})();
