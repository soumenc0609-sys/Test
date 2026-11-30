// 📚 Asset library tab: search / filter every reusable asset, see its version history, lock (approve) an identity.
// Talks to GET /api/assets, GET /api/assets/item?id=, POST /api/assets/lock (see docs/ARCHITECTURE.md).
(() => {
  "use strict";
  const $ = (s, r = document) => r.querySelector(s);
  const TYPES = [
    ["", "All"], ["character", "🧑 Characters"], ["animal", "🐄 Animals"], ["bird", "🐦 Birds"], ["environment", "🏞 Places"],
    ["prop", "🪔 Objects"], ["animation", "🏃 Movements"], ["effect", "✨ Effects"], ["sfx", "🔊 Sounds"], ["voice", "🎙 Voices"],
    ["music", "🎵 Music"],
  ];
  const ICON = { character: "🧑", animal: "🐄", bird: "🐦", environment: "🏞", prop: "🪔", animation: "🏃", effect: "✨",
    sfx: "🔊", voice: "🎙", music: "🎵" };
  const PAGE = 60;
  let type = "", query = "", offset = 0, total = 0, loaded = false, timer = 0, selected = null;
  let picking = false;                 // ☑ "Select several" is on: a click ticks a card
  const picked = new Map();            // asset id -> name, of the ticked cards

  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  function renderTypes(counts) {
    $("#assetTypes").innerHTML = TYPES.map(([id, label]) => {
      const n = id ? (counts?.[id] ?? 0) : Object.values(counts || {}).reduce((a, b) => a + b, 0);
      return `<button type="button" class="chip${id === type ? " active" : ""}" data-type="${id}" aria-pressed="${id === type}">${label} <span class="muted">${n}</span></button>`;
    }).join("");
    const all = Object.values(counts || {}).reduce((a, b) => a + b, 0);
    $("#assetCount").textContent = all ? String(all) : "";
  }

  function card(a) {
    const thumb = a.thumb
      ? `<img src="${esc(a.thumb)}" alt="" loading="lazy" />`
      : `<span class="assetico" aria-hidden="true">${ICON[a.type] || "📦"}</span>`;
    return `<button type="button" class="assetcard${selected === a.id ? " sel" : ""}${picked.has(a.id) ? " pick" : ""}" data-id="${esc(a.id)}">
      ${thumb}
      <span class="an">${a.locked ? "🔒 " : ""}${esc(a.name)}</span>
      <span class="am">${esc(a.type)} · v${a.version}${a.source !== "builtin" ? " · " + esc(a.source) : ""}${a.source === "import" && a.code ? " · 🔖 " + esc(a.code) : ""}</span>
    </button>`;
  }

  async function load(more = false) {
    if (!more) offset = 0;
    const u = new URLSearchParams({ limit: PAGE, offset });
    if (type) u.set("type", type);
    if (query) u.set("q", query);
    $("#assetStatus").textContent = "Loading…";
    try {
      const r = await fetch("api/assets?" + u);
      const j = await r.json();
      if (!r.ok) throw new Error(j.error || r.status);
      total = j.total;
      renderTypes(j.counts);
      const html = j.items.map(card).join("");
      if (more) $("#assetGrid").insertAdjacentHTML("beforeend", html); else $("#assetGrid").innerHTML = html;
      offset += j.items.length;
      $("#assetMore").classList.toggle("hidden", offset >= total);
      $("#assetStatus").textContent = total === 0
        ? (query ? `Nothing found for “${query}”.` : "The library is still being filled – try again in a moment.")
        : `${total} asset${total === 1 ? "" : "s"}${query ? ` for “${query}”` : ""}.`;
      loaded = true;
    } catch (e) {
      $("#assetStatus").textContent = "⚠ Could not load the asset library: " + e.message;
    }
  }

  async function showDetail(id) {
    selected = id;
    document.querySelectorAll(".assetcard").forEach((b) => b.classList.toggle("sel", b.dataset.id === id));
    const box = $("#assetDetail");
    box.classList.remove("hidden");
    box.innerHTML = "<p class='muted'>Loading…</p>";
    try {
      const r = await fetch("api/assets/item?id=" + encodeURIComponent(id));
      const d = await r.json();
      if (!r.ok) throw new Error(d.error || r.status);
      const a = d.asset;
      box.innerHTML = `
        <div class="row between"><h3>${a.locked ? "🔒 " : ""}${esc(a.name)}</h3>
          <button type="button" class="ghost small" id="assetClose" aria-label="Close">✕</button></div>
        ${a.thumb ? `<img class="adthumb" src="${esc(a.thumb)}" alt="${esc(a.name)}" />` : ""}
        <p class="muted">🔖 Code <b class="acode" title="This asset's own code. Write it in a story, a picture box or [props=${esc(a.code || "")}] and exactly this asset is used.">${esc(a.code || "")}</b>
          · <code>${esc(a.id)}</code> · ${esc(a.type)} · ${esc(a.source)} · version ${a.version} · ${esc(a.status)}</p>
        ${a.description ? `<p>${esc(a.description)}</p>` : ""}
        <div class="chips">${a.tags.map((t) => `<button type="button" class="chip" data-tag="${esc(t)}">${esc(t)}</button>`).join("")}</div>
        <div class="tagedit">
          <label for="assetTagsBox">🏷 Words that bring it into a story <span class="muted">– English, Hindi or Bengali, commas between</span></label>
          <div class="row"><input id="assetTagsBox" type="text" maxlength="600" placeholder="Loading…" disabled />
            <button type="button" class="primary inline" id="assetTagsSave" disabled>Save words</button></div>
          <span class="muted small-text" id="assetTagsMsg"></span>
        </div>
        <div class="row wrap" style="margin-top:10px">
          <button type="button" class="${a.locked ? "ghost" : "primary inline"}" id="assetLock">${a.locked ? "🔓 Unlock" : "🔒 Lock (approve)"}</button>
          ${a.id.startsWith("char:") || a.source === "import" ? `
          <button type="button" class="ghost" id="assetRename" title="Give it another name (the name you write in stories and pick on the scene cards)">✏ Rename</button>

          ${a.id.startsWith("char:") ? `<button type="button" class="ghost" id="assetEdit" title="Open this character on the Characters page to change its look and voice">🎨 Edit look &amp; voice</button>` : ""}
          <button type="button" class="ghost danger" id="assetDelete" title="${a.id.startsWith("char:") ? "Delete this character (a changed built-in one goes back to its original look; an unchanged one is removed from the gallery)" : "Take this file out of the library"}">🗑 Delete</button>` : `
          <button type="button" class="ghost danger" id="assetDelete" title="Remove it from the gallery list. It is drawn by the studio's own code, so a story that names it can still show it. Bring back: ⚙ Settings → Clean up.">🗑 Remove from gallery</button>`}
        </div>
        <p class="muted small-text">${a.locked
          ? "Locked: its identity is approved and stays exactly as in the newest version until you unlock it."
          : "Unlocked: saving a change makes a new version (the old ones stay below)."}</p>
        ${a.source === "import" ? `<div id="assetImportInfo" class="muted">Loading…</div>` : ""}
        <h4>Used in videos</h4>
        <div id="assetUsage" class="muted">Loading…</div>
        <h4>Versions</h4>
        <ol class="aversions">${d.versions.map((v) => `<li><b>v${v.version}</b> <span class="muted">${new Date(v.createdUtc).toLocaleString()} · ${esc(v.note)}</span>
          <details><summary>details</summary><pre>${esc(JSON.stringify(JSON.parse(v.specJson), null, 2))}</pre></details></li>`).join("")}</ol>`;
      $("#assetClose").onclick = () => { box.classList.add("hidden"); selected = null; document.querySelectorAll(".assetcard.sel").forEach((b) => b.classList.remove("sel")); };
      $("#assetLock").onclick = () => setLock(a.id, !a.locked);
      const post = async (url, body) => {
        const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
        const j = await r.json().catch(() => ({}));
        if (!r.ok) { alert("⚠ " + (j.error || r.status)); return false; }
        document.dispatchEvent(new CustomEvent("library:changed"));
        return true;
      };
      // 🏷 the words of this asset: shown in a box, changed and saved right here
      fetch("api/assets/tags?id=" + encodeURIComponent(a.id)).then((r) => r.json()).then((tg) => {
        const box = $("#assetTagsBox"), save = $("#assetTagsSave"), note = $("#assetTagsMsg");
        if (!box || selected !== a.id) return;
        box.value = (tg.mine || []).join(", ");
        box.disabled = save.disabled = !!a.locked;
        box.placeholder = tg.own ? "e.g. boat, nouka, নৌকা, नाव" : "your own extra words for it, e.g. kuo, কুয়ো, कुआँ";
        const others = (tg.all || []).filter((w) => !(tg.mine || []).includes(w));
        note.textContent = a.locked ? "Locked – unlock it to change its words."
          : tg.own ? `Wherever a story or a picture box says one of these words – or the code ${tg.code} – this asset is drawn.`
          : `Your words are added to the studio's own (${others.slice(0, 10).join(", ")}${others.length > 10 ? " …" : ""}). ` +
            (a.id.startsWith("char:") ? "A story that says one of your words brings this character into the scene."
              : "A story that says one of your words shows this.");
        save.onclick = async () => {
          save.disabled = true;
          if (await post("api/assets/tags", { id: a.id, tags: box.value })) { await load(); showDetail(a.id); }
          else save.disabled = false;
        };
      }).catch(() => { const n2 = $("#assetTagsMsg"); if (n2) n2.textContent = "The words could not be loaded."; });
      if ($("#assetRename")) $("#assetRename").onclick = async () => {
        const name = (prompt(`A new name for “${a.name}”:`, a.name) || "").trim();
        if (!name || name === a.name) return;
        if (await post("api/assets/rename", { id: a.id, name })) { await load(); showDetail(a.id); }
      };
      if ($("#assetTags")) $("#assetTags").onclick = async () => {
        const filing = ["prop", "object", "environment", "place", "music", "song", "imported", "drawn", "made", "moving", "still", "my"];
        const now = a.tags.filter((t) => !filing.includes(t)).join(", ");
        const typed = prompt(`The words that bring “${a.name}” into a story.\nAny language – English, Hindi, Bengali – separated by commas. For example: boat, nouka, নৌকা, नाव\n\n(Its name and its code ${a.code} always work.)`, now);
        if (typed === null) return;
        if (await post("api/assets/tags", { id: a.id, tags: typed })) { await load(); showDetail(a.id); }
      };
      if ($("#assetDelete")) $("#assetDelete").onclick = async () => {
        if (!confirm(`Delete “${a.name}” from the library?\nVideos already made keep working; new videos can't use it any more.`)) return;
        if (await post("api/assets/delete", { id: a.id })) { box.classList.add("hidden"); selected = null; load(); }
      };
      if ($("#assetEdit")) $("#assetEdit").onclick = () => {
        // the Characters page has the full editor: go there and open this character
        document.querySelector('.tab[data-tab="characters"]')?.click();
        document.dispatchEvent(new CustomEvent("character:edit", { detail: { id: a.id.slice(5) } }));
      };
      box.querySelectorAll("[data-tag]").forEach((b) => b.onclick = () => { $("#assetSearch").value = b.dataset.tag; query = b.dataset.tag; load(); });
      if (a.source === "import") showImportInfo(a);
      fetch("api/assets/usage?id=" + encodeURIComponent(a.id)).then((r) => r.json()).then((u) => {
        const el = $("#assetUsage");
        if (!el) return;
        el.innerHTML = u.length
          ? `<ul class="aversions">${u.map((x) => `<li>${esc(x.title)} <span class="muted">· v${x.version} · ${new Date(x.createdUtc).toLocaleDateString()}</span></li>`).join("")}</ul>`
          : "Not used in a video yet (videos are recorded from now on).";
      }).catch(() => {});
    } catch (e) {
      box.innerHTML = `<p>⚠ ${esc(e.message)}</p>`;
    }
  }

  // ---------------------------------------------------------------- ⬆ your imported files
  const HOW = {
    environment: (n) => `Use it as a place: <code>[bg=${esc(n)}]</code>, pick it as the place on a scene card, or write its name in the scene.`,
    prop: (n) => `Put it in a scene: <code>[props=${esc(n)}:left]</code> or “＋ Add object” on a scene card.`,
    music: () => "Choose it under <b>Music → from your asset library</b> when you make a video.",
  };

  async function showImportInfo(a) {
    const el = $("#assetImportInfo");
    try {
      const files = await (await fetch("api/assets/files?id=" + encodeURIComponent(a.id))).json();
      const main = files.filter((f) => f.role === "main");
      const cur = main.find((f) => f.version === a.version);
      const play = !cur ? "" : a.type === "music"
        ? `<audio controls preload="none" src="${esc(cur.url)}"></audio>`
        : `<a href="${esc(cur.url)}" target="_blank" rel="noopener">open the full picture</a>`;
      el.innerHTML = `<p>${(HOW[a.type] || (() => ""))(a.name)}</p>${play}
        <ul class="aversions">${main.map((f) => `<li>v${f.version}: <a href="${esc(f.url)}" target="_blank" rel="noopener">${esc(f.url.split("/").pop())}</a>
          <span class="muted">${(f.bytes / 1048576).toFixed(1)} MB</span></li>`).join("")}</ul>
        <div class="row"><button type="button" class="ghost small danger" id="assetArchive"
          title="Hidden from the library and from new videos; videos already made keep their record">🗑 Take out of the library</button></div>`;
      $("#assetArchive").onclick = async () => {
        if (!confirm(`Take “${a.name}” out of the library? New videos can't use it any more (it can be imported again).`)) return;
        const r = await fetch("api/assets/archive", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id: a.id, archived: true }) });
        const j = await r.json();
        if (!r.ok) { alert(j.error || r.status); return; }
        $("#assetDetail").classList.add("hidden");
        selected = null;
        document.dispatchEvent(new CustomEvent("library:changed"));
        load();
      };
    } catch (e) {
      el.textContent = "⚠ " + e.message;
    }
  }

  const MODELS = ".glb,.gltf,.obj,.fbx,.stl,.ply";
  const ACCEPT = { environment: ".png,.jpg,.jpeg,.webp", prop: ".png,.webp,.jpg,.jpeg", music: ".mp3,.wav,.m4a,.aac,.ogg,.flac,.wma,audio/*" };
  // (the file field has its own id: "importFile" is the "Copy a video" field on the first tab - with the same id the
  // file type, the name and the clearing went to the wrong field)
  function importMode() {
    const type = $("#importType").value;
    const how = $("#importHow");
    how.classList.toggle("hidden", type === "music");
    const draw = type !== "music" && $("#importForm").redraw.value === "1";
    $("#assetImportFile").accept = (ACCEPT[type] || "") + (draw && type === "prop" ? "," + MODELS : "");
    $("#importGo").textContent = draw ? "✏ Draw it" : "⬆ Import";
    $("#assetImportFile").closest("label").firstChild.textContent = type === "music" ? "Song " : draw && type === "prop" ? "Photo or 3D model " : "Picture ";
  }
  document.addEventListener("change", (e) => {
    if (e.target.id === "importType" || (e.target.name === "redraw" && e.target.closest("#importForm"))) importMode();
    if (e.target.id === "assetImportFile" && e.target.files[0] && !$("#importName").value.trim())
      $("#importName").value = e.target.files[0].name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").slice(0, 60);
  });
  if ($("#importType")) importMode();
  document.addEventListener("submit", async (e) => {
    if (e.target.id !== "importForm") return;
    e.preventDefault();
    const f = e.target, btn = $("#importGo"), msg = $("#importMsg");
    const draw = f.type.value !== "music" && f.redraw.value === "1";
    const fd = new FormData(f);
    if (f.type.value === "music") fd.set("redraw", "0");
    btn.disabled = true;
    msg.textContent = draw ? "✏ Drawing our own version… (a few seconds; a 3D model about 10 s)" : "⏳ Checking and saving…";
    $("#importResult").classList.add("hidden");
    try {
      const r = await fetch("api/assets/import", { method: "POST", body: fd });
      const j = await r.json();
      if (!r.ok) throw new Error(j.error || r.status);
      msg.textContent = "✓ " + j.message;
      if (draw) {
        // show what was drawn, next to the name to use in a story
        const it = await (await fetch(`api/assets/item?id=${encodeURIComponent(j.id)}`)).json().catch(() => null);
        const thumb = it?.asset?.thumb || "";
        if (thumb) {
          $("#importResult").innerHTML = `<img src="${esc(thumb)}" alt="" /><span>✏ Drawn by the studio – our own artwork.
            ${f.type.value === "prop" ? `Use it: <code>[props=${esc(it?.asset?.name || "")}:left]</code>` : `Use it: <code>[bg=${esc(it?.asset?.name || "")}]</code>`}</span>`;
          $("#importResult").classList.remove("hidden");
        }
      }
      $("#assetImportFile").value = "";
      $("#importName").value = "";
      document.dispatchEvent(new CustomEvent("library:changed"));
      type = $("#importType").value;
      await load();
      showDetail(j.id);
    } catch (err) {
      msg.textContent = "⚠ " + err.message;
    } finally {
      btn.disabled = false;
    }
  });

  async function setLock(id, locked) {
    try {
      const r = await fetch("api/assets/lock", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id, locked }) });
      const j = await r.json();
      if (!r.ok) throw new Error(j.error || r.status);
      await load();
      showDetail(id);
    } catch (e) {
      $("#assetStatus").textContent = "⚠ " + e.message;
    }
  }

  // ---------------------------------------------------------------- 🧑 characters of a video (identity pinning)
  async function showJobCharacters(id, box) {
    box.classList.remove("hidden");
    box.innerHTML = "<p class='muted'>Loading…</p>";
    try {
      const r = await fetch(`api/jobs/${encodeURIComponent(id)}/characters`);
      const j = await r.json();
      if (!r.ok) {
        box.innerHTML = `<p class="muted">${esc(j.error || r.status)}</p>
          <div class="row"><button type="button" class="ghost small" data-rerender="${esc(id)}" data-mode="latest">↻ Re-render with today's characters</button></div>`;
        return;
      }
      const chars = j.assets.filter((a) => a.assetId.startsWith("char:"));
      const places = j.assets.filter((a) => a.type === "environment").map((a) => a.name);
      const changed = chars.filter((a) => a.changedSince);
      box.innerHTML = `
        <ul class="jclist">${chars.map((a) => `<li>${a.locked ? "🔒 " : ""}<b>${esc(a.name)}</b>
          <span class="muted">version ${a.versionUsed}${a.changedSince ? ` – <b class="warn">changed since (now v${a.currentVersion})</b>` : " – unchanged"}</span></li>`).join("")}</ul>
        ${places.length ? `<p class="muted">Places: ${places.map(esc).join(", ")} · ${j.sceneCount} scene(s)</p>` : ""}
        <div class="row wrap">
          <button type="button" class="ghost small" data-rerender="${esc(id)}" data-mode="same"
            title="The exact character versions this video used – even if they were changed since">↻ Re-render with the same characters</button>
          ${changed.length ? `<button type="button" class="ghost small" data-rerender="${esc(id)}" data-mode="latest"
            title="Use the characters as they are saved today">↻ Re-render with today's characters</button>` : ""}
        </div>
        <p class="muted small-text">${changed.length
          ? `${changed.map((a) => esc(a.name)).join(", ")} changed after this video was made. “Same characters” keeps their old look and voice.`
          : "Every character is still exactly as in this video."}</p>`;
    } catch (e) {
      box.innerHTML = `<p>⚠ ${esc(e.message)}</p>`;
    }
  }

  async function rerender(id, mode, btn) {
    btn.disabled = true;
    try {
      const r = await fetch(`api/jobs/${encodeURIComponent(id)}/rerender`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ characters: mode }),
      });
      const j = await r.json();
      if (!r.ok) throw new Error(j.error || r.status);
      btn.textContent = "✓ Added to the list – it is being made";
    } catch (e) {
      btn.disabled = false;
      alert(e.message);
    }
  }

  // ---------------------------------------------------------------- 📋 quality report of a video
  async function showQuality(id, box) {
    box.classList.remove("hidden");
    box.innerHTML = "<p class='muted'>Loading…</p>";
    try {
      const r = await fetch(`api/jobs/${encodeURIComponent(id)}/qc`);
      const q = await r.json();
      if (!r.ok) { box.innerHTML = `<p class="muted">${esc(q.error || r.status)}</p>`; return; }
      const icon = { pass: "✅", warn: "⚠️", fail: "❌" };
      const m = q.metrics || {};
      const num = (k, unit = "", d = 1) => m[k] == null ? "–" : `${Number(m[k]).toFixed(d)}${unit}`;
      box.innerHTML = `
        <p><b>${icon[q.overall] || ""} ${q.overall === "pass" ? "Everything checked is fine" : q.overall === "warn" ? "Usable, with warnings" : "Problems found"}</b>
          <span class="muted">· checked ${new Date(q.createdUtc).toLocaleString()}</span></p>
        <ul class="qclist">${q.checks.map((c) => `<li class="${esc(c.status)}">${icon[c.status] || ""} <b>${esc(c.name)}</b> – ${esc(c.detail)}
          ${c.scenes && c.scenes.length ? `<span class="muted">(scene ${c.scenes.map((n) =>
            `<button type="button" class="linkish" data-goto-scene="${esc(id)}" data-n="${n}" title="Change scene ${n} and draw it again">${n}</button>`).join(", ")})</span>` : ""}</li>`).join("")}</ul>
        <p class="muted small-text">Lips on m/b/p: ${num("mbp_offset_ms", " ms", 0)} · mouth shapes per second of speech: ${num("mouth_shapes_per_speech_second")}
          · picture/sound: ${num("av_offset_ms", " ms", 0)} apart · loudness ${num("loudness_lufs", " LUFS")} · peak ${num("true_peak_dbfs", " dB")}
          · frames ${m.frames_in_video ?? "–"}/${m.frames_expected ?? "–"}</p>`;
    } catch (e) {
      box.innerHTML = `<p>⚠ ${esc(e.message)}</p>`;
    }
  }

  // ---------------------------------------------------------------- 📊 compare with the reference videos
  const cmpPolls = {};

  async function showCompare(id, box) {
    box.classList.remove("hidden");
    box.innerHTML = "<p class='muted'>Loading…</p>";
    try {
      const [lr, sr] = await Promise.all([fetch("api/compare/references"), fetch(`api/jobs/${encodeURIComponent(id)}/compare`)]);
      const refs = await lr.json();
      const st = await sr.json();
      if (!sr.ok) throw new Error(st.error || sr.status);
      const style = st.reference.startsWith("style:") ? st.reference.slice(6) : "";
      const group = refs.filter((r) => r.styles.includes(style)).map((r) => r.name);
      if (!refs.length) {
        box.innerHTML = `<p class="muted">No reference videos found. Put MP4 files named reference*.mp4 next to the website, or any MP4 in App_Data\\references.</p>`;
        return;
      }
      const opts = (group.length ? [`<option value="style:${esc(style)}">The references of this cartoon type (${esc(group.join(" + "))})</option>`] : [])
        .concat(refs.map((r) => `<option value="${esc(r.name)}">${esc(r.name)} (${r.sizeMb} MB${r.measured ? "" : ", not measured yet"})</option>`));
      box.innerHTML = `<p class="muted">Measures this video and a reference video the same way – how often the shot changes, light, colour,
          movement, line detail, loudness – and shows them side by side. The reference is only measured, nothing of it goes into your videos.</p>
        <div class="row wrap"><label>Compare with <select data-cmp-ref>${opts.join("")}</select></label>
          <button type="button" class="small" data-cmp-go="${esc(id)}">📊 Compare</button> <span class="muted" data-cmp-msg></span></div>
        <div data-cmp-out></div>`;
      const sel = box.querySelector("[data-cmp-ref]");
      if (group.length === 0 && st.reference.startsWith("style:")) sel.selectedIndex = 0;
      else sel.value = st.reference;
      if (st.report) renderCompare(box, st.report);
      if (st.status === "running") pollCompare(id, box, sel.value);
      sel.addEventListener("change", async () => {
        const r = await fetch(`api/jobs/${encodeURIComponent(id)}/compare?reference=${encodeURIComponent(sel.value)}`);
        const s = await r.json();
        box.querySelector("[data-cmp-out]").innerHTML = "";
        box.querySelector("[data-cmp-msg]").textContent = "";
        if (s.report) renderCompare(box, s.report);
        if (s.status === "running") pollCompare(id, box, sel.value);
      });
    } catch (e) {
      box.innerHTML = `<p>⚠ ${esc(e.message)}</p>`;
    }
  }

  function pollCompare(id, box, reference) {
    clearTimeout(cmpPolls[id]);
    const msg = box.querySelector("[data-cmp-msg]");
    const btn = box.querySelector("[data-cmp-go]");
    const tick = async () => {
      try {
        const r = await fetch(`api/jobs/${encodeURIComponent(id)}/compare?reference=${encodeURIComponent(reference)}`);
        const s = await r.json();
        if (s.status === "running") {
          msg.textContent = "⏳ " + s.message;
          btn.disabled = true;
          cmpPolls[id] = setTimeout(tick, 1500);
          return;
        }
        btn.disabled = false;
        msg.textContent = s.status === "failed" ? "⚠ " + (s.error || "failed") : "";
        if (s.report) renderCompare(box, s.report);
      } catch (e) {
        btn.disabled = false;
        msg.textContent = "⚠ " + e.message;
      }
    };
    tick();
  }

  function renderCompare(box, rep) {
    const out = box.querySelector("[data-cmp-out]");
    if (!out) return;
    const badge = { close: "✅ close", fine: "✅ fine for YouTube", more: "⬆ more", less: "⬇ less" };
    const fmt = (v, unit) => `${Number(v).toFixed(Math.abs(v) >= 10 ? 0 : 1)}${unit && unit !== "%" ? " " + unit : unit}`;
    const swatches = (p) => (p || []).map((c) => `<span class="swatch" style="background:${esc(c.hex)}" title="${esc(c.hex)} – ${Math.round(c.share * 100)}%"></span>`).join("");
    const refPal = rep.referenceProfiles.map((p) => `<div class="palrow"><span class="muted">${esc(p.name)}</span> ${swatches(p.palette)}</div>`).join("");
    const todo = rep.rows.filter((r) => r.verdict === "more" || r.verdict === "less");
    out.innerHTML = `
      <p><b>Match with ${esc(rep.referenceLabel)}: ${rep.score} / 100</b>
        <span class="muted">· ${todo.length ? `${todo.length} of ${rep.rows.length} measures differ` : "every measure is close"} · ${new Date(rep.createdUtc).toLocaleString()}</span></p>
      <div class="cmpbar"><div style="width:${Math.max(2, rep.score)}%"></div></div>
      <table class="cmptable">
        <thead><tr><th>Measure</th><th>Yours</th><th>Reference</th><th></th></tr></thead>
        <tbody>${rep.rows.map((r) => `<tr class="${esc(r.verdict)}">
          <td>${esc(r.label)}</td><td>${fmt(r.yours, r.unit)}</td>
          <td>${fmt(r.reference, r.unit)}${r.low !== r.high ? ` <span class="muted">(${fmt(r.low, "")}–${fmt(r.high, r.unit)})</span>` : ""}</td>
          <td>${badge[r.verdict] || ""}</td></tr>
          ${r.verdict !== "close" ? `<tr class="tip"><td colspan="4">💡 ${esc(r.tip)}</td></tr>` : ""}`).join("")}</tbody>
      </table>
      <div class="palrow"><span class="muted">yours</span> ${swatches(rep.yours.palette)}</div>${refPal}
      ${rep.sheetUrl ? `<p class="muted small-text">Top row: ${esc(rep.references[0])} · bottom row: your video (evenly over each video)</p>
        <img class="cmpsheet" src="${esc(rep.sheetUrl)}" alt="frames of the reference above frames of your video" loading="lazy" />` : ""}
      ${rep.clipUrl ? `<p class="muted small-text">20 seconds side by side – left: ${esc(rep.references[0])}, right: yours (your sound)</p>
        <video class="cmpclip" controls preload="metadata" src="${esc(rep.clipUrl)}"></video>` : ""}`;
  }

  document.addEventListener("click", async (e) => {
    const go = e.target.closest("[data-cmp-go]");
    if (!go) return;
    const id = go.dataset.cmpGo;
    const box = go.closest("[data-compare-box]");
    const ref = box.querySelector("[data-cmp-ref]").value;
    const msg = box.querySelector("[data-cmp-msg]");
    go.disabled = true;
    msg.textContent = "⏳ Starting…";
    try {
      const r = await fetch(`api/jobs/${encodeURIComponent(id)}/compare`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ reference: ref }),
      });
      const j = await r.json();
      if (!r.ok) throw new Error(j.error || r.status);
      pollCompare(id, box, ref);
    } catch (err) {
      go.disabled = false;
      msg.textContent = "⚠ " + err.message;
    }
  });

  // ---------------------------------------------------------------- 🩺 the video enhancement assistant
  const asPolls = {};
  const SEV = { problem: ["⚠", "Worth fixing"], suggestion: ["💡", "Could be better"], info: ["ℹ", "Good to know"] };

  async function showAssist(id, box) {
    box.classList.remove("hidden");
    box.innerHTML = `<p class="muted">Checks the picture scene by scene (light, contrast, colour, sharpness), the characters against the
        place around them, scenes at the same place, the jumps between scenes and the sound (loudness, music against the voices) –
        and suggests fixes. You choose what is fixed; the fixes go into a <b>new copy</b>, the original stays as it is.</p>
      <div class="row wrap"><button type="button" class="small" data-as-go="${esc(id)}">🩺 Check this video</button>
        <span class="muted" data-as-msg></span></div>
      <div data-as-out></div>`;
    try {
      const s = await (await fetch(`api/jobs/${encodeURIComponent(id)}/assist`)).json();
      if (s.report) renderAssist(box, id, s.report);
      if (s.status === "running") pollAssist(id, box);
    } catch { /* first check */ }
  }

  function pollAssist(id, box) {
    clearTimeout(asPolls[id]);
    const msg = box.querySelector("[data-as-msg]"), btn = box.querySelector("[data-as-go]");
    const tick = async () => {
      try {
        const s = await (await fetch(`api/jobs/${encodeURIComponent(id)}/assist`)).json();
        if (s.status === "running") {
          msg.textContent = "⏳ " + s.message;
          btn.disabled = true;
          asPolls[id] = setTimeout(tick, 1200);
          return;
        }
        btn.disabled = false;
        btn.textContent = "🩺 Check again";
        msg.textContent = s.status === "failed" ? "⚠ " + (s.error || "failed") : "";
        if (s.report) renderAssist(box, id, s.report);
      } catch (e) { btn.disabled = false; msg.textContent = "⚠ " + e.message; }
    };
    tick();
  }

  function renderAssist(box, id, rep) {
    const out = box.querySelector("[data-as-out]");
    const fixable = rep.findings.filter((f) => f.fix);
    const problems = rep.findings.filter((f) => f.severity === "problem").length;
    out.innerHTML = `
      <p><b>${rep.findings.length ? `${rep.findings.length} finding(s)` : "✅ Nothing to fix – the video looks and sounds fine to these checks."}</b>
        <span class="muted">${problems ? ` · ${problems} worth fixing` : ""} · ${rep.scenes.length} scene(s) checked · ${new Date(rep.createdUtc).toLocaleString()}</span></p>
      ${rep.notes.length ? `<ul class="muted small-text">${rep.notes.map((n) => `<li>${esc(n)}</li>`).join("")}</ul>` : ""}
      <div class="asfind">${rep.findings.map((f) => {
        const [icon, label] = SEV[f.severity] || ["", ""];
        return `<div class="asf ${esc(f.severity)}">
          <div class="row wrap">${f.fix ? `<input type="checkbox" data-as-pick value="${esc(f.id)}" ${f.severity === "problem" ? "checked" : ""} aria-label="Fix: ${esc(f.title)}" />` : ""}
            <b>${icon} ${esc(f.title)}</b> <span class="gbadge">${esc(label)}</span></div>
          <p class="small-text"><b>Measured:</b> ${esc(f.measured)}</p>
          <p class="small-text">${esc(f.why)}</p>
          ${f.fixHere ? `<p class="small-text"><b>Fix here:</b> ${esc(f.fixHere)}
            ${f.previewAt != null && f.fix ? ` <button type="button" class="linkish" data-as-preview="${esc(f.id)}">👁 before / after</button>` : ""}</p>` : ""}
          <p class="small-text"><b>In DaVinci Resolve:</b> ${esc(f.resolveTool)}${f.resolveHow ? " – " + esc(f.resolveHow) : ""}
            ${f.guideId ? ` <button type="button" class="linkish" data-as-guide="${esc(f.guideId)}">📘 Guide</button>` : ""}</p>
          <div data-as-pv="${esc(f.id)}"></div>
        </div>`;
      }).join("")}</div>
      ${fixable.length ? `<div class="row wrap" style="margin-top:8px">
        <button type="button" class="primary inline small" data-as-apply="${esc(id)}" data-mode="picked">✨ Make a copy with the ticked fixes</button>
        <button type="button" class="ghost small" data-as-apply="${esc(id)}" data-mode="all" title="Automatic professional enhancement: every fix the website can make">⚡ Automatic: all fixes</button>
        <span class="muted small-text" data-as-applymsg></span></div>` : ""}`;
  }

  document.addEventListener("click", async (e) => {
    const go = e.target.closest("[data-as-go]");
    if (go) {
      const id = go.dataset.asGo, box = go.closest("[data-assist-box]");
      go.disabled = true;
      const r = await fetch(`api/jobs/${encodeURIComponent(id)}/assist`, { method: "POST" });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) { go.disabled = false; box.querySelector("[data-as-msg]").textContent = "⚠ " + (j.error || r.status); return; }
      pollAssist(id, box);
      return;
    }
    const gd = e.target.closest("[data-as-guide]");
    if (gd) { window.avsGuide?.open(gd.dataset.asGuide); return; }
    const pv = e.target.closest("[data-as-preview]");
    if (pv) {
      const box = pv.closest("[data-assist-box]"), fid = pv.dataset.asPreview, slot = box.querySelector(`[data-as-pv="${CSS.escape(fid)}"]`);
      if (slot.innerHTML) { slot.innerHTML = ""; return; }
      slot.innerHTML = "<p class='muted small-text'>⏳ Making the picture…</p>";
      const r = await fetch(`api/jobs/${encodeURIComponent(box.dataset.assistBox)}/assist/preview/${encodeURIComponent(fid)}`);
      const j = await r.json().catch(() => ({}));
      slot.innerHTML = r.ok ? `<p class="muted small-text">Left: now · right: with the fix (a still at that moment)</p><img class="aspv" src="${esc(j.url)}" alt="before and after the fix" />`
        : `<p class="small-text">⚠ ${esc(j.error || r.status)}</p>`;
      return;
    }
    const ap = e.target.closest("[data-as-apply]");
    if (ap) {
      const box = ap.closest("[data-assist-box]"), id = ap.dataset.asApply, msg = box.querySelector("[data-as-applymsg]");
      const picks = [...box.querySelectorAll("[data-as-pick]")].filter((c) => ap.dataset.mode === "all" || c.checked).map((c) => c.value);
      if (!picks.length) { msg.textContent = "Tick at least one fix."; return; }
      if (ap.dataset.mode === "all") box.querySelectorAll("[data-as-pick]").forEach((c) => { c.checked = true; });
      box.querySelectorAll("[data-as-apply]").forEach((b) => { b.disabled = true; });
      msg.textContent = "⏳ Making the improved copy…";
      try {
        const r = await fetch(`api/jobs/${encodeURIComponent(id)}/assist/apply`, {
          method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ids: picks }),
        });
        const j = await r.json();
        if (!r.ok) throw new Error(j.error || r.status);
        // the copy is made by ✨ Improve: follow its progress
        for (;;) {
          await new Promise((res) => setTimeout(res, 1500));
          const st = await (await fetch(`api/enhance/${encodeURIComponent(j.taskId)}`)).json();
          if (st.state === "done") { msg.innerHTML = `✅ ${esc(st.message)} – <a href="${esc(st.url)}" target="_blank" rel="noopener">watch the copy</a> (also under ✨ Improve › Improved copies; the original is unchanged)`; break; }
          if (st.state === "error" || st.state === "cancelled") { msg.textContent = "⚠ " + st.message; break; }
          msg.textContent = `⏳ ${st.percent ?? 0}% – ${st.message}`;
        }
      } catch (err) {
        msg.textContent = "⚠ " + err.message;
      } finally {
        box.querySelectorAll("[data-as-apply]").forEach((b) => { b.disabled = false; });
      }
    }
  });

  // ---------------------------------------------------------------- 🎞 change one scene and draw only it again
  const clockOf = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

  async function showScenes(id, box, openN) {
    box.classList.remove("hidden");
    box.innerHTML = "<p class='muted'>Loading…</p>";
    try {
      const [r, qr] = await Promise.all([fetch(`api/jobs/${encodeURIComponent(id)}/scenes`),
        fetch(`api/jobs/${encodeURIComponent(id)}/qc`).catch(() => null)]);
      const d = await r.json();
      if (!r.ok) throw new Error(d.error || r.status);
      if (!d.canChange) { box.innerHTML = `<p class="muted">${esc(d.reason)}</p>`; return; }
      // scenes the quality report found problems in
      const bad = {};
      if (qr && qr.ok) {
        const q = await qr.json();
        for (const c of q.checks || []) for (const n of c.scenes || []) (bad[n] ||= []).push(c.name);
      }
      const opts = (list, sel) => list.map((o) => `<option value="${esc(o.id)}"${o.id === sel ? " selected" : ""}>${esc(o.label)}</option>`).join("");
      box.innerHTML = `<p class="muted">Change one scene and only that scene is drawn again, as a new video. The voices, the lip-sync,
          the music, the sound effects and the other scenes stay exactly as they are. (To change what is said, edit the script and make the video again.)</p>
        ${d.scenes.map((s) => {
          const n = s.index + 1;
          const cast = s.cast.map((c) => `${esc(c.name)} (${esc(c.action)})`).join(", ") || "narrator only";
          const first = s.lines[0] ? `“${esc(s.lines[0].speaker)}: ${esc(s.lines[0].text.slice(0, 90))}${s.lines[0].text.length > 90 ? "…" : ""}”` : "";
          return `<details class="scn" data-n="${n}"${n === openN ? " open" : ""}>
            <summary><b>Scene ${n}</b> <span class="muted">${clockOf(s.start)}–${clockOf(s.end)} · ${esc(s.background)}, ${esc(s.time)} · ${cast}</span>
              ${bad[n] ? `<span class="warn">⚠ ${esc([...new Set(bad[n])].join(", "))}</span>` : ""}</summary>
            ${first ? `<p class="muted">${first}</p>` : ""}
            <form class="scnform" data-job="${esc(id)}" data-n="${n}">
              <label>Place <select name="background">${opts(d.backgrounds, s.background)}</select></label>
              <label>Time <select name="time">${opts(d.times, s.time)}</select></label>
              ${s.cast.map((c) => `<label>${esc(c.name)} <select name="act:${esc(c.id)}">${opts(d.actions, c.action)}</select></label>`).join("")}
              <label class="wide">Objects <input name="props" value="${esc(s.props)}" placeholder="tree*2:left, well   (- = none)" /></label>
              <div class="row"><button type="submit" class="small">🎬 Re-render scene ${n}</button>
                ${s.lines.length ? `<button type="button" class="small ghost" data-mouth-job="${esc(id)}" data-mouth-n="${n}" title="Listen to this scene, see every mouth shape on a time line, move or change them by hand, and draw only this scene again">👄 Mouth timing</button>` : ""}
                <span class="muted" data-scn-msg></span></div>
            </form></details>`;
        }).join("")}`;
    } catch (e) {
      box.innerHTML = `<p>⚠ ${esc(e.message)}</p>`;
    }
  }

  document.addEventListener("submit", async (e) => {
    const f = e.target.closest("form.scnform");
    if (!f) return;
    e.preventDefault();
    const btn = f.querySelector("button[type=submit]"), msg = f.querySelector("[data-scn-msg]");
    const body = { background: f.background.value, time: f.time.value, props: f.props.value, actions: {} };
    for (const el of f.querySelectorAll("select[name^='act:']")) body.actions[el.name.slice(4)] = el.value;
    btn.disabled = true;
    msg.textContent = "";
    try {
      const r = await fetch(`api/jobs/${encodeURIComponent(f.dataset.job)}/scenes/${f.dataset.n}/rerender`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
      });
      const j = await r.json();
      if (!r.ok) throw new Error(j.error || r.status);
      msg.textContent = "✓ Added to the list as a new video – only this scene is being drawn";
    } catch (err) {
      btn.disabled = false;
      msg.textContent = "⚠ " + err.message;
    }
  });

  document.addEventListener("click", (e) => {
    const gs = e.target.closest("[data-goto-scene]");
    if (gs) {
      const box = document.querySelector(`[data-scenes-box="${CSS.escape(gs.dataset.gotoScene)}"]`);
      if (box) showScenes(gs.dataset.gotoScene, box, Number(gs.dataset.n)).then(() => box.scrollIntoView({ behavior: "smooth", block: "nearest" }));
      return;
    }
    const sb = e.target.closest("[data-scenes]");
    if (sb) {
      const box = document.querySelector(`[data-scenes-box="${CSS.escape(sb.dataset.scenes)}"]`);
      if (box) box.classList.contains("hidden") ? showScenes(sb.dataset.scenes, box) : box.classList.add("hidden");
      return;
    }
    const asb = e.target.closest("[data-assist]");
    if (asb) {
      const box = document.querySelector(`[data-assist-box="${CSS.escape(asb.dataset.assist)}"]`);
      if (box) box.classList.contains("hidden") ? showAssist(asb.dataset.assist, box) : box.classList.add("hidden");
      return;
    }
    const cmp = e.target.closest("[data-compare]");
    if (cmp) {
      const box = document.querySelector(`[data-compare-box="${CSS.escape(cmp.dataset.compare)}"]`);
      if (box) box.classList.contains("hidden") ? showCompare(cmp.dataset.compare, box) : box.classList.add("hidden");
      return;
    }
    const qb = e.target.closest("[data-qc]");
    if (qb) {
      const box = document.querySelector(`[data-qc-box="${CSS.escape(qb.dataset.qc)}"]`);
      if (box) box.classList.contains("hidden") ? showQuality(qb.dataset.qc, box) : box.classList.add("hidden");
      return;
    }
    const cb = e.target.closest("[data-chars]");
    if (cb) {
      const box = document.querySelector(`[data-chars-box="${CSS.escape(cb.dataset.chars)}"]`);
      if (box) box.classList.contains("hidden") ? showJobCharacters(cb.dataset.chars, box) : box.classList.add("hidden");
      return;
    }
    const rb = e.target.closest("[data-rerender]");
    if (rb) rerender(rb.dataset.rerender, rb.dataset.mode, rb);
  });

  document.addEventListener("assets:open", () => { if (!loaded) load(); });
  document.addEventListener("click", (e) => {
    const t = e.target.closest("#assetTypes [data-type]");
    if (t) { type = t.dataset.type; load(); return; }
    const c = e.target.closest(".assetcard");
    if (!c) return;
    if (picking) {            // ☑ selecting several: a click ticks the card instead of opening it
      picked.has(c.dataset.id) ? picked.delete(c.dataset.id) : picked.set(c.dataset.id, c.querySelector(".an")?.textContent.replace(/^🔒 /, "") || c.dataset.id);
      c.classList.toggle("pick", picked.has(c.dataset.id));
      bulkSync();
      return;
    }
    showDetail(c.dataset.id);
  });

  // ☑ several assets at once: "Select several" on, click the cards, then one "Delete selected"
  function bulkSync() {
    const n = picked.size;
    $("#assetSelMode").textContent = picking ? "✕ Stop selecting" : "☑ Select several";
    $("#assetSelMode").setAttribute("aria-pressed", String(picking));
    $("#assetSelAll").classList.toggle("hidden", !picking);
    $("#assetSelCount").classList.toggle("hidden", !picking);
    $("#assetSelCount").textContent = n ? `${n} selected` : "Click the cards to select them.";
    $("#assetSelNone").classList.toggle("hidden", !n);
    $("#assetSelDelete").classList.toggle("hidden", !n);
    $("#assetSelDelete").textContent = `🗑 Delete selected (${n})`;
    document.querySelectorAll(".assetcard").forEach((b) => b.classList.toggle("pick", picked.has(b.dataset.id)));
    $("#assetGrid").classList.toggle("picking", picking);
  }
  $("#assetSelMode").addEventListener("click", () => {
    picking = !picking;
    if (!picking) picked.clear();
    else { $("#assetDetail").classList.add("hidden"); selected = null; document.querySelectorAll(".assetcard.sel").forEach((b) => b.classList.remove("sel")); }
    bulkSync();
  });
  $("#assetSelAll").addEventListener("click", () => {
    document.querySelectorAll("#assetGrid .assetcard").forEach((b) => picked.set(b.dataset.id, b.querySelector(".an")?.textContent.replace(/^🔒 /, "") || b.dataset.id));
    bulkSync();
  });
  $("#assetSelNone").addEventListener("click", () => { picked.clear(); bulkSync(); });
  $("#assetSelDelete").addEventListener("click", async () => {
    const list = [...picked];
    if (!list.length) return;
    const names = (l) => l.slice(0, 6).map(([, name]) => name).join(", ") + (l.length > 6 ? ` and ${l.length - 6} more` : "");
    if (!confirm(`Delete ${list.length} asset${list.length === 1 ? "" : "s"} from the library?\n${names(list)}\n\n` +
      "Videos already made keep working; new videos can't use them any more. Your own characters are deleted; changed built-in characters go back " +
      "to their original look; things the studio draws itself are only removed from the gallery list (bring back: ⚙ Settings → Clean up). " +
      "Locked assets are skipped.")) return;
    const btn = $("#assetSelDelete");
    btn.disabled = true;
    let done = 0;
    const failed = [];
    for (let i = 0; i < list.length; i++) {
      btn.textContent = `Deleting ${i + 1} of ${list.length}…`;
      try {
        const r = await fetch("api/assets/delete", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id: list[i][0] }) });
        if (r.ok) done++;
        else failed.push([list[i][0], `${list[i][1]} (${(await r.json().catch(() => ({}))).error || r.status})`]);
      } catch { failed.push([list[i][0], `${list[i][1]} (the website was not reached)`]); }
    }
    btn.disabled = false;
    picked.clear();
    document.dispatchEvent(new CustomEvent("library:changed"));
    await load();
    bulkSync();
    $("#assetStatus").textContent = `🗑 ${done} asset${done === 1 ? "" : "s"} deleted.` + (failed.length ? ` ${failed.length} not deleted.` : "");
    if (failed.length) alert(`${failed.length} could not be deleted:\n${failed.slice(0, 12).map(([, why]) => "• " + why).join("\n")}`);
  });
  $("#assetSearch").addEventListener("input", (e) => {
    clearTimeout(timer);
    timer = setTimeout(() => { query = e.target.value.trim(); load(); }, 250);
  });
  $("#assetMore").addEventListener("click", () => load(true));

  // ================================================================ 🎨 create an asset from words (+ a picture)
  // Services/AssetMaker.cs draws several versions and a moving preview of each; the chosen one is saved with its
  // movement (Renderer2D/motion.py).
  (() => {
    const mk = { token: "", items: [], chosen: -1, motion: "none", motions: [] };
    const msg = (t) => { $("#makeMsg").textContent = t || ""; };
    const showItems = (stamp = "") => {
      $("#makeItems").innerHTML = mk.items.map((it) => `<button type="button" class="makeitem${it.index === mk.chosen ? " sel" : ""}" data-make="${it.index}" title="Choose this drawing">
          <img src="${esc(it.gif)}${stamp ? "?" + stamp : ""}" alt="${esc(it.label || "Drawing")}" />
          <span>${it.index === mk.chosen ? "✓ " : ""}${esc(it.label || "Drawing " + (it.index + 1))}</span></button>`).join("");
      $("#makeSave").disabled = mk.chosen < 0;
    };
    // 🤖 is an AI key saved in ⚙ Settings (and "assets I create" ticked)? Then the AI designs what the words describe;
    // without a key the studio's own code does it all. Shown under the form, kept in step with ⚙ Settings.
    const loadAi = async () => {
      try { mk.ai = !!(await (await fetch("api/settings/ai")).json()).assetsActive; } catch { mk.ai = false; }
      $("#makeAiHint").textContent = mk.ai
        ? " 🤖 An AI key is saved in ⚙ Settings: from words alone the AI now designs the thing (also things the studio has no drawing for, and people or animals as characters) – your description is sent to the AI, the drawing is still painted by the studio's own code. Remove the key and this works from the studio's code only."
        : "";
    };
    loadAi();
    document.addEventListener("keys:changed", loadAi);
    document.addEventListener("ai:changed", loadAi);
    fetch("api/assets/make/motions").then((r) => r.json()).then((list) => {
      mk.motions = list;
      $("#makeMotion").innerHTML = list.map((m) => `<option value="${esc(m.id)}">${esc(m.label)}</option>`).join("");
    }).catch(() => {});

    // 📋 the template: a short form for the box - one line for each thing the studio reads (Services/AssetMaker.ReadTemplate).
    // The lines for the chosen kind are put in; lines left empty are simply ignored.
    const TEMPLATES = {
      place: "Type: place\nName: \nWhat it is: \nPlace and time of day: \nThings in it: \nMood: ",
      character: "Type: character\nName: \nWho it is: \nAge and body: \nFace: \nHair: \nSkin: \nClothes and colours: \nWears / carries: \nMood: ",
      object: "Type: object\nName: \nWhat it is: \nColours: \nMaterial: \nDetails: \nWhat it does: ",
    };
    $("#makeTemplate").addEventListener("click", () => {
      const box = $("#makeText"), kind = $("#makeKind").value;
      const text = kind === "auto"
        ? "Type: place / character / object\nName: \nWhat it is: \nLooks: \nClothes and colours: \nWears / carries: \nPlace and time of day: \nThings in it: \nWhat it does: "
        : TEMPLATES[kind];
      if (box.value.trim() && !confirm("Replace what is written in the box with the template?")) return;
      box.value = text;
      box.rows = Math.max(box.rows, text.split("\n").length + 1);
      box.focus();
      const at = text.indexOf("Name: ") + 6;
      box.setSelectionRange(at, at);
      msg("Fill in the lines you need – in English, Bengali or Hindi. Lines you leave empty are ignored.");
    });

    $("#makeForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const btn = $("#makeGo");
      btn.disabled = true;
      $("#makeResult").classList.add("hidden");
      msg($("#makeFile").files.length ? "Drawing your picture a few ways and making the previews… (about half a minute)"
        : mk.ai ? "🤖 The AI is designing it, then the studio draws it… (this can take a minute or two)" : "Drawing it and making the previews…");
      try {
        const r = await fetch("api/assets/make/preview", { method: "POST", body: new FormData($("#makeForm")) });
        const j = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(j.error || "The previews could not be made.");
        Object.assign(mk, { token: j.token, items: j.items, chosen: j.items.length === 1 ? 0 : -1, motion: j.motion, kind: j.kind || "object" });
        // 👻 🧍 a character is saved in My characters; 🏞 a place with the places; an object in the library with its movement
        $("#makeMotionWrap").classList.toggle("hidden", mk.kind !== "object");
        $("#makeNote").textContent = j.note || "";
        $("#makeNote").classList.toggle("hidden", !j.note);
        $("#makeSave").textContent = mk.kind === "character" ? "💾 Save the chosen one as a character"
          : mk.kind === "place" ? "💾 Save the chosen one as a place" : "💾 Save the chosen one in the library";
        $("#makeFrom").textContent = `${j.items.length} drawing${j.items.length === 1 ? "" : "s"} from ${j.from}`;
        $("#makeMotion").value = j.motion;
        if (!$("#makeName").value.trim() && j.suggestedName) $("#makeName").value = j.suggestedName;
        if (!$("#makeTags").value.trim() && j.suggestedTags) $("#makeTags").value = j.suggestedTags.slice(0, 300);
        showItems();
        $("#makeResult").classList.remove("hidden");
        msg(mk.kind === "place" ? "Click the picture of the place you like, give it a name, and save it."
          : mk.kind === "character" ? (j.items.length === 1 ? "This is the character. Give it a name and save it." : "Click the ghost you want, give it a name, and save it as a character.") : `Understood as: ${j.motionLabel}. Click the drawing you like.`);
      } catch (ex) {
        msg("⚠ " + ex.message);
      } finally {
        btn.disabled = false;
      }
    });

    $("#makeItems").addEventListener("click", (e) => {
      const b = e.target.closest("[data-make]");
      if (!b) return;
      e.stopPropagation();
      mk.chosen = +b.dataset.make;
      showItems();
    });

    // another movement for the same drawings: only the previews are made again
    $("#makeMotion").addEventListener("change", async (e) => {
      if (!mk.token) return;
      const want = e.target.value;
      msg("Making the previews with the new movement…");
      try {
        const r = await fetch(`api/assets/make/${encodeURIComponent(mk.token)}/motion?motion=${encodeURIComponent(want)}`, { method: "POST" });
        const j = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(j.error || "The previews could not be made again.");
        mk.motion = j.motion;
        showItems(j.stamp);
        msg(`Now: ${j.motionLabel}.`);
      } catch (ex) {
        e.target.value = mk.motion;
        msg("⚠ " + ex.message);
      }
    });

    $("#makeSave").addEventListener("click", async () => {
      if (mk.chosen < 0) return;
      const name = $("#makeName").value.trim();
      if (name.length < 2) { msg("Give it a name first."); $("#makeName").focus(); return; }
      const btn = $("#makeSave");
      btn.disabled = true;
      msg("Saving…");
      try {
        const r = await fetch("api/assets/make/save", { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ token: mk.token, index: mk.chosen, name, tags: $("#makeTags").value, motion: mk.motion }) });
        const j = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(j.error || "It could not be saved.");
        msg("✅ " + j.message);
        Object.assign(mk, { token: "", items: [], chosen: -1 });
        $("#makeResult").classList.add("hidden");
        $("#makeForm").reset();
        $("#makeName").value = "";
        $("#makeTags").value = "";
        document.dispatchEvent(new CustomEvent("library:changed"));
        type = j.character ? "character" : j.place ? "environment" : "prop";
        await load();
        showDetail(j.id);
      } catch (ex) {
        msg("⚠ " + ex.message);
        btn.disabled = false;
      }
    });
  })();
  // the count in the tab label
  fetch("api/assets?limit=1").then((r) => r.json()).then((j) => renderTypes(j.counts)).catch(() => {});
})();
