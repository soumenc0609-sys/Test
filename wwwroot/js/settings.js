// ⚙ Settings: API keys typed into the page (server: Services/StudioSettings.cs → App_Data/apikeys.json) and the list of
// 📄 log files (one per video, App_Data/logs/generation). The page never gets a saved key back - only "set" and
// its last 4 letters; a key box left empty keeps what is saved. Works only on this PC (not from a phone).
(() => {
  const btn = document.getElementById("sbSettings");
  if (!btn) return;
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  const dlg = document.createElement("dialog");
  dlg.id = "settingsDialog";
  dlg.className = "chardialog settingsdialog";
  dlg.innerHTML = `<form method="dialog" id="settingsForm">
      <div class="settingstop"><h3>⚙ Settings</h3>
        <button type="button" class="ghost small" data-settings-close title="Close the settings">✕ Close</button></div>
      <h4>🔑 API keys</h4>
      <p class="muted">Paste a key and press Save – it works at once, no restart. Keys are kept on this PC only
        (App_Data/apikeys.json) and are never shown again in full. Leave a box empty to keep what is saved.</p>
      <div id="settingsKeys"></div>
      <p id="settingsMsg" class="muted" role="status"></p>
      <div class="actions">
        <button type="button" class="primary" id="settingsSave">💾 Save keys</button>
      </div>
      <h4 id="settingsSitesHead">📚 Story sites (the story collection)</h4>
      <p class="muted">The addresses the stories of the <b>📚 Stories</b> page come from. You can <b>add</b> an address, <b>✏ change</b> it or
        <b>✕ remove</b> it at any time. Every address is <b>checked first</b> – the licence notice on the page, the year the author died,
        the year it was printed. Only when it is free are its stories added; if not, you get the reason and nothing is added or changed.
        Accepted: a book on <b>Wikisource</b> (Bengali, Hindi, English …), the <b>Pratham Books</b> stories (github.com/global-asp/pb-source),
        a <b>Project Gutenberg</b> book on github.com/GutenbergSource.</p>
      <div class="keyline"><input id="settingsSiteUrl" type="text" autocomplete="off" spellcheck="false" placeholder="Paste an address: https://en.wikisource.org/wiki/…  or  https://github.com/…">
        <button type="button" class="primary" id="settingsSiteAdd">🔎 Check the copyright &amp; add</button></div>
      <div class="keyline"><select id="settingsSiteLang" title="Which Wikisource to search" style="max-width:150px">
          <option value="bn">Bengali Wikisource</option><option value="hi">Hindi Wikisource</option><option value="en">English Wikisource</option></select>
        <input id="settingsSiteFind" type="text" autocomplete="off" placeholder="or find a book by its name: ভূত, fairy tales, कहानी …">
        <button type="button" class="ghost" id="settingsSiteFindGo">🔎 Find a book</button></div>
      <div id="settingsSiteFound" class="siteideas"></div>
      <p id="settingsSiteMsg" class="sitemsg" role="status"></p>
      <div id="settingsSites" class="sitelist"></div>
      <div id="settingsSiteIdeas" class="siteideas"></div>
      <h4>🤖 AI (optional – the studio works without it)</h4>
      <p class="muted">Standard: <b>No AI</b> – the studio reads your story and pictures by its own rules. If you have a
        subscription, choose its AI here and save its key above. Take the key away or choose “No AI” and the studio is
        back to its own rules at once; put a key in again any time.</p>
      <label class="check" title="On: no AI model is ever asked anything - story, pictures, characters and assets are all made by the studio's own code. A saved key changes nothing while this is on. It is checked on the server for every video."><input type="checkbox" id="settingsNonAi" checked>
        <b>🚫 No AI at all (non-AI production mode)</b> – every video is made by the studio's own code only</label>
      <div class="keyline"><label for="settingsAiProvider"><b>Which AI&nbsp;</b></label>
        <select id="settingsAiProvider">
          <option value="off">No AI (standard)</option>
          <option value="claude">Claude (Anthropic)</option>
          <option value="google">Google AI Studio (Gemini)</option></select></div>
      <label class="lookupswitch"><input type="checkbox" id="settingsAiStory"> Let the AI read my <b>story text</b> – for each
        scene it works out the place, the time, who is there, what they do and every thing the words name</label>
      <label class="lookupswitch"><input type="checkbox" id="settingsAi"> Let the AI read the <b>pictures</b> I attach to dialogue
        lines – every person, animal and thing in them</label>
      <label class="lookupswitch"><input type="checkbox" id="settingsAiAssets"> Let the AI design the <b>assets I create</b> from
        words (Asset library → 🎨 Create an asset) – an object as shapes the studio paints, a person or animal from the studio's own
        character parts</label>
      <p class="muted"><b>Saving an AI key above switches all of this on by itself</b> – nothing else to do. Untick what you do not
        want; take the key away and the studio works from its own code only.</p>
      <p class="muted">The AI only reads and designs. The studio still draws every picture and animates it itself, with lip-sync. Sent
        to the AI: the lines of your story, the attached picture, or the description of the asset you create – never your name or
        your keys. The AI company may charge for use.</p>
      <div class="keyline"><label for="settingsAiClaudeModel" class="muted small">Claude model&nbsp;</label>
        <input id="settingsAiClaudeModel" type="text" autocomplete="off" spellcheck="false" style="max-width:200px">
        <label for="settingsAiModel" class="muted small">&nbsp;Google model&nbsp;</label>
        <input id="settingsAiModel" type="text" autocomplete="off" spellcheck="false" style="max-width:200px"></div>
      <p id="settingsAiState" class="muted small" role="status"></p>
      <h4>🎞 The type of cartoon I choose</h4>
      <label class="lookupswitch"><input type="checkbox" id="settingsFollow"> Draw like the sample video of the type I choose</label>
      <p class="muted">When the card you choose under “Type of cartoon” carries <b>your own sample video</b>, the video is drawn by the
        2D engine in the look of that sample – a dark night-story sample gives the Bengali 2D story look, a bright one the bright
        folk-tale look – also when the card is a 3D type such as “Realistic people”. Only the 2D engine can follow a sample video;
        the 3D types build their own 3D people whatever the sample shows. Switch this off to get the 3D type itself.</p>
      <h4>✏ The picture in time with the words</h4>
      <div class="row"><label for="settingsRefs">How each scene is drawn&nbsp;</label>
        <select id="settingsRefs">
          <option value="photo">🌐 Look at pictures from the internet, then draw the place ourselves – the same drawing style as the characters (usual)</option>
          <option value="draw">✏ The studio's own 2D drawing, without looking anything up on the internet</option>
          <option value="off">One unchanged drawing for each scene</option>
        </select></div>
      <p class="muted"><b>🌐 Pictures from the internet:</b> for each place or big thing a line names the studio searches Wikimedia
        Commons and Openverse (Indian subjects only, free pictures only), redraws the best one and shows it behind the characters
        from the moment the voice says the word. Who made the pictures is saved as <i>video id</i>.credits.txt next to the video.
        A scene for which no picture fits is drawn by the studio.<br>
        <b>✏ The studio's own 2D drawing:</b> every scene is drawn by the studio. What a line names – a canal, a ghat, a banyan
        tree, the river bank – comes into the drawing at the moment the voice says the word. Nothing is taken from the internet.<br>
        Both work in the <b>2D cartoon types</b> only (not in “Realistic” and the other 3D types). No AI is used.
        <span id="settingsRefsKept"></span></p>
      <h4>🌐 Words the studio does not know</h4>
      <label class="lookupswitch"><input type="checkbox" id="settingsLookup"> Look up unknown character / place words on the
        internet (Wikidata and Wikipedia) before drawing</label>
      <p class="muted">When a story has a speaker or a place the studio's word lists do not know (“Sultan”, “fort”), that one
        word is looked up and its short description decides what is drawn (a king, a palace …). Only the single word is
        sent, never your story. No AI is used. Without internet the studio decides by its own lists, as before.</p>
      <div id="settingsLookupWords" class="muted small"></div>
      <h4>📖 My words (Bengali / Hindi)</h4>
      <p class="muted">Add a word the studio does not understand – in Bengali or Hindi letters, or typed in English letters – and
        say what it <b>means in English</b> (for example <i>banyan tree</i>, <i>old boatman</i>, <i>village market</i>, <i>evening</i>).
        Wherever the word stands in a dialogue line or a picture box, the studio then knows what to draw. <b>Say it as</b> is
        optional: the spelling the voice should read when it says the word wrongly. <b>🌐</b> asks the internet (Wikidata) what the
        word is and fills in the meaning – only that one word is sent.</p>
      <label class="lookupswitch"><input type="checkbox" id="settingsStock"> Also use the built-in Bangla dictionary
        <span id="settingsStockInfo" class="muted"></span></label>
      <p class="muted small">The built-in dictionary is the open English–Bangla word list by Md Zakaria Hossen (MIT licence). The studio
        takes from it only words it can draw – places, things, people, animals, times of day. Your own words below come first.</p>
      <div id="settingsWords" class="wordlist"></div>
      <div class="actions">
        <button type="button" class="ghost" id="settingsWordAdd">＋ Add a word</button>
        <button type="button" class="ghost" id="settingsWordFind" title="Reads the story on the first tab, finds the Hindi words the studio does not understand (real words only – checked against the Hindi word list), looks them up and fills in the ones it can draw">🔎 Find unknown Hindi words in my story</button>
        <button type="button" class="ghost" id="settingsWordMany"title="Paste many Hindi or Bengali words at once; each is looked up in the dictionary on the internet and added below with its English meaning for you to check">🌐 Look up a list of words</button>
        <button type="button" class="primary" id="settingsWordSave">💾 Save my words</button>
      </div>
      <div class="keyline"><input id="settingsWordTry" type="text" placeholder="Try it: type a word or a sentence, e.g. বটগাছের নিচে খাল" style="flex:1">
        <button type="button" class="ghost" id="settingsWordTryGo">What does the studio understand?</button></div>
      <p id="settingsWordMsg" class="muted" role="status"></p>
      <h4 id="settingsCleanHead">🧹 Clean up – free space on this PC</h4>
      <p class="muted">Tick what you want to delete from this PC and press the button. Your characters, imported files, recordings,
        voices and keys are never deleted here, and a video that is being made right now is left alone.</p>
      <div id="settingsClean" class="cleanlist"></div>
      <div class="actions">
        <button type="button" class="ghost danger" id="settingsCleanGo">🗑 Delete the ticked files</button>
        <button type="button" class="ghost hidden" id="settingsCleanBack"></button>
      </div>
      <p id="settingsCleanMsg" class="muted" role="status"></p>
      <h4>📄 Log files of your videos</h4>
      <p class="muted" id="settingsLogInfo"></p>
      <div id="settingsLogs" class="settingslogs"></div>
      <div class="actions settingsend">
        <button type="button" class="primary" data-settings-close>Close</button>
      </div>
    </form>`;
  document.body.appendChild(dlg);
  // ✕ Close at the top (stays in view while you scroll) and Close at the end of the page
  dlg.querySelectorAll("[data-settings-close]").forEach((b) => b.addEventListener("click", () => dlg.close()));
  const box = dlg.querySelector("#settingsKeys"), msg = dlg.querySelector("#settingsMsg");

  function draw(keys) {
    box.innerHTML = keys.map((k) => `<div class="keyrow" data-key="${esc(k.id)}">
        <label for="key-${esc(k.id)}"><b>${esc(k.label)}</b>
          <span class="keystate ${k.set ? "ok" : ""}">${k.set ? `✅ set ${esc(k.shown)} <span class="muted">(${esc(k.from)})</span>` : "– not set"}</span></label>
        <div class="keyline">
          <input id="key-${esc(k.id)}" type="${k.secret ? "password" : "text"}" autocomplete="off" spellcheck="false"
            placeholder="${k.set ? "type a new one to replace it" : "paste the key here"}">
          ${k.set && k.from === "saved on this page" ? `<label class="keyforget"><input type="checkbox" data-forget="${esc(k.id)}"> remove</label>` : ""}
        </div>
        <div class="muted small">Used by: ${esc(k.used)}. Where to get it: ${esc(k.help)}</div>
      </div>`).join("");
    document.dispatchEvent(new CustomEvent("keys:changed", { detail: {
      google: !!keys.find((k) => k.id === "GoogleTtsApiKey")?.set, azure: !!keys.find((k) => k.id === "AzureSpeechKey")?.set,
      huggingFace: !!keys.find((k) => k.id === "HuggingFaceToken")?.set } }));
  }

  async function load() {
    msg.textContent = "";
    try {
      const r = await fetch("api/settings/keys");
      if (r.status === 403) { box.innerHTML = `<p class="error">API keys can only be seen and changed on the PC the studio runs on (open http://localhost… there).</p>`; return; }
      draw(await r.json());
    } catch { box.innerHTML = `<p class="error">The settings could not be read – is the website running?</p>`; }
    try {
      const lk = await (await fetch("api/settings/lookup")).json();
      dlg.querySelector("#settingsLookup").checked = !!lk.on;
      dlg.querySelector("#settingsLookupWords").innerHTML = (lk.words || []).length
        ? "Looked up so far: " + lk.words.map((w) => `<b>${esc(w.word)}</b> → ${esc(w.role || w.place)} <span title="${esc(w.description)}">(${esc(w.source)})</span>`).join(" · ")
        : "No word has been looked up yet.";
    } catch { /* the switch stays as it is */ }
    try {
      const rf = await (await fetch("api/settings/references")).json();
      dlg.querySelector("#settingsRefs").value = rf.mode || "photo";
      dlg.querySelector("#settingsFollow").checked = rf.followSample !== false;
      dlg.querySelector("#settingsRefsKept").textContent = rf.kept ? `${rf.kept} picture(s) kept so far (App_Data/references).` : "";
    } catch { /* the switch stays as it is */ }
    await loadAi();
    await loadWords();
    await loadClean();
    try {
      const d = await (await fetch("api/genlog")).json();
      dlg.querySelector("#settingsLogInfo").textContent = `Every video writes one text file: what you asked, what the computer understood of each scene, where they differ, and every step. Folder on this PC: ${d.folder || "–"}`;
      dlg.querySelector("#settingsLogs").innerHTML = (d.logs || []).length
        ? d.logs.slice(0, 30).map((l) => `<a class="ghost small" href="api/genlog/${encodeURIComponent(l.id)}" download>📄 ${esc(l.id)} <span class="muted">(${l.kb} KB)</span></a>`).join(" ")
        : `<span class="muted">No log files yet – the next video you make writes the first one.</span>`;
    } catch { /* the list is only a convenience */ }
  }

  dlg.querySelector("#settingsSave").addEventListener("click", async () => {
    const body = {};
    for (const row of box.querySelectorAll(".keyrow")) {
      const id = row.dataset.key, v = row.querySelector("input:not([type=checkbox])").value.trim();
      if (row.querySelector("[data-forget]")?.checked) body[id] = "";
      else if (v) body[id] = v;
    }
    if (!Object.keys(body).length) { msg.textContent = "Nothing to save – paste a key first."; return; }
    msg.textContent = "Saving…";
    try {
      const r = await fetch("api/settings/keys", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) { msg.textContent = "⚠ " + (d.error || `Server error ${r.status}`); return; }
      draw(d);
      msg.textContent = "✅ Saved. The voice engines that need these keys can be chosen now.";
      document.getElementById("sbRecheck")?.click();   // the status bar's check shows the new state
    } catch { msg.textContent = "⚠ The keys could not be saved – is the website running?"; }
  });

  // 📖 My words: word → what it means in English (+ how it is spoken); saved on the server (App_Data/my-words.json)
  const wordBox = dlg.querySelector("#settingsWords"), wordMsg = dlg.querySelector("#settingsWordMsg");
  const wordRow = (w = {}) => `<div class="wordrow">
      <input data-w="word" type="text" placeholder="word (বটগাছ, खेत, khal …)" value="${esc(w.word || "")}" maxlength="40">
      <input data-w="means" type="text" placeholder="means in English (banyan tree)" value="${esc(w.means || "")}" maxlength="80">
      <input data-w="say" type="text" placeholder="say it as (optional)" value="${esc(w.say || "")}" maxlength="60">
      <button type="button" class="ghost small" data-wlook title="Ask the internet what this word is and fill in the meaning">🌐</button>
      <button type="button" class="ghost small danger" data-wdel title="Remove this word">×</button></div>`;
  const readWords = () => [...wordBox.querySelectorAll(".wordrow")].map((r) => ({
    word: r.querySelector('[data-w="word"]').value.trim(), means: r.querySelector('[data-w="means"]').value.trim(),
    say: r.querySelector('[data-w="say"]').value.trim() })).filter((w) => w.word);
  async function loadWords() {
    try {
      const r = await fetch("api/words");
      if (!r.ok) { wordBox.innerHTML = `<p class="muted">Restart the website to use My words.</p>`; return; }
      const list = await r.json();
      wordBox.innerHTML = list.map(wordRow).join("") || wordRow();
    } catch { /* stays as it is */ }
    try { showStock(await (await fetch("api/words/stock")).json()); } catch { /* stays as it is */ }
  }
  function showStock(s) {
    dlg.querySelector("#settingsStock").checked = !!s.on;
    dlg.querySelector("#settingsStockInfo").textContent = s.words ? `(${s.words} Bangla words the studio can draw)` : "(the dictionary file was not found)";
  }
  dlg.querySelector("#settingsStock").addEventListener("change", async (e) => {
    try {
      showStock(await (await fetch("api/words/stock", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ on: e.target.checked }) })).json());
    } catch { e.target.checked = !e.target.checked; }
  });
  dlg.querySelector("#settingsWordAdd").addEventListener("click", () => {
    wordBox.insertAdjacentHTML("beforeend", wordRow());
    wordBox.lastElementChild.querySelector("input").focus();
  });
  wordBox.addEventListener("click", async (e) => {
    const row = e.target.closest(".wordrow");
    if (!row) return;
    if (e.target.closest("[data-wdel]")) { row.remove(); wordMsg.textContent = "Removed – press “Save my words” to keep the change."; return; }
    if (!e.target.closest("[data-wlook]")) return;
    const word = row.querySelector('[data-w="word"]').value.trim();
    if (!word) { wordMsg.textContent = "Type the word first."; return; }
    wordMsg.textContent = `Asking the internet about “${word}”…`;
    try {
      const d = await (await fetch("api/words/lookup?word=" + encodeURIComponent(word))).json();
      if (!d.found) { wordMsg.textContent = d.error ? "⚠ " + d.error : `Nothing found for “${word}” – type its English meaning yourself.`; return; }
      const box = row.querySelector('[data-w="means"]');
      if (!box.value.trim() || confirm(`The internet says “${word}” is: ${d.label}${d.description ? " (" + d.description + ")" : ""}.\nUse “${d.label}” as the meaning?`)) box.value = d.label;
      wordMsg.textContent = `“${word}” = ${d.label}${d.description ? " – " + d.description : ""}. Check it, then press “Save my words”.`;
    } catch { wordMsg.textContent = "⚠ The internet could not be reached."; }
  });
  dlg.querySelector("#settingsWordMany").addEventListener("click", () => {
    const typed = prompt("Paste or type the Hindi / Bengali words, separated by spaces, commas or new lines (up to 40 at a time):", "");
    lookUpMany([...new Set((typed || "").split(/[\s,،;।]+/).map((w) => w.trim()).filter((w) => w.length >= 2))].slice(0, 40), false);
  });
  // 🔎 the Hindi words of the story on the first tab that are real words but that the studio does not understand:
  // looked up, and the ones it can draw are filled in below
  dlg.querySelector("#settingsWordFind").addEventListener("click", async () => {
    const text = window.avsStoryText ? window.avsStoryText() : "";
    if (!text.trim()) { wordMsg.textContent = "Write your story on the first tab first."; return; }
    wordMsg.textContent = "Reading your story…";
    try {
      const r = await fetch("api/words/unknown", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }) });
      const d = await r.json();
      if (!r.ok) { wordMsg.textContent = "⚠ The story could not be read."; return; }
      if (!d.listed) { wordMsg.textContent = "The Hindi word list is not installed (Data/hindi/hi_IN.dic) – use “Look up a list of words” instead."; return; }
      if (!d.words.length) { wordMsg.textContent = "✅ The studio finds no Hindi word in your story that it does not know (names and small words are not counted)."; return; }
      lookUpMany(d.words, true);
    } catch { wordMsg.textContent = "⚠ Could not read the story – is the website running?"; }
  });
  async function lookUpMany(words, onlyDrawable) {
    if (!words.length) return;
    wordMsg.textContent = `Looking up ${words.length} word(s) on the internet – about ${Math.ceil(words.length * 0.8)} seconds…`;
    try {
      const r = await fetch("api/words/lookup-many", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(words) });
      const list = await r.json();
      if (!r.ok) { wordMsg.textContent = "⚠ The words could not be looked up."; return; }
      const have = new Set(readWords().map((w) => w.word.toLowerCase()));
      let added = 0, known = 0;
      const missing = [], notDrawn = [];
      // an empty first row is not kept
      [...wordBox.querySelectorAll(".wordrow")].filter((x) => !x.querySelector('[data-w="word"]').value.trim()).forEach((x) => x.remove());
      for (const w of list) {
        if (w.known) { known++; continue; }                       // the studio understands it already
        if (have.has(w.word.toLowerCase())) continue;
        if (!w.found) { missing.push(w.word); if (!onlyDrawable) wordBox.insertAdjacentHTML("beforeend", wordRow({ word: w.word })); continue; }
        if (!w.drawable) { notDrawn.push(`${w.word} (${w.means})`); if (onlyDrawable) continue; }
        wordBox.insertAdjacentHTML("beforeend", wordRow({ word: w.word, means: w.means }));
        added++;
      }
      wordMsg.textContent = `${added} word(s) filled in below` + (known ? `, ${known} the studio knows already` : "")
        + (missing.length ? `. Not found – type the meaning yourself: ${missing.join(", ")}` : "")
        + (notDrawn.length ? `. Understood, but the studio has no drawing for: ${notDrawn.join(", ")}` : "")
        + ". Check the meanings, then press “Save my words”.";
    } catch { wordMsg.textContent = "⚠ The internet could not be reached."; }
  }

  dlg.querySelector("#settingsWordSave").addEventListener("click", async () => {
    wordMsg.textContent = "Saving…";
    try {
      const r = await fetch("api/words", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(readWords()) });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) { wordMsg.textContent = "⚠ " + (d.error || `Server error ${r.status}`); return; }
      wordBox.innerHTML = d.map(wordRow).join("") || wordRow();
      wordMsg.textContent = `✅ ${d.length} word(s) saved – they are used from the next video on.`;
    } catch { wordMsg.textContent = "⚠ The words could not be saved – is the website running?"; }
  });
  dlg.querySelector("#settingsWordTryGo").addEventListener("click", async () => {
    const text = dlg.querySelector("#settingsWordTry").value.trim();
    if (!text) return;
    try {
      const d = await (await fetch("api/words/try?text=" + encodeURIComponent(text))).json();
      const got = [d.place ? "place: " + d.place : "", d.time ? "time: " + d.time : "", d.who ? "who: " + d.who : "",
        (d.objects || []).length ? "things: " + d.objects.join(", ") : ""].filter(Boolean);
      wordMsg.textContent = (got.length ? "The studio understands → " + got.join(" · ") : "The studio finds nothing to draw in this – add the word above with its English meaning.")
        + (d.spoken !== text ? ` · spoken as: ${d.spoken}` : "");
    } catch { wordMsg.textContent = "⚠ Could not ask the studio – is the website running?"; }
  });

  // 🧹 Clean up: the kinds of files the studio keeps, with their size; delete the ticked kinds
  const mb = (b) => b >= 1073741824 ? (b / 1073741824).toFixed(1) + " GB" : b >= 1048576 ? (b / 1048576).toFixed(0) + " MB" : b > 0 ? Math.max(1, Math.round(b / 1024)) + " KB" : "empty";
  function showClean(d) {
    dlg.querySelector("#settingsClean").innerHTML = (d.items || []).map((k) => `<label class="cleanrow">
        <input type="checkbox" data-clean="${esc(k.id)}" ${k.files ? "" : "disabled"}>
        <span><b>${esc(k.label)}</b> – <span class="${k.files ? "" : "muted"}">${k.files} file(s), ${mb(k.bytes)}</span>
          <span class="muted small" style="display:block">${esc(k.detail)}</span></span></label>`).join("");
    // (how much the studio keeps in all, and how much the ticked kinds would free)
    const total = (d.items || []).reduce((s, k) => s + (k.bytes || 0), 0);
    const sum = document.createElement("p");
    sum.className = "muted small";
    sum.id = "settingsCleanSum";
    const tell = () => {
      const ticked = [...dlg.querySelectorAll("[data-clean]:checked")].map((x) => (d.items || []).find((k) => k.id === x.dataset.clean)).filter(Boolean);
      sum.textContent = `These files take ${mb(total)} in all (biggest first).` + (ticked.length ? ` Ticked: ${mb(ticked.reduce((s, k) => s + k.bytes, 0))} would be freed.` : " Tick what you want to remove.");
    };
    dlg.querySelector("#settingsClean").prepend(sum);
    dlg.querySelector("#settingsClean").onchange = tell;
    tell();
    const back = dlg.querySelector("#settingsCleanBack"), gone = d.removedBuiltins || [];
    back.classList.toggle("hidden", !gone.length);
    back.textContent = `↺ Bring back the ${gone.length} built-in character(s) I removed`;
    back.title = gone.join(", ");
  }
  async function loadClean() {
    try {
      const r = await fetch("api/cleanup");
      if (r.ok) showClean(await r.json());
      else dlg.querySelector("#settingsClean").innerHTML = `<p class="muted">Restart the website to see the clean-up list.</p>`;
    } catch { /* the list is only a convenience */ }
  }
  async function runClean(what, ask) {
    const out = dlg.querySelector("#settingsCleanMsg");
    if (!what.length) { out.textContent = "Tick at least one box first."; return; }
    if (ask && !confirm(ask)) return;
    out.textContent = "Deleting…";
    try {
      const r = await fetch("api/cleanup", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ what }) });
      if (r.status === 403) { out.textContent = "⚠ Cleaning up works only on the PC the studio runs on (open http://localhost… there)."; return; }
      const d = await r.json();
      showClean(d);
      out.textContent = (d.done || []).join(" ") || "Nothing was deleted.";
      document.dispatchEvent(new CustomEvent("library:changed"));
      load();      // (the log list below)
    } catch { out.textContent = "⚠ Could not clean up – is the website running?"; }
  }
  dlg.querySelector("#settingsCleanGo").addEventListener("click", () => {
    const what = [...dlg.querySelectorAll("[data-clean]:checked")].map((x) => x.dataset.clean);
    runClean(what, `Delete the ticked files from this PC?${what.includes("videos") ? "\n\n⚠ This includes ALL your finished videos." : ""}${what.includes("backups") ? "\n\n⚠ This includes the old safety copies of your characters and assets." : ""}${what.includes("pictures") ? "\n\n⚠ This includes every picture you attached to a line." : ""}\nThis cannot be undone.`);
  });
  dlg.querySelector("#settingsCleanBack").addEventListener("click", () => runClean(["builtins"], ""));

  // 🤖 the optional AI switch: shown as it really is (on needs a key as well)
  function showAi(a) {
    dlg.querySelector("#settingsNonAi").checked = a.nonAi !== false;
    for (const id of ["#settingsAiProvider", "#settingsAi", "#settingsAiStory", "#settingsAiAssets", "#settingsAiModel", "#settingsAiClaudeModel"])
      dlg.querySelector(id).disabled = a.nonAi !== false;
    dlg.querySelector("#settingsAiProvider").value = a.provider || "off";
    dlg.querySelector("#settingsAi").checked = !!a.pictures;
    dlg.querySelector("#settingsAiStory").checked = !!a.story;
    dlg.querySelector("#settingsAiAssets").checked = !!a.assets;
    for (const [id, v] of [["#settingsAiModel", a.googleModel], ["#settingsAiClaudeModel", a.claudeModel]]) {
      const m = dlg.querySelector(id);
      if (document.activeElement !== m) m.value = v || "";
    }
    const who = a.provider === "claude" ? "Claude" : "Google";
    const jobs = [a.storyActive ? "your story text" : "", a.active ? "your attached pictures" : "", a.assetsActive ? "the assets you create" : ""].filter(Boolean).join(", ");
    dlg.querySelector("#settingsAiState").textContent = a.nonAi !== false ? "🚫 Non-AI production mode is ON – no AI model is asked anything, whatever key is saved."
      : !a.provider || a.provider === "off" ? "AI is OFF – the studio works without AI."
      : !a.ready ? `⚠ ${who} is chosen, but its key is not saved above – the studio keeps working without AI.`
      : jobs ? `✅ AI is ON: ${who} works on ${jobs}.`
      : `${who} is ready – tick what it should do. Until then the studio works without AI.`;
    if (a.lastError) dlg.querySelector("#settingsAiState").textContent += " Last problem: " + a.lastError;
    document.dispatchEvent(new CustomEvent("ai:changed"));
  }
  async function loadAi() {
    try { showAi(await (await fetch("api/settings/ai")).json()); } catch { /* stays as it is */ }
  }
  async function saveAi(body) {
    try {
      const r = await fetch("api/settings/ai", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      if (r.ok) showAi(await r.json()); else await loadAi();
    } catch { await loadAi(); }
  }
  dlg.querySelector("#settingsNonAi").addEventListener("change", (e) => saveAi({ nonAi: e.target.checked }));
  dlg.querySelector("#settingsAiProvider").addEventListener("change", (e) => saveAi({ provider: e.target.value }));
  dlg.querySelector("#settingsAi").addEventListener("change", (e) => saveAi({ pictures: e.target.checked }));
  dlg.querySelector("#settingsAiStory").addEventListener("change", (e) => saveAi({ story: e.target.checked }));
  dlg.querySelector("#settingsAiAssets").addEventListener("change", (e) => saveAi({ assets: e.target.checked }));
  dlg.querySelector("#settingsAiModel").addEventListener("change", (e) => saveAi({ googleModel: e.target.value }));
  dlg.querySelector("#settingsAiClaudeModel").addEventListener("change", (e) => saveAi({ claudeModel: e.target.value }));
  document.addEventListener("keys:changed", loadAi);

  dlg.querySelector("#settingsLookup").addEventListener("change", async (e) => {
    try {
      await fetch("api/settings/lookup", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ on: e.target.checked }) });
    } catch { e.target.checked = !e.target.checked; }
  });

  dlg.querySelector("#settingsFollow").addEventListener("change", async (e) => {
    try {
      await fetch("api/settings/references", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ followSample: e.target.checked ? "true" : "false" }) });
    } catch { e.target.checked = !e.target.checked; }
  });

  dlg.querySelector("#settingsRefs").addEventListener("change", async (e) => {
    try {
      await fetch("api/settings/references", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ mode: e.target.value }) });
    } catch { /* the choice is sent again when it is changed next */ }
  });

  // 🧹 "Free up space" shows the clean-up ALONE - not the whole of the settings with the clean-up somewhere in it.
  // The same window: everything of the form that is not the clean-up (or the Close buttons) is put away, and
  // comes back when ⚙ Settings is opened.
  function onlyCleanUp(on) {
    const form = dlg.querySelector("#settingsForm");
    const first = dlg.querySelector("#settingsCleanHead"), last = dlg.querySelector("#settingsCleanMsg");
    let inside = false;
    for (const el of [...form.children]) {
      if (el === first) inside = true;
      const keep = inside || el.classList.contains("settingstop") || el.classList.contains("settingsend");
      el.style.display = on && !keep ? "none" : "";
      if (el === last) inside = false;
    }
    dlg.querySelector(".settingstop h3").textContent = on ? "🧹 Free up space" : "⚙ Settings";
    first.style.display = on ? "none" : "";       // (the window's own title says it)
    dlg.classList.toggle("cleanonly", on);
  }
  btn.addEventListener("click", () => { onlyCleanUp(false); load(); dlg.showModal(); dlg.scrollTop = 0; });
  // 🧹 a button of its own in the top bar: the clean-up was only to be found far down in ⚙ Settings
  const clean = document.createElement("button");
  clean.type = "button";
  clean.className = btn.className;
  clean.id = "sbClean";
  clean.textContent = "🧹 Free up space";
  clean.title = "See what the studio keeps on this PC (drawing cache, old copies, working files …), how big each kind is, and delete what you do not need";
  btn.insertAdjacentElement("afterend", clean);
  clean.addEventListener("click", () => {
    onlyCleanUp(true);
    dlg.querySelector("#settingsCleanMsg").textContent = "";
    loadClean();
    dlg.showModal();
    dlg.scrollTop = 0;
  });
  if (location.hash === "#settings") { onlyCleanUp(false); load(); dlg.showModal(); }   // a link straight to the settings
})();
