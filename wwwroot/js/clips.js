// 🔔 Clips tab: a "Subscribe · Like · Share" animation and "Text to video" - both made on the server by the
// studio's own code (Renderer2D/clips.py). This file sends the settings, follows the progress and shows the result.
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  if (!$("#tab-clips")) return;

  // live numbers next to the sliders
  document.addEventListener("input", (e) => {
    const f = e.target.closest("#subForm");
    if (!f || e.target.type !== "range") return;
    const out = f.querySelector(`[data-out="${e.target.name}"]`);
    if (out) out.textContent = e.target.name === "volume" ? `${e.target.value} %` : `${e.target.value} s`;
  });

  // ➕ your own extra sounds: file, when it starts, how loud
  let soundRows = 0;
  $("#subAddSound").addEventListener("click", () => {
    if ($("#subSounds").children.length >= 6) return alert("Up to 6 extra sounds.");
    const i = soundRows++;
    const row = document.createElement("div");
    row.className = "soundrow";
    row.innerHTML = `<input type="file" accept=".mp3,.wav,.m4a,.aac,.ogg,.flac,audio/*" data-i="${i}" aria-label="Sound file" />
      <label>starts at <input type="number" min="0" max="12" step="0.1" value="0" data-start="${i}" /> s</label>
      <label>volume <input type="number" min="0" max="200" step="1" value="100" data-volume="${i}" /> %</label>
      <button type="button" class="x" title="Remove this sound">×</button>`;
    row.querySelector(".x").onclick = () => row.remove();
    $("#subSounds").append(row);
  });

  // the clip being made is remembered: after a refresh of the page (or a restart of the website) it is followed again
  const KEY = (kind) => "avs-clip-" + kind;
  const remember = (kind, v) => { try { v ? localStorage.setItem(KEY(kind), JSON.stringify(v)) : localStorage.removeItem(KEY(kind)); } catch { /* private mode */ } };
  const remembered = (kind) => { try { return JSON.parse(localStorage.getItem(KEY(kind)) || "null"); } catch { return null; } };

  async function follow(id, msg, box, kind) {
    remember(kind, { id, at: Date.now() });
    let missing = 0;
    for (;;) {
      await new Promise((r) => setTimeout(r, 700));
      let r, t;
      try {
        r = await fetch(`api/clips/${encodeURIComponent(id)}`);
        t = await r.json().catch(() => ({}));
      } catch {
        msg.textContent = "⏳ The website is restarting – the clip carries on as soon as it is back…";
        await new Promise((res) => setTimeout(res, 2000));
        continue;
      }
      if (r.status === 404 && ++missing < 3) continue;
      if (!r.ok) { remember(kind, null); throw new Error(t.error || r.status); }
      missing = 0;
      msg.textContent = t.state === "running" ? `⏳ ${t.message} ${t.percent} %` : t.message;
      if (t.state === "error") { remember(kind, null); throw new Error(t.message); }
      if (t.state === "done") { remember(kind, { id, at: Date.now(), done: true }); return show(t.result, box, kind); }
    }
  }

  // after a reload: the clip that was being made (or the last one made, for an hour) is shown again
  for (const [kind, msgSel, boxSel, btnSel] of [["subscribe", "#subMsg", "#subResult", "#subGo"], ["text", "#textMsg", "#textResult", "#textGo"]]) {
    const saved = remembered(kind);
    if (!saved?.id) continue;
    if (saved.done && Date.now() - saved.at > 3600e3) { remember(kind, null); continue; }
    const msg = $(msgSel), btn = $(btnSel);
    btn.disabled = !saved.done;
    msg.textContent = saved.done ? "" : "⏳ Following the clip that was being made…";
    follow(saved.id, msg, $(boxSel), kind)
      .then(() => { if (!saved.done) msg.textContent = "✓ Ready – download it below"; })
      .catch((err) => { msg.textContent = "⚠ " + err.message; })
      .finally(() => { btn.disabled = false; });
  }

  function show(res, box, kind) {
    const f = res.files || {};
    const main = kind === "subscribe" ? (f.webm || f.green) : f.mp4;
    const dl = (url, label, hint) => url ? `<a class="ghost small" href="${esc(url)}" download title="${esc(hint)}">⬇ ${esc(label)}</a>` : "";
    box.innerHTML = `
      <div class="clipview ${kind === "subscribe" ? "checker" : ""}"><video src="${esc(main)}" controls autoplay loop playsinline></video></div>
      <div class="row wrap">${kind === "subscribe"
        ? dl(f.webm, "WebM (see-through)", "With a transparent background – for web editors, CapCut, the Editing Studio") +
          dl(f.mov, "MOV (see-through, DaVinci Resolve)", "ProRes 4444 with transparency – DaVinci Resolve, Premiere, Final Cut") +
          dl(f.green, "MP4 on green", "For any editor: put it on top and key out the green")
        : dl(f.mp4, "MP4", "The finished video")}</div>
      <p class="muted small-text">${res.seconds ?? ""} s · made by the studio – the pictures and sounds are your own.</p>`;
    box.classList.remove("hidden");
    listClips();
  }

  // ---------------------------------------------------------------- every clip made so far, each with 🗑 Delete
  const listBox = document.createElement("section");
  listBox.className = "card";
  listBox.innerHTML = `<h3>🗂 Clips you made</h3><p class="muted small-text" id="clipListMsg"></p><div class="cliplist" id="clipList"></div>`;
  $("#tab-clips").append(listBox);

  async function listClips() {
    try {
      const r = await fetch("api/clips", { cache: "no-store" });
      const list = r.ok ? await r.json() : [];
      $("#clipListMsg").textContent = list.length ? `${list.length} clip${list.length === 1 ? "" : "s"} – 🗑 deletes one with its files.` : "No clips yet – make one above.";
      $("#clipList").innerHTML = list.map((c) => {
        const f = c.result?.files || {};
        const main = c.kind === "subscribe" ? (f.webm || f.green) : f.mp4;
        const links = Object.entries(f).filter(([, u]) => u).map(([k, u]) => `<a class="ghost small" href="${esc(u)}" download>⬇ ${esc(k.toUpperCase())}</a>`).join("");
        return `<div class="clipitem" data-clip="${esc(c.id)}">
          ${main ? `<video src="${esc(main)}" controls preload="metadata" playsinline></video>` : ""}
          <b>${c.kind === "subscribe" ? "🔔 Subscribe animation" : "📝 Text video"}</b>
          <span class="muted small-text">${esc(c.made || "")} · ${esc(c.result?.seconds ?? "")} s</span>
          <div class="row">${links}<button type="button" class="ghost small danger" data-clip-del="${esc(c.id)}" title="Delete this clip and its files">🗑 Delete</button></div></div>`;
      }).join("");
    } catch { $("#clipListMsg").textContent = "⚠ The list of clips could not be loaded."; }
  }

  listBox.addEventListener("click", async (e) => {
    const b = e.target.closest("[data-clip-del]");
    if (!b) return;
    if (!confirm("Delete this clip and its files? This cannot be undone.")) return;
    b.disabled = true;
    const id = b.dataset.clipDel;
    try {
      const r = await fetch(`api/clips/${encodeURIComponent(id)}`, { method: "DELETE" });
      if (!r.ok) { const j = await r.json().catch(() => ({})); throw new Error(j.error || r.status); }
      // the big player above shows this clip too: clear it
      for (const kind of ["subscribe", "text"]) {
        if (remembered(kind)?.id === id) {
          remember(kind, null);
          const box = $(kind === "subscribe" ? "#subResult" : "#textResult");
          box.innerHTML = "";
          box.classList.add("hidden");
        }
      }
      listClips();
    } catch (err) {
      b.disabled = false;
      alert("⚠ " + err.message);
    }
  });
  listClips();

  // a field the browser finds invalid stops the form without a word: say which one
  document.addEventListener("invalid", (e) => {
    const f = e.target.closest("#subForm, #textForm");
    if (!f) return;
    const msg = f.id === "subForm" ? $("#subMsg") : $("#textMsg");
    msg.textContent = `⚠ Check “${(e.target.closest("label")?.textContent || e.target.name || "a field").trim().slice(0, 40)}”: ${e.target.validationMessage}`;
  }, true);

  document.addEventListener("submit", async (e) => {
    if (e.target.id === "subForm") {
      e.preventDefault();
      const f = e.target, msg = $("#subMsg"), btn = $("#subGo");
      const o = {
        channel: f.channel.value, tagline: f.tagline.value, accent: f.accent.value, subscribeLabel: f.subscribeLabel.value,
        subscribedLabel: f.subscribedLabel.value, position: f.position.value, aspect: f.aspect.value, seconds: +f.seconds.value,
        bell: f.bell.checked, like: f.like.checked, share: f.share.checked, sound: f.sound.value, volume: +f.volume.value,
      };
      const fd = new FormData();
      fd.set("options", JSON.stringify(o));
      if (f.logo.files[0]) fd.set("logo", f.logo.files[0]);
      [...document.querySelectorAll("#subSounds .soundrow")].forEach((row, n) => {
        const file = row.querySelector("input[type=file]").files[0];
        if (!file) return;
        fd.set(`sound${n}`, file);
        fd.set(`start${n}`, row.querySelector("[data-start]").value);
        fd.set(`volume${n}`, row.querySelector("[data-volume]").value);
      });
      btn.disabled = true;
      msg.textContent = "⏳ Starting…";
      try {
        const r = await fetch("api/clips/subscribe", { method: "POST", body: fd });
        const j = await r.json();
        if (!r.ok) throw new Error(j.error || r.status);
        await follow(j.id, msg, $("#subResult"), "subscribe");
        msg.textContent = "✓ Ready – download it below";
      } catch (err) {
        msg.textContent = "⚠ " + err.message;
      } finally {
        btn.disabled = false;
      }
    } else if (e.target.id === "textForm") {
      e.preventDefault();
      const f = e.target, msg = $("#textMsg"), btn = $("#textGo");
      const body = { title: f.title.value, text: f.text.value, theme: f.theme.value, aspect: f.aspect.value, voice: f.voice.value,
        language: f.language.value, voiceType: f.voiceType.value };
      btn.disabled = true;
      msg.textContent = "⏳ Starting…";
      try {
        const r = await fetch("api/clips/text", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
        const j = await r.json();
        if (!r.ok) throw new Error(j.error || r.status);
        await follow(j.id, msg, $("#textResult"), "text");
        msg.textContent = "✓ Ready – download it below";
      } catch (err) {
        msg.textContent = "⚠ " + err.message;
      } finally {
        btn.disabled = false;
      }
    }
  });

  // purpose → an example to start from (in the chosen language)
  const PRESETS = {
    tutorial: {
      "bn-IN": ["এই ভিডিও সম্পর্কে", "এই ভিডিওটি শুধুমাত্র শিক্ষা ও টিউটোরিয়ালের উদ্দেশ্যে তৈরি। এখানে আমরা ধাপে ধাপে বিষয়টি বুঝিয়েছি।"],
      "hi-IN": ["इस वीडियो के बारे में", "यह वीडियो केवल शिक्षा और ट्यूटोरियल के उद्देश्य से बनाया गया है। इसमें हम कदम दर कदम समझाते हैं।"],
      "en-IN": ["About this video", "This video is made for tutorial and educational purposes. We explain everything step by step."],
    },
    own: {
      "bn-IN": ["আমাদের নিজস্ব তৈরি", "এই ভিডিওর সব ছবি, চরিত্র, কণ্ঠ ও শব্দ আমাদের নিজস্ব স্টুডিও সফটওয়্যারে তৈরি।"],
      "hi-IN": ["हमारा अपना बनाया", "इस वीडियो के सभी चित्र, किरदार, आवाज़ें और ध्वनियाँ हमारे अपने स्टूडियो सॉफ़्टवेयर से बनी हैं।"],
      "en-IN": ["Made by us", "All pictures, characters, voices and sounds in this video were made with our own studio software."],
    },
    intro: {
      "bn-IN": ["স্বাগতম!", "আমাদের চ্যানেলে আপনাকে স্বাগত। নতুন গল্পের জন্য সাবস্ক্রাইব করুন।"],
      "hi-IN": ["स्वागत है!", "हमारे चैनल में आपका स्वागत है। नई कहानियों के लिए सब्सक्राइब करें।"],
      "en-IN": ["Welcome!", "Welcome to our channel. Subscribe for new stories every week."],
    },
    credits: {
      "bn-IN": ["কৃতজ্ঞতা", "গল্প ও পরিচালনা: আমাদের দল। অ্যানিমেশন: আমাদের স্টুডিও। দেখার জন্য ধন্যবাদ!"],
      "hi-IN": ["आभार", "कहानी और निर्देशन: हमारी टीम। एनीमेशन: हमारा स्टूडियो। देखने के लिए धन्यवाद!"],
      "en-IN": ["Credits", "Story and direction: our team. Animation: our studio. Thank you for watching!"],
    },
  };
  function fillPreset() {
    const f = $("#textForm"), p = PRESETS[$("#textPreset").value];
    if (!p) return;
    const [title, text] = p[f.language.value] || p["en-IN"];
    $("#textTitle").value = title;
    $("#textBody").value = text;
  }
  $("#textPreset").addEventListener("change", fillPreset);
  $("#textForm").language.addEventListener("change", fillPreset);
})();
