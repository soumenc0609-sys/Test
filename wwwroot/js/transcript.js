// 📝 Video → script tab: upload a video, get what is said in it as text - by speaker, scene by scene (30 s at most) -
// change it, export everything as .txt, or send it to the scene cards of "Make a video".
// The server does the work (Services/VideoScriptService.cs, PhotoAnalysis/video_script.py); this file uploads,
// follows the progress (also after a refresh of the page) and holds the text while you edit it.
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  if (!$("#tab-transcript")) return;
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const KINDS = [["male", "Man"], ["female", "Woman"], ["girl", "Girl"], ["boy", "Boy"], ["oldman", "Old man"], ["oldwoman", "Old woman"]];
  const BODY = { male: "man", female: "woman", girl: "girl", boy: "boy", oldman: "oldman", oldwoman: "oldwoman" };
  const LANG = { bn: "bn-IN", hi: "hi-IN", en: "en-IN" };
  const KEY_TASK = "avs-transcript-task", KEY_DOC = "avs-transcript-doc";
  const mmss = (t) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;

  let doc = null;          // {title, language, duration, speakers:[{id,name,kind,seconds}], scenes:[{start,end,bg,time,lines:[{speaker,text,start,end}]}], notes}
  let places = [];         // the places a scene can have (from the website's list)
  let xhr = null, taskId = null;

  const store = {
    get(k) { try { return JSON.parse(localStorage.getItem(k) || "null"); } catch { return null; } },
    set(k, v) { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, JSON.stringify(v)); } catch { /* private mode / full */ } },
  };
  const saveDoc = () => store.set(KEY_DOC, doc);

  fetch("api/options").then((r) => r.json()).then((o) => { places = (o.backgrounds || []).filter((b) => b.id !== "image" && b.id !== "plain"); if (doc) render(); }).catch(() => {});

  // ---------------------------------------------------------------- upload + progress
  function busy(on, msg = "") {
    $("#tsGo").disabled = on;
    $("#tsCancel").classList.toggle("hidden", !on);
    $("#tsTrack").classList.toggle("hidden", !on);
    $("#tsMsg").textContent = msg;
    if (!on) $("#tsFill").style.width = "0%";
  }

  $("#tsGo").addEventListener("click", () => {
    const file = $("#tsFile").files[0];
    if (!file) { $("#tsMsg").textContent = "Choose a video file first."; return; }
    if (file.size > 1024 * 1024 * 1024) { $("#tsMsg").textContent = "⚠ The video is too big (max 1 GB)."; return; }
    if (doc && !confirm("Read this video instead of the script that is here now? (Export it first if you still need it.)")) return;
    const fd = new FormData();
    fd.append("video", file, file.name);
    fd.append("language", $("#tsLang").value);
    busy(true, "⬆ Uploading… 0 %");
    xhr = new XMLHttpRequest();
    xhr.open("POST", "api/video-script");
    xhr.upload.onprogress = (e) => {
      if (!e.lengthComputable) return;
      const p = Math.round(e.loaded * 100 / e.total);
      $("#tsMsg").textContent = `⬆ Uploading… ${p} %`;
      $("#tsFill").style.width = Math.max(2, p * 0.05) + "%";
    };
    xhr.onerror = () => { xhr = null; busy(false, "⚠ The upload failed – is the website still running?"); };
    xhr.onabort = () => { xhr = null; busy(false, "Cancelled."); };
    xhr.onload = () => {
      let j = {};
      try { j = JSON.parse(xhr.responseText || "{}"); } catch { /* not JSON */ }
      const ok = xhr.status >= 200 && xhr.status < 300;
      xhr = null;
      if (!ok || !j.id) { busy(false, "⚠ " + (j.error || "The video was not accepted.")); return; }
      follow(j.id);
    };
    xhr.send(fd);
  });

  $("#tsCancel").addEventListener("click", async () => {
    if (xhr) { xhr.abort(); return; }
    if (taskId) await fetch(`api/video-script/${encodeURIComponent(taskId)}/cancel`, { method: "POST" }).catch(() => {});
  });

  async function follow(id) {
    taskId = id;
    store.set(KEY_TASK, { id, at: Date.now() });
    busy(true, "⏳ Starting…");
    let missing = 0;
    for (;;) {
      await new Promise((r) => setTimeout(r, 1200));
      let r, t;
      try {
        r = await fetch(`api/video-script/${encodeURIComponent(id)}`, { cache: "no-store" });
        t = await r.json().catch(() => ({}));
      } catch {
        $("#tsMsg").textContent = "⏳ The website is restarting – the work carries on when it is back…";
        continue;
      }
      if (r.status === 404) { if (++missing < 4) continue; store.set(KEY_TASK, null); taskId = null; busy(false, "⚠ This task is not there any more."); return; }
      missing = 0;
      if (t.state === "done") {
        store.set(KEY_TASK, null);
        taskId = null;
        busy(false, "✓ Ready – check the speakers and the text below.");
        open(t.result);
        return;
      }
      if (t.state === "error" || t.state === "cancelled") {
        store.set(KEY_TASK, null);
        taskId = null;
        busy(false, t.state === "cancelled" ? "Cancelled." : "⚠ " + t.message);
        return;
      }
      $("#tsMsg").textContent = `⏳ ${t.message || "Working…"} ${t.percent | 0} %`;
      $("#tsFill").style.width = Math.max(5, t.percent | 0) + "%";
    }
  }

  // ---------------------------------------------------------------- the script on the page
  function open(res) {
    doc = {
      title: res.title || "Video", language: res.language || "", duration: res.duration || 0, max: res.maxScene || 30,
      notes: res.notes || [],
      speakers: (res.speakers || []).map((s) => ({ id: s.id, name: s.name, kind: s.name === "Narrator" ? "female" : s.kind, seconds: s.seconds, pitch: s.pitch })),
      scenes: (res.scenes || []).map((s) => ({ start: s.start, end: s.end, bg: s.bg || "", time: s.time || "",
        lines: (s.lines || []).map((l) => ({ speaker: l.speaker, text: l.text, start: l.start, end: l.end })) })),
    };
    saveDoc();
    render();
    $("#tsResult").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  const nameOf = (id) => doc.speakers.find((s) => s.id === id)?.name || "Narrator";
  const speakerOptions = (sel) => doc.speakers.map((s) => `<option value="${esc(s.id)}" ${s.id === sel ? "selected" : ""}>${esc(s.name)}</option>`).join("");

  function render() {
    if (!doc) { $("#tsResult").classList.add("hidden"); return; }
    $("#tsResult").classList.remove("hidden");
    $("#tsTitle").textContent = "Script of “" + doc.title + "”";
    const lines = doc.scenes.reduce((a, s) => a + s.lines.length, 0);
    $("#tsInfo").textContent = `${doc.scenes.length} scene${doc.scenes.length === 1 ? "" : "s"} (none longer than ${doc.max} s) · ${lines} line${lines === 1 ? "" : "s"} · ` +
      `${doc.speakers.length} speaker${doc.speakers.length === 1 ? "" : "s"}${doc.language ? " · language found: " + doc.language : ""}${doc.duration ? " · video " + mmss(doc.duration) : ""}`;
    $("#tsNotes").innerHTML = doc.notes.map((n) => `<li>${esc(n)}</li>`).join("");
    $("#tsSpeakers").innerHTML = doc.speakers.map((s, i) => `
      <span class="tsspeaker">
        <input type="text" data-sp-name="${i}" value="${esc(s.name)}" maxlength="30" aria-label="Name of speaker ${i + 1}" title="The name of this speaker – a character from your library, a new name, or Narrator" />
        <select data-sp-kind="${i}" aria-label="Kind of voice" ${s.name === "Narrator" ? "disabled" : ""} title="What kind of character this is (its body and voice in your animation)">
          ${KINDS.map(([v, l]) => `<option value="${v}" ${v === s.kind ? "selected" : ""}>${l}</option>`).join("")}</select>
        <span class="muted small-text">${s.seconds ? Math.round(s.seconds) + " s" : ""}${s.pitch ? " · " + s.pitch + " Hz" : ""}</span>
        <button type="button" class="x" data-sp-del="${i}" title="Remove this speaker (the lines go to the narrator)" ${doc.speakers.length <= 1 ? "disabled" : ""}>×</button>
      </span>`).join("");
    const placeOpts = (sel) => `<option value="">✨ Auto</option>` + places.map((p) => `<option value="${esc(p.id)}" ${p.id === sel ? "selected" : ""}>${esc(p.label)}</option>`).join("");
    const timeOpts = (sel) => [["", "✨ Auto"], ["day", "Day"], ["evening", "Evening"], ["night", "Night"], ["spooky", "Spooky night"]]
      .map(([v, l]) => `<option value="${v}" ${v === sel ? "selected" : ""}>${l}</option>`).join("");
    $("#tsScenes").innerHTML = doc.scenes.map((s, i) => `
      <div class="tsscene">
        <h5>Scene ${i + 1} <span class="muted small-text">${mmss(s.start)} – ${mmss(s.end)} · ${Math.round(s.end - s.start)} s</span>
          <select data-sc-bg="${i}" aria-label="Place of scene ${i + 1}" title="The place of this scene in your animation">${placeOpts(s.bg)}</select>
          <select data-sc-time="${i}" aria-label="Time of day of scene ${i + 1}">${timeOpts(s.time)}</select>
          <button type="button" class="ghost small danger" data-sc-del="${i}" title="Delete this scene">✕ Scene</button></h5>
        ${s.lines.map((l, li) => `
          <div class="tsline">
            <select data-ln-sp="${i}:${li}" aria-label="Who says it">${speakerOptions(l.speaker)}</select>
            <textarea data-ln-text="${i}:${li}" rows="1" aria-label="What is said">${esc(l.text)}</textarea>
            <span class="tstime">${mmss(l.start)} <button type="button" class="x" data-ln-del="${i}:${li}" title="Delete this line">×</button></span>
          </div>`).join("")}
        <button type="button" class="ghost small" data-ln-add="${i}">＋ Add line</button>
      </div>`).join("");
  }

  const box = $("#tsResult");
  box.addEventListener("input", (e) => {
    const t = e.target;
    if (t.dataset.lnText) {
      const [i, li] = t.dataset.lnText.split(":").map(Number);
      doc.scenes[i].lines[li].text = t.value;
      saveDoc();
    } else if (t.dataset.spName !== undefined) {
      doc.speakers[+t.dataset.spName].name = t.value.replace(/[:：\[\]()]/g, "").slice(0, 30);
      saveDoc();
    }
  });
  box.addEventListener("change", (e) => {
    const t = e.target;
    if (t.dataset.spName !== undefined) {
      const s = doc.speakers[+t.dataset.spName];
      s.name = s.name.trim() || "Voice " + (+t.dataset.spName + 1);
      render();                                   // the new name shows in every line
    } else if (t.dataset.spKind !== undefined) doc.speakers[+t.dataset.spKind].kind = t.value;
    else if (t.dataset.lnSp) { const [i, li] = t.dataset.lnSp.split(":").map(Number); doc.scenes[i].lines[li].speaker = t.value; }
    else if (t.dataset.scBg !== undefined) doc.scenes[+t.dataset.scBg].bg = t.value;
    else if (t.dataset.scTime !== undefined) doc.scenes[+t.dataset.scTime].time = t.value;
    else return;
    saveDoc();
  });
  box.addEventListener("click", (e) => {
    const t = e.target.closest("button");
    if (!t) return;
    if (t.dataset.spDel !== undefined) {
      const gone = doc.speakers.splice(+t.dataset.spDel, 1)[0];
      let narr = doc.speakers.find((s) => s.name === "Narrator");
      if (!narr) { narr = { id: "narr" + Date.now(), name: "Narrator", kind: "female", seconds: 0 }; doc.speakers.unshift(narr); }
      doc.scenes.forEach((s) => s.lines.forEach((l) => { if (l.speaker === gone.id) l.speaker = narr.id; }));
    } else if (t.dataset.scDel !== undefined) {
      if (!confirm(`Delete scene ${+t.dataset.scDel + 1} with its lines?`)) return;
      doc.scenes.splice(+t.dataset.scDel, 1);
    } else if (t.dataset.lnDel) {
      const [i, li] = t.dataset.lnDel.split(":").map(Number);
      doc.scenes[i].lines.splice(li, 1);
    } else if (t.dataset.lnAdd !== undefined) {
      const s = doc.scenes[+t.dataset.lnAdd], last = s.lines[s.lines.length - 1];
      s.lines.push({ speaker: last?.speaker || doc.speakers[0].id, text: "", start: last?.end ?? s.start, end: last?.end ?? s.start });
    } else return;
    saveDoc();
    render();
  });
  $("#tsAddSpeaker").addEventListener("click", () => {
    if (!doc) return;
    doc.speakers.push({ id: "n" + Date.now(), name: "Voice " + (doc.speakers.length + 1), kind: "male", seconds: 0 });
    saveDoc();
    render();
  });

  // ---------------------------------------------------------------- ⬇ everything as one .txt, scene by scene
  function asText() {
    const out = [`${doc.title}`, `${doc.scenes.length} scenes · speakers: ${doc.speakers.map((s) => s.name).join(", ")}`, ""];
    doc.scenes.forEach((s, i) => {
      const where = [s.bg && (places.find((p) => p.id === s.bg)?.label || s.bg), s.time].filter(Boolean).join(", ");
      out.push(`===== Scene ${i + 1}  (${mmss(s.start)} – ${mmss(s.end)}, ${Math.round(s.end - s.start)} s)${where ? "  [" + where + "]" : ""} =====`);
      s.lines.filter((l) => l.text.trim()).forEach((l) => out.push(`${nameOf(l.speaker)}: ${l.text.trim().replace(/\s*\n\s*/g, " ")}`));
      out.push("");
    });
    return out.join("\r\n");
  }
  $("#tsExport").addEventListener("click", () => {
    if (!doc) return;
    // (with a byte-order mark, so Notepad shows Hindi and Bengali letters correctly)
    const blob = new Blob(["﻿" + asText()], { type: "text/plain;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = (doc.title.replace(/[\\/:*?"<>|]+/g, " ").trim() || "script") + " - script.txt";
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  });

  // ---------------------------------------------------------------- 🎬 onto the scene cards of "Make a video"
  $("#tsSend").addEventListener("click", () => {
    if (!doc) return;
    const script = doc.scenes.filter((s) => s.lines.some((l) => l.text.trim())).map((s) => {
      const tags = [];
      if (s.bg) tags.push(`[bg=${s.bg}]`);
      if (s.time) tags.push(`[time=${s.time}]`);
      tags.push(`[dur=${Math.max(1, Math.min(120, Math.round(s.end - s.start)))}]`, "[cast=auto]", "[props=auto]");
      const lines = s.lines.filter((l) => l.text.trim()).map((l) => `${nameOf(l.speaker)}: ${l.text.trim().replace(/\s*\n\s*/g, " ")}`);
      return [tags.join(" "), ...lines].join("\n");
    }).join("\n\n");
    if (!script) { alert("There is no text to send yet."); return; }
    const standIns = Object.fromEntries(doc.speakers.filter((s) => s.name !== "Narrator").map((s) => [s.name, BODY[s.kind] || "man"]));
    document.dispatchEvent(new CustomEvent("script:load", { detail: { script, standIns, title: doc.title, language: LANG[doc.language] || "" } }));
  });

  // ---------------------------------------------------------------- after a refresh: the work in progress and the last script are back
  const savedDoc = store.get(KEY_DOC);
  if (savedDoc?.scenes) { doc = savedDoc; render(); }
  const savedTask = store.get(KEY_TASK);
  if (savedTask?.id && Date.now() - savedTask.at < 6 * 3600e3) follow(savedTask.id);
})();
