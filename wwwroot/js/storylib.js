// 📚 Stories page (#tab-stories). Server: Services/StoryLibrary.cs.
// Left: every story of the story sites (find by name, by site) and the story sites themselves (add / remove / find a
// book - each one copyright-checked by the server, rules only, no AI).
// Right: the chosen story - its text, where it was collected from, how much of it to animate (the complete story or
// the parts you tick), the characters and places the studio finds in it (who plays them, which voice speaks them),
// the narrator, the look and the finish. Change nothing and everything is decided from the words (✨ Auto).
// ✅ Confirm: every chosen part becomes a video, one after the other, to the end of the story (one video holds a
// limited number of letters). The video settings on this page are the same fields as on "Make a video".
(() => {
  const $ = (s) => document.querySelector(s);
  const page = $("#tab-stories"), list = $("#stList");
  if (!page || !list) return;
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const msg = $("#libMsg"), err = $("#libError");
  const LEVEL = { free: "✅ free", india: "⚠ India only", none: "⛔ not free" };
  let lib = { sources: [], suggestions: [] }, story = null, chosen = "", busy = false, stop = false, loaded = false, checkRun = 0;
  let found = [];          // the characters of the chosen parts: [{name, kind, source, base, scenes}]
  let drafts = [];         // what the story reader made of each chosen part: [{k, d}] (d.scenes: place, people, lines)
  let pictures = {};       // 🖼 the pictures you described: {key of a scene / a sentence (avsStory.picKey): your words}
  let acts = {};           // 🤼 who does what to whom in a line, in your words: {key of the line: text}
  let people = {};         // 👥 more people for a line: {key of the line: "Name, Name"}
  let openings = {};       // 🎬 how a scene opens, before anybody speaks: {key of the scene: text}
  let places = {};         // 📍 the place chosen for a line: {key of the line: place id}
  let placeNotes = {};     // 📍 … or written in words: {key of the line: text}
  let soundNotes = {};     // 📝 the sounds of a line in your own words: {key of the line: text}
  let sounds = {};         // 🔔 the sound chosen beside a line: {key of the line: sound id}
  let scores = {};         // 🎼 the music chosen for a scene: {key of the scene: mood}
  let speakers = {};       // 🗣 who speaks a line when you chose it: {key of the line (avsStory.picKey): "Narrator" / a character's name}
  let kept = {};           // the choices in the character table as they were before it was read again

  const api = () => window.avsStory;
  const fail = (text) => { err.textContent = text ? "⚠ " + text : ""; err.classList.toggle("hidden", !text); };
  const mins = (chars) => { const m = chars / 13 / 60; return m < 1 ? "under 1 minute" : `about ${Math.round(m)} minute${Math.round(m) === 1 ? "" : "s"}`; };

  // ---------------------------------------------------------------- the list of stories
  function drawList() {
    const q = $("#stSearch").value.trim().toLowerCase(), only = $("#stSource").value;
    let shown = 0, total = 0;
    const html = lib.sources.map((s, i) => {
      total += s.stories.length;
      if (only !== "" && String(i) !== only) return "";
      const rows = s.stories.map((x, j) => ({ x, j })).filter(({ x }) => !q || x.title.toLowerCase().includes(q) || s.book.toLowerCase().includes(q));
      if (!rows.length) return "";
      shown += rows.length;
      return `<div class="stbook"><b>${esc(s.book)}</b> <span class="muted small-text">· ${esc(s.site)}</span> <span class="lic ${esc(s.licence.level)}">${LEVEL[s.licence.level] || ""}</span></div>` +
        rows.slice(0, 400).map(({ x, j }) => `<button type="button" role="option" class="ststory ${chosen === `${i}:${j}` ? "on" : ""}" data-story="${i}:${j}">${esc(x.title)}</button>`).join("") +
        (rows.length > 400 ? `<p class="muted small-text">… ${rows.length - 400} more – type a word of the name above.</p>` : "");
    }).join("");
    list.innerHTML = html || (lib.sources.length
      ? `<p class="muted">No story has “${esc(q)}” in its name.</p>`
      : `<p class="muted">No story site yet. Press <b>⚙ Story sites</b> below and add one – or press a suggestion there.</p>`);
    $("#stCount").textContent = lib.sources.length ? `${shown} of ${total} stories from ${lib.sources.length} site(s).` : "";
    const badge = document.getElementById("storyCount");
    if (badge) badge.textContent = total || "";
  }

  function drawSources() {
    const sel = $("#stSource"), keep = sel.value;
    sel.innerHTML = `<option value="">All story sites</option>` + lib.sources.map((s, i) => `<option value="${i}">${esc(s.book)} (${s.stories.length})</option>`).join("");
    if ([...sel.options].some((o) => o.value === keep)) sel.value = keep;
  }

  async function load() {
    try {
      const r = await fetch("api/storylib");
      if (!r.ok) throw new Error();
      lib = await r.json();
      loaded = true;
      drawSources();
      drawList();
      drawSites();
    } catch {
      list.innerHTML = `<p class="error">The story list could not be read – restart the website.</p>`;
    }
  }
  $("#stSearch").addEventListener("input", drawList);
  $("#stSource").addEventListener("change", drawList);
  document.addEventListener("stories:open", () => { if (!loaded) load(); syncFields(); });
  // "Choose a ready story" on the Make-a-video page opens this page
  document.getElementById("libStart")?.addEventListener("click", () => document.querySelector('.tab[data-tab="stories"]')?.click());
  load();        // (the number on the tab)

  // ---------------------------------------------------------------- the video settings shown on this page
  // They ARE the fields of "Make a video" (window.avsStory.field): changed here = changed there.
  function syncFields() {
    if (!api()) return;
    const form = document.getElementById("form");
    for (const el of page.querySelectorAll("[data-field]")) {
      const name = el.dataset.field;
      if (el.tagName === "SELECT") {
        // (the lists are those of "Make a video" - copied again whenever they changed there: the songs of the asset
        // library, the voices of another language … are filled in after the page has opened)
        const from = form?.querySelector(`select[name="${name}"]`);
        if (from && (el.options.length !== from.options.length || el.dataset.copied !== from.innerHTML.length + ":" + from.options[0]?.value))
          { el.innerHTML = from.innerHTML; el.dataset.copied = from.innerHTML.length + ":" + from.options[0]?.value; }
      }
      const v = api().field(name);
      if (v === undefined) continue;
      if (el.type === "checkbox") el.checked = !!v; else el.value = v;
    }
    fillStyles();
  }
  // the types of cartoon: the same list as the cards of "Make a video" step 1. Those cards are drawn a moment after
  // the page opens, so the list is filled again whenever they change (it used to stay empty if this page was opened
  // first) - and once more when the list is clicked, should it still be empty.
  function fillStyles() {
    const st = $("#stStyle");
    if (!api() || !st) return;
    const styles = api().styles();
    st.innerHTML = styles.map((s) => `<option value="${esc(s.id)}" ${s.on ? "selected" : ""}>${esc(s.label)}</option>`).join("")
      || `<option value="">(the types of cartoon are still loading…)</option>`;
  }
  document.addEventListener("styles:changed", fillStyles);
  // (a key saved under ⚙ Settings switches a voice engine on: the list here is copied again at once)
  document.addEventListener("engines:changed", syncFields);
  // (… and the voice of each character in the table below shows the voices of that engine, the choice made stays)
  document.addEventListener("engines:changed", () => {
    if (!api()?.voices) return;
    for (const sel of page.querySelectorAll('#stCast select[data-c="voice"]')) {
      const was = sel.value, auto = sel.options[0];
      sel.innerHTML = "";
      if (auto) sel.add(auto);
      for (const v of api().voices(was)) sel.add(new Option(v.label, v.id));
      sel.value = was;
    }
  });
  $("#stStyle").addEventListener("pointerdown", () => { if (!$("#stStyle").value) fillStyles(); });
  $("#stStyle").addEventListener("focus", () => { if (!$("#stStyle").value) fillStyles(); });
  page.addEventListener("change", (e) => {
    const el = e.target;
    if (el.dataset?.field && api()) {
      api().field(el.dataset.field, el.type === "checkbox" ? el.checked : el.value);
      // (one choice can change the lists of others - another language has other voices: shown again as they are now)
      setTimeout(syncFields, 500);
    }
    if (el.id === "stStyle" && api()) api().field("style", el.value);
    if (el.name === "stMuch" || el.dataset?.part !== undefined) { drawParts(false); checkCast(); }
    if (el.id === "stSentence") drawScenes();          // (the lines are shown as they will be cut)
    // 🎙 who tells: the story is read again - the characters (default) or the narrator for what is told
    if (el.id === "stNarrator") { speakers = {}; drawParts(false); checkCast(); }
    if (el.dataset?.c === "words") understood(el);
    // 🗣 who speaks this line: the narrator or a character (kept like the described pictures; "" = as the studio read it)
    // 🔔 the sound of this line / 🎼 the music of this scene ("" = none / as chosen for the whole video)
    if (el.dataset?.place !== undefined) { if (el.value) places[el.dataset.place] = el.value; else delete places[el.dataset.place]; el.classList.toggle("set", !!el.value); }
    if (el.dataset?.snd !== undefined) { if (el.value) sounds[el.dataset.snd] = el.value; else delete sounds[el.dataset.snd]; el.classList.toggle("set", !!el.value); }
    if (el.dataset?.score !== undefined) { if (el.value) scores[el.dataset.score] = el.value; else delete scores[el.dataset.score]; el.classList.toggle("set", !!el.value); }
    if (el.dataset?.who !== undefined) {
      if (el.value) speakers[el.dataset.who] = el.value; else delete speakers[el.dataset.who];
      el.classList.toggle("set", !!el.value);
      // (the same words twice in the story are one line to the studio: both show the same speaker)
      page.querySelectorAll("#stScenes [data-who]").forEach((x) => { if (x !== el && x.dataset.who === el.dataset.who) { x.value = el.value; x.classList.toggle("set", !!el.value); } });
      page.querySelectorAll("#stScenes .stscene").forEach(scenePeople);
      picCount();
    }
  });
  page.addEventListener("input", (e) => {
    if (e.target.dataset?.act !== undefined) { const v = e.target.value.replace(/\s+/g, " ").trim(); if (v) acts[e.target.dataset.act] = v; else delete acts[e.target.dataset.act]; return; }
    if (e.target.dataset?.people !== undefined) { const v = e.target.value.replace(/\s+/g, " ").trim(); if (v) people[e.target.dataset.people] = v; else delete people[e.target.dataset.people]; return; }
    if (e.target.dataset?.open !== undefined) { const v = e.target.value.replace(/\s+/g, " ").trim(); if (v) openings[e.target.dataset.open] = v; else delete openings[e.target.dataset.open]; return; }
    if (e.target.dataset?.placetext !== undefined) { const v = e.target.value.replace(/\s+/g, " ").trim(); if (v) placeNotes[e.target.dataset.placetext] = v; else delete placeNotes[e.target.dataset.placetext]; return; }
    if (e.target.dataset?.sfx !== undefined) { const v = e.target.value.replace(/\s+/g, " ").trim(); if (v) soundNotes[e.target.dataset.sfx] = v; else delete soundNotes[e.target.dataset.sfx]; return; }
    if (e.target.id === "stDirection" && api()) api().field("explanation", e.target.value);
    // 🖼 a described picture is kept as it is typed (and survives "Check again")
    const key = e.target.dataset?.pic;
    if (key) { const v = e.target.value.replace(/\s+/g, " ").trim(); if (v) pictures[key] = v; else delete pictures[key]; picCount(); }
  });

  // ---------------------------------------------------------------- one story: read it
  list.addEventListener("click", (e) => {
    const b = e.target.closest("[data-story]");
    if (b && !busy) open(b.dataset.story);
  });

  async function open(key) {
    chosen = key;
    story = null;
    found = [];
    drafts = [];
    kept = {};
    pictures = {};           // (another story: its own pictures)
    sounds = {}; scores = {}; soundNotes = {}; places = {}; placeNotes = {}; people = {}; openings = {}; acts = {};
    speakers = {};           // (… and its own speakers)
    drawScenes();
    fail("");
    drawList();
    const [i, j] = key.split(":").map(Number);
    const src = lib.sources[i], ref = src?.stories[j];
    if (!ref) return;
    $("#stEmpty").classList.add("hidden");
    $("#libRead").classList.add("hidden");
    $("#stOwn").classList.add("hidden");
    msg.textContent = `Reading “${ref.title}” from ${src.site}…`;
    try {
      const r = await fetch(`api/storylib/story?url=${encodeURIComponent(src.url)}&page=${encodeURIComponent(ref.page)}`);
      const d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(d.error || `Server error ${r.status}`);
      if (chosen !== key) return;       // another story was chosen meanwhile
      showStory(d);
    } catch (e) {
      msg.textContent = "";
      $("#stEmpty").classList.remove("hidden");
      fail(e.message);
    }
  }

  /** the chosen story on the page: a story of a story site, or your own (✍ - d.own holds what was pasted) */
  function showStory(d) {
    {
      story = d;
      $("#stTitle").textContent = d.title;
      const lic = $("#libLicence");
      lic.textContent = d.licence.text;
      lic.className = `small-text liblicence ${d.licence.level}`;
      const n = d.parts.length;
      $("#libInfo").innerHTML = `${d.chars.toLocaleString()} letters, ${mins(d.chars)} of video` +
        (n > 1 ? ` – one video holds about ${lib.partChars || 4200} letters of story, so it is made in <b>${n} parts</b>, one video after the other. ` : " – it fits into <b>one video</b>. ") +
        (d.link ? `<a href="${esc(d.link)}" target="_blank" rel="noopener">Open it on the site ↗</a>` : "");
      // 📌 where the story was collected from (goes with every video of it: the log and <video id>.credits.txt)
      const pic = d.pictures || {};
      $("#libFrom").innerHTML = `<b>📌 Source (goes with every video of it):</b> ${esc(d.source)}` +
        (pic.found && !pic.on ? ` <span class="muted">(${pic.found} picture(s) of the story are on the site; using them as reference pictures is switched off below.)</span>`
          : pic.found && !pic.used ? ` <span class="muted">(The story's pictures could not be fetched now – the scenes are drawn from the words alone.)</span>` : "");
      $("#libText").value = d.text;
      $("#libText").scrollTop = 0;
      page.querySelector('input[name="stMuch"][value="all"]').checked = true;
      drawParts(true);
      syncFields();
      $("#libRead").classList.remove("hidden");
      msg.textContent = "";
      $("#libRead").scrollIntoView({ behavior: "smooth", block: "start" });
      checkCast();
    }
  }

  // ---------------------------------------------------------------- ✍ My own story: written or pasted on this page
  // No story site, no server: the text is read here and then goes the same way as a story of a story site (the
  // characters and places found in it, the scenes with their boxes, ✅ Confirm). Plain text is taken as it is, one
  // block for every paragraph. A story written in parts is understood by its headings (each on a line of its own,
  // Bengali / Hindi / English): title, opening hook, characters ("Name: how they look"), story, "Scene 1" …,
  // "Picture: …" (what that scene's picture shows - not read aloud, it fills the scene's picture box), moral,
  // thumbnail and description (kept for you, not read aloud). Rules only, no AI.
  const OWN_HEADS = [
    ["title", /^(শিরোনাম|গল্পের নাম|title|शीर्षक)$/i],
    ["hook", /^(শুরুর চমক|শুরু|ভূমিকা|hook|opening|intro|introduction|शुरुआत|भूमिका)$/i],
    ["cast", /^(চরিত্র|চরিত্রগুলি|চরিত্রগুলো|চরিত্রসমূহ|characters?|cast|पात्र)$/i],
    ["story", /^(গল্প|কাহিনি|কাহিনী|story|कहानी)$/i],
    ["moral", /^(শিক্ষা|নীতিকথা|নীতি|উপদেশ|moral|lesson|सीख|शिक्षा)$/i],
    ["thumb", /^(থাম্বনেইল|থাম্বনেল|thumbnail|थंबनेल)$/i],
    ["about", /^(বিবরণ|বর্ণনা|description|विवरण)$/i],
  ];
  const OWN_SCENE = /^(দৃশ্য|scene|दृश्य)\s*[-–:#]?\s*[0-9০-৯०-९]+\s*[:.।)–-]?\s*(.*)$/i;
  const OWN_PIC = /^(ছবি|চিত্র|picture|image|चित्र|तस्वीर)\s*[:：–-]\s*(.+)$/i;
  // the kind of animal or bird a character's description names → the body it is drawn with (the nearest one the studio has)
  const OWN_BODIES = Object.entries({
    cat: "বিড়াল বেড়াল बिल्ली cat", dog: "কুকুর कुत्ता dog", tiger: "বাঘ बाघ tiger", lion: "সিংহ शेर lion", jackal: "শিয়াল শেয়াল सियार jackal",
    fox: "খেঁকশিয়াল लोमड़ी fox", elephant: "হাতি हाथी elephant", horse: "ঘোড়া घोड़ा horse", deer: "হরিণ हिरण deer", rabbit: "খরগোশ खरगोश rabbit",
    bear: "ভালুক ভাল্লুক भालू bear", crocodile: "কুমির मगरमच्छ crocodile", snake: "সাপ साँप सांप snake", buffalo: "মহিষ মোষ भैंस buffalo",
    sheep: "ভেড়া भेड़ sheep", pig: "শূকর শুয়োর सूअर pig", wolf: "নেকড়ে भेड़िया wolf", camel: "উট ऊँट ऊंट camel", cow: "গরু গাভী गाय cow",
    goat: "ছাগল बकरी goat", crow: "কাক कौआ crow", parrot: "টিয়া तोता parrot", peacock: "ময়ূর मोर peacock", owl: "পেঁচা প্যাঁচা उल्लू owl",
    hen: "মুরগি মোরগ मुर्गी मुर्गा hen rooster", duck: "হাঁস बत्तख duck", eagle: "ঈগল চিল चील eagle", pigeon: "পায়রা কবুতর कबूतर pigeon",
    kingfisher: "মাছরাঙা kingfisher", crane: "বক सारस बगुला crane stork", vulture: "শকুন गिद्ध vulture", myna: "শালিক ময়না मैना myna",
    // (any other small bird - a tailorbird, a sparrow - is drawn as the sparrow, the smallest bird the studio has)
    sparrow: "টুনটুনি চড়ুই পাখি चिड़िया गौरैया पक्षी bird sparrow",
    // a whole word, with or without a Bengali ending (বিড়ালের, পাখিটি) - never a part of another word (কাক is not কাকা)
  }).map(([id, words]) => [new RegExp(`(?<![\\p{L}\\p{M}])(${words.split(" ").join("|")})(ের|টির|টি|টা|রা|কে|য়|s)?(?![\\p{L}\\p{M}])`, "iu"), id]);
  const ownHead = (line) => {
    const t = line.replace(/^[#*\s]+|[*\s:：।]+$/g, "").trim();
    return t.length <= 40 ? (OWN_HEADS.find(([, rx]) => rx.test(t)) || [""])[0] : "";
  };
  /** the pasted text → { title, hook, cast: [{name, words}], scenes: [{text, pic}], moral, thumb, about, shaped } */
  function readOwn(raw) {
    const lines = String(raw || "").replace(/\r/g, "").replace(/[​﻿]/g, "").split("\n").map((l) => l.trim());
    const out = { title: "", hook: "", cast: [], scenes: [], moral: "", thumb: "", about: "", shaped: false };
    let sec = "story", cur = null, gap = true;
    const say = (key, l) => { out[key] = (out[key] ? out[key] + " " : "") + l; };
    for (const l of lines) {
      if (!l) { gap = true; continue; }
      const head = ownHead(l);
      if (head) { sec = head; cur = null; gap = true; out.shaped = true; continue; }
      const sc = l.match(OWN_SCENE);
      if (sc && (sec === "story" || sec === "hook" || sec === "cast")) {
        sec = "story"; out.shaped = true;
        cur = { text: sc[2] || "", pic: "" };
        out.scenes.push(cur);
        gap = false;
        continue;
      }
      const pic = l.match(OWN_PIC);
      if (pic && sec === "story") {
        if (!cur) { cur = { text: "", pic: "" }; out.scenes.push(cur); }
        cur.pic = (cur.pic ? cur.pic + " " : "") + pic[2].trim();
        gap = true;                    // (words after a picture line begin the next block)
        continue;
      }
      if (sec === "title") { if (!out.title) out.title = l; }
      else if (sec === "cast") {
        const m = l.match(/^([^:：–]{1,40})\s*[:：–]\s*(.+)$/);
        if (m) out.cast.push({ name: m[1].replace(/^[-•*\d.)\s]+/, "").trim(), words: m[2].trim() });
      }
      else if (sec === "story") {
        if (!cur || (gap && cur.text)) { cur = { text: "", pic: "" }; out.scenes.push(cur); }
        cur.text = (cur.text ? cur.text + " " : "") + l;
      }
      else say(sec, l);
      gap = false;
    }
    out.scenes = out.scenes.filter((s) => s.text.trim());
    return out;
  }
  /** the parts of a long story: whole blocks, one video's worth of letters each */
  function ownParts(blocks, max) {
    const parts = [];
    let now = [], chars = 0;
    for (const b of blocks) {
      if (now.length && chars + b.length > max) { parts.push(now.join("\n\n")); now = []; chars = 0; }
      now.push(b);
      chars += b.length;
    }
    if (now.length) parts.push(now.join("\n\n"));
    return parts;
  }
  const ownFlat = (t) => String(t || "").replace(/[^\p{L}\p{N}]+/gu, "");

  /** after the story was read: the pictures written under its scenes fill the picture boxes of those scenes, and the
   *  characters described in it get that description (and, for an animal or a bird, its body) - once; what you
   *  change on the page afterwards stays */
  function ownChoices(own, keep) {
    // 🖼 each scene the story reader made lies inside one of your scenes: it gets that scene's picture
    const mine = own.scenes.map((s) => ({ flat: ownFlat(s.text), pic: s.pic }));
    let at = 0;
    for (const { d } of drafts) for (const sc of d.scenes) {
      const first = ownFlat(sc.lines[0]?.text).slice(0, 24);
      if (!first) continue;
      for (let k = at; k < mine.length; k++) if (mine[k].flat.includes(first)) { at = k; break; }
      const sKey = api().picKey("S", sc.lines.map((l) => l.text).join(" "));
      if (mine[at]?.pic && mine[at].flat.includes(first) && !own.done.has(sKey)) { own.done.add(sKey); if (!pictures[sKey]) pictures[sKey] = mine[at].pic; }
    }
    // 🧑 the characters: "Name: how they look"
    const norm = api().norm, bodies = api().info().options || {};
    const has = (id) => [...(bodies.animalBases || []), ...(bodies.birdBases || [])].some((b) => b.id === id);
    for (const f of found) {
      const key = norm(f.name);
      if (own.done.has("C|" + key)) continue;
      const c = own.cast.find((x) => norm(x.name) === key) || own.cast.find((x) => x.name.split(/\s+/).some((w) => norm(w) === key) || f.name.split(/\s+/).some((w) => norm(w) === norm(x.name)));
      if (!c) continue;
      own.done.add("C|" + key);
      if (keep[key]) continue;
      const body = (OWN_BODIES.find(([rx]) => rx.test(c.name + " " + c.words)) || [])[1];
      const was = { name: f.name, playedBy: "", base: "", voice: "", words: "" };
      if (body && has(body) && f.source === "new" && f.base !== body) was.base = body;
      if (!body && f.kind === "person") was.words = c.words.slice(0, 300);
      if (was.base || was.words) keep[key] = was;
    }
  }

  const ownBox = $("#stOwnText"), ownMsg = $("#stOwnMsg");
  const OWN_KEY = "avs-own-story";
  try {
    const saved = JSON.parse(localStorage.getItem(OWN_KEY) || "null");       // (what you wrote is still there after the page was closed)
    if (saved) { ownBox.value = saved.text || ""; $("#stOwnTitle").value = saved.title || ""; }
  } catch { /* private mode */ }
  const ownSave = () => { try { localStorage.setItem(OWN_KEY, JSON.stringify({ text: ownBox.value, title: $("#stOwnTitle").value })); } catch { /* ignore */ } };
  ownBox.addEventListener("input", () => { ownSave(); ownMsg.textContent = ownBox.value.trim() ? `${ownBox.value.trim().length.toLocaleString()} letters` : ""; });
  $("#stOwnTitle").addEventListener("input", ownSave);

  $("#stOwnBtn").addEventListener("click", () => {
    if (busy) return;
    chosen = "";
    drawList();
    fail("");
    $("#stEmpty").classList.add("hidden");
    $("#stOwn").classList.remove("hidden");
    if (!story?.own) { story = null; $("#libRead").classList.add("hidden"); }
    $("#stOwn").scrollIntoView({ behavior: "smooth", block: "start" });
    ownBox.focus({ preventScroll: true });
  });
  $("#stOwnClear").addEventListener("click", () => {
    if (ownBox.value.trim() && !confirm("Empty the box? The story written in it is removed.")) return;
    ownBox.value = ""; $("#stOwnTitle").value = ""; $("#stOwnFound").innerHTML = ""; ownMsg.textContent = "";
    ownSave();
    if (story?.own && !busy) { story = null; drafts = []; $("#libRead").classList.add("hidden"); }
  });
  $("#stOwnRead").addEventListener("click", () => {
    if (busy) return;
    fail("");
    if (!api()) { fail("The page is still loading – try again in a moment."); return; }
    const own = readOwn(ownBox.value);
    if (!own.scenes.length) { ownMsg.textContent = ""; fail(ownBox.value.trim() ? "No story text was found – only headings. Write the words of the story under “গল্প / Story” or under each “দৃশ্য / Scene”." : "Paste or write the story in the box first."); return; }
    const first = own.scenes[0].text;
    const title = ($("#stOwnTitle").value.trim() || own.title.split("|")[0].trim() || (first.match(/^[^।.!?\n]{3,60}/) || ["My story"])[0].trim()).slice(0, 120);
    const blocks = [];
    if (own.hook && $("#stOwnHook").checked) blocks.push(own.hook);
    own.scenes.forEach((s) => blocks.push(s.text));
    if (own.moral && $("#stOwnMoral").checked) blocks.push(own.moral);
    const text = blocks.join("\n\n");
    own.done = new Set();
    const pics = own.scenes.filter((s) => s.pic).length;
    // (another story: its own choices - as when a story of a site is chosen)
    chosen = ""; found = []; drafts = []; kept = {}; pictures = {};
    sounds = {}; scores = {}; soundNotes = {}; places = {}; placeNotes = {}; people = {}; openings = {}; acts = {}; speakers = {};
    drawList();
    $("#stOwnFound").innerHTML = (own.shaped
      ? `<span>✓ Understood: <b>${own.scenes.length}</b> scene(s)` + (pics ? `, <b>${pics}</b> with a picture described (put into the scenes' picture boxes below)` : "") +
        (own.cast.length ? `, <b>${own.cast.length}</b> character(s) described: ${own.cast.map((c) => esc(c.name)).join(", ")}` : "") +
        (own.hook ? `, the opening` : "") + (own.moral ? `, the moral` : "") + `.</span>`
      : `<span>✓ Read as plain text: <b>${own.scenes.length}</b> paragraph(s).</span>`) +
      (own.thumb ? `<span><b>🖼 Thumbnail idea (kept for you, not in the video):</b> ${esc(own.thumb)}</span>` : "") +
      (own.about ? `<span><b>📝 Description for the upload (kept for you, not in the video):</b> ${esc(own.about)}</span>` : "");
    ownMsg.textContent = "";
    showStory({
      own, title, text, chars: text.length, parts: ownParts(blocks, lib.partChars || 4200), partPics: [], pictures: {},
      source: `Own story “${title}” – written by the maker of this video`,
      licence: { level: "free", text: "✅ Your own story – nothing was collected from a site. (If you copied it from somewhere, make sure you may use it.)" },
    });
  });

  // ---------------------------------------------------------------- how much: the complete story, or the parts you tick
  const whole = () => page.querySelector('input[name="stMuch"]:checked')?.value !== "some";
  function drawParts(fresh) {
    const box = $("#stParts"), n = story ? story.parts.length : 0;
    if (fresh) {
      box.innerHTML = n < 2 ? "" : story.parts.map((p, k) => `<label class="stpart" title="${esc(p.slice(0, 160))}…">
          <input type="checkbox" data-part="${k}" checked> <b>Part ${k + 1}</b> <span class="muted">${mins(p.length)} · “${esc(p.slice(0, 46))}…”</span></label>`).join("");
      page.querySelector(".stmuch").classList.toggle("hidden", n < 2);
    }
    box.classList.toggle("off", whole());
    const picked = parts();
    $("#libGo").textContent = !story ? "✅ Confirm" : picked.length > 1 ? `✅ Confirm – animate ${whole() ? "the complete story" : "the ticked parts"} (${picked.length} videos)`
      : picked.length === 1 && n > 1 ? `✅ Confirm – animate part ${picked[0] + 1}` : "✅ Confirm – animate this story";
    $("#libGo").disabled = busy || !picked.length;
  }
  /** the numbers of the parts that will be animated */
  function parts() {
    if (!story) return [];
    const all = story.parts.map((_, k) => k);
    return whole() ? all : all.filter((k) => page.querySelector(`[data-part="${k}"]`)?.checked);
  }

  // ---------------------------------------------------------------- 🔎 the characters and places of the chosen parts
  async function checkCast() {
    const run = ++checkRun, box = $("#stCast"), s = story;
    if (!s || !api()) return;
    const picked = parts();
    if (!picked.length) { box.innerHTML = `<p class="muted">Tick at least one part.</p>`; $("#stPlaces").textContent = ""; drafts = []; drawScenes(); return; }
    // (what was chosen and described before "Check again" stays - read before the table is cleared; it used to be
    // read after, when the table was already empty, so every choice was lost)
    if (page.querySelector("#stCast [data-cast]")) kept = castChoices();
    box.innerHTML = `<p class="muted">Reading every sentence of ${picked.length > 1 ? picked.length + " parts" : "the story"}…</p>`;
    const people = new Map(), places = new Set(), things = new Set();
    let scenes = 0, lines = 0;
    const read = [];
    try {
      for (const k of picked) {
        const d = await api().inspect(s.parts[k]);
        if (run !== checkRun) return;
        read.push({ k, d });
        scenes += d.scenes.length;
        lines += d.scenes.reduce((a, sc) => a + sc.lines.length, 0);
        for (const f of d.found) {
          const key = api().norm(f.name), have = people.get(key);
          if (have) have.scenes += (f.scenes || []).length;
          else people.set(key, { name: f.name, kind: f.kind, source: f.source, base: f.base, scenes: (f.scenes || []).length, note: f.note || "" });
        }
        (d.places || []).forEach((p) => places.add(p));
        (d.objects || []).forEach((p) => things.add(p));
      }
    } catch (e) { box.innerHTML = `<p class="error">⚠ ${esc(e.message)}</p>`; return; }
    drafts = read;
    const keep = kept;
    found = [...people.values()].sort((a, b) => b.scenes - a.scenes);
    if (s.own) ownChoices(s.own, keep);        // ✍ the pictures and characters written in your own story
    const { options, characters } = api().info();
    const label = (arr, id) => (arr || []).find((x) => x.id === id)?.label || id;
    const bodies = [...(options?.peopleBases || []), ...(options?.animalBases || []), ...(options?.birdBases || [])];
    const voices = (options?.voices || []).filter((v) => v.id !== "auto");
    const icon = { person: "🧑", animal: "🐄", bird: "🐦" };
    box.innerHTML = found.length ? `<div class="strow sthd"><span>Character</span><span>Played by</span><span>Body</span><span>Voice</span><span>Describe the look</span></div>` + found.map((f) => {
      const key = api().norm(f.name), was = keep[key] || {};
      const mine = f.source !== "new";
      return `<div class="strow" data-cast="${esc(key)}" data-name="${esc(f.name)}">
        <span><b>${icon[f.kind] || "🧑"} ${esc(f.name)}</b>
          <span class="dtag ${mine ? "ok" : "new"}">${f.source === "library" ? "in the library" : f.source === "yours" ? "your character" : "new – designed by the studio"}</span>
          <span class="muted small-text">in ${f.scenes} scene(s)</span></span>
        <select data-c="playedBy" title="One of your characters plays this part – with its own picture, clothes and voice">
          <option value="">✨ Auto${mine ? " (the library's " + esc(f.name) + ")" : ""}</option>
          ${(characters || []).map((c) => `<option value="${esc(c.name)}" ${was.playedBy === c.name ? "selected" : ""}>${esc(c.name)}</option>`).join("")}</select>
        <select data-c="base" ${mine ? "disabled" : ""} title="The kind of body the studio designs for a new character">
          <option value="">✨ Auto (${esc(label(bodies, f.base))})</option>
          ${mine ? "" : bodies.map((b) => `<option value="${esc(b.id)}" ${was.base === b.id ? "selected" : ""}>${esc(b.label)}</option>`).join("")}</select>
        <select data-c="voice" title="The voice that speaks every line of this character">
          <option value="">✨ Auto (fits the character)</option>
          ${(api()?.voices ? api().voices(was.voice) : voices).map((v) => `<option value="${esc(v.id)}" ${was.voice === v.id ? "selected" : ""}>${esc(v.label)}</option>`).join("")}</select>
        <span class="stwords">${f.kind && f.kind !== "person" ? `<span class="muted small-text">(animals and birds are drawn as they are)</span>` : `<input type="text" data-c="words" maxlength="300" value="${esc(was.words || "")}"
            placeholder="optional – e.g. old man, white beard, torn dhoti, stick" aria-label="Describe how ${esc(f.name)} looks"
            title="Describe this character in your own words: age, hair, beard, clothes and their colours, things worn or carried. Used in every scene of the video. Leave empty and the studio decides (✨ Auto).">
          <span class="stknown muted small-text" aria-live="polite"></span>`}</span>
      </div>`;
    }).join("")
      : `<p class="muted">The story names no person or animal the studio knows – the narrator tells it, and the studio draws the places and things of every sentence.</p>`;
    const { options: o2 } = api().info();
    const nice = (arr, ids) => [...ids].map((id) => esc(label(arr, id))).join(", ");
    $("#stPlaces").innerHTML = `<b>${scenes}</b> scene(s), <b>${lines}</b> lines read.` +
      (places.size ? ` <b>🏞 Places:</b> ${nice(o2?.backgrounds, places)}.` : "") +
      (things.size ? ` <b>🪔 Objects:</b> ${nice(o2?.props, things)}.` : "") +
      ` <span class="muted">All chosen from the words (✨ Auto) – describe a scene's picture below, or press “🎞 Look at the scene cards first” to change a place or an object by hand.</span>`;
    page.querySelectorAll('#stCast [data-c="words"]').forEach(understood);
    drawScenes();
  }
  $("#stCheck").addEventListener("click", checkCast);

  /** under a character's description: what the studio understood of it */
  function understood(input) {
    const note = input.parentElement?.querySelector(".stknown");
    if (!note || !api()) return;
    const text = input.value.trim();
    if (!text) { note.textContent = ""; return; }
    const d = api().describe(text);
    note.textContent = d.understood.length ? "✓ understood: " + d.understood.join(", ")
      : "nothing understood yet – try words like “old man, white beard, red saree, turban, stick”";
  }

  // ---------------------------------------------------------------- 🖼 the scenes of the chosen parts, each with its picture
  // Every scene the story reader made, in order: its place, time and people, a box to describe what its picture
  // should show (background, people, things), and under it every line as it will be spoken - each with its own box.
  // An empty box = the studio decides from the words. What is written is used exactly like the same boxes on the
  // scene cards of "Make a video" ("What should the picture show" and "🖼 Picture for this line").
  function drawScenes() {
    const box = $("#stScenes");
    if (!box) return;
    if (!drafts.length || !api()) { box.innerHTML = story ? "" : `<p class="muted">Choose a story first.</p>`; picCount(); return; }
    const { options } = api().info();
    const label = (arr, id) => (arr || []).find((x) => x.id === id)?.label || id;
    const bySentence = $("#stSentence").checked;
    const many = drafts.length > 1;
    let n = 0, total = 0;
    drafts.forEach(({ d }) => d.scenes.forEach((sc) => { total += sc.lines.length; }));
    // 🗣 who can speak a line: the narrator, every character of the story, and your own characters
    const norm = api().norm, isNarr = (name) => !name || norm(name) === norm("Narrator");
    const mine = (api().info().characters || []).map((c) => c.name).filter((name) => !found.some((f) => norm(f.name) === norm(name)));
    const whoSelect = (lKey, auto) => {
      const now = speakers[lKey] || "";
      const opt = (name, text) => `<option value="${esc(name)}" ${now === name ? "selected" : ""}>${esc(text)}</option>`;
      const inStory = found.filter((f) => norm(f.name) !== norm(auto)).map((f) => opt(f.name, f.name)).join("");
      const own = mine.filter((name) => norm(name) !== norm(auto)).map((name) => opt(name, name)).join("");
      const gone = now && now !== "Narrator" && !found.some((f) => f.name === now) && !mine.includes(now) ? opt(now, now) : "";
      return `<select class="stwho ${now ? "set" : ""}" data-who="${esc(lKey)}" aria-label="Who speaks this line"
          title="Who says these words. ✨ = as the studio read the story. Choose a character and that character speaks them on screen, with its own voice and a moving mouth; choose the narrator and they are told as a voice only.">
          <option value="">✨ ${isNarr(auto) ? "🎙 Narrator" : esc(auto)}</option>
          ${isNarr(auto) ? "" : opt("Narrator", "🎙 Narrator")}
          ${inStory || gone ? `<optgroup label="Characters of the story">${inStory}${gone}</optgroup>` : ""}
          ${own ? `<optgroup label="Your characters">${own}</optgroup>` : ""}</select>`;
    };
    const optList = (list, now) => list.map((x) => `<option value="${esc(x.id)}" ${now === x.id ? "selected" : ""}>${esc(x.label)}</option>`).join("");
    box.innerHTML = drafts.map(({ k, d }) => (many ? `<div class="stpartname">Part ${k + 1}</div>` : "") + d.scenes.map((sc) => {
      n++;
      const sKey = api().picKey("S", sc.lines.map((l) => l.text).join(" "));
      const who = sc.cast.map((c) => c.name).join(", ");
      const things = (sc.props || []).map((p) => label(options?.props, p.name)).join(", ");
      const rows = sc.lines.flatMap((l) => (bySentence ? api().sentences(l.text) : [l.text]).map((text) => {
        const lKey = api().picKey("L", text);
        return `<div class="stline">${whoSelect(lKey, l.speaker || "Narrator")}<span class="stsay">${esc(text)}</span>
          <input type="text" class="stact-in" data-act="${esc(lKey)}" maxlength="300" value="${esc(acts[lKey] || "")}" aria-label="Who does what to whom in this dialogue"
            placeholder="🤼 who does what to whom: “Ramu pushes Gopal; Gopal falls” · “Mina pulls the cart”" title="What one does to another - or to a thing - during these words: fighting, pushing, pulling, giving … Write it with the names of the scene's people (English, Bengali or Hindi)." />
          <input type="text" class="stpeople-in" data-people="${esc(lKey)}" maxlength="160" value="${esc(people[lKey] || "")}" aria-label="More people in this dialogue"
            placeholder="👥 more people in this dialogue – “Gopal, Mina”  or with what each does: “Gopal: carries a sack, white dhoti; Mina: sits by the door”"
            title="People who are in the picture for these words besides the scene's own people. Names divided by commas - or, to say what each one does and wears, write Name: what they do, divided by ; . Names of your characters, or new names (a new name gets a stand-in body)." />
          <select class="stplace ${places[lKey] ? "set" : ""}" data-place="${esc(lKey)}" aria-label="Place for this line"
            title="Where these words happen, when it is somewhere else than the scene. From this line on the picture shows that place.">${optList(api().linePlaces(), places[lKey] || "")}</select>
          <input type="text" class="stplacetext" data-placetext="${esc(lKey)}" maxlength="300" value="${esc(placeNotes[lKey] || "")}" aria-label="The place of this line in your own words"
            placeholder="✍ or write the place: an old temple by the river at dusk" title="Describe the place of these words - the studio chooses and draws the place from them." />
          <select class="stsnd ${sounds[lKey] ? "set" : ""}" data-snd="${esc(lKey)}" aria-label="Sound for this line"
            title="A sound for these words only: footsteps while somebody walks, the breath of a sleeper, a laugh, a jump … 'during' sounds play all through the line, 'after' sounds once when it has been spoken.">${optList(api().lineSounds(), sounds[lKey] || "")}</select>
          <input type="text" class="stsfx" data-sfx="${esc(lKey)}" maxlength="600" value="${esc(soundNotes[lKey] || "")}" aria-label="Sounds of this line in your own words"
            placeholder="✍ or write: walking from “word” to “word”; rest laughing"
            title="Which sound belongs to which part of these words. One direction per part, divided by ; – name the sound (walking, laughing, jump, sleeping …) and the words it runs between, best in quotes. Example: walking from “আমি” to “যাই”; rest laughing" />
          <input type="text" data-pic="${esc(lKey)}" maxlength="600" value="${esc(pictures[lKey] || "")}"
            placeholder="🖼 picture for this line (optional)" aria-label="Picture for this line"
            title="Describe the picture for these words only – in plain words, or like a prompt: “close shot, the girl looks at a big dark well, a cat beside her”. From this line on the picture is the one described here.&#10;&#10;🎬 Several steps inside this one line: divide them with >> – “in the field, Raju walks >> at home, Raju comes in >> in the room at night, Raju sleeps on the bed”. The line is cut into that many pieces and each piece gets its own place, people and movement."></div>`;
      })).join("");
      return `<div class="stscene" data-people="${esc(who)}">
        <div class="stscenehd"><b>Scene ${n}</b> <span class="dtag ok">🏞 ${esc(label(options?.backgrounds, sc.bg))}</span>
          <span class="dtag ok">🕐 ${esc(label(options?.times, sc.time))}</span>
          <span class="muted small-text stpeople"></span>
          ${things ? `<span class="muted small-text">🪔 ${esc(things)}</span>` : ""}
          <label class="stscore" title="The background music under this scene. Auto = the choice in 🎵 Music and sounds above.">🎼 Music
            <select class="${scores[sKey] ? "set" : ""}" data-score="${esc(sKey)}">${optList(api().sceneScores(), scores[sKey] || "")}</select></label></div>
        <input type="text" class="stopen" data-open="${esc(sKey)}" maxlength="600" value="${esc(openings[sKey] || "")}" aria-label="How scene ${n} opens"
          placeholder="🎬 How this scene opens, before anybody speaks (optional): “early morning, mist over the river, a boat at the ghat” – shown first, then the dialogues"
          title="Describe the picture the scene starts with. It is shown for about three seconds with nobody speaking; then the first dialogue begins." />
        <textarea rows="2" data-pic="${esc(sKey)}" maxlength="900" aria-label="What the picture of scene ${n} should show"
          placeholder="🖼 What should this scene's picture show? (optional) – the background, the people and how they look, the things: e.g. “a dark village yard at night, a mud hut with a lit window on the left, an old stone well, a small girl in a pink frock, a striped cat”"
          title="Your own description of this scene. It is not read aloud. The place, the time of day, the people and the objects are taken from it before the story's own words. Leave it empty and the studio decides (✨ Auto).">${esc(pictures[sKey] || "")}</textarea>
        <details class="stlines" ${total <= 60 ? "open" : ""}><summary>${sc.lines.length ? "The lines of this scene – choose who speaks each one (narrator or a character) and give it its own picture" : "No lines"}</summary>${rows}</details>
      </div>`;
    }).join("")).join("");
    box.querySelectorAll(".stscene").forEach(scenePeople);
    picCount();
  }
  /** 👥 the people of a scene: the ones the studio found, and whoever you let speak a line there */
  function scenePeople(el) {
    const out = el.querySelector(".stpeople");
    if (!out || !api()) return;
    const names = (el.dataset.people || "").split(", ").filter(Boolean);
    for (const s of el.querySelectorAll("[data-who]"))
      if (s.value && s.value !== "Narrator" && !names.some((x) => api().norm(x) === api().norm(s.value))) names.push(s.value);
    out.textContent = "👥 " + (names.join(", ") || "narrator only");
  }
  function picCount() {
    const el = $("#stPicCount");
    if (!el) return;
    const shown = new Set([...page.querySelectorAll("#stScenes [data-pic]")].map((x) => x.dataset.pic));
    const n = Object.keys(pictures).filter((key) => shown.has(key)).length;
    const lines = new Set([...page.querySelectorAll("#stScenes [data-who]")].map((x) => x.dataset.who));
    const m = Object.keys(speakers).filter((key) => lines.has(key)).length;
    el.textContent = [n ? `${n} picture(s) described – used as written.` : "", m ? `${m} line(s) given to the speaker you chose.` : ""].filter(Boolean).join(" ");
  }

  /** your choices in the character table: {name (normalised): {name, playedBy, base, voice, words}} - only what was changed */
  function castChoices() {
    const out = {};
    for (const row of page.querySelectorAll("#stCast [data-cast]")) {
      const pick = (k) => row.querySelector(`[data-c="${k}"]`)?.value || "";
      const c = { name: row.dataset.name, playedBy: pick("playedBy"), base: pick("base"), voice: pick("voice"), words: pick("words").trim() };
      if (c.playedBy || c.base || c.voice || c.words) out[row.dataset.cast] = c;
    }
    return out;
  }
  /** everything chosen on this page for the story: who plays whom, the described characters and pictures, the cutting */
  function choices() {
    const cast = castChoices(), looks = {};
    for (const c of Object.values(cast)) {
      if (!c.words || !api()) continue;
      const d = api().describe(c.words);
      // (a body chosen in the list wins over one named in the words; the look goes to whoever plays the part)
      if (!c.base && !c.playedBy && d.base) c.base = d.base;
      if (Object.keys(d.look).length) looks[c.playedBy || c.name] = d.look;
    }
    return { cast, looks, pictures: { ...pictures }, speakers: { ...speakers }, sounds: { ...sounds }, scores: { ...scores }, soundNotes: { ...soundNotes }, places: { ...places }, placeNotes: { ...placeNotes }, people: { ...people }, openings: { ...openings }, acts: { ...acts }, perSentence: $("#stSentence").checked, tight: $("#stTight").checked };
  }

  // ---------------------------------------------------------------- 🎞 look at one part on the scene cards first
  $("#libCards").addEventListener("click", async () => {
    if (!story || busy || !api()) return;
    const picked = parts(), k = picked[0] ?? 0, n = story.parts.length;
    if (api().hasStory() && !confirm("Put this story on the scene cards instead of the scenes there now? (↶ Undo brings them back.)")) return;
    fail("");
    msg.textContent = "Putting the story on the scene cards…";
    try {
      await api().show(story.parts[k], n > 1 ? `${story.title} – part ${k + 1}` : story.title, (story.partPics || [])[k], story.source, choices());
      msg.textContent = "";
      document.querySelector('.tab[data-tab="studio"]')?.click();
      document.getElementById("board")?.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (e) { msg.textContent = ""; fail(e.message); }
  });

  // ---------------------------------------------------------------- ✅ confirm: every chosen part becomes a video
  /** a part the server finds too long (many short lines, many scenes) is cut in two and tried again */
  function halve(text) {
    let bits = text.split("\n\n").filter((x) => x.trim());
    let glue = "\n\n";
    if (bits.length < 2) { bits = text.split(/(?<=[।॥.!?]["”’»]?)\s+/).filter((x) => x.trim()); glue = " "; }
    if (bits.length < 2) return null;
    const total = bits.reduce((a, b) => a + b.length, 0);
    let at = 0, sum = 0;
    while (at < bits.length - 1 && sum + bits[at].length <= total / 2) sum += bits[at++].length;
    at = Math.max(1, at);
    return [bits.slice(0, at).join(glue), bits.slice(at).join(glue)];
  }

  $("#libStop").addEventListener("click", () => { stop = true; msg.textContent = "Stopping – the parts already started keep going…"; });

  $("#libGo").addEventListener("click", async () => {
    if (!story || busy || !api()) return;
    const s = story, picked = parts(), opts = choices();
    if (!picked.length) return;
    if (!api().styles().some((x) => x.on)) { fail("Choose a type of cartoon first (Look and finish)."); return; }
    let made = 0, many = s.parts.length > 1;
    busy = true;
    stop = false;
    fail("");
    drawParts(false);
    $("#libCards").disabled = true;
    $("#libStop").classList.toggle("hidden", picked.length < 2);

    async function make(text, depth, pics, name) {
      if (stop) return;
      try {
        const d = await api().script(text, pics, opts);
        if (stop) return;
        await api().create(d.script, name(), d.standIns, s.source, opts);
        made++;
        msg.textContent = `▶ ${made} video(s) started${made < picked.length ? " – starting the next part…" : "."}`;
      } catch (e) {
        const halves = depth < 4 && /too long|too many scenes/i.test(e.message) ? halve(text) : null;
        if (!halves) throw e;
        let half = 0;
        for (const h of halves) await make(h, depth + 1, pics, () => `${name()} (${++half})`);
      }
    }

    try {
      msg.textContent = picked.length > 1 ? `Starting part ${picked[0] + 1}…` : "Starting the video…";
      for (const k of picked) await make(s.parts[k], 0, (s.partPics || [])[k], () => (many ? `${s.title} – part ${k + 1}` : s.title));
      msg.textContent = stop
        ? `Stopped. ${made} video(s) of “${s.title}” were started; the rest was not.`
        : made > 1
          ? `✅ “${s.title}” is being animated: ${made} videos, made one after the other. They are under “Your videos” on the Make-a-video page – you can close this page, the studio keeps working.`
          : `✅ “${s.title}” is being animated. It is under “Your videos” on the Make-a-video page.`;
      if (made && !stop) {
        document.querySelector('.tab[data-tab="studio"]')?.click();
        await api().showJobs();
      }
    } catch (e) {
      msg.textContent = made ? `${made} video(s) were started; the next part could not be started.` : "";
      fail(e.message);
    } finally {
      busy = false;
      drawParts(false);
      $("#libCards").disabled = false;
      $("#libStop").classList.add("hidden");
    }
  });

  // ---------------------------------------------------------------- 📚 Story sites (⚙ Settings): add / change / remove
  // The list itself lives in the Settings dialog (js/settings.js builds the boxes). Every address is checked by the
  // server before anything is added or changed; a refusal shows the reason and leaves the list as it was.
  const siteMsg = (t, kind) => {
    const m = $("#settingsSiteMsg");
    if (!m) return;
    m.textContent = t;
    m.className = "sitemsg " + (kind || "");
  };
  const nice = (url) => { try { return decodeURI(url); } catch { return url; } };

  function drawSites() {
    const box = $("#settingsSites");
    if (box) box.innerHTML = lib.sources.length ? lib.sources.map((s) => `<div class="siterow" data-site="${esc(s.url)}">
        <div class="sitehead"><span><b>${esc(s.book)}</b> <span class="muted">· ${s.stories.length} ${s.stories.length === 1 ? "story" : "stories / chapters"}</span>
          <span class="lic ${esc(s.licence.level)}">${LEVEL[s.licence.level] || ""}</span></span>
          <span class="sitebtns"><button type="button" class="ghost small" data-site-edit title="Change the address of this site – the new address is checked before the old one is replaced">✏ Change</button>
          <button type="button" class="ghost small" data-site-again="${esc(s.url)}" title="Read the site again: new stories, and the copyright checked again">↻ Check again</button>
          <button type="button" class="ghost small danger" data-site-del="${esc(s.url)}" title="Take this site off the list (videos already made stay)">✕ Remove</button></span></div>
        <div class="siteurl"><a href="${esc(s.url)}" target="_blank" rel="noopener" class="small">${esc(nice(s.url))}</a></div>
        <div class="siteedit hidden"><input type="text" value="${esc(nice(s.url))}" autocomplete="off" spellcheck="false" aria-label="New address">
          <button type="button" class="primary inline" data-site-save>🔎 Check &amp; save</button>
          <button type="button" class="ghost small" data-site-cancel>Cancel</button></div>
        <div class="muted small">${esc(s.licence.text)}</div>
      </div>`).join("")
      : `<p class="muted">No story site yet. Paste an address above, or press one of the suggestions below.</p>`;
    const ideas = $("#settingsSiteIdeas");
    if (ideas) ideas.innerHTML = (lib.suggestions || []).length
      ? `<span class="muted small">Suggestions (each is checked when you press it):</span>` +
        lib.suggestions.map((g) => `<button type="button" class="ghost small" data-site-idea="${esc(g.url)}" title="${esc(g.kind)}">＋ ${esc(g.title)}</button>`).join("")
      : "";
    $("#settingsSitePics").checked = lib.pictures !== false;
    const note = $("#stSiteNote");
    if (note) note.textContent = lib.sources.length ? `${lib.sources.length} site(s) on the list.` : "No site yet – add one here.";
  }

  /** add (replace = "") · check again (replace = the same address) · change the address (replace = the old address) */
  async function addSite(url, replace) {
    if (!url) { siteMsg("Paste the address of the book page first.", "bad"); return false; }
    const again = replace === url;
    siteMsg(again ? "Reading the site again…" : "⏳ Checking the copyright and the licence of this address – a few seconds…");
    try {
      const r = await fetch("api/storylib/sources", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url, replace: replace && !again ? replace : null }) });
      if (r.status === 403) { siteMsg("⚠ Story sites can only be changed on the PC the studio runs on (open http://localhost… there).", "bad"); return false; }
      const d = await r.json().catch(() => ({}));
      if (d.list) { lib = d.list; drawSources(); drawList(); drawSites(); }
      if (!r.ok) {
        siteMsg("⛔ Not added" + (replace && !again ? " – the old address stays" : "") + ". " + (d.error || `Server error ${r.status}`), "bad");
        return false;
      }
      if (!replace) $("#settingsSiteUrl").value = "";
      const count = (a) => `“${a.book}” (${a.stories} ${a.stories === 1 ? "story" : "stories / chapters"})`;
      siteMsg(`✅ ${again ? "Checked again" : replace ? "Changed to" : "Added"}: ${d.added.map(count).join(", ")}. ` +
        (d.added.length === 1 ? d.added[0].licence.text : "The copyright of each one is written on its card below.") +
        ((d.skipped || []).length ? ` Not added: ${d.skipped.join(", ")}.` : "") + " The stories are on the 📚 Stories page now.", "ok");
      return true;
    } catch { siteMsg("⚠ The site could not be checked – is the website running?", "bad"); return false; }
  }

  // 🔎 a book anywhere on a Wikisource, found by words of its name; pressing a result checks its copyright and adds it
  async function findBooks() {
    const q = $("#settingsSiteFind").value.trim(), site = $("#settingsSiteLang").value;
    if (!q) { siteMsg("Type a word of the book's name first.", "bad"); return; }
    siteMsg("Searching the site…");
    try {
      const r = await fetch(`api/storylib/search?site=${encodeURIComponent(site)}&q=${encodeURIComponent(q)}`);
      const d = await r.json().catch(() => ({}));
      if (!r.ok) { siteMsg("⚠ " + (d.error || `Server error ${r.status}`), "bad"); return; }
      $("#settingsSiteFound").innerHTML = (d.books || []).length
        ? `<span class="muted small">Found – press one to check its copyright and add it:</span>` +
          d.books.map((b) => `<button type="button" class="ghost small" data-site-idea="${esc(b.url)}">＋ ${esc(b.title)}</button>`).join("")
        : "";
      siteMsg((d.books || []).length ? `${d.books.length} book(s) found for “${q}”.` : `Nothing found for “${q}” on this site – try another word or the other spelling.`);
    } catch { siteMsg("⚠ The site could not be searched – is the website running?", "bad"); }
  }

  /** the story that is open belongs to a site that is gone or changed: back to "choose a story" */
  function closeStory() {
    story = null;
    chosen = "";
    $("#libRead").classList.add("hidden");
    $("#stEmpty").classList.remove("hidden");
    drawList();
  }

  document.addEventListener("click", async (e) => {
    const t = e.target.closest?.("#settingsSiteAdd, #settingsSiteFindGo, [data-site-idea], [data-site-again], [data-site-del], [data-site-edit], [data-site-save], [data-site-cancel]");
    if (!t) return;
    const row = t.closest(".siterow");
    if (t.id === "settingsSiteAdd") return addSite($("#settingsSiteUrl").value.trim(), "");
    if (t.id === "settingsSiteFindGo") return findBooks();
    if (t.dataset.siteIdea) return addSite(t.dataset.siteIdea, "");
    if (t.dataset.siteAgain) return addSite(t.dataset.siteAgain, t.dataset.siteAgain);
    if (t.dataset.siteEdit !== undefined || t.dataset.siteCancel !== undefined) {
      const edit = row.querySelector(".siteedit"), open = t.dataset.siteEdit !== undefined && edit.classList.contains("hidden");
      edit.classList.toggle("hidden", !open);
      row.querySelector(".siteurl").classList.toggle("hidden", open);
      if (open) { const i = edit.querySelector("input"); i.value = nice(row.dataset.site); i.focus(); i.select(); }
      return;
    }
    if (t.dataset.siteSave !== undefined) {
      const typed = row.querySelector(".siteedit input").value.trim(), old = row.dataset.site;
      if (!typed) { siteMsg("Type the new address first – or press ✕ Remove to take the site off the list.", "bad"); return; }
      t.disabled = true;
      const done = await addSite(typed, old);
      t.disabled = false;
      if (done) closeStory();
      return;
    }
    if (!confirm("Take this story site off the list? Its stories leave the 📚 Stories page. Videos already made stay.")) return;
    try {
      const r = await fetch("api/storylib/sources?url=" + encodeURIComponent(t.dataset.siteDel), { method: "DELETE" });
      if (r.status === 403) { siteMsg("⚠ Story sites can only be changed on the PC the studio runs on.", "bad"); return; }
      if (!r.ok) throw new Error();
      lib = await r.json();
      closeStory();
      drawSources();
      drawSites();
      siteMsg("Removed. Its stories are no longer on the 📚 Stories page.", "ok");
    } catch { siteMsg("⚠ The site could not be removed – is the website running?", "bad"); }
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Enter") return;
    if (e.target.id === "settingsSiteUrl") { e.preventDefault(); addSite(e.target.value.trim(), ""); }
    else if (e.target.id === "settingsSiteFind") { e.preventDefault(); findBooks(); }
    else if (e.target.closest?.(".siteedit")) { e.preventDefault(); e.target.closest(".siteedit").querySelector("[data-site-save]").click(); }
  });
  // "⚙ Story sites" on the Stories page opens the Settings at that part; opening the Settings shows the list as it is
  document.getElementById("stManage")?.addEventListener("click", () => {
    document.getElementById("sbSettings")?.click();
    setTimeout(() => document.getElementById("settingsSitesHead")?.scrollIntoView({ block: "start" }), 200);
  });
  document.getElementById("sbSettings")?.addEventListener("click", load);
  // 🖼 the story's own pictures as reference pictures: on / off (kept on the server)
  $("#settingsSitePics").addEventListener("change", async (e) => {
    try {
      const r = await fetch("api/storylib/settings", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ pictures: e.target.checked }) });
      if (!r.ok) throw new Error();
      lib = await r.json();
      if (chosen && !busy) open(chosen);      // the story that is open is read again with / without its pictures
    } catch { e.target.checked = !e.target.checked; fail("The picture switch can only be changed on the PC the studio runs on."); }
  });
})();
