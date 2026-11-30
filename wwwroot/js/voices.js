// 🎙 My voices: add real voice samples (file or microphone), see what was measured, try new text in that voice as any
// kind of character, hear the real sample changed into a girl / boy / old voice, rename, delete. No AI anywhere.
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const KINDS = { male: "Man", female: "Woman", boy: "Boy", girl: "Girl", oldman: "Old man", oldwoman: "Old woman" };
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const TRY = {
    "bn-IN": "রাজু, তুমি কোথায় গিয়েছিলে? আমি সারা দিন তোমাকে খুঁজেছি।",
    "hi-IN": "राजू, तुम कहाँ गए थे? मैं पूरे दिन तुम्हें ढूँढता रहा।",
    "en-IN": "Raju, where did you go? I looked for you all day.",
  };
  const form = $("#voiceForm");
  if (!form) return;
  const list = $("#voiceList"), msg = $("#voiceMsg");
  let recorded = null, rec = null, chunks = [], recStart = 0, recTimer = 0;

  async function api(url, opt) {
    const r = await fetch(url, opt);
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.error || `Error ${r.status}`);
    return j;
  }
  function say(t, bad) { msg.textContent = t; msg.className = "small-text " + (bad ? "error" : "muted"); }

  async function load() {
    let voices = [];
    try { voices = await api("/api/voices"); } catch (e) { list.innerHTML = `<p class="error">${esc(e.message)}</p>`; return; }
    const cnt = $("#voiceCount");
    if (cnt) cnt.textContent = voices.length ? String(voices.length) : "";
    if (!voices.length) { list.innerHTML = `<p class="muted">No samples yet – add a man's, a woman's or your own voice above.</p>`; return; }
    list.innerHTML = voices.map((v) => `
      <article class="vcard" data-id="${esc(v.id)}">
        <header>
          <b class="vname">${esc(v.name)}</b>
          <select class="vkind" title="What kind of voice the sample is">${Object.entries(KINDS).map(([k, l]) =>
            `<option value="${k}"${k === v.kind ? " selected" : ""}>${l}</option>`).join("")}</select>
          <button type="button" class="x vdel" title="Delete this sample">🗑</button>
        </header>
        <audio controls preload="none" src="${esc(v.url)}"></audio>
        <div class="vmeasure">
          <span title="Middle pitch of the voice">🎵 ${Math.round(v.pitch)} Hz</span>
          <span title="How much the voice goes up and down">↕ ${v.range} semitones</span>
          <span title="Syllables a second">⏩ ${v.speed}/s</span>
          <span title="Length of the sample">⏱ ${v.seconds} s</span>
        </div>
        <details class="vtry">
          <summary>▶ Try a sentence in this voice</summary>
          <textarea rows="2" class="vtext">${esc(TRY["bn-IN"])}</textarea>
          <div class="row wrap">
            <select class="vlang"><option value="bn-IN">Bengali</option><option value="hi-IN">Hindi</option><option value="en-IN">English</option></select>
            <select class="vas" title="Speak as">${Object.entries(KINDS).map(([k, l]) =>
              `<option value="${k}"${k === v.kind ? " selected" : ""}>as ${l}</option>`).join("")}</select>
            <button type="button" class="ghost small vgo">▶ Speak</button>
            <button type="button" class="ghost small vfit" title="Your real sample, changed into the chosen kind of voice (pitch and voice size)">🎙 Real sample as …</button>
          </div>
          <audio controls class="vout hidden"></audio>
          <p class="small-text vstate muted"></p>
        </details>
      </article>`).join("");
  }

  list.addEventListener("change", async (e) => {
    const card = e.target.closest(".vcard");
    if (!card) return;
    if (e.target.classList.contains("vkind")) {
      try { await api(`/api/voices/${card.dataset.id}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ kind: e.target.value }) }); }
      catch (err) { alert(err.message); }
    }
    if (e.target.classList.contains("vlang")) $(".vtext", card).value = TRY[e.target.value] || "";
  });
  list.addEventListener("click", async (e) => {
    const card = e.target.closest(".vcard");
    if (!card) return;
    const id = card.dataset.id, out = $(".vout", card), st = $(".vstate", card);
    if (e.target.classList.contains("vdel")) {
      if (!confirm(`Delete the voice sample “${$(".vname", card).textContent}”?`)) return;
      try { await api(`/api/voices/${id}`, { method: "DELETE" }); load(); } catch (err) { alert(err.message); }
      return;
    }
    const go = e.target.classList.contains("vgo"), fit = e.target.classList.contains("vfit");
    if (!go && !fit) return;
    e.target.disabled = true;
    st.textContent = go ? "Speaking…" : "Changing the real sample…";
    try {
      const body = { text: $(".vtext", card).value, as: $(".vas", card).value, language: $(".vlang", card).value };
      const r = await api(`/api/voices/${id}/${go ? "try" : "fit"}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      out.src = r.url + "?t=" + Date.now();
      out.classList.remove("hidden");
      out.play().catch(() => {});
      st.textContent = go ? "The studio voice at this sample's pitch, speed and tone colour (no AI)."
        : (r.changed ? "Your real sample with its pitch and voice size moved." : "The sample already is this kind of voice.");
    } catch (err) { st.textContent = "⚠ " + err.message; }
    e.target.disabled = false;
  });

  // ⏺ record a sample in the browser
  $("#voiceRec").addEventListener("click", async () => {
    const b = $("#voiceRec"), st = $("#voiceRecState");
    if (rec && rec.state === "recording") { rec.stop(); return; }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
      chunks = [];
      rec = new MediaRecorder(stream);
      rec.ondataavailable = (ev) => { if (ev.data.size) chunks.push(ev.data); };
      rec.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        clearInterval(recTimer);
        recorded = new Blob(chunks, { type: rec.mimeType || "audio/webm" });
        b.textContent = "⏺ Record again";
        st.textContent = `✓ ${Math.round((Date.now() - recStart) / 1000)} s recorded – press “Add this voice”`;
        $("#voiceFile").value = "";
      };
      rec.start();
      recStart = Date.now();
      b.textContent = "⏹ Stop";
      recTimer = setInterval(() => { st.textContent = `● Recording… ${Math.round((Date.now() - recStart) / 1000)} s (talk normally, 20–30 s is good)`; }, 300);
    } catch (err) { st.textContent = "⚠ The microphone could not be used: " + err.message; }
  });
  $("#voiceFile").addEventListener("change", () => { recorded = null; $("#voiceRecState").textContent = ""; });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const file = $("#voiceFile").files[0];
    if (!file && !recorded) { say("Choose a sample file or record one first.", true); return; }
    const fd = new FormData();
    fd.append("name", form.name.value);
    fd.append("kind", form.kind.value);
    if (file) fd.append("audio", file);
    else fd.append("audio", recorded, "recording.webm");
    const btn = $("#voiceAdd");
    btn.disabled = true;
    say("Measuring the voice…");
    try {
      const v = await api("/api/voices", { method: "POST", body: fd });
      say(`✓ “${v.name}” added – ${KINDS[v.kind] || v.kind}, ${Math.round(v.pitch)} Hz, ${v.speed} syllables a second.`);
      form.reset();
      recorded = null;
      $("#voiceRecState").textContent = "";
      $("#voiceRec").textContent = "⏺ Record with the microphone";
      load();
    } catch (err) { say("⚠ " + err.message, true); }
    btn.disabled = false;
  });

  document.addEventListener("voices:open", load);
  load();
})();
