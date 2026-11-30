// 📘 DaVinci Resolve guide: every page and major tool – what it does, why, where, step by step, recommended
// settings, common mistakes, an example, Free / Studio, and what this website does for it. Beginner /
// Intermediate / Professional only change what is shown first: the more advanced tools are always there, in
// "More advanced tools". Content: data/resolve-guide.json (written for the Resolve versions it names).
(() => {
  "use strict";
  const $ = (s, r = document) => r.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  let guide = null, status = null, page = "start", level = 1, query = "", onlyFree = false;
  try { level = +(localStorage.getItem("avs-guide-level") || 1) || 1; } catch { /* private mode */ }

  const EDITION_BADGE = { free: ["Free", "ok"], studio: ["Studio only", "studio"], watermark: ["Studio (free: watermark)", "studio"], check: ["Free / Studio: check", "check"] };
  const HERE_BADGE = { auto: "🤖 website does it", script: "🖱 import script", guided: "🧭 guided", none: "" };

  async function load() {
    if (guide) return render();
    $("#guideList").innerHTML = "<p class='muted'>Loading the guide…</p>";
    try {
      const [g, s] = await Promise.all([
        fetch("data/resolve-guide.json", { cache: "no-cache" }).then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); }),
        fetch("api/resolve/status").then((r) => r.json()).catch(() => ({})),
      ]);
      guide = g;
      status = s;
      renderHead();
      render();
    } catch (e) {
      $("#guideList").innerHTML = `<p>⚠ The guide could not be loaded (${esc(e.message)}).</p>`;
    }
  }

  function renderHead() {
    const major = parseInt(String(status?.version || "").split(".")[0], 10);
    const w = guide.writtenFor;
    let note;
    if (!status?.installed) note = `DaVinci Resolve is not installed on this PC – the guide still explains everything (written for Resolve ${w.from}–${w.to}).`;
    else if (major > w.to) note = `⚠ Your DaVinci Resolve ${esc(status.version)} is newer than this guide (written for ${w.from}–${w.to}): a few menus may have moved – Resolve's own manual (Help › Documentation) is right where they differ.`;
    else if (major && major < w.from) note = `⚠ Your DaVinci Resolve ${esc(status.version)} is older than this guide (written for ${w.from}–${w.to}): some tools may be missing or named differently.`;
    else note = `Your DaVinci Resolve ${esc(status.version)} – <b>${esc(status.edition)} edition</b>. This guide is written for ${w.from}–${w.to}.`;
    $("#guideVersion").innerHTML = `${note}<br><span class="muted small-text">${esc(guide.source)}</span>`;
    $("#guidePages").innerHTML = guide.pages.map((p) =>
      `<button type="button" class="chip${p.id === page ? " active" : ""}" data-gpage="${esc(p.id)}" aria-pressed="${p.id === page}">${p.icon} ${esc(p.name)}</button>`).join("");
    $("#guideLevel").value = String(level);
  }

  const text = (e) => [e.name, e.what, e.why, e.where, ...(e.steps || []), e.settings, e.mistakes, e.example, e.tags, e.here?.text].join(" ").toLowerCase();

  function entryHtml(e, open) {
    const [eb, ecls] = EDITION_BADGE[e.edition] || ["", ""];
    const studioHere = status?.edition === "Free" && (e.edition === "studio" || e.edition === "watermark");
    const field = (label, v) => v ? `<div class="gf"><b>${label}</b><p>${esc(v)}</p></div>` : "";
    return `<details class="gentry" ${open ? "open" : ""} data-gid="${esc(e.id)}">
      <summary><b>${esc(e.name)}</b>
        <span class="gbadge lvl">${esc(guide.levels[e.level])}</span>
        <span class="gbadge ${ecls}">${esc(eb)}</span>
        ${HERE_BADGE[e.here?.how] ? `<span class="gbadge here">${HERE_BADGE[e.here.how]}</span>` : ""}</summary>
      ${field("What it does", e.what)}
      ${field("Why it is useful", e.why)}
      ${field("Where in DaVinci Resolve", e.where)}
      ${e.steps?.length ? `<div class="gf"><b>Step by step</b><ol>${e.steps.map((s) => `<li>${esc(s)}</li>`).join("")}</ol></div>` : ""}
      ${field("Recommended settings", e.settings)}
      ${field("Common mistakes", e.mistakes)}
      ${field("Example", e.example)}
      <div class="gf"><b>Free or Studio</b><p>${esc(guide.editions[e.edition] || "")}${studioHere ? " Your Resolve is the free edition." : ""}</p></div>
      ${e.here?.how && e.here.how !== "none" ? `<div class="gf"><b>In this website</b><p>${esc(guide.here[e.here.how])}${e.here.text ? " – " + esc(e.here.text) : ""}</p></div>` : ""}
    </details>`;
  }

  function render() {
    if (!guide) return;
    const q = query.trim().toLowerCase();
    const words = q.split(/\s+/).filter(Boolean);
    let list = guide.entries.filter((e) => (q ? words.every((w) => text(e).includes(w)) : e.page === page));
    if (onlyFree) list = list.filter((e) => e.edition === "free" || e.edition === "check");
    const main = list.filter((e) => e.level <= level);
    const more = list.filter((e) => e.level > level);
    const p = guide.pages.find((x) => x.id === page);
    const head = q ? `<p class="muted">${list.length} result${list.length === 1 ? "" : "s"} for “${esc(query)}” in every page.</p>`
      : `<p class="gintro">${p ? esc(p.intro) : ""}</p>`;
    const groupByPage = (arr) => q ? guide.pages.map((pg) => {
      const inPg = arr.filter((e) => e.page === pg.id);
      return inPg.length ? `<h4 class="subhead">${pg.icon} ${esc(pg.name)}</h4>${inPg.map((e) => entryHtml(e, false)).join("")}` : "";
    }).join("") : arr.map((e, i) => entryHtml(e, i === 0 && level === 1)).join("");
    $("#guideList").innerHTML = head +
      (main.length ? groupByPage(main) : (more.length ? "" : `<p class="muted">Nothing here${q ? " – try other words" : ""}.</p>`)) +
      (more.length ? `<details class="gmore"><summary>More advanced tools (${more.length}) – ${level === 1 ? "Intermediate and Professional" : "Professional"}</summary>${groupByPage(more)}</details>` : "");
  }

  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-gpage]");
    if (!b) return;
    page = b.dataset.gpage;
    query = "";
    $("#guideSearch").value = "";
    document.querySelectorAll("#guidePages .chip").forEach((c) => { c.classList.toggle("active", c === b); c.setAttribute("aria-pressed", String(c === b)); });
    render();
  });
  let t = 0;
  document.addEventListener("input", (e) => {
    if (e.target.id !== "guideSearch") return;
    clearTimeout(t);
    t = setTimeout(() => { query = e.target.value; render(); }, 150);
  });
  document.addEventListener("change", (e) => {
    if (e.target.id === "guideLevel") {
      level = +e.target.value || 1;
      try { localStorage.setItem("avs-guide-level", String(level)); } catch { /* ignore */ }
      render();
    }
    if (e.target.id === "guideFree") { onlyFree = e.target.checked; render(); }
  });
  document.addEventListener("guide:open", load);

  /// opens the guide tab on one entry (from the 🩺 assistant: "📘 Guide")
  async function open(id) {
    document.querySelector("[data-tab='guide']")?.click();
    await load();
    const e = guide?.entries.find((x) => x.id === id);
    if (!e) return;
    page = e.page;
    query = "";
    $("#guideSearch").value = "";
    renderHead();
    render();
    const el = document.querySelector(`.gentry[data-gid="${CSS.escape(id)}"]`);
    if (!el) return;
    document.querySelectorAll("#guideList .gentry[open]").forEach((x) => { x.open = false; });   // only the asked-for entry open
    el.closest(".gmore")?.setAttribute("open", "");
    el.open = true;
    el.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  window.avsGuide = { load, open };
})();
