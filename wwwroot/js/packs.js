// 📦 Bring in a copyright-free pack (server: Services/PackImporter.cs). The link of a pack's page (or the zip the user
// downloaded) → the studio checks the licence (CC0 only), unpacks the pictures and shows them; the ticked ones go into
// the library as places or objects, one after the other, each with its source and licence in its description.
(() => {
  const form = document.getElementById("packForm");
  if (!form) return;
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const msg = (t) => { $("packMsg").textContent = t || ""; };
  const pk = { token: "", items: [], busy: false };

  function showItems() {
    $("packItems").innerHTML = pk.items.map((it) => `<div class="packitem${it.done ? " done" : ""}${it.failed ? " failed" : ""}" data-i="${it.index}">
        <label class="packpic"><input type="checkbox" data-pack-tick="${it.index}"${it.tick ? " checked" : ""}${it.done ? " disabled" : ""} />
          <img loading="lazy" src="${esc(it.url)}" alt="${esc(it.name)}" /></label>
        <input type="text" data-pack-name="${it.index}" value="${esc(it.name)}" maxlength="60" aria-label="Name"${it.done ? " disabled" : ""} />
        <select data-pack-type="${it.index}" aria-label="What it is"${it.done ? " disabled" : ""}>
          <option value="environment"${it.type === "environment" ? " selected" : ""}>🏞 Place</option>
          <option value="prop"${it.type === "prop" ? " selected" : ""}>📦 Object</option></select>
        <span class="muted small-text">${it.done ? "✅ in the library" : it.failed ? "⚠ " + esc(it.failed)
          : it.sheet ? "a strip of many drawings (sprite sheet) – not useful as one picture" : esc(it.path)}${it.width ? ` · ${it.width}×${it.height}` : ""}${
          it.small && !it.done ? " · ⚠ a very small picture (pixel art): it will look coarse in a video, drawn or not" : ""}</span></div>`).join("");
    $("packAdd").disabled = pk.busy || !pk.items.some((it) => it.tick && !it.done);
  }

  async function open(body) {
    const btn = $("packGo");
    btn.disabled = true;
    $("packResult").classList.add("hidden");
    $("packMembers").classList.add("hidden");
    msg("Reading the page and its licence, downloading the pack… (a big pack takes a minute or two)");
    try {
      const r = await fetch("api/assets/pack/open", { method: "POST", body });
      if (r.status === 403) throw new Error("Packs can be brought in only on the PC the studio runs on.");
      const j = await r.json().catch(() => ({}));
      if (!r.ok) {
        if (j.needConfirm) $("packConfirmWrap").classList.remove("hidden");
        // a collection page: its pieces, to choose one
        if (/collection of \d+ pieces/.test(j.error || "")) await members(body.get("url"));
        throw new Error(j.error || "The pack could not be opened.");
      }
      Object.assign(pk, { token: j.token, items: j.items.map((it) => ({ ...it, tick: false, type: it.suggest === "prop" ? "prop" : "environment" })) });
      $("packInfo").innerHTML = `<b>${esc(j.title)}</b>${j.author ? " by " + esc(j.author) : ""} · ${esc(j.site)} · licence: <b>${esc(j.licence)}</b>
        ${j.checkedByStudio ? "(read from the page by the studio)" : ""} · ${j.count} picture${j.count === 1 ? "" : "s"}${j.more ? " (the first ones of a bigger pack)" : ""}.
        Tick the ones you want, say whether each is a place or an object, and give it a name.`;
      showItems();
      $("packResult").classList.remove("hidden");
      msg("");
    } catch (ex) {
      msg("⚠ " + ex.message);
    } finally {
      btn.disabled = false;
    }
  }

  async function members(url) {
    try {
      const r = await fetch("api/assets/pack/check", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ url }) });
      const j = await r.json();
      if (!r.ok || !(j.members || []).length) return;
      $("packMembers").innerHTML = `<p class="muted small-text">The pieces of “${esc(j.title)}” – click one to check its licence and open it:</p>
        <div class="packmembers">${j.members.map((m) => `<button type="button" class="ghost small" data-pack-open="${esc(m.url)}">${esc(m.name)}</button>`).join("")}</div>`;
      $("packMembers").classList.remove("hidden");
    } catch { /* the message above already says what to do */ }
  }

  form.addEventListener("submit", (e) => { e.preventDefault(); open(new FormData(form)); });
  $("packMembers").addEventListener("click", (e) => {
    const b = e.target.closest("[data-pack-open]");
    if (!b) return;
    $("packUrl").value = b.dataset.packOpen;
    open(new FormData(form));
  });
  $("packItems").addEventListener("change", (e) => {
    const t = e.target;
    const it = pk.items[+(t.dataset.packTick ?? t.dataset.packName ?? t.dataset.packType)];
    if (!it) return;
    if (t.dataset.packTick !== undefined) it.tick = t.checked;
    else if (t.dataset.packName !== undefined) it.name = t.value;
    else it.type = t.value;
    $("packAdd").disabled = pk.busy || !pk.items.some((x) => x.tick && !x.done);
  });
  $("packAll").addEventListener("click", () => { pk.items.forEach((it) => { if (!it.done && !it.sheet) it.tick = true; }); showItems(); });
  $("packNone").addEventListener("click", () => { pk.items.forEach((it) => { it.tick = false; }); showItems(); });

  $("packAdd").addEventListener("click", async () => {
    const todo = pk.items.filter((it) => it.tick && !it.done);
    if (!todo.length || pk.busy) return;
    const redraw = $("packRedraw").checked;
    if (todo.length > 12 && !confirm(`Add ${todo.length} pictures?${redraw ? " Drawing each one takes about half a minute." : ""}`)) return;
    pk.busy = true;
    $("packAdd").disabled = true;
    let ok = 0;
    for (let n = 0; n < todo.length; n++) {
      const it = todo[n];
      $("packAddMsg").textContent = `${redraw ? "Drawing" : "Adding"} ${n + 1} of ${todo.length}: ${it.name}…`;
      try {
        const r = await fetch(`api/assets/pack/${encodeURIComponent(pk.token)}/import`, { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ index: it.index, type: it.type, name: it.name, redraw }) });
        const j = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(j.error || r.status);
        it.done = true; it.tick = false; it.failed = "";
        ok++;
      } catch (ex) {
        it.failed = ex.message;
      }
      showItems();
    }
    pk.busy = false;
    const bad = todo.length - ok;
    $("packAddMsg").textContent = `✅ ${ok} added to the library${bad ? `, ${bad} could not be added (see the note under each)` : ""}. Their descriptions say where they came from and the licence.`;
    showItems();
    document.dispatchEvent(new CustomEvent("library:changed"));
  });
})();
