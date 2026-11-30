// Animated Video Studio – front end (plain JavaScript, no build step needed)
(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
  const form = $("#form");
  const scriptBox = $("#script");
  const jobsBox = $("#jobs");
  let options = null;
  let maxChars = 6000;
  let characters = [];          // the character library
  let scenes = [];              // the storyboard
  // ⚙ "More for this line" stays open once you opened it (the scene cards are drawn again after many changes)
  document.addEventListener("toggle", (e) => {
    const d = e.target;
    if (!d || !d.classList || !d.classList.contains("lnmore")) return;
    const l = (scenes[+d.dataset.s] || {}).lines && scenes[+d.dataset.s].lines[+d.dataset.l];
    if (l) l._more = d.open;
  }, true);
  let mode = "board";           // "board" or "text"

  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const label = (list, id) => (list || []).find((o) => o.id === id)?.label || id;
// your imported places / objects (📚 Asset library → ⬆ Import) next to the built-in ones; ids are the names in
// lower case, like the script tags are read ([bg=Rajbari ghat] → "rajbari ghat")
const importsOf = (type) => (options?.imports || []).filter((a) => a.type === type)
  .map((a) => ({ id: a.name.toLowerCase(), label: "📥 " + a.name }));
const placeList = () => [...(options?.backgrounds || []), ...importsOf("environment")];
const propList = () => [...(options?.props || []), ...importsOf("prop")];

  const EMOJI = {
    boy: "👦", girl: "👧", man: "👨", woman: "👩", oldman: "👴", oldwoman: "👵", fatman: "🧔", fatwoman: "👩‍🦱",
    tallman: "🧍", monkey: "🐒", dog: "🐕", cat: "🐈", cow: "🐄", goat: "🐐", tiger: "🐅", lion: "🦁", elephant: "🐘",
    horse: "🐎", deer: "🦌", rabbit: "🐇", fox: "🦊", jackal: "🐺", bear: "🐻", crocodile: "🐊", crow: "🐦",
    parrot: "🦜", sparrow: "🐦", peacock: "🦚", owl: "🦉", hen: "🐔", duck: "🦆", ghost: "👻",
    baby: "👶", toddler: "🧒", teenboy: "🧑", teengirl: "👱‍♀️", snake: "🐍", buffalo: "🐃", sheep: "🐑", pig: "🐖",
    wolf: "🐺", camel: "🐫", eagle: "🦅", pigeon: "🕊️", kingfisher: "🐦", crane: "🦩", vulture: "🦅", myna: "🐦",
    fish: "🐟", rohu: "🐟", catla: "🐟", hilsa: "🐟", punti: "🐠",
  };

  // ================================================================ samples
  const SAMPLES = {
    bholu: {
      language: "hi-IN", title: "चतुर भोलू और राजा", narrator: "female",
      script:
`[bg=palace] [cast=Raja Mahendra, Bholu:namaste, Mantri] [props=lamp:left]
Raja Mahendra: भोलू! सुना है तुम बहुत चतुर हो। बताओ, आसमान में कितने तारे हैं?
Bholu (think): महाराज, उतने ही जितने मंत्री जी की दाढ़ी में बाल हैं!
Mantri (angry): महाराज, यह भोलू हमें मूर्ख बना रहा है!
Raja Mahendra (laugh): हा हा हा! भोलू, तुम सच में बहुत चतुर हो। यह लो इनाम!

[bg=village] [time=evening] [cast=Bholu:walk, Kalu:walk] [props=sweets:front]
Narrator: इस तरह भोलू ने एक बार फिर सबका दिल जीत लिया और इनाम लेकर खुशी-खुशी गाँव लौट आया।
Bholu (celebrate): कालू, आज हम दोनों मिठाई खाएँगे!`,
    },
    adventure: {
      language: "hi-IN", title: "दोस्तों का जंगल सफ़र", narrator: "female",
      script:
`[bg=village] [cast=Raju:enter, Tuni, Kalu]
Raju (wave): नमस्ते दोस्तों! आज हम जंगल में खजाना ढूँढने जा रहे हैं।
Tuni (celebrate): वाह! चलो चलते हैं!

[bg=forest] [cast=Raju:walk, Tuni:walk, Kalu:walk] [props=birds]
Narrator: तीनों दोस्त घने जंगल में आगे बढ़ते गए।

[bg=forest] [time=evening] [cast=Raju:scared, Tuni:scared, Kalu:angry, Bagha:angry]
Bagha: ग्र्र्र! मेरे जंगल में कौन आया है?
Tuni: बचाओ! बाघ!
Raju (point): कालू, बाघ को भगाओ!

[bg=jungle] [time=evening] [cast=Kalu:fight, Bagha:fight]
Narrator: कालू ज़ोर से भौंका और बाघ से भिड़ गया। डरपोक बाघ दुम दबाकर भाग गया!

[bg=jungle] [cast=Raju:celebrate, Tuni:dance, Kalu:jump] [props=chest:front, cave:back]
Raju: देखो! गुफा के पास खजाना!
Tuni (laugh): हम सबने मिलकर खजाना ढूँढ लिया!`,
    },
    thakuma: {
      language: "bn-IN", title: "ঠাকুমার গল্প – শিয়াল আর কুমির", narrator: "oldwoman",
      script:
`[bg=room] [time=night] [cast=Thakuma, Tuni:sit, Raju:sit] [props=lamp:left]
Tuni: ঠাকুমা, আজ একটা গল্প বলো না!
Thakuma: আচ্ছা, শোনো তাহলে। এক নদীর ধারে থাকত এক চালাক শিয়াল।

[bg=river] [cast=Shiyal Pandit:enter, Kumir]
Narrator: একদিন শিয়াল নদীর ধারে হাঁটছিল, তখন জল থেকে উঠে এল এক বিশাল কুমির।
Kumir (angry): হা হা! আজ তোকে খাব শিয়াল!
Shiyal Pandit (scared): দাঁড়াও কুমিরমশাই! আমি তো আজ ভীষণ রোগা। কাল মোটা হয়ে আসব।

[bg=river] [cast=Shiyal Pandit:exit, Kumir:idle]
Narrator: এই বলে শিয়াল এক দৌড়ে পালিয়ে গেল, আর বোকা কুমির বসে বসে অপেক্ষা করতে লাগল।

[bg=room] [time=night] [cast=Thakuma, Tuni:laugh, Raju:clap] [props=lamp:left]
Thakuma: তাই বুদ্ধি থাকলে বিপদ থেকেও বাঁচা যায়।
Raju: দারুণ গল্প ঠাকুমা!`,
    },
    bhoot: {
      language: "bn-IN", title: "ও কে? – গ্রামবাংলার ভূতের গল্প", narrator: "oldman",
      script:
`[bg=village] [time=evening] [cast=Haru:walk] [props=lamp:left]
Narrator: অনেক দিন আগের কথা। হারু রোজ সন্ধেবেলা হাট থেকে একা বাড়ি ফিরত।
Haru: আজ বড্ড দেরি হয়ে গেল। তাড়াতাড়ি পা চালাই।

[bg=haunted] [cast=Haru:scared, Petni:enter] [props=grave:left]
Petni: ও হারু… কোথায় যাচ্ছিস? একটু দাঁড়া না…
Haru (scared): ও কে? কে ওখানে? রাম রাম রাম!

[bg=haunted] [cast=Haru:scared, Petni, Bhoot:enter]
Bhoot (laugh): হি হি হি! ভয় পেলি নাকি হারু?
Haru: বাবা গো! ভূ…ভূত!

[bg=haunted] [dur=5] [cast=Haru:run, Bhoot:run]
Narrator: হারু এমন দৌড় দিল যে সোজা গিয়ে থামল নিজের বাড়ির দাওয়ায়।`,
    },
    blank: {
      language: null, title: "My cartoon story", narrator: null,
      script: `[bg=village] [cast=Raju]\nRaju (wave): `,
    },
  };

  // ================================================================ helpers for characters
  const kindOf = (b) =>
    options?.animalBases.some((o) => o.id === b) ? "animals" : options?.birdBases.some((o) => o.id === b) ? "birds" : "people";
  const isAnimal = (b) => kindOf(b) !== "people";
  const norm = (s) => String(s || "").trim().toLowerCase().replace(/\s+/g, " ");
  const OLD_TYPES = { boy: "raju", girl: "tuni", man: "baba", woman: "maa", grandfather: "dadu", grandmother: "thakuma" };

  function findChar(name) {
    const k = norm(name);
    if (!k) return null;
    return characters.find((c) => norm(c.name) === k) || characters.find((c) => c.id === k)
      || characters.find((c) => norm(c.name).split(" ").includes(k))
      || (OLD_TYPES[k] && characters.find((c) => c.id === OLD_TYPES[k])) || null;
  }
  const avatar = (c, cls = "avatar") => c?.previewUrl
    ? `<img src="${esc(c.previewUrl)}" alt="${esc(c.name)}" loading="lazy" />`
    : `<span class="${cls}">${EMOJI[c?.base] || "🙂"}</span>`;

  function fill(select, items, withAuto, autoLabel) {
    select.innerHTML = "";
    if (withAuto) select.add(new Option(autoLabel || "Auto", "auto"));
    for (const o of items) select.add(new Option(o.label, o.id));
  }
  const optionsHtml = (items, selected) =>
    items.map((o) => `<option value="${esc(o.id)}" ${o.id === selected ? "selected" : ""}>${esc(o.label)}</option>`).join("");

  // 🔊 The voices of the chosen voice engine - only what that engine really has, in every voice list of every page
  // (the narrator, each character, each line). Ava, Emma, Brian and Andrew are Microsoft voices: the other engines
  // have a woman, a man, a girl, a boy, an old woman and an old man. The 🤗 Hugging Face engine's own speakers are
  // named (Bengali: Arjun / Aditi, Hindi and English: Rohit / Divya - parler_voice.py).
  // keep = a voice already chosen that this engine has not: it stays in the list, saying how it will be spoken.
  const NAMED_VOICE_KIND = { ava: "female", emma: "female", brian: "male", andrew: "male" };
  function engineVoices(keep) {
    const engine = form.ttsEngine?.value || "edge", lang = form.language?.value || "";
    const all = (options?.voices || []).filter((v) => v.id !== "auto");
    let list = engine === "edge" || engine === "edgechat" ? all : all.filter((v) => !NAMED_VOICE_KIND[v.id]);
    if (engine === "indicparler") {
      const [man, woman] = lang.startsWith("bn") ? ["Arjun", "Aditi"] : ["Rohit", "Divya"];
      list = list.map((v) => ({ id: v.id, label: `${v.label} – ${v.id === "male" || v.id === "oldman" ? man : woman}` }));
    }
    const lost = keep && !list.some((v) => v.id === keep) && all.find((v) => v.id === keep);
    if (lost) list = [...list, { id: lost.id, label: `${lost.label.split(" – ")[0]} – not in this voice engine (spoken as ${label(all, NAMED_VOICE_KIND[lost.id] || "female")})` }];
    return list;
  }
  // the lists are made again when another voice engine or language is chosen (a narrator voice the new engine has not
  // becomes the same kind of voice: Ava → Female, Brian → Male)
  function refreshVoiceLists() {
    if (!options) return;
    const nv = $("#narratorVoice"), cv = $("#charVoice");
    if (nv) {
      const was = nv.value, list = engineVoices();
      fill(nv, list, false);
      nv.value = list.some((v) => v.id === was) ? was : NAMED_VOICE_KIND[was] || "female";
    }
    if (cv) { const was = cv.value; fill(cv, engineVoices(was), false); if (was) cv.value = was; }
    renderBoard();
    document.dispatchEvent(new CustomEvent("engines:changed"));       // (📚 Stories shows the same lists)
  }

  // ================================================================ script <-> storyboard
  const TAG_RX = /\[\s*([a-zA-Z]+)\s*(?:[:=]\s*([^\]]*?))?\s*\]/g;
  // 🎬 storyboard: the camera a line can ask for, and where somebody can stand (Services/Storyboard.cs)
  // 🔔 the sounds a line can carry (Services/SfxService.cs LineSounds) and 🎼 the music a scene can have (VideoPipeline.ScoreMoods)
  const LINE_SOUNDS = [{ id: "", label: "🔕 No sound" },
    { id: "walk", label: "👣 Walking steps (during the line)" }, { id: "run", label: "🏃 Running steps (during)" },
    { id: "sleep", label: "😴 Sleeping breath (during)" }, { id: "laughing", label: "😄 Laughing (during)" },
    { id: "crying", label: "😢 Crying (during)" }, { id: "heartbeat", label: "💓 Heartbeat (during)" },
    { id: "crowd", label: "👥 People murmur (during)" }, { id: "eerie", label: "👻 Eerie swell (during)" },
    { id: "jump", label: "🦘 Jump (after the line)" }, { id: "land", label: "💥 Landing / thud (after)" }, { id: "heavy", label: "💥 Heavy thud (after)" },
    { id: "laugh", label: "😄 A laugh (after)" }, { id: "clap", label: "👏 Clap (after)" }, { id: "sit", label: "🪑 Sitting down (after)" },
    { id: "whoosh", label: "💨 Whoosh (after)" }, { id: "bonk", label: "🤕 Bonk (after)" }, { id: "punch", label: "🥊 Punch (after)" },
    { id: "hit", label: "✋ Slap / hit (after)" }, { id: "fright", label: "😱 Fright (after)" }, { id: "zip", label: "⚡ Zip, dash off (after)" }];
  const OLD_LINE_SOUNDS = { laughs: "crowd", thud: "land", boing: "jump", steps: "walk", snore: "sleep" };
  // 🤼 what one does to another (or to a thing) in a dialogue, and what the other one does then
  const ACT_VERBS = [{ id: "", label: "— nothing —" }, { id: "fight", label: "🥊 fights with / hits" }, { id: "push", label: "🫸 pushes" },
    { id: "pull", label: "🪢 pulls" }, { id: "give", label: "🎁 gives something to" }, { id: "handshake", label: "🤝 shakes hands with" },
    { id: "pat", label: "🫳 pats / strokes" }, { id: "point", label: "👉 points at" }];
  const ACT_REACTS = [{ id: "", label: "— stays as they are —" }, { id: "fall", label: "falls down" }, { id: "scared", label: "is scared" },
    { id: "fight", label: "fights back" }, { id: "cry", label: "cries" }, { id: "run", label: "runs away" }, { id: "angry", label: "gets angry" }, { id: "laugh", label: "laughs" }];
  const ACT_WORDS = { fight: ["fight", "hit", "beat", "punch", "slap", "মার", "ঘুষি", "লড়", "পেটা", "मार", "लड़", "पीट", "थप्पड़"],
    push: ["push", "shove", "ধাক্কা", "ঠেল", "धक्का", "धकेल"], pull: ["pull", "drag", "tug", "টান", "টেনে", "खींच", "घसीट"],
    give: ["give", "hand over", "দিল", "দেয়", "दिया", "देता", "देती"], handshake: ["shake hands", "handshake", "হাত মেলা", "हाथ मिला"],
    pat: ["pat", "stroke", "হাত বুলি", "सहला", "थपथपा"], point: ["point", "দেখিয়ে", "इशारा"] };
  const REACT_WORDS = { fall: ["fall", "fell", "পড়ে", "গির", "गिर"], scared: ["scared", "afraid", "ভয়", "डर"], cry: ["cry", "cries", "কাঁদ", "रो"],
    run: ["run", "runs away", "পালা", "দৌড়", "भाग"], angry: ["angry", "রেগে", "গुस्सा", "गुस्सा"], laugh: ["laugh", "হাস", "हँस", "हंस"], fight: ["fights back", "hits back", "পাল্টা", "पलट"] };
  /** "Ramu pushes Gopal; Gopal falls" → who, what, whom, and what the other does (by the names of the scene's people) */
  function readAct(text, names) {
    const t = String(text || "").toLowerCase();
    if (!t.trim()) return null;
    const found = names.map((n) => ({ n, at: t.indexOf(String(n).toLowerCase()) })).filter((x) => x.at >= 0).sort((a, b) => a.at - b.at);
    let verb = "", vat = 1e9;
    for (const [id, words] of Object.entries(ACT_WORDS)) for (const w of words) { const at = t.indexOf(w.toLowerCase()); if (at >= 0 && at < vat) { vat = at; verb = id; } }
    if (!verb) return null;
    const before = found.filter((x) => x.at < vat), after = found.filter((x) => x.at > vat);
    const who = (before[before.length - 1] || found[0] || {}).n || "";
    const to = ((after.find((x) => x.n !== who)) || (found.find((x) => x.n !== who)) || {}).n || "";
    let react = "", rat = 1e9;
    const rest = t.slice(vat + 3);
    for (const [id, words] of Object.entries(REACT_WORDS)) for (const w of words) { const at = rest.indexOf(w.toLowerCase()); if (at >= 0 && at < rat) { rat = at; react = id; } }
    return { who, verb, to, react: react === verb ? "" : react };
  }
  const cleanAct = (t) => String(t || "").replace(/[\[\]{}>\r\n]+/g, " ").replace(/\s+/g, " ").trim().slice(0, 300);

  const SCENE_SCORES = [{ id: "", label: "Auto (as chosen at the top)" }, { id: "playful", label: "Playful" }, { id: "happy", label: "Happy" },
    { id: "royal", label: "Royal court" }, { id: "chase", label: "Chase" }, { id: "sneaky", label: "Sneaky" }, { id: "day", label: "Calm day" },
    { id: "evening", label: "Evening" }, { id: "night", label: "Night" }, { id: "sad", label: "Sad" }, { id: "tense", label: "Tense / scary" }];

  const SHOTS = [{ id: "wide", label: "Everybody (wide)" }, { id: "full", label: "Whole body" }, { id: "medium", label: "Waist up" },
    { id: "close", label: "Close-up – the face" }, { id: "ecu", label: "Extreme close-up – eyes and mouth" }, { id: "ots", label: "Over the other one's shoulder" }];
  const STANDS = [{ id: "farleft", label: "⇤ Far left" }, { id: "left", label: "← Left" }, { id: "midleft", label: "Left of middle" },
    { id: "center", label: "Middle" }, { id: "midright", label: "Right of middle" }, { id: "right", label: "→ Right" }, { id: "farright", label: "⇥ Far right" }];
  const SPEAKER_RX =/^\s*([^:：\[\]()（）\r\n।!?.]{1,40}?)\s*(?:[(（]\s*([^)）]{1,48}?)\s*[)）])?\s*[:：]\s*(.*)$/;
  // 🎭 how a line is said (Services/Prosody.cs): speed, pitch and loudness of the voice
  const TONES = [{ id: "", label: "🎭 plain" }, { id: "happy", label: "🎭 happy" }, { id: "excited", label: "🎭 excited" },
    { id: "sad", label: "🎭 sad" }, { id: "angry", label: "🎭 angry" }, { id: "scared", label: "🎭 scared" },
    { id: "calm", label: "🎭 calm" }, { id: "whisper", label: "🎭 whisper" }, { id: "shout", label: "🎭 shout" }];
  const NARRATOR = ["narrator", "narration", "कथावाचक", "सूत्रधार", "কথক", "বর্ণনা"];
  const KEY = { character: "character", char: "character", who: "character", bg: "bg", background: "bg", place: "bg",
    time: "time", cast: "cast", characters: "cast", props: "props", objects: "props", prop: "props", action: "action",
    act: "action", voice: "voice", dur: "dur", duration: "dur", seconds: "dur", length: "dur",
    show: "show", picture: "show", image: "show", looks: "show" };

  function fromScript(text) {
    const out = [];
    let pendingOpening = null;
    for (const para of String(text || "").split(/\r?\n\s*\r?\n/)) {
      const tags = {};
      for (const m of para.matchAll(TAG_RX)) {
        const k = KEY[m[1].toLowerCase()] || m[1].toLowerCase();
        tags[k] = (tags[k] ? tags[k] + ", " : "") + (m[2] || "on").trim();
      }
      const body = para.replace(TAG_RX, " ").split("\n").map((l) => l.replace(/\s+/g, " ").trim()).filter(Boolean);
      if (!body.length && !Object.keys(tags).length) continue;
      // 🎬 "[opening]": the silent opening picture of the scene that follows (kept for that scene's card)
      if (tags.opening !== undefined && !body.length) { pendingOpening = { text: tags.show || "", dur: Math.max(1, Math.min(30, parseFloat(tags.dur || "3") || 3)) }; continue; }
      // ✨ auto: no [bg] / [time] tag = the computer chooses from the words; "auto" in [cast=…] / [props=…] (or no
      // such tag) = it also adds who / what the story mentions; "none" = only what is listed
      const isAuto = (v) => v === undefined ? null : /(^|,)\s*auto\s*(,|$)/i.test(v);
      const sc = { bg: (tags.bg || "auto").toLowerCase(), time: (tags.time || "auto").toLowerCase(),
        dur: Math.max(0, parseFloat(tags.dur || tags.duration || "0") || 0),
        music: tags.music !== undefined && !/^(off|no|false|0)$/i.test(tags.music), cast: [], props: [], lines: [],
        score: SCENE_SCORES.some((x) => x.id && x.id === (tags.score || "").trim().toLowerCase()) ? (tags.score || "").trim().toLowerCase() : "",
        picture: tags.show || "",
        // 🎞 "[ref=…]" = a frame of a reference video: the scene is drawn by the studio in that frame's light
        ref: /^[a-f0-9]{16}$/.test((tags.ref || "").trim().toLowerCase()) ? tags.ref.trim().toLowerCase() : "",
        // 👥 "[group]" = the people stand round in a ring and talk together, "[group=off]" = in a row, no tag = auto
        group: tags.group === undefined ? "" : /^(off|no|none|false|0|line)$/i.test(tags.group) ? "off" : "on",
        autoCast: isAuto(tags.cast) ?? !tags.character, autoProps: isAuto(tags.props) ?? true };
      const addCast = (name, action) => {
        name = String(name || "").trim();
        if (!name) return;
        const c = findChar(name);
        const nm = c ? c.name : name;
        const have = sc.cast.find((x) => norm(x.name) === norm(nm));
        if (have) { if (action) have.action = action; return; }
        sc.cast.push({ name: nm, action: action || "idle" });
      };
      if (tags.character) addCast(tags.character, tags.action || "");
      for (const part of (tags.cast || "").split(",")) {
        if (/^\s*(auto|none)\s*$/i.test(part)) continue;
        const [n, a] = part.split(/[:=]/);
        addCast(n, (a || "").trim().toLowerCase());
      }
      if (tags.action && !tags.character) sc.cast.forEach((c) => { if (c.action === "idle") c.action = tags.action.toLowerCase(); });
      // 🎬 storyboard: "[stand=Name:left, Other:right]" = where each one stands (set again after the lines: a speaker
      // who is only named on a line joins the cast there)
      const applyStand = () => {
        for (const part of (tags.stand || "").split(",")) {
          const cut = Math.max(part.lastIndexOf(":"), part.lastIndexOf("="));
          if (cut <= 0) continue;
          const who = sc.cast.find((x) => norm(x.name) === norm(findChar(part.slice(0, cut).trim())?.name || part.slice(0, cut).trim()));
          const where = part.slice(cut + 1).trim().toLowerCase();
          if (who && STANDS.some((x) => x.id === where)) who.stand = where;
        }
      };
      for (const part of (tags.props || "").split(",")) {
        const m = part.trim().match(/^([^*:=]+?)\s*(?:[*x×]\s*(\d+))?\s*(?:[:=]\s*(\w+))?$/i);
        if (m && !/^(auto|none)$/i.test(m[1].trim())) sc.props.push({ name: m[1].trim().toLowerCase(), count: +(m[2] || 1), pos: (m[3] || "auto").toLowerCase() });
      }
      const defaultSpeaker = tags.character ? (findChar(tags.character)?.name || tags.character) : sc.cast[0]?.name || "Narrator";
      for (const line of body) {
        const m = line.match(SPEAKER_RX);
        if (m) {
          const name = m[1].trim();
          const narr = NARRATOR.includes(name.toLowerCase());
          const c = narr ? null : findChar(name);
          if (narr || c || name.split(" ").length <= 2) {
            const speaker = narr ? "Narrator" : (c ? c.name : name);
            if (!narr) addCast(speaker, "");
            // "(wave, whisper)": a movement and / or a 🎭 feeling; "{rec:…}" at the end = ⏺ your recorded voice
            let parts = (m[2] || "").split(/[,،/]/).map((x) => x.trim().toLowerCase()).filter(Boolean);
            // 🔊 "(voice=male)" = this line in a voice of its own (for the narrator the bare word is enough)
            const isVoice = (x) => (options.voices || []).some((v) => v.id === x && x !== "auto");
            let voice = "";
            parts = parts.filter((x) => {
              const vm = x.match(/^voice\s*=\s*(\w+)$/);
              const id = vm ? vm[1] : narr ? x : "";
              if (id && isVoice(id)) { voice = id; return false; }
              return !vm;
            });
            const tone = parts.find((x) => TONES.some((t) => t.id === x)) || "";
            const action = parts.find((x) => x !== tone) || "";
            const rec = (m[3].match(/\{\s*rec\s*:\s*([a-f0-9]{12,32})\s*\}/i) || [])[1] || "";
            // 📎 "{img:id,id}" = the pictures attached to the line
            const imgs = [...m[3].matchAll(/\{\s*img\s*:\s*([a-f0-9,\s]{12,2000})\}/gi)].flatMap((x) => x[1].split(",").map((y) => y.trim().toLowerCase()).filter((y) => /^[a-f0-9]{16}$/.test(y)));
            const cam = ((m[3].match(/\{\s*cam\s*:\s*(redraw|reference|angles|whole|in|out|left|right|scene)\s*\}/i) || [])[1] || "").toLowerCase();
            // 🎬 storyboard: "{shot:close@Name}" = the camera of this line, "{pause:1.5}" = silence after it,
            // "{do:Name=bow; Other=wave}" = what the others do meanwhile
            const sm = m[3].match(/\{\s*shot\s*:\s*([a-z]{2,12})\s*(?:@\s*([^}]{1,40}?))?\s*\}/i);
            const shot = sm && SHOTS.some((x) => x.id === sm[1].toLowerCase()) ? sm[1].toLowerCase() : "";
            const shotOn = shot && sm[2] ? sm[2].trim() : "";
            const pause = Math.max(0, Math.min(15, parseFloat(((m[3].match(/\{\s*pause\s*:\s*([0-9.,]{1,6})\s*\}/i) || [])[1] || "0").replace(",", ".")) || 0));
            const does = {};
            for (const d of m[3].matchAll(/\{\s*do\s*:\s*([^}]{0,300})\}/gi))
              for (const part of d[1].split(/[;,،]/)) {
                const [n, a] = part.split(/[=:]/).map((x) => (x || "").trim());
                if (n && a) does[n] = a.toLowerCase();
              }
            // 🔊 "{say:…}" = the spelling the voice reads for this line, 👄 "{lip:-0.08}" = its mouth earlier (-) / later (+)
            const say = ((m[3].match(/\{\s*say\s*:\s*([^}]{0,4000})\}/i) || [])[1] || "").replace(/\s+/g, " ").trim();
            const lip = Math.max(-0.5, Math.min(0.5, parseFloat(((m[3].match(/\{\s*lip\s*:\s*([+-]?[0-9.,]{1,6})\s*\}/i) || [])[1] || "0").replace(",", ".")) || 0));
            // 🔔 "{snd:clap}" = the sound right after this line
            const snd = ((m[3].match(/\{\s*snd\s*:\s*([a-z]{2,16})\s*\}/i) || [])[1] || "").toLowerCase();
            // 🤼 "{act:Who>verb>Whom>what the other does>your own words}"
            const am = (m[3].match(/\{\s*act\s*:\s*([^}]{0,500})\}/i) || [])[1];
            const ab = am ? am.split(">").map((x) => x.trim()) : null;
            const act = ab && ACT_VERBS.some((x) => x.id && x.id === ab[1]) ? { who: ab[0] || "", verb: ab[1], to: ab[2] || "", react: ACT_REACTS.some((x) => x.id === ab[3]) ? ab[3] : "", text: ab[4] || "" }
              : ab && ab[4] ? { who: "", verb: "", to: "", react: "", text: ab[4] } : null;
            // 📝 "{sfx:…}" = the sounds of this line in your own words
            const sfx = ((m[3].match(/\{\s*sfx\s*:\s*([^}]{0,600})\}/i) || [])[1] || "").replace(/\s+/g, " ").trim();
            sc.lines.push({ speaker, action, tone, voice, rec, imgs, cam, shot, shotOn, pause, does, say, lip, sfx, snd: LINE_SOUNDS.some((x) => x.id === (OLD_LINE_SOUNDS[snd] || snd)) ? (OLD_LINE_SOUNDS[snd] || snd) : "", act,
              text: m[3].replace(/\s*\{\s*(?:rec|img|cam|shot|pause|do|say|lip|snd|sfx|act)\s*:[^}]*\}\s*/gi, " ").trim() });
            continue;
          }
        }
        if (sc.lines.length) sc.lines[sc.lines.length - 1].text += " " + line;
        else sc.lines.push({ speaker: defaultSpeaker, action: "", text: line });
      }
      applyStand();
      if (!sc.lines.length && !sc.dur && !sc.music) sc.lines.push({ speaker: sc.cast[0]?.name || "Narrator", action: "", text: "" });
      // 🖼 "[showfirst]": the description belongs to the part's first line, not to the whole scene;
      // "[part]": this paragraph is a later part of the scene card before it (see toScript)
      if (tags.showfirst !== undefined && sc.lines[0]) {
        sc.lines[0].picture = sc.picture;
        sc.picture = "";
      }
      // 👥 "[extra=…]": the people added for this part's first dialogue only (not the scene's own people)
      const extraNames = String(tags.extra || "").split(",").map((x) => x.trim()).filter(Boolean);
      if (extraNames.length && sc.lines[0]) {
        sc.lines[0].people = extraNames;
        // (what each of them does: the movement stands in the cast tag, your own words in "[extranote=…]")
        sc.lines[0].peopleDo = {};
        for (const n of extraNames) { const c = sc.cast.find((x) => norm(x.name) === norm(n)); if (c && c.action && c.action !== "idle") sc.lines[0].peopleDo[n] = c.action; }
        sc.lines[0].peopleNote = {};
        for (const bit of String(tags.extranote || "").split(";")) {
          const at = bit.indexOf("=");
          if (at > 0) sc.lines[0].peopleNote[bit.slice(0, at).trim()] = bit.slice(at + 1).trim();
        }
        // (their words were put at the end of the picture's words for the story reader: taken off again)
        const tail = extraNames.map((n) => [n, sc.lines[0].peopleNote[n]]).filter(([, t]) => t).map(([n, t]) => `${n} ${t}`).join(". ");
        for (const holder of [sc.lines[0], sc]) {
          const p0 = holder.picture || "";
          if (tail && p0.endsWith(tail)) holder.picture = p0.slice(0, p0.length - tail.length).replace(/[.\s]+$/, "");
        }
        sc.cast = sc.cast.filter((c) => !extraNames.some((n) => norm(n) === norm(c.name)) || sc.lines.some((l) => norm(l.speaker || "") === norm(c.name)));
      }
      // 📍 "[spot=…]": the place of this part written in words (it stands at the start of the picture's words too)
      const ownPlace = cleanPic(tags.spot || "");
      if (ownPlace && sc.lines[0]) {
        sc.lines[0].placeText = ownPlace;
        const p0 = sc.lines[0].picture || "";
        if (p0.startsWith(ownPlace)) sc.lines[0].picture = p0.slice(ownPlace.length).replace(/^[.\s]+/, "");
      }
      if (tags.part !== undefined && out.length) {
        const prev = out[out.length - 1];
        // 📍 a later part at another place: that place belongs to the part's first line
        if (sc.lines[0] && sc.bg && sc.bg !== "auto" && sc.bg !== prev.bg) sc.lines[0].place = sc.bg;
        prev.lines.push(...sc.lines);
        for (const c of sc.cast) {
          const have = prev.cast.find((x) => norm(x.name) === norm(c.name));
          if (!have) prev.cast.push(c);
          else if (c.stand && !have.stand) have.stand = c.stand;
        }
        continue;
      }
      if (pendingOpening) { sc.opening = pendingOpening.text; sc.openDur = pendingOpening.dur; pendingOpening = null; }
      out.push(sc);
    }
    return out;
  }

  // ✨ A new story typed into a ready example's scene cards: the card still carried the example's place, time,
  // people, objects and movements ("palace", "Raja Mahendra", a lamp, think / angry / laugh) - to the server those
  // were the user's own choices, so a tale about a village canal was played in the throne hall. When NONE of a
  // scene's lines is the example's any more (no line shares half its words with one of the example's lines), the
  // scene goes back to Auto: place and time from the words, only the people who still speak, no objects, no
  // movements. One "↺ Undo" brings the example's settings back.
  function wordsOf(t) { return new Set(String(t || "").toLowerCase().split(/[^\p{L}\p{M}\p{N}]+/u).filter((w) => w.length > 1)); }
  function stillSample(text, sample) {
    const w = wordsOf(text);
    if (!w.size) return true;                         // an empty line: nothing was written instead yet
    return sample.some((s) => {
      const sw = wordsOf(s);
      let same = 0;
      for (const x of w) if (sw.has(x)) same++;
      return same * 2 >= Math.min(w.size, sw.size);
    });
  }
  // a card that was loaded from an example before this check existed (kept in the browser from an earlier visit):
  // it is an example's card when its place, time and objects are an example scene's and its people are among that
  // scene's people
  let sampleScenes = null;
  function guessSample(sc) {
    if (!sampleScenes) {
      sampleScenes = [];
      for (const k of Object.keys(SAMPLES)) for (const s of fromScript(SAMPLES[k].script)) sampleScenes.push(s);
    }
    const names = (list) => list.map((x) => norm(x.name)).sort().join("|");
    const hit = sampleScenes.find((s) => s.bg === sc.bg && s.bg !== "auto" && s.time === sc.time && names(s.props) === names(sc.props)
      && sc.cast.length > 0 && sc.cast.every((c) => s.cast.some((x) => norm(x.name) === norm(c.name))));
    return hit ? hit.lines.map((l) => l.text) : null;
  }

  function detachSamples() {
    const undo = [];
    for (const sc of scenes) {
      if (!sc._sample && sc._sample !== false) sc._sample = guessSample(sc) || false;
      if (!sc._sample || !sc.lines.some((l) => (l.text || "").trim())) continue;
      if (sc.lines.some((l) => stillSample(l.text, sc._sample))) continue;
      undo.push([sc, JSON.stringify(sc)]);
      const speakers = new Set(sc.lines.map((l) => norm(l.speaker || "")));
      sc.bg = "auto";
      sc.time = "auto";
      sc.props = [];
      sc.autoCast = true;
      sc.autoProps = true;
      sc.cast = sc.cast.filter((c) => speakers.has(norm(c.name)));
      sc.cast.forEach((c) => { c.action = "idle"; });
      sc.lines.forEach((l) => { l.action = ""; l.tone = ""; });
      delete sc._sample;
    }
    if (!undo.length) return 0;
    renderBoard();
    changed(true);
    undoToast(`✨ ${undo.length === 1 ? "This scene has" : undo.length + " scenes have"} your own words now – place, time, people and objects are chosen from them (✨ Auto), not from the example`, async () => {
      for (const [sc, was] of undo) if (scenes.includes(sc)) Object.assign(sc, JSON.parse(was));
      renderBoard();
      changed(true);
      return "↺ The example's place, people and objects are back.";
    });
    return undo.length;
  }

  // (never spoken; brackets and line breaks cannot be inside a tag)
  const cleanPic = (t) => String(t || "").replace(/[\[\]\r\n]+/g, " ").replace(/\s+/g, " ").trim();
  // (a "say it as" spelling sits inside "{say:…}": no brackets or braces in it)
  const cleanSay = (t) => String(t || "").replace(/[\[\]{}\r\n]+/g, " ").replace(/\s+/g, " ").trim().slice(0, 4000);

  // 🎬 SEVERAL STEPS IN ONE PICTURE BOX: "in the field, Raju walks >> at the door of the house, Raju comes in >> in the
  // room at night, Raju sleeps on the bed" (steps divided by ">>" or "→"). Written on a line, the line is cut into
  // that many pieces - at its commas and "and"s, else evenly by its words - and each piece gets its own step: its
  // place, its people and what they do. Written for a whole scene, the steps are spread over the scene's lines in
  // order. Every word is still spoken, in the same order.
  const STEP_RX = /\s*(?:>>|→|=>)\s*/;
  const stepsIn = (t) => String(t || "").split(STEP_RX).map((x) => x.trim()).filter(Boolean);
  function cutText(text, n) {
    const bits = String(text).trim().split(/(?<=[,;:।.!?—–])\s+|\s+(?=(?:and|then|और|फिर|এবং|তারপর|আর)\s)/).filter(Boolean);
    const units = bits.length >= n ? bits : String(text).trim().split(/\s+/);
    if (units.length < n) return [String(text).trim()];
    const total = units.reduce((a, b) => a + b.length, 0), out = [];
    let cur = [], sum = 0;
    units.forEach((u, i) => {
      cur.push(u);
      sum += u.length;
      const left = units.length - i - 1, need = n - out.length - 1;
      // (a piece is full when it has its share of the letters - and enough is always left for the pieces to come)
      if (need > 0 && (left === need || sum >= (total * (out.length + 1)) / n)) { out.push(cur.join(" ")); cur = []; }
    });
    if (cur.length) out.push(cur.join(" "));
    return out;
  }
  function withSteps(sc) {
    let lines = sc.lines.filter((x) => x.text.trim()).map((l) => ({ ...l }));
    let picture = sc.picture;
    const whole = stepsIn(sc.picture);
    if (whole.length > 1 && lines.length) {
      // the scene's steps over its lines, in order (more steps than lines: the last lines are cut further below)
      picture = "";
      const per = lines.map(() => []);
      whole.forEach((s, i) => per[Math.min(lines.length - 1, Math.floor((i * lines.length) / whole.length))].push(s));
      lines.forEach((l, j) => { if (per[j].length && !cleanPic(l.picture)) l.picture = per[j].join(" >> "); });
    }
    lines = lines.flatMap((l) => {
      const steps = stepsIn(l.picture);
      if (steps.length < 2) return [l];
      const texts = l.rec ? [l.text] : cutText(l.text, steps.length);      // (a recorded line cannot be cut)
      if (texts.length < 2) return [{ ...l, picture: steps[0] }];
      // (fewer pieces than steps - a very short line: the last piece keeps the last step)
      return texts.map((text, i) => ({ ...l, text, picture: i === texts.length - 1 ? steps[steps.length - 1] : steps[i],
        imgs: i ? [] : l.imgs, cam: i ? "" : l.cam, say: "", pause: i === texts.length - 1 ? l.pause : 0 }));
    });
    return { ...sc, lines, picture };
  }

  function toScript(list) {
    return list.map(withSteps).map((sc) => {
      const lineText = (l) => {
        const paren0 = [l.action, l.tone, l.voice ? "voice=" + l.voice : ""];
        // 🎬 storyboard tags (only for people who are still in the scene)
        const inScene = (n) => sc.cast.some((c) => norm(c.name) === norm(n));
        // 🤼 "who does what to whom": the doer's movement (the speaker's own = the line's movement) and the other one's
        const a = l.act && l.act.verb ? l.act : null;
        const doesMap = { ...(l.does || {}) };
        let ownAct = "";
        if (a) {
            const doer = a.who || l.speaker || "";
            if (norm(doer) === norm(l.speaker || "")) ownAct = a.verb; else if (doer) doesMap[doer] = a.verb;
            if (a.react && a.to) { if (norm(a.to) === norm(l.speaker || "")) ownAct = ownAct || a.react; else doesMap[a.to] = a.react; }
        }
        const inPart = (n) => inScene(n) || (l.people || []).some((x) => norm(x) === norm(n));
        const does = Object.entries(doesMap).filter(([n, a2]) => a2 && inPart(n) && norm(n) !== norm(l.speaker || "")).map(([n, a2]) => `${n}=${a2}`);
        const actTag = l.act && (l.act.verb || cleanAct(l.act.text)) ? ` {act:${[l.act.who || "", l.act.verb || "", l.act.to || "", l.act.react || "", cleanAct(l.act.text)].join(">")}}` : "";
        const board = (l.shot ? ` {shot:${l.shot}${l.shotOn && l.shot !== "wide" && inScene(l.shotOn) ? "@" + l.shotOn : ""}}` : "")
          + (l.pause > 0 ? ` {pause:${l.pause}}` : "") + (does.length ? ` {do:${does.join("; ")}}` : "")
          + actTag + (l.snd ? ` {snd:${l.snd}}` : "") + (cleanSay(l.sfx) ? ` {sfx:${cleanSay(l.sfx).slice(0, 600)}}` : "")
          // 🔊 the sound of the line set by hand
          + (cleanSay(l.say) ? ` {say:${cleanSay(l.say)}}` : "") + (Math.abs(l.lip || 0) >= 0.005 ? ` {lip:${(+l.lip).toFixed(2)}}` : "");
        if (ownAct && l.speaker && l.speaker !== "Narrator") paren0[0] = ownAct;
        const paren = paren0.filter(Boolean).join(", ");
        return `${l.speaker || "Narrator"}${paren ? ` (${paren})` : ""}: ${l.text.trim().replace(/\s*\n\s*/g, " ")}${l.rec ? ` {rec:${l.rec}}` : ""}${(l.imgs || []).length ? ` {img:${l.imgs.join(",")}}${l.cam ? ` {cam:${l.cam}}` : ""}` : ""}${board}`;
      };
      // 🖼 A line with its own picture starts a new part of the scene: from that line on the picture is the one
      // described there (until a later line describes another). Each part goes to the server as a paragraph of its
      // own - a cut to the new picture; "[part]" marks the paragraphs that belong to the same scene card.
      const parts = [];
      for (const l of sc.lines.filter((x) => x.text.trim())) {
        const lp = [cleanPic(l.picture), l.act && l.act.verb ? "" : cleanPic(l.act && l.act.text)].filter(Boolean).join(". ");
        // (🎭 a line whose attached picture is the place starts a part of its own too: a cut to that place)
        // (📐 … and so does a line whose picture is the reference for what is drawn from there on)
        const placePic = (l.imgs || []).length > 0 && (!l.cam || l.cam === "scene" || l.cam === "reference" || l.cam === "redraw");
        // 📍 a line with its own place (chosen from the list, or described in words) starts a part too: the picture
        // cuts to that place from this line on
        const ownBg = l.place && l.place !== "auto" ? l.place : "", ownPlace = cleanPic(l.placeText);
        // 👥 … and so does a line with more people of its own: from this line on they are in the picture too
        const more = (l.people || []).map((n) => String(n || "").trim()).filter((n) => n && !sc.cast.some((c) => norm(c.name) === norm(n)));
        if (lp || placePic || ownBg || ownPlace || more.length || !parts.length)
          parts.push({ lines: [], pic: lp, place: placePic, bg: ownBg, placeText: ownPlace, people: more,
            does: l.peopleDo || {}, notes: l.peopleNote || {} });
        parts[parts.length - 1].lines.push(l);
      }
      if (!parts.length) parts.push({ lines: [], pic: "" });
      // 🎬 "How this scene opens": the picture you describe is shown for a few seconds before anybody speaks - a
      // paragraph of its own without lines, marked "[opening]"
      const openText = cleanPic(sc.opening);
      const opening = openText ? [[`[opening]`, sc.bg && sc.bg !== "auto" ? `[bg=${sc.bg}]` : "", sc.time && sc.time !== "auto" ? `[time=${sc.time}]` : "",
        `[dur=${Math.max(1, Math.min(30, +sc.openDur || 3))}]`, `[show=${openText}]`, `[cast=auto${sc.cast.length ? ", " + sc.cast.map((c) => c.name).join(", ") : ""}]`, "[props=auto]"].filter(Boolean).join(" ")] : [];
      return [...opening, ...parts.map((part, pi) => {
        const tags = [];
        if (pi > 0) tags.push("[part]");
        if (part.bg) tags.push(`[bg=${part.bg}]`);
        else if (sc.bg && sc.bg !== "auto" && !part.placeText) tags.push(`[bg=${sc.bg}]`);
        if (part.placeText) tags.push(`[spot=${part.placeText}]`);
        if (sc.time && sc.time !== "auto") tags.push(`[time=${sc.time}]`);
        if (pi === 0 && sc.dur > 0) tags.push(`[dur=${sc.dur}]`);
        if (sc.music) tags.push("[music]");
        if (sc.score) tags.push(`[score=${sc.score}]`);
        if (sc.group === "on") tags.push("[group=circle]");
        else if (sc.group === "off") tags.push("[group=off]");
        // the picture: the line's own description (it then comes before the card's place / time: "[showfirst]"),
        // else the one written for the whole scene
        // (the place written in words is read with the picture's words: the studio takes the place from them)
        const peopleWords = (part.people || []).map((name) => [name, cleanPic((part.notes || {})[name])]).filter(([, t]) => t).map(([n, t]) => `${n} ${t}`).join(". ");
        const pic = [part.placeText, part.pic || (pi === 0 ? cleanPic(sc.picture) : ""), peopleWords].filter(Boolean).join(". ");
        if (pic) tags.push(`[show=${pic}]`);
        if (part.pic || part.placeText || (peopleWords && pi > 0)) tags.push("[showfirst]");
        if (sc.ref && !part.pic) tags.push(`[ref=${sc.ref}]`);     // 🎞 the reference frame of this scene
        // the people: the whole card's in its first part; in a later part only the ones who speak there (the new
        // picture may be somewhere else entirely) - plus whoever its description and words name (auto)
        const speaks = new Set(part.lines.map((l) => norm(l.speaker || "")));
        // (👥 a gathering stays together through every part of its card)
        const extra = (part.people || []).map((name) => ({ name, action: (part.does || {})[name] || "idle" }));
        // (✍ what you wrote each of them does: read with the picture's words, and kept for the card)
        const extraNotes = (part.people || []).map((name) => [name, cleanPic((part.notes || {})[name]).replace(/[;=]/g, ",")]).filter(([, t]) => t);
        if (extraNotes.length) tags.push(`[extranote=${extraNotes.map(([n, t]) => `${n}=${t}`).join("; ")}]`);
        const members = [...((pi === 0 && !part.pic) || sc.group === "on" || extra.length ? sc.cast : sc.cast.filter((c) => speaks.has(norm(c.name)))), ...extra];
        if (extra.length) tags.push(`[extra=${extra.map((c) => c.name).join(", ")}]`);
        const castBits = [...(sc.autoCast || part.pic ? ["auto"] : []), ...members.map((c) => c.name + (c.action && c.action !== "idle" ? ":" + c.action : ""))];
        tags.push(`[cast=${castBits.length ? castBits.join(", ") : "none"}]`);
        // 🎬 storyboard: where the people of this part stand, when set by hand
        const standBits = members.filter((c) => c.stand).map((c) => `${c.name}:${c.stand}`);
        if (standBits.length) tags.push(`[stand=${standBits.join(", ")}]`);
        const propBits = [...(sc.autoProps !== false || part.pic ? ["auto"] : []),
          ...(pi === 0 && !part.pic ? sc.props : []).map((p) => p.name + (p.count > 1 ? "*" + p.count : "") + (p.pos && p.pos !== "auto" ? ":" + p.pos : ""))];
        tags.push(`[props=${propBits.length ? propBits.join(", ") : "none"}]`);
        return [tags.join(" "), ...part.lines.map(lineText)].join("\n");
      })].join("\n\n");
    }).join("\n\n");
  }

  // ================================================================ ⏺ record your own voice for a line
  // (the browser asks for the microphone; it works on http://localhost and on the https address - phones need the
  // https one, see enable-phone-mic.ps1). Click ⏺ to start, click again (⏹) to stop; the recording is cleaned a
  // little on the website and used instead of the made voice.
  let recording = null;
  async function recordLine(line, btn) {
    if (recording) { recording.stop(); return; }
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      alert("This browser can't record here. Use the website on this PC (http://localhost…) or its https address on a phone.");
      return;
    }
    let stream;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } }); }
    catch { alert("The microphone is not allowed. Allow it in the browser (the 🔒 / 🎤 sign next to the address) and try again."); return; }
    const chunks = [];
    const rec = new MediaRecorder(stream);
    recording = rec;
    btn.textContent = "⏹";
    btn.classList.add("live");
    btn.title = "Recording… click to stop";
    const stopAt = setTimeout(() => rec.state === "recording" && rec.stop(), 90000);   // at most 90 s
    rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    rec.onstop = async () => {
      clearTimeout(stopAt);
      stream.getTracks().forEach((tr) => tr.stop());
      recording = null;
      btn.textContent = "⏳";
      try {
        const fd = new FormData();
        fd.append("audio", new Blob(chunks, { type: rec.mimeType || "audio/webm" }), "line.webm");
        const r = await fetch("api/recordings", { method: "POST", body: fd });
        const j = await r.json();
        if (!r.ok) throw new Error(j.error || r.status);
        line.rec = j.id;
        renderBoard();
        changed(true);
      } catch (e) {
        alert("⏺ " + e.message);
        renderBoard();
      }
    };
    rec.start();
  }

  // 📁 a sound file of your own for a line (the same clean-up as a recording made with ⏺)
  async function uploadLineSound(line, input) {
    const f = input.files[0];
    input.value = "";
    if (!f) return;
    if (f.size > 15 * 1024 * 1024) { alert("📁 The sound file is too big (15 MB at most)."); return; }
    try {
      const fd = new FormData();
      fd.append("audio", f, f.name);
      const r = await fetch("api/recordings", { method: "POST", body: fd });
      const j = await r.json().catch(() => ({}));
      if (!r.ok || !j.id) throw new Error(j.error || "The sound file could not be read.");
      line.rec = j.id;
      renderBoard();
      changed(true);
    } catch (e) {
      alert("📁 " + e.message);
    }
  }

  // ▶ hear one line as the video will say it (its voice, the "say it as" spelling, 📖 My words)
  let hearing = null;
  const pickedScenes = new Set();     // ☑ the scene cards ticked for "delete several at once"
  async function hearLine(line, btn) {
    if (hearing) { hearing.pause(); hearing = null; }
    if (line.rec) { hearing = new Audio(`recordings/${encodeURIComponent(line.rec)}.wav`); hearing.play().catch(() => alert("The recording could not be played.")); return; }
    if (!(line.say || line.text || "").trim()) { alert("Write the line first."); return; }
    const was = btn.textContent;
    // (the 🤗 Hugging Face voices are made on this PC: about a minute a line, the first one after a start several minutes)
    btn.textContent = form.ttsEngine.value === "indicparler" ? "⏳ Making the voice… about a minute (the first time up to 5 minutes)" : "⏳ Making the voice…";
    btn.disabled = true;
    try {
      const voice = line.voice || (line.speaker === "Narrator" ? form.narratorVoice.value : findChar(line.speaker)?.voice) || "male";
      const r = await fetch("api/voices/line", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: line.text || "", say: cleanSay(line.say), voice, language: form.language.value, engine: form.ttsEngine.value }) });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || "The line could not be spoken.");
      const url = URL.createObjectURL(await r.blob());
      hearing = new Audio(url);
      hearing.onended = () => URL.revokeObjectURL(url);
      await hearing.play();
    } catch (e) {
      alert("▶ " + e.message);
    } finally {
      btn.textContent = was;
      btn.disabled = false;
    }
  }

  // ================================================================ storyboard UI
  const board = $("#board");
  // the microphone drawn inside a text box (at its right end, like in a search bar)
  const MIC_SVG = `<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" focusable="false">
    <rect class="m1" x="8.5" y="2.5" width="7" height="12" rx="3.5"/>
    <path class="m2" d="M5.5 11a6.5 6.5 0 0 0 13 0" fill="none" stroke-width="2" stroke-linecap="round"/>
    <path class="m3" d="M12 17.5V21M8.5 21h7" fill="none" stroke-width="2" stroke-linecap="round"/></svg>`;

  function renderBoard() {
    queueMicrotask(bulkBar);          // (the "ticked scenes" bar follows the cards)
    board.innerHTML = scenes.map((sc, i) => sceneHtml(sc, i)).join("");
    requestAnimationFrame(() => $$("textarea[data-k=lineText]", board).forEach(autoGrow));
    updateCount();
    syncAutoBar();
  }

  // ================================================================ ✨ Auto design (the computer decides from the story)
  // The bar above the scene cards switches the three auto choices for the whole story; every scene card also has
  // its own ✨ Auto chips / "✨ Auto" place. The choosing itself is done by the server (Services/ScenePlanner.cs).
  let lastPlan = null;          // what the server planned for the scene cards as they are now
  const planFor = (i) => (lastPlan && lastPlan.scenes.length === scenes.length ? lastPlan.scenes[i] : null);
  const autoBox = { places: $("#autoPlaces"), people: $("#autoPeople"), things: $("#autoThings") };

  // switching Auto off keeps what the computer chose so far - as your own choices, to change by hand
  function freezeAuto(i, what) {
    const s = scenes[i], p = planFor(i);
    if (!s || !p) return;
    const a = p.auto || {};
    if (what === "cast") for (const name of a.cast || []) {
      if (s.cast.some((c) => norm(c.name) === norm(name))) continue;
      const pc = p.cast.find((c) => c.name === name);
      s.cast.push({ name, action: pc?.action || "idle" });
      if (pc && !findChar(name)) { standIns[name] = pc.base; syncStandIns(); }   // a designed character keeps its body
    }
    if (what === "props") for (const name of a.props || [])
      if (!s.props.some((x) => x.name === name)) s.props.push({ name, pos: "auto", count: 1 });
    if (what === "place") {
      if (s.bg === "auto" && p.background && p.background !== "image") s.bg = p.background;
      if (s.time === "auto" && p.time) s.time = p.time;
    }
  }

  function syncAutoBar() {
    const set = (el, flags) => {
      const on = flags.filter(Boolean).length;
      el.checked = on > 0 && on === flags.length;
      el.indeterminate = on > 0 && on < flags.length;      // some scenes auto, some by hand
    };
    set(autoBox.places, scenes.map((s) => s.bg === "auto" && s.time === "auto"));
    set(autoBox.people, scenes.map((s) => !!s.autoCast));
    set(autoBox.things, scenes.map((s) => s.autoProps !== false));
  }

  function autoBarChange(kind, on) {
    if (kind === "places") {
      const own = scenes.filter((s) => s.bg !== "auto" || s.time !== "auto").length;
      if (on && own && !confirm(`Let the computer choose the place and time of every scene from the story?\nYour own choices in ${own} scene${own === 1 ? "" : "s"} are replaced (↶ Undo brings them back).`)) return syncAutoBar();
      scenes.forEach((s, i) => { if (on) { s.bg = "auto"; s.time = "auto"; } else freezeAuto(i, "place"); });
    } else if (kind === "people") scenes.forEach((s, i) => { if (!on) freezeAuto(i, "cast"); s.autoCast = on; });
    else scenes.forEach((s, i) => { if (!on) freezeAuto(i, "props"); s.autoProps = on; });
    renderBoard();
    changed(true);
  }
  autoBox.places.addEventListener("change", (e) => autoBarChange("places", e.target.checked));
  autoBox.people.addEventListener("change", (e) => autoBarChange("people", e.target.checked));
  autoBox.things.addEventListener("change", (e) => autoBarChange("things", e.target.checked));

  // under the bar: everything the computer chose for this story
  function autoSummary(p) {
    const places = new Set(), people = new Set(), things = new Set();
    for (const s of p.scenes) {
      const a = s.auto || {};
      if (a.bg) places.add(label(placeList(), s.background));
      (a.cast || []).forEach((x) => people.add(x));
      (a.props || []).forEach((x) => things.add(label(propList(), x)));
    }
    const few = (set) => { const l = [...set]; return esc(l.slice(0, 8).join(", ")) + (l.length > 8 ? ` +${l.length - 8} more` : ""); };
    const bits = [];
    if (places.size) bits.push(`🏞 <b>${few(places)}</b>`);
    if (people.size) bits.push(`🧑 <b>${few(people)}</b>`);
    if (things.size) bits.push(`🪔 <b>${few(things)}</b>`);
    const el = $("#autoSummary");
    el.innerHTML = bits.length ? "The computer chose for this story: " + bits.join(" · ") : "";
    el.classList.toggle("hidden", !bits.length);
  }

  function sceneHtml(sc, i) {
    const places = [{ id: "auto", label: "✨ Auto – from the story" }, ...placeList()];
    const bgOpts = optionsHtml(places.some((o) => o.id === sc.bg) ? places : [...places, { id: sc.bg, label: sc.bg }], sc.bg);
    const timeOpts = optionsHtml([{ id: "auto", label: "✨ Auto" }, ...options.times], sc.time);
    const autoChip = (key, on, what) => `<label class="autochip ${on ? "on" : ""}" title="On: the computer also adds the ${what} the words of this scene mention (word lists on this PC, no AI). What you add yourself always stays. Off: only what is on this card (what the computer chose so far is kept as chips you can remove).">
      <input type="checkbox" data-k="${key}" data-s="${i}" ${on ? "checked" : ""} /> ✨ Auto</label>`;
    const cast = sc.cast.map((c, ci) => {
      const ch = findChar(c.name);
      const acts = options.actions.filter((a) => !ch || !isAnimal(ch.base) || !["wave", "namaste", "clap", "point", "think", "bow"].includes(a.id));
      return `<span class="castchip ${ch ? "" : "unknown"}" title="${ch ? esc(ch.description || "") : "Not in the library – a default look is used"}">
        ${ch?.previewUrl ? `<img src="${esc(ch.previewUrl)}" alt="" />` : `<span class="mini">${EMOJI[ch?.base] || "❔"}</span>`}
        <b>${esc(c.name)}</b>
        <select data-k="castAction" data-s="${i}" data-c="${ci}" aria-label="Movement of ${esc(c.name)}">${optionsHtml(acts, c.action)}</select>
        <select data-k="castStand" data-s="${i}" data-c="${ci}" aria-label="Where ${esc(c.name)} stands" title="🎬 Where ${esc(c.name)} stands in this scene. Auto = the computer places them side by side. Choose a place to put them there yourself; everybody then turns toward the others.">${optionsHtml([{ id: "", label: "📍 Auto place" }, ...STANDS.map((x) => ({ id: x.id, label: "📍 " + x.label }))], c.stand || "")}</select>
        ${ch && !isAnimal(ch.base) ? `<span class="infield dressfield"><input type="text" class="dress" data-k="castDress" data-s="${i}" data-name="${esc(c.name)}"
          value="${esc(looks[c.name]?.dress || "")}" maxlength="200" placeholder="👗 Clothes – e.g. red saree" aria-label="Clothes of ${esc(c.name)}"
          title="Write the clothes in your own words, e.g. “red saree with gold border”, “white kurta and black pajama”, “royal robe with crown”. Press Enter. Used in the whole video." />
          <button type="button" class="micbtn" data-k="dressMic" data-s="${i}" data-name="${esc(c.name)}" title="Say the clothes (microphone)" aria-label="Say the clothes of ${esc(c.name)}">${MIC_SVG}</button></span>` : ""}
        ${ch && !isAnimal(ch.base) ? `<button type="button" class="x look ${looks[c.name] ? "on" : ""}" data-k="look" data-s="${i}" data-name="${esc(c.name)}"
          title="${looks[c.name] ? "Look changed for this video – click to edit" : "Change hair / clothes / extras / size for this video only"}">🎨</button>` : ""}
        <button type="button" class="x" data-k="castDel" data-s="${i}" data-c="${ci}" title="Remove">×</button></span>`;
    }).join("");
    const addChar = `<select class="adder" data-k="castAdd" data-s="${i}"><option value="">＋ Add character…</option>
      ${["people", "animals", "birds"].map((g) => `<optgroup label="${g[0].toUpperCase() + g.slice(1)}">${characters
        .filter((c) => kindOf(c.base) === g && !sc.cast.some((x) => norm(x.name) === norm(c.name)))
        .map((c) => `<option value="${esc(c.name)}">${EMOJI[c.base] || ""} ${esc(c.name)}</option>`).join("")}</optgroup>`).join("")}</select>`;
    const props = sc.props.map((p, pi) => `<span class="propchip">${esc(label(propList(), p.name))}${p.count > 1 ? " ×" + p.count : ""}
        <select data-k="propPos" data-s="${i}" data-p="${pi}" aria-label="Position">${optionsHtml(options.propPositions, p.pos)}</select>
        <button type="button" class="x" data-k="propDel" data-s="${i}" data-p="${pi}" title="Remove">×</button></span>`).join("");
    const addProp = `<select class="adder" data-k="propAdd" data-s="${i}"><option value="">＋ Add object…</option>${optionsHtml(propList(), "")}</select>`;
    const speakers = [{ id: "Narrator", label: "🎙 Narrator" }, ...sc.cast.map((c) => ({ id: c.name, label: c.name }))];
    const lineActs = [{ id: "", label: "— same —" }, ...options.actions];
    const lines = sc.lines.map((l, li) => {
      const sp = speakers.some((s) => s.id === l.speaker) ? speakers : [...speakers, { id: l.speaker, label: l.speaker }];
      const autoVoice = l.speaker === "Narrator" ? form.narratorVoice.value : (findChar(l.speaker)?.voice || "");
      const voiceOpts = [{ id: "", label: "🔊 Auto" + (autoVoice ? " – " + label(options.voices, autoVoice).split(" – ")[0] : "") },
        ...engineVoices(l.voice).map((v) => ({ id: v.id, label: "🔊 " + v.label }))];
      return `<div class="ln">
        <span class="lnwho"><select data-k="lineSpeaker" data-s="${i}" data-l="${li}" aria-label="Who speaks" title="Who says this line: the narrator (tells the story, nobody's mouth moves), somebody in the scene, another character from your library, or a new name – the computer designs that person">${optionsHtml(sp, l.speaker)}
          <optgroup label="Other characters">${characters.filter((c) => !sc.cast.some((x) => norm(x.name) === norm(c.name)))
            .map((c) => `<option value="${esc(c.name)}">${EMOJI[c.base] || ""} ${esc(c.name)}</option>`).join("")}</optgroup>
          <option value="__new">✏ Another name…</option></select>
          <select data-k="lineVoice" data-s="${i}" data-l="${li}" aria-label="Voice of this line" title="The voice of this line. Auto = ${l.speaker === "Narrator" ? "the narrator voice chosen at the top" : "this character's own voice (set by the kind of person the story names)"}. Choose another one to let a man tell one part and a woman the next, or to give a character a voice of your choice.">${optionsHtml(voiceOpts, l.voice || "")}</select>
          <button type="button" class="x lnplay" data-k="lineVoicePlay" data-s="${i}" data-l="${li}" title="Hear this voice" aria-label="Hear this voice">▶</button></span>
        <select data-k="lineAction" data-s="${i}" data-l="${li}" aria-label="Movement while speaking" ${l.speaker === "Narrator" ? "disabled" : ""}>${optionsHtml(lineActs, l.action)}</select>
        <select data-k="lineTone" data-s="${i}" data-l="${li}" aria-label="How it is said" title="How it is said: the voice gets faster / slower, higher / lower, louder / softer">${optionsHtml(TONES, l.tone || "")}</select>
        <div class="infield"><textarea rows="1" data-k="lineText" data-s="${i}" data-l="${li}" placeholder="What does ${esc(l.speaker)} say?">${esc(l.text)}</textarea>
          <button type="button" class="micbtn" data-k="lineMic" data-s="${i}" data-l="${li}" title="Speak this line (microphone) – it is typed for you" aria-label="Speak this line">${MIC_SVG}</button></div>
        <span class="lnend">${l.rec
          ? `<button type="button" class="x rec on" data-k="lineRecPlay" data-s="${i}" data-l="${li}" title="Your own voice is used for this line – play it">▶</button>
             <button type="button" class="x" data-k="lineRecDel" data-s="${i}" data-l="${li}" title="Use the made voice again">⏺✕</button>`
          : `<button type="button" class="x rec" data-k="lineRec" data-s="${i}" data-l="${li}" title="Record your own voice for this line (click again to stop)">⏺</button>`}
        <button type="button" class="x" data-k="lineUp" data-s="${i}" data-l="${li}" title="Move this line up" ${li === 0 ? "disabled" : ""}>↑</button>
        <button type="button" class="x" data-k="lineDown" data-s="${i}" data-l="${li}" title="Move this line down" ${li === sc.lines.length - 1 ? "disabled" : ""}>↓</button>
        <button type="button" class="x" data-k="lineDel" data-s="${i}" data-l="${li}" title="Delete line">×</button></span>
        <div class="lnpic"><span class="lnpic-label" title="Describe the picture for this line – in plain words, or like a prompt for a picture AI (“wide shot, dark village at night, old man walking in from the left, a ghost on the right behind the banyan tree, no other people”). It is not spoken. What you write here is what is drawn: the place, the time of day, WHO is in the picture and what they do, where each one stands (left / right / middle), which objects and where (in front / behind / far away), and the camera (wide shot, whole body, waist up, close-up of …). “no …” / “without …” leaves things out. People and objects the lines only talk about are then not added. It holds from this line until a later line describes another picture. Leave it empty to keep the picture as it is.">🖼 Picture for this line</span>
          <textarea rows="1" data-k="linePicture" data-s="${i}" data-l="${li}"
            placeholder="optional – plain words or a prompt, e.g. “wide shot, evening, a dead canal with a broken ghat, an old boatman sitting on the left, no other people”">${esc(l.picture || "")}</textarea>
          <label class="ghost small lnimg-add" title="Attach pictures to this line (PNG or JPEG, one or several). The whole picture is redrawn as a cartoon drawing – every object and person in it stays – and that drawing is animated for this line; whoever speaks stands in it. Other ways (reference only, show the picture itself) are in the box that appears next to it.">📎 Add picture(s)
            <input type="file" accept=".png,.jpg,.jpeg,image/png,image/jpeg" multiple hidden data-k="lineImgAdd" data-s="${i}" data-l="${li}" /></label></div>
        <div class="lnpic lnplace ${l.place || l.placeText ? "on" : ""}"><span class="lnpic-label" title="Where THIS line happens, when it is somewhere else than the scene: choose a place, or write it in your own words. From this line on the picture shows that place (until a later line names another).">📍 Place for this line</span>
          <select data-k="linePlace" data-s="${i}" data-l="${li}" aria-label="Place for this line">${optionsHtml([{ id: "", label: "— the scene's place —" }, ...placeList()], l.place || "")}</select>
          <input type="text" class="lnsfx" data-k="linePlaceText" data-s="${i}" data-l="${li}" maxlength="300" value="${esc(l.placeText || "")}" aria-label="The place of this line in your own words"
            placeholder="✍ or write the place: an old temple by the river at dusk"
            title="Describe the place of this line in your own words - the studio chooses and draws the place from them (the kind of place, the time of day, the things that stand there)." /></div>
        <div class="lnpic lnpeople ${(l.people || []).length ? "on" : ""}"><span class="lnpic-label" title="More people who are in the picture for THIS dialogue (and the ones after it, until another dialogue changes the picture) - besides the people of the scene. They stand with the others; give them their own dialogue to let them speak.">👥 People in this line</span>
          ${(l.people || []).map((n, pi) => `<div class="lnperson"><span class="lnchip">${esc(n)} <button type="button" class="x" data-k="linePeopleDel" data-s="${i}" data-l="${li}" data-p="${pi}" title="Take ${esc(n)} out of this dialogue">×</button></span>
            <select data-k="linePeopleDo" data-s="${i}" data-l="${li}" data-name="${esc(n)}" aria-label="What ${esc(n)} does" title="What ${esc(n)} does in this dialogue">${optionsHtml(options.actions, (l.peopleDo || {})[n] || "idle")}</select>
            <input type="text" class="lnsfx" data-k="castDress" data-s="${i}" data-name="${esc(n)}" maxlength="200" value="${esc(looks[n]?.dress || "")}" aria-label="Clothes of ${esc(n)}"
              placeholder="👗 clothes: white dhoti, red gamchha" title="The clothes of ${esc(n)} in your own words. Press Enter. A character wears the same clothes in the whole video." />
            <input type="text" class="lnsfx" data-k="linePeopleNote" data-s="${i}" data-l="${li}" data-name="${esc(n)}" maxlength="200" value="${esc((l.peopleNote || {})[n] || "")}" aria-label="What ${esc(n)} does, in your own words"
              placeholder="✍ what ${esc(n)} does: carries a sack, stands at the door" title="Write what ${esc(n)} does here in your own words. The studio reads it with the picture's words: what it knows how to draw (carrying, sitting, a thing in the hand, where they stand) is drawn." /></div>`).join("")}
          <select data-k="linePeopleAdd" data-s="${i}" data-l="${li}" aria-label="Add a person to this dialogue"><option value="">➕ Add a person…</option>${characters.filter((c) => !sc.cast.some((x) => norm(x.name) === norm(c.name)) && !(l.people || []).some((n) => norm(n) === norm(c.name)))
            .map((c) => `<option value="${esc(c.name)}">${EMOJI[c.base] || ""} ${esc(c.name)}</option>`).join("")}</select>
          <input type="text" class="lnsfx" data-k="linePeopleText" data-s="${i}" data-l="${li}" maxlength="120" aria-label="Add people by name" placeholder="✍ or type names, divided by commas, and press Enter"
            title="Type the names of the people to add (your characters, or new names - a new name gets a stand-in body), divided by commas, then press Enter." /></div>
        <div class="lnpic lnact ${l.act && (l.act.verb || l.act.text) ? "on" : ""}"><span class="lnpic-label" title="What one does TO another - or to a thing - during this dialogue: fighting, pushing, pulling, giving … and what the other one does then. Choose it, or write it in the box and press Enter (the choices are filled in from your words).">🤼 Who does what to whom</span>
          ${(() => { const names = [...new Set([...sc.cast.map((c) => c.name), ...(l.people || [])])]; const a = l.act || {};
            const who = [{ id: "", label: l.speaker && l.speaker !== "Narrator" ? l.speaker + " (speaks)" : "— who —" }, ...names.filter((n) => norm(n) !== norm(l.speaker || "")).map((n) => ({ id: n, label: n }))];
            const to = [{ id: "", label: "— whom / what —" }, ...names.map((n) => ({ id: n, label: n })), ...sc.props.map((p) => ({ id: "the " + p.name, label: "🪔 the " + p.name }))];
            return `<select data-k="lineActWho" data-s="${i}" data-l="${li}" aria-label="Who does it">${optionsHtml(who, a.who || "")}</select>
          <select data-k="lineActVerb" data-s="${i}" data-l="${li}" aria-label="Does what">${optionsHtml(ACT_VERBS, a.verb || "")}</select>
          <select data-k="lineActTo" data-s="${i}" data-l="${li}" aria-label="To whom or what">${optionsHtml(to.some((x) => x.id === (a.to || "")) ? to : [...to, { id: a.to, label: a.to }], a.to || "")}</select>
          <select data-k="lineActReact" data-s="${i}" data-l="${li}" aria-label="What the other one does" title="What the other one does then">${optionsHtml(ACT_REACTS, a.react || "")}</select>
          <input type="text" class="lnsfx" data-k="lineActText" data-s="${i}" data-l="${li}" maxlength="300" value="${esc(a.text || "")}" aria-label="Who does what to whom, in your own words"
            placeholder="✍ or write it: Ramu pushes Gopal; Gopal falls   ·   Mina pulls the cart"
            title="Write it in your own words with the names of the people of this scene, and press Enter: the choices on the left are filled in from it. English, Bengali or Hindi." />`; })()}</div>
        <div class="lnpic lnsnd ${l.snd ? "on" : ""}"><span class="lnpic-label" title="A sound for THIS line: footsteps while somebody walks, the breath of a sleeper, a laugh, a jump … 'during' sounds play all through the line, 'after' sounds once when the line has been spoken.">🔔 Sound for this line</span>
          <select data-k="lineSnd" data-s="${i}" data-l="${li}" aria-label="Sound for this line">${optionsHtml(LINE_SOUNDS, l.snd || "")}</select>
          <input type="text" class="lnsfx" data-k="lineSfx" data-s="${i}" data-l="${li}" maxlength="600" value="${esc(l.sfx || "")}" aria-label="Sounds of this line in your own words"
            placeholder="✍ or write it: walking from “first word” to “last word”; rest laughing"
            title="Write which sound belongs to which part of THIS line. One direction per part, divided by ; – name the sound (walking, running, sleeping, laughing, crying, jump, clap, thud, heartbeat …, also in Bengali or Hindi) and the words of the line it runs between, best in quotes.&#10;&#10;Examples:&#10;walking from “আমি” to “যাই”; rest laughing&#10;jump after “গেল”&#10;sleeping&#10;&#10;A word that is not in the line is left out and named in the video's log." /></div>
        <details class="lnmore" data-s="${i}" data-l="${li}" ${l._more || (l.say || Math.abs(l.lip || 0) >= 0.005 || l.shot || l.pause > 0 || Object.values(l.does || {}).some(Boolean)) ? "open" : ""}>
          <summary title="The voice, the camera, a pause and a sound for THIS line only. Leave it closed and the computer decides.">⚙ More for this line <span class="lnmore-set">${[l.say ? "🔊 own spelling" : "", Math.abs(l.lip || 0) >= 0.005 ? "👄 mouth moved" : "", l.shot ? "🎥 camera" : "", l.pause > 0 ? "⏸ pause" : "", Object.values(l.does || {}).some(Boolean) ? "🎬 others act" : ""].filter(Boolean).join(" · ") || "voice · camera · pause"}</span></summary>
        <div class="lnshot lnsound ${l.say || Math.abs(l.lip || 0) >= 0.005 ? "on" : ""}"><span class="lnpic-label" title="🔊 Sound of this line, set by hand. Nothing here changes the words on screen: the subtitle keeps the line as you wrote it.">🔊 Sound of this line</span>
          <input type="text" class="lnsay" data-k="lineSay" data-s="${i}" data-l="${li}" maxlength="4000" value="${esc(l.say || "")}"
            placeholder="Say it as… (optional) – the spelling the voice should read, e.g. আচার্যি for Acharyi"
            title="When the voice says a word of this line wrongly, write the whole line here the way it should SOUND (in Bengali / Hindi letters works best). The voice reads this instead; the subtitle keeps the line above. For a word that is wrong in every line use ⚙ Settings → My words instead." aria-label="How the voice should read this line" />
          <button type="button" class="ghost small" data-k="lineHear" data-s="${i}" data-l="${li}" title="Hear this line now, exactly as the video will say it (its voice, your spelling). Change the spelling and listen again until it sounds right.">▶ Hear the line</button>
          <label class="ghost small lnimg-add" title="Use a sound file of your own for this line instead of the made voice (MP3, WAV, M4A, OGG – at most 90 seconds). It is cleaned a little, like a recording made with ⏺.">📁 Use my sound file
            <input type="file" accept="audio/*,.mp3,.wav,.m4a,.ogg,.aac,.flac,.webm" hidden data-k="lineRecFile" data-s="${i}" data-l="${li}" /></label>
          <label class="lnpause" title="When the lips of this line move too early or too late in the finished video, move them here. Minus = the mouth moves earlier, plus = later. 40 is one frame at 24 frames a second; try -80 or 80 first. Empty = the computer's timing.">👄 Mouth
            <input type="number" min="-500" max="500" step="20" data-k="lineLip" data-s="${i}" data-l="${li}" value="${Math.abs(l.lip || 0) >= 0.005 ? Math.round(l.lip * 1000) : ""}" placeholder="0" /> ms ${l.lip < -0.004 ? "earlier" : l.lip > 0.004 ? "later" : ""}</label></div>
        <div class="lnshot ${l.shot || l.pause > 0 || Object.values(l.does || {}).some(Boolean) ? "on" : ""}"><span class="lnpic-label" title="🎬 Storyboard: set the picture of this line yourself. The camera stays as you choose from this line until the next line starts. Leave everything on Auto and the computer plans the shot as before.">🎬 Shot for this line</span>
          <select data-k="lineShot" data-s="${i}" data-l="${li}" aria-label="Camera of this line" title="What the camera shows while this line is spoken">${optionsHtml([{ id: "", label: "🎥 Auto camera" }, ...SHOTS.map((x) => ({ id: x.id, label: "🎥 " + x.label }))], l.shot || "")}</select>
          ${l.shot && l.shot !== "wide" && sc.cast.length ? `<select data-k="lineShotOn" data-s="${i}" data-l="${li}" aria-label="Whom the camera shows" title="Whom the camera looks at. The speaker is the usual choice; pick somebody else to show the one who listens.">${optionsHtml([{ id: "", label: l.speaker === "Narrator" ? "on the first person" : "on " + l.speaker + " (speaks)" },
            ...sc.cast.filter((c) => norm(c.name) !== norm(l.speaker)).map((c) => ({ id: c.name, label: "on " + c.name }))], sc.cast.some((c) => norm(c.name) === norm(l.shotOn || "")) ? l.shotOn : "")}</select>` : ""}
          <label class="lnpause" title="Seconds of silence after this line. The picture holds and the people keep acting.">⏸ Pause after
            <input type="number" min="0" max="15" step="0.5" data-k="linePause" data-s="${i}" data-l="${li}" value="${l.pause > 0 ? l.pause : ""}" placeholder="0" /> s</label>
          ${sc.cast.filter((c) => norm(c.name) !== norm(l.speaker)).map((c) => `<label class="lndo" title="What ${esc(c.name)} does while this line is spoken">${esc(c.name)}
            <select data-k="lineDo" data-s="${i}" data-l="${li}" data-name="${esc(c.name)}" aria-label="What ${esc(c.name)} does during this line">${optionsHtml(lineActs, (l.does || {})[c.name] || "")}</select></label>`).join("")}</div>
        </details>
        ${(l.imgs || []).length ? `<div class="lnimgs">${l.imgs.map((id, ii) => `<span class="lnimg"><img src="api/linepics/${esc(id)}" alt="Picture ${ii + 1}" loading="lazy" />
            <b>${ii + 1}</b>
            ${ii > 0 ? `<button type="button" class="x" data-k="lineImgUp" data-s="${i}" data-l="${li}" data-i="${ii}" title="Show this picture earlier">←</button>` : ""}
            <button type="button" class="x" data-k="lineImgDel" data-s="${i}" data-l="${li}" data-i="${ii}" title="Take this picture off the line">×</button></span>`).join("")}
          <select data-k="lineCam" data-s="${i}" data-l="${li}" aria-label="Camera on the pictures" title="How the camera shows your picture(s) while this line is spoken. They are always your own files, never redrawn – in every cartoon type, also Realistic.">
            ${[["", aiPictures ? "🤖 AI reads the picture – the studio draws every person and thing in it itself and animates them with lip-sync (your ⚙ Settings)"
                : "🎨 Redraw it as animation – the whole picture as a cartoon drawing, nothing left out; the people who speak act inside it"],
              ...(aiPictures ? [["redraw", "🎨 Without AI: redraw the whole picture as a cartoon drawing and animate it"]] : []),
              ["reference", "📐 Reference only – the studio draws its own scene from the picture's time, place, light and colours"],
              ["angles", "🎥 Show the picture itself – different angles (whole, then closer on its parts)"], ["whole", "🖼 Show the picture itself – whole, all the time"], ["in", "🔍 Slowly closer"], ["out", "↔ Start close, pull back"], ["left", "← Travel to the left"], ["right", "→ Travel to the right"],
              ["scene", "🎭 Use it as the place – the people of this line act and speak in front of it"]]
              .map(([v, t]) => `<option value="${v}" ${(l.cam || "") === v ? "selected" : ""}>${t}</option>`).join("")}</select>
          <span class="muted small-text">${!l.cam && aiPictures ? "AI is on (⚙ Settings): the picture is sent to Google's AI once; it lists every person, animal and thing in it, and the studio draws and animates that scene itself. If the AI cannot be reached, the picture is redrawn without AI."
            : !l.cam || l.cam === "redraw" ? "The whole picture is redrawn as a cartoon drawing (every object and person in it stays) and animated: moving camera, swaying leaves, flickering lights, drifting mist. Whoever speaks on this card stands in it with moving lips."
            : l.cam === "reference" ? "The picture is a reference: the scene is drawn by the studio from your words, in this picture's light. It is not put into the video."
            : l.cam === "scene" ? "The picture is the place; the people of this line act in front of it."
            : "The picture itself fills the screen while this line is spoken."}</span></div>` : ""}</div>`;
    }).join("");
    return `<section class="sc" data-scene="${i}">
      <div class="sc-head"><b><input type="checkbox" class="scpick" data-pick="${i}" ${pickedScenes.has(sc) ? "checked" : ""} title="Tick this scene – the ticked scenes can be deleted together (bar above the scene cards)" aria-label="Tick scene ${i + 1}"> Scene ${i + 1}<span class="est" data-est="${i}">≈ ${Math.round(estScene(sc))} s</span></b>
        <div class="tools">
          ${previewCtrls.has(sc)
            ? `<button type="button" class="ghost small danger" data-k="preview" data-s="${i}" title="Stop drawing this preview">✕ Cancel preview</button>`
            : `<button type="button" class="ghost small" data-k="preview" data-s="${i}">🖼 Preview</button>`}
          <button type="button" class="ghost small" data-k="up" data-s="${i}" ${i === 0 ? "disabled" : ""} title="Move up">↑</button>
          <button type="button" class="ghost small" data-k="down" data-s="${i}" ${i === scenes.length - 1 ? "disabled" : ""} title="Move down">↓</button>
          <button type="button" class="ghost small" data-k="dup" data-s="${i}" title="Copy scene">⧉</button>
          <button type="button" class="ghost small danger" data-k="del" data-s="${i}" title="Delete scene">✕</button>
        </div></div>
      <div class="sc-body">
        <div class="sc-row three">
          <label>Place <select data-k="bg" data-s="${i}">${bgOpts}</select></label>
          <label>Time <select data-k="time" data-s="${i}">${timeOpts}</select></label>
          <label title="The background music under this scene. Auto = the choice for the whole video (Music and sounds, at the top).">🎼 Music of this scene <select data-k="score" data-s="${i}">${optionsHtml(SCENE_SCORES, sc.score || "")}</select></label>
          <label class="musicswitch" title="Everybody in this scene dances on the beat of the uploaded song">
            <input type="checkbox" data-k="music" data-s="${i}" ${sc.music ? "checked" : ""} /> 🎵 Dance to the music</label>
          <label title="Minimum length of the scene. Longer than the dialogue = the characters keep moving (e.g. walking) without talking.">Length (seconds)
            <input type="number" min="0" max="120" step="1" data-k="dur" data-s="${i}" value="${sc.dur || ""}" placeholder="Auto" /></label>
        </div>
        ${sc.ref ? `<div class="scref"><img src="api/linepics/${esc(sc.ref)}" alt="Reference frame" loading="lazy" />
          <span class="muted small-text">🎞 <b>Reference frame</b> – this scene is drawn by the studio in this frame's time of day, light, colours and layout. The frame itself is never shown in your video.</span>
          <button type="button" class="x" data-k="refDel" data-s="${i}" title="Take the reference frame off this scene">×</button></div>` : ""}
        <div><div class="sc-label">Characters in this scene & what they do</div><div class="chips">${autoChip("autoCast", !!sc.autoCast, "people and animals")}${cast}
          <button type="button" class="ghost small pickbtn" data-k="pick" data-s="${i}">🧑‍🎨 Choose characters</button>${addChar}</div></div>
        <div class="sc-row"><label title="How the people of this scene stand. In a ring = they gather round (in a shop, in the forest, anywhere), face each other and talk together: whoever has a line speaks with moving lips, the others murmur among themselves in between, and a soft murmur of voices is added to the sound. Give each person a line of their own below (＋ 🗣 Character line) – 4 lines for 4 people. Auto = a ring when the words say people gathered / whispered and three or more are there.">👥 How they stand
            <select data-k="group" data-s="${i}">
              <option value="" ${!sc.group ? "selected" : ""}>✨ Auto (a ring when the story says they gathered)</option>
              <option value="on" ${sc.group === "on" ? "selected" : ""}>👥 Gathered in a ring – talking / murmuring together</option>
              <option value="off" ${sc.group === "off" ? "selected" : ""}>In a row (never a ring)</option></select></label></div>
        <div><div class="sc-label">Objects</div><div class="chips">${autoChip("autoProps", sc.autoProps !== false, "objects")}${props}${addProp}</div></div>
        <div class="autonote hidden" data-autonote="${i}" aria-live="polite"></div>
        <div class="scopen"><div class="sc-label">🎬 How this scene opens – before anybody speaks <span class="muted small-text">(optional – a silent picture, then the dialogues start)</span></div>
          <div class="scopen-row"><input type="text" data-k="sceneOpening" data-s="${i}" maxlength="600" value="${esc(sc.opening || "")}" aria-label="How this scene opens"
              placeholder="e.g. “early morning, mist over the river, a boat tied at the ghat, birds flying” – shown first, then the dialogues"
              title="Describe the picture the scene starts with. It is shown for the seconds on the right with nobody speaking; then the first dialogue begins. Leave it empty and the scene starts with its first dialogue." />
            <label title="How long the opening picture is shown before the first dialogue">for <input type="number" min="1" max="30" step="0.5" data-k="sceneOpenDur" data-s="${i}" value="${sc.openDur || 3}" /> s</label></div></div>
        <div><div class="sc-label">🖼 What should the picture show – for the whole scene? <span class="muted small-text">(optional – not spoken; a line below can have its own picture)</span></div>
          <textarea rows="2" class="scpicture" data-k="scenePicture" data-s="${i}"
            placeholder="Describe the picture of this scene in your own words, e.g. “a village at evening, a dead canal with an old broken ghat, two huts, a banyan tree, an old boatman sitting”. The place, time, people and objects are chosen from this first – then from the lines."
            title="Your own description of what this scene should look like. It is not read aloud. The computer takes the place, the time of day, the people and the objects from it before it looks at the lines. What you choose in the boxes above still wins.">${esc(sc.picture || "")}</textarea></div>
        <div><div class="sc-label">Dialogue</div><div class="lines">${lines}</div>
          <div class="row wrap" style="margin-top:6px">
            <button type="button" class="ghost small" data-k="lineAddNarr" data-s="${i}" title="A line the narrator reads (describes what happens). Add as many as you like, in any order with the characters' lines: narrator, character, narrator again …">＋ 🎙 Narrator line</button>
            <button type="button" class="ghost small" data-k="lineAdd" data-s="${i}" title="A line a character says. Pick who says it in the first box of the line.">＋ 🗣 Character line</button>
            <span class="muted small-text">Narrator and characters can take turns in any order – use ↑ ↓ to move a line.</span></div></div>
      </div></section>`;
  }

  // 🤖 Is the optional AI for attached pictures on (⚙ Settings: a Google AI Studio key + the switch)? Only changes
  // what the first choice of a picture's box says; the server decides what really happens.
  let aiPictures = false;
  async function loadAiPictures() {
    try {
      const was = aiPictures;
      aiPictures = !!(await (await fetch("api/settings/ai")).json()).active;
      if (was !== aiPictures && scenes.some((s) => s.lines.some((l) => (l.imgs || []).length))) renderBoard();
    } catch { /* treated as off */ }
  }
  loadAiPictures();
  document.addEventListener("keys:changed", loadAiPictures);
  document.addEventListener("ai:changed", loadAiPictures);
  // (⚙ Settings → My words → "find the words of my story the studio does not know" reads the story from here)
  window.avsStoryText = () => toScript(scenes);

  // 📎 Pictures attached to a line (PNG / JPEG, one or many): sent to the website once, the line keeps their ids
  // ("{img:…}" in the script). The video shows exactly these files while the line is spoken.
  async function attachLinePictures(line, files, btn) {
    if (!line || !files.length) return;
    line.imgs = line.imgs || [];
    const problems = [];
    btn?.classList.add("busy");
    for (const f of files) {
      if (line.imgs.length >= 12) { problems.push("A line can have up to 12 pictures – the rest were not added."); break; }
      if (!/\.(png|jpe?g)$/i.test(f.name) && !/^image\/(png|jpeg)$/.test(f.type)) { problems.push(`${f.name}: only PNG and JPEG pictures can be attached.`); continue; }
      try {
        const fd = new FormData();
        fd.append("picture", f, f.name);
        const r = await fetch("api/linepics", { method: "POST", body: fd });
        const j = await r.json().catch(() => ({}));
        if (!r.ok || !j.id) { problems.push(`${f.name}: ${j.error || "could not be added."}`); continue; }
        line.imgs.push(j.id);
      } catch { problems.push(`${f.name}: the website could not be reached.`); }
    }
    renderBoard();
    changed(true);
    if (problems.length) alert(problems.join("\n"));
  }

  function autoGrow(t) {
    t.style.height = "auto";
    t.style.height = Math.min(220, t.scrollHeight + 2) + "px";
  }

  board.addEventListener("input", (e) => {
    const t = e.target;
    if (t.dataset.k === "dur") {
      scenes[+t.dataset.s].dur = Math.max(0, Math.min(120, parseFloat(t.value) || 0));
      changed(false);
      return;
    }
    if (t.dataset.k === "lineText") {
      scenes[+t.dataset.s].lines[+t.dataset.l].text = t.value;
      autoGrow(t);
      changed(false);
    }
    if (t.dataset.k === "lineSay") {
      scenes[+t.dataset.s].lines[+t.dataset.l].say = t.value;
      changed(false);
    }
    if (t.dataset.k === "scenePicture") {
      scenes[+t.dataset.s].picture = t.value;
      changed(false);
    }
    if (t.dataset.k === "linePeopleNote") {
      const pl = scenes[+t.dataset.s].lines[+t.dataset.l];
      (pl.peopleNote = pl.peopleNote || {})[t.dataset.name] = t.value;
      changed(false);
    }
    if (t.dataset.k === "sceneOpening") {
      scenes[+t.dataset.s].opening = t.value;
      changed(false);
    }
    if (t.dataset.k === "linePlaceText") {
      scenes[+t.dataset.s].lines[+t.dataset.l].placeText = t.value;
      changed(false);
    }
    if (t.dataset.k === "lineSfx") {
      scenes[+t.dataset.s].lines[+t.dataset.l].sfx = t.value;
      changed(false);
    }
    if (t.dataset.k === "linePicture") {
      scenes[+t.dataset.s].lines[+t.dataset.l].picture = t.value;
      autoGrow(t);
      changed(false);
    }
  });

  board.addEventListener("change", (e) => {
    const t = e.target, k = t.dataset.k, s = scenes[+t.dataset.s];
    if (!k || !s) return;
    if (k === "lineImgAdd") return void attachLinePictures(s.lines[+t.dataset.l], [...t.files], t.closest("label"));
    let redraw = true;
    if (k === "bg") s.bg = t.value, redraw = false;
    else if (k === "time") s.time = t.value, redraw = false;
    else if (k === "castAction") s.cast[+t.dataset.c].action = t.value, redraw = false;
    else if (k === "castDress") return applyDress(t.dataset.name, t.value);
    else if (k === "castAdd" && t.value) {
      const entry = { name: t.value, action: "idle" };
      s.cast.push(entry);
      // an empty scene: its first (empty) narrator line becomes the new character's line
      const firstLine = s.lines.length === 1 && !s.lines[0].text.trim() && s.lines[0].speaker === "Narrator" ? s.lines[0] : null;
      if (firstLine) firstLine.speaker = t.value;
      // "↺ Undo": the character leaves the scene again (asks first if it already has lines of its own)
      const who = t.value, scNo = +t.dataset.s + 1;
      undoToast(`➕ ${who} was added to scene ${scNo}`, async () => {
        if (!scenes.includes(s) || !s.cast.includes(entry)) return `${who} is not in that scene any more.`;
        const own = s.lines.filter((l) => l.speaker === who && l !== firstLine && l.text.trim());
        if (own.length && !confirm(`${who} already has ${own.length} line(s) in scene ${scNo}. Take ${who} out anyway? (Those lines go to ${s.cast.find((c) => c !== entry)?.name || "the narrator"}.)`)) return `${who} stays.`;
        s.cast.splice(s.cast.indexOf(entry), 1);
        if (firstLine && firstLine.speaker === who && !firstLine.text.trim()) firstLine.speaker = "Narrator";
        s.lines.forEach((l) => { if (l.speaker === who) l.speaker = s.cast[0]?.name || "Narrator"; });
        if (mode === "text") scriptBox.value = toScript(scenes);
        renderBoard();
        changed(true);
        return `↺ ${who} is not in scene ${scNo} any more`;
      });
    } else if (k === "propAdd" && t.value) {
      const have = s.props.find((p) => p.name === t.value);
      const before = have ? have.count : 0;
      let entry = have;
      if (have) have.count = Math.min(6, have.count + 1); else s.props.push(entry = { name: t.value, pos: "auto", count: 1 });
      // "↺ Undo": one less again (the object goes away when it was the only one)
      const what = label(propList(), t.value), scNo = +t.dataset.s + 1;
      if (entry.count !== before) undoToast(`➕ ${what}${entry.count > 1 ? " (now ×" + entry.count + ")" : ""} was added to scene ${scNo}`, async () => {
        if (!scenes.includes(s) || !s.props.includes(entry)) return `${what} is not in that scene any more.`;
        if (entry.count > 1) entry.count -= 1; else s.props.splice(s.props.indexOf(entry), 1);
        if (mode === "text") scriptBox.value = toScript(scenes);
        renderBoard();
        changed(true);
        return `↺ ${what}: ${entry.count > 0 && s.props.includes(entry) ? "×" + entry.count + " again" : "taken out again"}`;
      });
    } else if (k === "propPos") s.props[+t.dataset.p].pos = t.value, redraw = false;
    else if (k === "autoCast") { if (!t.checked) freezeAuto(+t.dataset.s, "cast"); s.autoCast = t.checked; }
    else if (k === "autoProps") { if (!t.checked) freezeAuto(+t.dataset.s, "props"); s.autoProps = t.checked; }
    else if (k === "lineTone") s.lines[+t.dataset.l].tone = t.value, redraw = false;
    else if (k === "lineVoice") s.lines[+t.dataset.l].voice = t.value, redraw = false;
    else if (k === "dur") s.dur = Math.max(0, Math.min(120, parseFloat(t.value) || 0)), redraw = false;
    else if (k === "group") s.group = t.value, redraw = false;
    else if (k === "lineCam") s.lines[+t.dataset.l].cam = t.value;
    // 🎬 storyboard
    else if (k === "castStand") s.cast[+t.dataset.c].stand = t.value, redraw = false;
    else if (k === "lineShot") { const l = s.lines[+t.dataset.l]; l.shot = t.value; if (!t.value || t.value === "wide") l.shotOn = ""; }
    else if (k === "lineShotOn") s.lines[+t.dataset.l].shotOn = t.value, redraw = false;
    // 🔊 the sound of a line
    else if (k === "lineSay") s.lines[+t.dataset.l].say = cleanSay(t.value), redraw = false;
    else if (k === "lineLip") s.lines[+t.dataset.l].lip = Math.max(-500, Math.min(500, parseFloat(t.value) || 0)) / 1000;
    else if (k === "lineRecFile") return uploadLineSound(s.lines[+t.dataset.l], t);
    else if (k === "linePause") s.lines[+t.dataset.l].pause = Math.max(0, Math.min(15, parseFloat(t.value) || 0)), redraw = false;
    else if (k === "lineSnd") s.lines[+t.dataset.l].snd = t.value, redraw = false;
    else if (k === "linePlace") s.lines[+t.dataset.l].place = t.value, redraw = false;
    else if (k === "lineActWho" || k === "lineActVerb" || k === "lineActTo" || k === "lineActReact") {
      const l = s.lines[+t.dataset.l];
      l.act = { who: "", verb: "", to: "", react: "", text: "", ...(l.act || {}) };
      l.act[{ lineActWho: "who", lineActVerb: "verb", lineActTo: "to", lineActReact: "react" }[k]] = t.value;
      redraw = false;
    }
    else if (k === "lineActText") {
      const l = s.lines[+t.dataset.l];
      const names = [...new Set([...s.cast.map((c) => c.name), ...(l.people || [])])];
      const read = readAct(t.value, names);
      l.act = { who: "", verb: "", to: "", react: "", ...(l.act || {}), ...(read || {}), text: t.value };
      if (read && norm(read.who) === norm(l.speaker || "")) l.act.who = "";
    }
    else if (k === "linePeopleDo") { const l = s.lines[+t.dataset.l]; (l.peopleDo = l.peopleDo || {})[t.dataset.name] = t.value; redraw = false; }
    else if (k === "linePeopleNote") { const l = s.lines[+t.dataset.l]; (l.peopleNote = l.peopleNote || {})[t.dataset.name] = t.value; redraw = false; }
    else if (k === "linePeopleAdd") { const l = s.lines[+t.dataset.l]; if (t.value) { l.people = [...(l.people || []), t.value].slice(0, 8); } }
    else if (k === "linePeopleText") {
      const l = s.lines[+t.dataset.l];
      const names = t.value.split(/[,،;]/).map((x) => x.replace(/[\[\]{}:]/g, " ").replace(/\s+/g, " ").trim()).filter(Boolean);
      l.people = [...new Set([...(l.people || []), ...names])].slice(0, 8);
    }
    else if (k === "sceneOpening") s.opening = t.value, redraw = false;
    else if (k === "sceneOpenDur") s.openDur = Math.max(1, Math.min(30, parseFloat(t.value) || 3)), redraw = false;
    else if (k === "linePlaceText") s.lines[+t.dataset.l].placeText = t.value, redraw = false;
    else if (k === "lineSfx") s.lines[+t.dataset.l].sfx = t.value, redraw = false;
    else if (k === "score") s.score = t.value, redraw = false;
    else if (k === "lineDo") { const l = s.lines[+t.dataset.l]; l.does = l.does || {}; if (t.value) l.does[t.dataset.name] = t.value; else delete l.does[t.dataset.name]; redraw = false; }
    else if (k === "music") {
      s.music = t.checked;
      if (s.music) {
        s.cast.forEach((c) => { if (c.action === "idle") c.action = isAnimal(findChar(c.name)?.base) && kindOf(findChar(c.name)?.base) === "birds" ? "fly" : "dance"; });
        if (!s.dur) s.dur = 10;
        if (!$("#musicFile").files.length && !$("#musicAsset").value) setTimeout(() => alert("Now choose your song in the 🎵 Music box (section 2)."), 50);
      }
    }
    else if (k === "lineSpeaker") {
      let who = t.value;
      if (who === "__new") {
        who = (prompt("Who says this line?\nType a name – a character from your library, or any new name (the computer designs that person from the story).") || "").trim().slice(0, 30);
        if (!who) { renderBoard(); return; }
      }
      if (who !== "Narrator") {
        who = findChar(who)?.name || who;
        if (!s.cast.some((c) => norm(c.name) === norm(who))) s.cast.push({ name: who, action: "idle" });   // whoever speaks is in the scene
      }
      s.lines[+t.dataset.l].speaker = who;
    }
    else if (k === "lineAction") s.lines[+t.dataset.l].action = t.value, redraw = false;
    else return;
    if (redraw) renderBoard();
    changed(true);
  });

  board.addEventListener("click", (e) => {
    const t = e.target.closest("button[data-k]");
    if (!t) return;
    const k = t.dataset.k, i = +t.dataset.s, s = scenes[i];
    if (k === "castDel") {
      const at = +t.dataset.c;
      const gone = s.cast.splice(at, 1)[0];
      // their lines go to the first other character (or the narrator) – remembered for "↺ Undo"
      const moved = s.lines.filter((l) => l.speaker === gone.name);
      moved.forEach((l) => { l.speaker = s.cast[0]?.name || "Narrator"; });
      const scNo = i + 1;
      undoToast(`× ${gone.name} was taken out of scene ${scNo}${moved.length ? ` (${moved.length} line(s) moved to ${moved[0].speaker})` : ""}`, async () => {
        if (!scenes.includes(s)) return "That scene was deleted – undo that first.";
        if (!s.cast.some((c) => norm(c.name) === norm(gone.name))) s.cast.splice(Math.min(at, s.cast.length), 0, gone);
        moved.forEach((l) => { if (s.lines.includes(l)) l.speaker = gone.name; });   // their own lines again
        if (mode === "text") scriptBox.value = toScript(scenes);
        renderBoard();
        changed(true);
        return `↺ ${gone.name} is back in the scene${moved.length ? " with their lines" : ""}`;
      });
    } else if (k === "propDel") {
      const at = +t.dataset.p;
      const gone = s.props.splice(at, 1)[0];
      const scNo = i + 1;
      // "↺ Undo": the object comes back at its place, with its position and how many there were
      if (gone) undoToast(`× ${label(propList(), gone.name)}${gone.count > 1 ? " ×" + gone.count : ""} was taken out of scene ${scNo}`, async () => {
        if (!scenes.includes(s)) return "That scene was deleted – undo that first.";
        const have = s.props.find((p) => p.name === gone.name);
        if (have) have.count = Math.min(6, have.count + gone.count);   // added again meanwhile: counted together
        else s.props.splice(Math.min(at, s.props.length), 0, gone);
        if (mode === "text") scriptBox.value = toScript(scenes);
        renderBoard();
        changed(true);
        return `↺ ${label(propList(), gone.name)} is back in scene ${scNo}`;
      });
    }
    else if (k === "lineAddNarr") s.lines.push({ speaker: "Narrator", action: "", text: "" });
    else if (k === "lineUp" || k === "lineDown") {
      const li = +t.dataset.l, to = li + (k === "lineUp" ? -1 : 1);
      if (to < 0 || to >= s.lines.length) return;
      [s.lines[li], s.lines[to]] = [s.lines[to], s.lines[li]];
    }
    else if (k === "lineAdd") {
      const last = s.lines[s.lines.length - 1];
      let next = s.cast.find((c) => c.name !== last?.speaker)?.name || (last?.speaker !== "Narrator" ? last?.speaker : "") || s.cast[0]?.name || "";
      if (!next) {
        // nobody in the scene yet: ask who speaks (they join the scene)
        next = (prompt("Who says this line?\nType a name – a character from your library, or any new name (the computer designs that person from the story).") || "").trim().slice(0, 30);
        if (!next) return;
        next = findChar(next)?.name || next;
        s.cast.push({ name: next, action: "idle" });
      }
      const added = { speaker: next, action: "", text: "" };
      s.lines.push(added);
      // "↺ Undo": the new line goes away again (asks first if you already typed into it)
      const scNo = i + 1;
      undoToast(`➕ A line for ${next} was added to scene ${scNo}`, async () => {
        const at = s.lines.indexOf(added);
        if (at < 0 || !scenes.includes(s)) return "That line is not there any more.";
        if (added.text.trim() && !confirm(`You already wrote in the new line (“${added.text.trim().slice(0, 40)}”). Remove it anyway?`)) return "The line stays.";
        s.lines.splice(at, 1);
        if (!s.lines.length) s.lines.push({ speaker: s.cast[0]?.name || "Narrator", action: "", text: "" });
        if (mode === "text") scriptBox.value = toScript(scenes);
        renderBoard();
        changed(true);
        return "↺ The new line was removed";
      });
    } else if (k === "linePeopleDel") {
      // 👥 one of the people added for this dialogue is taken out again
      (s.lines[+t.dataset.l].people || []).splice(+t.dataset.p, 1);
    } else if (k === "lineDel") {
      const at = +t.dataset.l;
      const gone = s.lines.splice(at, 1)[0];
      const placeholder = !s.lines.length ? { speaker: s.cast[0]?.name || "Narrator", action: "", text: "" } : null;
      if (placeholder) s.lines.push(placeholder);   // a scene always keeps one line
      // "↺ Undo": the line comes back at its place in its scene (also when the scenes were moved meanwhile)
      if (gone && (gone.text || "").trim()) {
        const short = gone.text.trim().length > 30 ? gone.text.trim().slice(0, 30) + "…" : gone.text.trim();
        undoToast(`🗑 Line deleted: ${gone.speaker} – “${short}”`, async () => {
          if (!scenes.includes(s)) return "The scene of that line was deleted – undo that first.";
          if (placeholder && s.lines.length === 1 && s.lines[0] === placeholder && !placeholder.text.trim()) s.lines.length = 0;
          s.lines.splice(Math.min(at, s.lines.length), 0, gone);
          if (mode === "text") scriptBox.value = toScript(scenes);
          renderBoard();
          changed(true);
          return `↺ The line of ${gone.speaker} is back`;
        });
      }
    } else if ((k === "up" && i > 0) || (k === "down" && i < scenes.length - 1)) {
      const j = k === "up" ? i - 1 : i + 1;
      [scenes[j], scenes[i]] = [scenes[i], scenes[j]];
      // "↺ Undo": this scene goes back to where it was (found by the scene itself, also after other changes)
      const moved = s;
      undoToast(`${k === "up" ? "↑" : "↓"} Scene ${i + 1} is now scene ${j + 1}`, async () => {
        const now = scenes.indexOf(moved);
        if (now < 0) return "That scene was deleted meanwhile.";
        scenes.splice(now, 1);
        scenes.splice(Math.min(i, scenes.length), 0, moved);
        if (mode === "text") scriptBox.value = toScript(scenes);
        renderBoard();
        changed(true);
        return `↺ It is scene ${Math.min(i, scenes.length - 1) + 1} again`;
      });
    }
    else if (k === "dup") {
      const copy = JSON.parse(JSON.stringify(s));
      scenes.splice(i + 1, 0, copy);
      const fresh = JSON.stringify(copy);
      // "↺ Undo": the copy goes away again (asks first if you already changed something in it)
      undoToast(`⧉ Scene ${i + 1} was copied (the copy is scene ${i + 2})`, async () => {
        const at = scenes.indexOf(copy);
        if (at < 0) return "The copy was deleted already.";
        if (JSON.stringify(copy) !== fresh && !confirm(`You already changed the copy (scene ${at + 1}). Remove it anyway?`)) return "The copy stays.";
        scenes.splice(at, 1);
        if (!scenes.length) scenes.push(emptyScene());
        if (mode === "text") scriptBox.value = toScript(scenes);
        renderBoard();
        changed(true);
        return "↺ The copy was removed";
      });
    }
    else if (k === "del") {
      if (!confirm(`Delete scene ${i + 1}?`)) return;   // (Cancel keeps it)
      const gone = scenes.splice(i, 1)[0];
      const placeholder = !scenes.length ? emptyScene() : null;   // the board always keeps one scene
      if (placeholder) scenes.push(placeholder);
      const number = i + 1;
      // "↺ Undo": the scene comes back at its place, with its cast, objects, lines and settings
      undoToast(`🗑 Scene ${number} was deleted`, async () => {
        if (placeholder && scenes.length === 1 && scenes[0] === placeholder) scenes.length = 0;
        scenes.splice(Math.min(i, scenes.length), 0, gone);
        if (mode === "text") scriptBox.value = toScript(scenes);
        renderBoard();
        changed(true);
        return `↺ Scene ${number} is back`;
      });
    } else if (k === "look") return openLook(t.dataset.name);
    else if (k === "preview") return previewScene(i, t);
    else if (k === "lineMic") return micOpen({ scene: scenes[i], line: s.lines[+t.dataset.l] });
    else if (k === "dressMic") return micOpen({ dress: t.dataset.name });
    else if (k === "lineRec") return recordLine(s.lines[+t.dataset.l], t);
    else if (k === "lineVoicePlay") {
      const l = s.lines[+t.dataset.l];
      const voice = l.voice || (l.speaker === "Narrator" ? form.narratorVoice.value : findChar(l.speaker)?.voice) || "male";
      const q = new URLSearchParams({ engine: form.ttsEngine.value, voice, language: form.language.value });
      return void window.listenSample?.(t, "api/voices/sample?" + q, null);
    }
    else if (k === "lineHear") return hearLine(s.lines[+t.dataset.l], t);
    else if (k === "refDel") s.ref = "";
    else if (k === "lineRecPlay") {
      const l = s.lines[+t.dataset.l];
      return void new Audio(`recordings/${encodeURIComponent(l.rec)}.wav`).play().catch(() => alert("The recording could not be played."));
    } else if (k === "lineRecDel") {
      if (!confirm("Use the made voice for this line again? (Your recording stays on the website.)")) return;
      s.lines[+t.dataset.l].rec = "";
    }
    else if (k === "lineImgDel") s.lines[+t.dataset.l].imgs.splice(+t.dataset.i, 1);
    else if (k === "lineImgUp") {
      const a = s.lines[+t.dataset.l].imgs, n = +t.dataset.i;
      [a[n - 1], a[n]] = [a[n], a[n - 1]];
    }
    else if (k === "pick") return openPicker(i);
    else return;
    renderBoard();
    changed(true);
    if (k === "lineAdd" || k === "lineAddNarr") $(`textarea[data-s="${i}"][data-l="${s.lines.length - 1}"]`)?.focus();
  });

  const emptyScene = (prev) => ({
    bg: "auto", time: "auto", autoCast: true, autoProps: true, dur: 0, music: false,
    cast: prev ? prev.cast.map((c) => ({ name: c.name, action: "idle" })) : [],
    props: [], lines: [{ speaker: prev?.cast[0]?.name || "Narrator", action: "", text: "" }],
  });

  // ---------------------------------------------------------------- ☑ several scenes at once
  // A tick box on every scene card; the bar above the cards deletes all ticked scenes in one go (↺ Undo brings
  // every one of them back at its place).
  function bulkBar() {
    const bar = $("#sceneBulk");
    if (!bar) return;
    for (const sc of [...pickedScenes]) if (!scenes.includes(sc)) pickedScenes.delete(sc);
    const n = pickedScenes.size;
    bar.classList.toggle("hidden", mode !== "board" || scenes.length < 2);
    $("#bulkCount").textContent = n ? `${n} of ${scenes.length} scenes ticked` : `Tick scenes (the box before “Scene 1”, “Scene 2” …) to delete several at once.`;
    $("#bulkDel").disabled = !n;
    $("#bulkDel").textContent = n ? `🗑 Delete the ${n} ticked scene${n === 1 ? "" : "s"}` : "🗑 Delete ticked scenes";
    $("#bulkNone").disabled = !n;
    $("#bulkAll").disabled = n === scenes.length;
  }
  board.addEventListener("change", (e) => {
    const t = e.target;
    if (!t.classList?.contains("scpick")) return;
    const sc = scenes[+t.dataset.pick];
    if (!sc) return;
    if (t.checked) pickedScenes.add(sc); else pickedScenes.delete(sc);
    bulkBar();
  });
  const pickAll = (on) => {
    pickedScenes.clear();
    if (on) scenes.forEach((sc) => pickedScenes.add(sc));
    board.querySelectorAll(".scpick").forEach((x) => { x.checked = on; });
    bulkBar();
  };
  $("#bulkAll")?.addEventListener("click", () => pickAll(true));
  $("#bulkNone")?.addEventListener("click", () => pickAll(false));
  $("#bulkDel")?.addEventListener("click", () => {
    const gone = scenes.map((sc, i) => ({ sc, i })).filter((x) => pickedScenes.has(x.sc));
    if (!gone.length) return;
    const numbers = gone.map((x) => x.i + 1).join(", ");
    if (!confirm(`Delete ${gone.length} scene${gone.length === 1 ? "" : "s"} (${numbers})?`)) return;   // (Cancel keeps them)
    scenes = scenes.filter((sc) => !pickedScenes.has(sc));
    pickedScenes.clear();
    const placeholder = !scenes.length ? emptyScene() : null;   // the board always keeps one scene
    if (placeholder) scenes.push(placeholder);
    if (mode === "text") scriptBox.value = toScript(scenes);
    renderBoard();
    changed(true);
    undoToast(`🗑 ${gone.length} scene${gone.length === 1 ? " was" : "s were"} deleted (${numbers})`, async () => {
      if (placeholder && scenes.length === 1 && scenes[0] === placeholder) scenes.length = 0;
      for (const x of gone) scenes.splice(Math.min(x.i, scenes.length), 0, x.sc);     // (in order: each back at its own place)
      if (mode === "text") scriptBox.value = toScript(scenes);
      renderBoard();
      changed(true);
      return `↺ ${gone.length} scene${gone.length === 1 ? " is" : "s are"} back`;
    });
  });

  $("#addScene").addEventListener("click", () => {
    scenes.push(emptyScene(scenes[scenes.length - 1]));
    renderBoard();
    changed(true);
    board.lastElementChild?.scrollIntoView({ behavior: "smooth", block: "center" });
  });

  // ---------------------------------------------------------------- modes
  function setMode(m) {
    if (m === mode) return;
    if (m === "text") scriptBox.value = toScript(scenes);
    else {
      scenes = fromScript(scriptBox.value);
      if (!scenes.length) scenes.push(emptyScene());
      renderBoard();
    }
    mode = m;
    $$(".segbtn").forEach((b) => b.classList.toggle("active", b.dataset.mode === m));
    board.classList.toggle("hidden", m !== "board");
    $("#addScene").classList.toggle("hidden", m !== "board");
    $("#autoBar").classList.toggle("hidden", m !== "board");
    $("#textMode").classList.toggle("hidden", m !== "text");
    updateCount();
  }
  $$(".segbtn").forEach((b) => b.addEventListener("click", () => setMode(b.dataset.mode)));
  scriptBox.addEventListener("input", () => changed(false));
  // (when a line's box is left: has the whole scene become the user's own story? - see detachSamples)
  board.addEventListener("focusout", (e) => {
    if (e.target.matches?.("textarea[data-k=lineText]")) setTimeout(() => {
      if (!board.contains(document.activeElement) || !document.activeElement.matches?.("textarea, input")) detachSamples();
    }, 150);
  });

  function currentScript() {
    return mode === "board" ? toScript(scenes) : scriptBox.value;
  }

  // ≈ seconds: about 13 letters per second of speech + pauses (the real length comes from the voices)
  function estScene(sc) {
    const said = sc.lines.filter((l) => l.text.trim());
    const talk = said.reduce((a, l) => a + Math.max(0.8, l.text.trim().length / 13) + (l.pause > 0 ? l.pause : 0), 0) + 0.3 * Math.max(0, said.length - 1);
    return Math.max(sc.dur || 0, talk) + 0.6;
  }

  function updateCount() {
    if (mode === "board") {
      const total = scenes.reduce((a, s) => a + estScene(s), 0) + 0.9;
      $("#totalDur").textContent = `≈ ${Math.floor(total / 60)}:${String(Math.round(total % 60)).padStart(2, "0")} min video`;
      scenes.forEach((s, i) => { const e = $(`[data-est="${i}"]`); if (e) e.textContent = `≈ ${Math.round(estScene(s))} s`; });
    } else {
      $("#totalDur").textContent = "";
    }
    // (🖼 picture descriptions are not spoken and have no length limit: they are not counted)
    // (… and neither are the settings of a scene card "[cast=…]" or of a line "{shot:…}": only the words count,
    // the same way the server counts them - ScenePlanner.SpokenLength)
    const n = currentScript().replace(TAG_RX, "").replace(/\{\s*(?:img|rec|cam|shot|pause|do|say|lip)\s*:[^}]*\}/gi, "").replace(/[ \t]{2,}/g, " ").trim().length;
    const count = $("#count");
    count.textContent = `${n} / ${maxChars} characters`;
    count.style.color = n > maxChars ? "var(--bad)" : "";
  }

  // the server checks the story (who is who, which objects…) – shown under the editor
  let planTimer = 0;
  function changed() {
    updateCount();
    clearTimeout(planTimer);
    planTimer = setTimeout(checkPlan, 700);
    historyLater();
  }

  // ---------------------------------------------------------------- ↶ Undo / ↷ Redo for the whole story
  // every change (scenes, places, cast, objects, lines, looks, title, an example or a copied video loaded over your
  // story …) is remembered ~0.6 s after it happens (typing a sentence = one step); up to 150 steps
  const hist = { list: [], at: -1, timer: 0, applying: false };
  function storyState() {
    return JSON.stringify({ s: mode === "board" ? scenes : null, t: mode === "text" ? scriptBox.value : null, l: looks, title: form.title.value });
  }
  function historyNow() {
    clearTimeout(hist.timer);
    if (hist.applying) return;
    const st = storyState();
    if (hist.list[hist.at] === st) return;
    hist.list.splice(hist.at + 1);
    hist.list.push(st);
    if (hist.list.length > 150) hist.list.shift();
    hist.at = hist.list.length - 1;
    historyButtons();
    draftLater();          // 💾 … and kept for the next time the page is opened
  }
  function historyLater() {
    if (hist.applying) return;
    clearTimeout(hist.timer);
    hist.timer = setTimeout(historyNow, 600);
  }
  function historyButtons() {
    const u = $("#storyUndo"), r = $("#storyRedo");
    if (!u || !r) return;
    u.disabled = hist.at <= 0;
    r.disabled = hist.at >= hist.list.length - 1;
  }
  function historyApply(st) {
    hist.applying = true;
    try {
      const o = JSON.parse(st);
      looks = o.l || {};
      syncLooks();
      if (o.title != null) form.title.value = o.title;
      if (mode === "text") scriptBox.value = o.t ?? toScript(o.s || []);
      else {
        scenes = o.s ? o.s : fromScript(o.t || "");
        if (!scenes.length) scenes.push(emptyScene());
        renderBoard();
      }
      updateCount();
      clearTimeout(planTimer);
      planTimer = setTimeout(checkPlan, 700);
    } finally {
      hist.applying = false;
    }
    historyButtons();
  }
  function storyUndo() {
    historyNow();   // a change still waiting is a step of its own
    if (hist.at <= 0) return;
    hist.at -= 1;
    historyApply(hist.list[hist.at]);
  }
  function storyRedo() {
    if (hist.at >= hist.list.length - 1) return;
    hist.at += 1;
    historyApply(hist.list[hist.at]);
  }
  $("#storyUndo").addEventListener("click", storyUndo);
  $("#storyRedo").addEventListener("click", storyRedo);

  // ---------------------------------------------------------------- 💾 what you are working on stays
  // The story being written (scenes, lines, picture boxes, looks, title) and the settings of the form are kept in
  // this browser a moment after every change. Opening or refreshing the page brings exactly that back - the ready
  // example is only shown the very first time, or after "➕ Empty story" / choosing an example yourself.
  // (Kept per browser and per address: the copy under IIS and the one on localhost each remember their own.)
  const DRAFT_KEY = "avs-work";
  let draftTimer = 0, draftReady = false;
  function saveDraft() {
    if (!draftReady) return;                         // not while the page is still being filled at the start
    try {
      const fields = {};
      for (const el of form.elements) {
        if (!el.name || el.type === "file" || el.name === "script" || el.type === "hidden" || el.type === "submit" || el.type === "button") continue;
        if (el.type === "checkbox") fields["cb:" + el.name + ":" + (el.value || "on")] = el.checked;
        else if (el.type === "radio") { if (el.checked) fields[el.name] = el.value; }
        else fields[el.name] = el.value;
      }
      localStorage.setItem(DRAFT_KEY, JSON.stringify({ v: 1, when: Date.now(), mode, state: storyState(), fields, standIns }));
    } catch { /* private window / storage full: the page still works, it just does not remember */ }
  }
  function draftLater() {
    clearTimeout(draftTimer);
    draftTimer = setTimeout(saveDraft, 700);
  }
  form.addEventListener("input", draftLater);
  form.addEventListener("change", draftLater);
  window.addEventListener("pagehide", saveDraft);
  document.addEventListener("visibilitychange", () => { if (document.hidden) saveDraft(); });

  /** true when the last work was put back (else the caller shows the ready example) */
  function restoreDraft() {
    let d = null;
    try { d = JSON.parse(localStorage.getItem(DRAFT_KEY) || "null"); } catch { d = null; }
    if (!d || !d.state) return false;
    let o;
    try { o = JSON.parse(d.state); } catch { return false; }
    const written = (o.s && o.s.some((sc) => (sc.lines || []).some((l) => (l.text || "").trim()) || (sc.picture || "").trim()))
      || (o.t && o.t.trim());
    if (!written) return false;
    for (const el of form.elements) {
      if (!el.name || el.type === "file" || el.name === "script" || el.type === "hidden") continue;
      if (el.type === "checkbox") {
        const v = d.fields?.["cb:" + el.name + ":" + (el.value || "on")];
        if (typeof v === "boolean" && el.checked !== v) { el.checked = v; el.dispatchEvent(new Event("change", { bubbles: true })); }
      } else if (el.type === "radio") {
        if (d.fields?.[el.name] === el.value && !el.checked) { el.checked = true; el.dispatchEvent(new Event("change", { bubbles: true })); }
      } else {
        const v = d.fields?.[el.name];
        if (typeof v !== "string" || el.value === v) continue;
        // (a choice that is not on the list any more - a deleted cartoon type, a voice - keeps today's value)
        if (el.tagName === "SELECT" && ![...el.options].some((op) => op.value === v)) continue;
        el.value = v;
        el.dispatchEvent(new Event("change", { bubbles: true }));
      }
    }
    if (d.standIns && typeof d.standIns === "object") standIns = { ...d.standIns };
    if (d.mode === "text" && mode !== "text") setMode("text");
    historyApply(d.state);
    hist.list = [storyState()];
    hist.at = 0;
    historyButtons();
    return true;
  }
  document.addEventListener("keydown", (e) => {
    if (!(e.ctrlKey || e.metaKey) || e.altKey) return;
    const key = e.key.toLowerCase();
    if (key !== "z" && key !== "y") return;
    // in a text box the browser's own undo works on what you type
    if (e.target.closest("textarea, input, select, [contenteditable]")) return;
    if ($("#tab-studio").classList.contains("hidden") || document.querySelector("dialog[open]")) return;
    e.preventDefault();
    if (key === "y" || e.shiftKey) storyRedo(); else storyUndo();
  });

  async function checkPlan() {
    const fd = new FormData(form);
    fd.set("script", currentScript());
    fd.delete("backgroundImage");
    fd.delete("music");
    try {
      const r = await fetch("api/plan", { method: "POST", body: fd });
      if (!r.ok) return;
      let p = await r.json();
      const full = p;
      // 🖼 a card whose lines have pictures of their own went to the server as several parts: the card shows what
      // was planned for its first part
      if (mode === "board") {
        const first = [];
        let k = 0;
        for (const sc of scenes) {
          first.push(k);
          let n = 0;
          for (const l of sc.lines) if (l.text.trim() && (cleanPic(l.picture) || n === 0)) n++;
          k += Math.max(1, n);
        }
        if (k !== scenes.length && p.scenes.length === k) p = { ...p, parts: p.scenes.length, scenes: first.map((i) => p.scenes[i]) };
      }
      const lines = full.scenes.reduce((a, s) => a + s.lines.length, 0);
      const who = new Set(full.scenes.flatMap((s) => s.cast.map((c) => c.name)));
      $("#planInfo").textContent = `${p.scenes.length} scene${p.scenes.length === 1 ? "" : "s"}${p.parts ? ` (${p.parts} pictures)` : ""} · ${lines} line${lines === 1 ? "" : "s"} · ${who.size} character${who.size === 1 ? "" : "s"}`;
      lastPlan = mode === "board" && p.scenes.length === scenes.length ? p : null;
      autoSummary(p);
      // ✨ what the computer chose for each scene, shown on its card
      if (mode === "board" && p.scenes.length === scenes.length) p.scenes.forEach((s, i) => {
        const el = board.querySelector(`[data-autonote="${i}"]`);
        if (!el) return;
        const a = s.auto || {}, bits = [];
        if (a.bg) bits.push(`place <b>${esc(label(placeList(), s.background))}</b>`);
        if (a.time) bits.push(`time <b>${esc(label(options.times, s.time))}</b>`);
        if (a.cast?.length) bits.push(`characters <b>${a.cast.map(esc).join(", ")}</b>`);
        if (a.props?.length) bits.push(`objects <b>${a.props.map((x) => esc(label(propList(), x))).join(", ")}</b>`);
        el.innerHTML = bits.length ? "✨ Auto chose: " + bits.join(" · ") : "";
        el.classList.toggle("hidden", !bits.length);
      });
      const notes = $("#planNotes");
      notes.innerHTML = p.notes.map((n) => `<div>ℹ ${esc(n)}</div>`).join("");
      notes.classList.toggle("hidden", !p.notes.length);
    } catch { /* offline – ignore */ }
  }

  // ================================================================ 📝 a whole story → scenes (Phase 4)
  // The server splits the story with word lists (no AI service); the result goes onto the scene cards, where you check it.
  let lastDraft = null, draftRename = null;
  let standIns = {};   // characters of the story that are not in the library yet: {name: body}, so they get the right body
  const syncStandIns = () => { $("#standinsField").value = JSON.stringify(standIns); };

  $("#draftStart").addEventListener("click", () => {
    const box = $("#draftBox");
    const open = box.classList.toggle("hidden") === false;
    $("#draftStart").setAttribute("aria-expanded", String(open));
    if (open) { box.scrollIntoView({ behavior: "smooth", block: "nearest" }); $("#draftText").focus(); }
  });

  $("#draftGo").addEventListener("click", async () => {
    const text = $("#draftText").value.trim();
    const err = $("#draftError"), btn = $("#draftGo");
    err.classList.add("hidden");
    if (!text) { $("#draftText").focus(); return; }
    const hasStory = mode === "text" ? scriptBox.value.trim().length > 0 : scenes.some((s) => s.lines.some((l) => l.text.trim()));
    if (hasStory && !confirm("Put this story on the scene cards instead of the scenes there now? (↶ Undo brings them back.)")) return;
    btn.disabled = true;
    btn.textContent = "⏳ Reading the story…";
    try {
      const r = await fetch("api/story/draft", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text, language: form.language.value, narrator: !!document.getElementById("stNarrator")?.checked }),
      });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(d.error || `Server error ${r.status}`);
      historyNow();          // the story before, as an undo step
      setMode("board");
      $("#storySourceField").value = "";     // (your own pasted story: not one collected from a story site)
      $("#tightPausesField").checked = false;
      scenes = d.scenes.map((s) => ({
        bg: s.bg, time: s.time, dur: s.dur || 0, music: false, autoCast: true, autoProps: true,   // (the story reader chose the places with the whole story in view)
        cast: s.cast.map((c) => ({ name: c.name, action: c.action || "idle" })),
        props: s.props.map((p) => ({ name: p.name, count: p.count || 1, pos: p.pos || "auto" })),
        lines: s.lines.map((l) => ({ speaker: l.speaker, action: l.action || "", text: l.text })),
      }));
      if (!scenes.length) scenes.push(emptyScene());
      standIns = Object.fromEntries(d.found.filter((f) => f.source === "new").map((f) => [f.name, f.base]));
      syncStandIns();
      lastDraft = d;
      renderBoard();
      changed(true);
      historyNow();
      renderDraftReport();
      $("#draftReport").scrollIntoView({ behavior: "smooth", block: "nearest" });
    } catch (e) {
      err.textContent = "⚠ " + e.message;
      err.classList.remove("hidden");
    } finally {
      btn.disabled = false;
      btn.textContent = "✨ Make the scenes";
    }
  });

  // ================================================================ 📚 a story from the story library (js/storylib.js)
  // The same story reader as "📝 Paste a whole story", used for a story that came from a story site: one part of it
  // becomes a script (and a video) without touching the scene cards, or is put on the cards to look at first.
  const draftScenes = (d) => d.scenes.map((s) => ({
    bg: s.bg, time: s.time, dur: s.dur || 0, music: false, autoCast: true, autoProps: true,
    cast: s.cast.map((c) => ({ name: c.name, action: c.action || "idle" })),
    props: s.props.map((p) => ({ name: p.name, count: p.count || 1, pos: p.pos || "auto" })),
    lines: s.lines.map((l) => ({ speaker: l.speaker, action: l.action || "", text: l.text })),
  }));
  // 🖼 the pictures a story has on its site: each one is given to the scene that tells its part of the story (the scene
  // with the words the picture's paragraph starts with), on that scene's first line, as a 📐 reference - the server
  // keeps these pictures as reference-only: never shown, never redrawn; the scene takes its light and colours from it
  const flat = (t) => String(t || "").replace(/\s+/g, " ");
  function withPics(list, pics) {
    for (const p of pics || []) {
      const sc = list.find((s) => s.lines.some((l) => flat(l.text).includes(flat(p.start))));
      const line = sc?.lines[0];
      if (!line || (line.imgs || []).length) continue;
      line.imgs = [p.id];
      line.cam = "reference";
    }
    return list;
  }
  // 📚 your choices for a story (Stories page): who plays a character (one of your library characters), which voice
  // speaks every line of a character, and "one line for every sentence" (each sentence gets its own voice clip, its own
  // camera shot and its own moment in the drawing)
  const sentencesOf = (t) => {
    const bits = String(t || "").match(/[^।॥.!?]+[।॥.!?]+["”’»)]*\s*|[^।॥.!?]+$/g) || [t];
    const out = [];
    for (const b of bits.map((x) => x.trim()).filter(Boolean)) {
      // a piece too short to be a sentence ("এফ্.", "Mr.") stays with what follows / comes before
      if (out.length && (out[out.length - 1].length < 14 || b.length < 14)) out[out.length - 1] += " " + b;
      else out.push(b);
    }
    return out;
  };
  function shaped(list, opts) {
    const cast = (opts && opts.cast) || {};
    const says = (opts && opts.speakers) || {};
    const anySays = Object.keys(says).length > 0;
    for (const sc of list) {
      // 🗣 "who speaks" chosen for a line on the Stories page: the narrator, or a character instead of the narrator
      // (found by the line's words, exactly as the page shows it: the whole line, or one sentence of it). A character
      // who was not in the scene yet joins it; a line given to the narrator has nobody's mouth moving.
      if (anySays) {
        const own = (text) => says[picKey("L", text)];
        sc.lines = sc.lines.flatMap((l) => {
          if (own(l.text)) return [l];
          const bits = opts.perSentence ? sentencesOf(l.text) : [l.text];
          if (bits.length < 2 || !bits.some(own)) return [l];
          // (only some sentences of the line were given to somebody else: the line is cut there)
          return bits.map((text, i) => ({ ...l, text, imgs: i ? [] : l.imgs, cam: i ? "" : l.cam }));
        });
        for (const l of sc.lines) {
          const who = own(l.text);
          if (!who || norm(who) === norm(l.speaker || "")) continue;
          l.speaker = who;
          if (who === "Narrator") l.action = "";
          else if (!sc.cast.some((c) => norm(c.name) === norm(who))) sc.cast.push({ name: who, action: "idle" });
        }
      }
      sc.cast.forEach((c) => { const who = cast[norm(c.name)]; if (who?.playedBy) c.name = who.playedBy; });
      sc.cast = sc.cast.filter((c, i, a) => a.findIndex((x) => norm(x.name) === norm(c.name)) === i);
      for (const l of sc.lines) {
        const who = cast[norm(l.speaker || "")];
        if (!who) continue;
        if (who.voice) l.voice = who.voice;
        if (who.playedBy) l.speaker = who.playedBy;
      }
      if (opts && opts.perSentence)
        sc.lines = sc.lines.flatMap((l) => {
          const bits = sentencesOf(l.text);
          return bits.length < 2 ? [l] : bits.map((text, i) => ({ ...l, text, imgs: i ? [] : l.imgs, cam: i ? "" : l.cam }));
        });
    }
    // 🖼 the pictures you described on the Stories page: for a whole scene (found by the words the scene starts
    // with) and for single sentences (found by their words) - the same boxes as "What should the picture show" and
    // "🖼 Picture for this line" on the scene cards
    const pics = (opts && opts.pictures) || {};
    if (Object.keys(pics).length)
      for (const sc of list) {
        const whole = pics[picKey("S", sc.lines.map((l) => l.text).join(" "))];
        if (whole) sc.picture = whole;
        for (const l of sc.lines) { const own = pics[picKey("L", l.text)]; if (own) l.picture = own; }
      }
    // 🔔 the sound chosen beside a line and 🎼 the music chosen for a scene on the Stories page (found by their words,
    // like the pictures): the same choices as "🔔 Sound for this line" and "🎼 Music of this scene" on the scene cards
    const snds = (opts && opts.sounds) || {}, scores = (opts && opts.scores) || {}, notes = (opts && opts.soundNotes) || {};
    const lacts = (opts && opts.acts) || {};
    if (Object.keys(lacts).length)
      for (const sc of list) for (const l of sc.lines) {
        const own = lacts[picKey("L", l.text)];
        if (!own) continue;
        const read = readAct(own, sc.cast.map((c) => c.name));
        l.act = { who: "", verb: "", to: "", react: "", ...(read || {}), text: own };
        if (read && norm(read.who) === norm(l.speaker || "")) l.act.who = "";
      }
    const lpeople = (opts && opts.people) || {}, openings = (opts && opts.openings) || {};
    if (Object.keys(lpeople).length || Object.keys(openings).length)
      for (const sc of list) {
        const open = openings[picKey("S", sc.lines.map((l) => l.text).join(" "))];
        if (open) sc.opening = open;
        for (const l of sc.lines) {
          const own = lpeople[picKey("L", l.text)];
          if (own) {
            // "Gopal, Mina" = they are there; "Gopal: carries a sack; Mina: sits by the door" = and what each one does
            const bits = String(own).includes(":") ? String(own).split(/[;\n]/) : String(own).split(/[,،;]/);
            l.people = []; l.peopleNote = {};
            for (const bit of bits) {
              const at = bit.indexOf(":");
              const name = (at > 0 ? bit.slice(0, at) : bit).replace(/[\[\]{}:=]/g, " ").replace(/\s+/g, " ").trim();
              if (!name || l.people.length >= 8) continue;
              l.people.push(name);
              if (at > 0 && bit.slice(at + 1).trim()) l.peopleNote[name] = bit.slice(at + 1).replace(/[\[\]{}]/g, " ").replace(/\s+/g, " ").trim();
            }
          }
        }
      }
    const lplaces = (opts && opts.places) || {}, lplaceNotes = (opts && opts.placeNotes) || {};
    if (Object.keys(lplaces).length || Object.keys(lplaceNotes).length)
      for (const sc of list) for (const l of sc.lines) {
        const key = picKey("L", l.text);
        if (lplaces[key]) l.place = lplaces[key];
        if (lplaceNotes[key]) l.placeText = lplaceNotes[key];
      }
    if (Object.keys(notes).length)
      for (const sc of list) for (const l of sc.lines) { const own = notes[picKey("L", l.text)]; if (own) l.sfx = own; }
    if (Object.keys(snds).length || Object.keys(scores).length)
      for (const sc of list) {
        const mood = scores[picKey("S", sc.lines.map((l) => l.text).join(" "))];
        if (mood && SCENE_SCORES.some((x) => x.id === mood)) sc.score = mood;
        for (const l of sc.lines) { const own = snds[picKey("L", l.text)]; if (own && LINE_SOUNDS.some((x) => x.id === own)) l.snd = own; }
      }
    return list;
  }
  /** the name a described picture is kept under: "S" a scene (by the words it starts with), "L" one sentence */
  const picKey = (kind, text) => kind + "|" + flat(text).trim().slice(0, kind === "S" ? 60 : 400);
  /** a character described in words ("old man, white beard, torn dhoti, stick") → its body and its look for this video */
  function describedLook(text) {
    const d = fromDescription(String(text || "").replace(/\s+/g, " ").trim().slice(0, 300));
    const look = {};
    for (const k of ["hair", "hairColor", "outfit", "top", "bottom", "accent", "size"]) if (d[k]) look[k] = d[k];
    if ((d.extras || []).length) look.extras = d.extras;
    return { base: d.base || "", look, understood: d.understood || [] };
  }
  /** the body you chose for a new character of the story (not for one played by a library character) */
  function castBodies(found, opts) {
    const out = { ...found };
    for (const [key, who] of Object.entries((opts && opts.cast) || {})) {
      const name = Object.keys(out).find((n) => norm(n) === key) || who.name;
      if (who.playedBy) { if (name) delete out[name]; continue; }
      if (who.base && name) out[name] = who.base;
    }
    return out;
  }
  const draftStandIns = (d) => Object.fromEntries(d.found.filter((f) => f.source === "new").map((f) => [f.name, f.base]));
  async function draftOf(text) {
    const r = await fetch("api/story/draft", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text, language: form.language.value, narrator: !!document.getElementById("stNarrator")?.checked }),
    });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || `Server error ${r.status}`);
    return d;
  }
  window.avsStory = {
    lineSounds: () => LINE_SOUNDS, sceneScores: () => SCENE_SCORES, linePlaces: () => [{ id: "", label: "📍 scene's place" }, ...placeList()],
    hasStory: () => (mode === "text" ? scriptBox.value.trim().length > 0 : scenes.some((s) => s.lines.some((l) => l.text.trim()))),
    norm,
    /** what the page knows: the voices, bodies and library characters (for the choices on the 📚 Stories page) */
    info: () => ({ options, characters }),
    /** the cartoon types that can be chosen now (the cards of step 1) */
    styles: () => [...form.querySelectorAll('input[name="style"]')].map((r) => ({
      id: r.value, label: (r.closest("label")?.querySelector("span")?.firstChild?.textContent || r.value).trim(), on: r.checked })),
    /** the voices of the chosen voice engine (keep = one already chosen that stays in the list) */
    voices: (keep) => engineVoices(keep),
    /** reads (no value) or sets one field of the video settings, the same as changing it on the "Make a video" page */
    field(name, value) {
      const els = [...form.querySelectorAll(`[name="${name}"]`)].filter((e) => e.type !== "hidden");
      const el = els[0];
      if (!el) return undefined;
      if (value === undefined) return el.type === "checkbox" ? el.checked : el.type === "radio" ? (els.find((e) => e.checked)?.value || "") : el.value;
      if (el.type === "checkbox") el.checked = !!value;
      else if (el.type === "radio") { const r = els.find((e) => e.value === value); if (r) r.checked = true; }
      else el.value = value;
      (el.type === "radio" ? els.find((e) => e.checked) : el)?.dispatchEvent(new Event("change", { bubbles: true }));
      return value;
    },
    /** what the story reader finds in a text: the people and animals, the places, the objects (nothing is changed) */
    inspect: (text) => draftOf(text),
    /** the sentences of a line (as "one picture moment for every sentence" cuts it), and the names described pictures go by */
    sentences: sentencesOf,
    picKey,
    /** a character described in words → { base, look, understood } */
    describe: describedLook,
    /** story text → the script of one video (the scene cards stay as they are); pics = the story's reference pictures;
     *  opts = your choices on the 📚 Stories page: { cast: {name: {voice, base, playedBy}}, speakers: {line key: who speaks}, perSentence } */
    async script(text, pics, opts) {
      const d = await draftOf(text);
      return { script: toScript(shaped(withPics(draftScenes(d), pics), opts)), standIns: castBodies(draftStandIns(d), opts) };
    },
    /** story text → onto the scene cards, to look at and change (↶ Undo brings the old scenes back) */
    async show(text, title, pics, source, opts) {
      const d = await draftOf(text);
      historyNow();
      setMode("board");
      scenes = shaped(withPics(draftScenes(d), pics), opts);
      $("#storySourceField").value = source || "";
      $("#tightPausesField").checked = !!(opts && opts.tight);
      if (!scenes.length) scenes.push(emptyScene());
      if (title) form.title.value = title.slice(0, 120);
      standIns = castBodies(draftStandIns(d), opts);
      syncStandIns();
      // (the characters you described in words on the Stories page keep that look on the cards)
      if (opts && opts.looks && Object.keys(opts.looks).length) { Object.assign(looks, opts.looks); syncLooks(); }
      lastDraft = d;
      renderBoard();
      changed(true);
      historyNow();
      renderDraftReport();
      $("#board").scrollIntoView({ behavior: "smooth", block: "start" });
    },
    /** one video of this script, with the cartoon type, voices and settings chosen on the page */
    async create(script, title, partStandIns, source, opts) {
      const fd = new FormData(form);
      if (opts && opts.tight) fd.set("tightPauses", "on"); else fd.delete("tightPauses");
      fd.set("storySource", source || "");
      fd.set("script", script);
      fd.set("title", String(title || "Story").slice(0, 120));
      fd.set("standins", JSON.stringify(partStandIns || {}));
      fd.set("looks", JSON.stringify((opts && opts.looks) || {}));      // (the characters you described in words)
      const r = await fetch("api/jobs", { method: "POST", body: fd });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(data.error || `Server error ${r.status}`);
      return data;
    },
    async showJobs() {
      await refreshJobs();
      jobsBox.scrollIntoView({ behavior: "smooth", block: "start" });
    },
  };

  /** "What I found": every character / animal with where it came from (library first), places, objects, notes */
  function renderDraftReport() {
    const d = lastDraft, box = $("#draftReport");
    if (!d) { box.classList.add("hidden"); return; }
    const icon = { person: "🧑", animal: "🐄", bird: "🐦" };
    const where = (f) => {
      if (f.source === "library") return `<span class="dtag ok">from the library</span>`;
      if (f.source === "yours") return `<span class="dtag ok">your character</span>`;
      if (findChar(f.name)) return `<span class="dtag ok">✓ created</span>`;
      return `<span class="dtag new">new – default look</span>
        <button type="button" class="ghost small" data-draft-create="${esc(f.name)}" data-base="${esc(f.base)}">➕ Create</button>`;
    };
    box.innerHTML = `<h4>What I found in your story</h4>
      <ul class="draftfound">${d.found.map((f) => `<li>${icon[f.kind] || ""} <b>${esc(f.name)}</b> ${where(f)}
        <span class="muted small-text">· scene ${f.scenes.join(", ")}${f.note && !findChar(f.name) ? " · " + esc(f.note) : ""}</span></li>`).join("")
        || `<li class="muted">No characters were recognised – add them on the scene cards.</li>`}</ul>
      <p class="muted small-text">Places: ${d.places.map((p) => esc(label(placeList(), p))).join(", ")}
        · Objects: ${d.objects.length ? d.objects.map((o) => esc(label(propList(), o))).join(", ") : "none"}</p>
      ${d.notes.map((n) => `<p class="warn small-text">ℹ ${esc(n)}</p>`).join("")}
      <p class="small-text">✅ ${d.scenes.length} scene${d.scenes.length === 1 ? "" : "s"} are on the cards below. Check who says each line,
        the places and the movements (press 🖼 Preview on a card to see it), then press 🎥 Create video.</p>`;
    box.classList.remove("hidden");
  }

  $("#draftReport").addEventListener("click", (e) => {
    const b = e.target.closest("[data-draft-create]");
    if (!b) return;
    // the character editor, filled in with the name and body from the story
    openEditor(null);
    draftRename = b.dataset.draftCreate;
    toForm({ name: b.dataset.draftCreate, base: b.dataset.base, model: "",
      description: `${b.dataset.draftCreate} from the story “${form.title.value || "my story"}”` });
    cf.base.dispatchEvent(new Event("change"));   // voice, clothes and colours that suit the body
  });

  function loadSample(key) {
    const s = SAMPLES[key] || customStories.find((x) => x.id === key);
    if (!s) return;
    form.title.value = s.title;
    if (s.language) form.language.value = s.language;
    if (s.narrator) form.narratorVoice.value = s.narrator;
    try { looks = s.looks ? JSON.parse(s.looks) : {}; } catch { looks = {}; }
    syncLooks();
    $("#storySourceField").value = "";
    $("#tightPausesField").checked = false;
    scenes = fromScript(s.script);
    // ✨ the ready examples start with Auto on (the computer adds who / what their story tells about); a story you
    // saved yourself comes back exactly as you saved it
    if (SAMPLES[key]) scenes.forEach((sc) => {
      sc.autoCast = true;
      sc.autoProps = true;
      sc._sample = sc.lines.map((l) => l.text);      // (see detachSamples: your own words in this card = your own story)
    });
    if (mode === "text") scriptBox.value = SAMPLES[key] ? toScript(scenes) : s.script;
    renderBoard();
    changed(true);
  }

  // ---------------------------------------------------------------- example stories (delete / save your own)
  const SAMPLE_LABELS = {
    bholu: "🤴 Hindi: Clever Bholu & the King", adventure: "🐅 Hindi: Friends' jungle adventure",
    thakuma: "👵 Bengali: Thakuma's story", bhoot: "👻 Bengali: village ghost story",
  };
  let customStories = [], hiddenSamples = [];

  async function loadSamples() {
    try {
      const r = await fetch("api/samples");
      if (r.ok) {
        const d = await r.json();
        customStories = d.custom || [];
        hiddenSamples = d.hidden || [];
      }
    } catch { /* offline: built-ins only */ }
    renderSamples();
  }

  function renderSamples() {
    const box = $("#samples");
    const chip = (id, label, title) => `<span class="samplechip"><button type="button" class="ghost small" data-sample="${esc(id)}"
      title="${esc(title)}">${esc(label)}</button><button type="button" class="x" data-del-sample="${esc(id)}" title="Delete this example">×</button></span>`;
    const built = Object.keys(SAMPLE_LABELS).filter((k) => !hiddenSamples.includes(k))
      .map((k) => chip(k, SAMPLE_LABELS[k], "Built-in example"));
    const mine = customStories.map((s) => chip(s.id, "⭐ " + s.title, "Your saved story"));
    box.innerHTML = `<span class="muted">Examples:</span>${built.join("")}${mine.join("")}
      <button type="button" class="ghost small" data-sample="blank">➕ Empty story</button>
      <button type="button" class="ghost small" id="saveSample" title="Save this story (scenes, characters, looks) as an example">💾 Save as example</button>
      ${hiddenSamples.length ? `<button type="button" class="ghost small" id="restoreSamples">↺ Show deleted examples</button>` : ""}
      ${restoredExamples.length ? `<button type="button" class="ghost small" id="undoRestoreSamples" title="Hide the examples that were deleted before again">↺ Undo (hide ${restoredExamples.length} again)</button>` : ""}`;
  }

  // "↺ Show deleted examples" is instant (nothing to cancel) – "↺ Undo" hides exactly those examples again (15 s)
  let restoredExamples = [], restoredTimer = 0;

  $("#samples").addEventListener("click", async (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.sample) return loadSample(b.dataset.sample);
    if (b.dataset.delSample) {
      const id = b.dataset.delSample;
      const mine = customStories.find((s) => s.id === id);
      const name = SAMPLE_LABELS[id] || mine?.title || id;
      if (!confirm(`Delete the example “${name}”?`)) return;
      const kept = mine ? JSON.parse(JSON.stringify(mine)) : null;
      await fetch(`api/samples/${encodeURIComponent(id)}`, { method: "DELETE" });
      await loadSamples();
      // "↺ Undo": a built-in example is shown again, one of yours is put back as it was
      undoToast(`🗑 Example “${name}” was deleted`, async () => {
        const r = kept
          ? await fetch("api/samples/putback", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(kept) })
          : await fetch(`api/samples/${encodeURIComponent(id)}/unhide`, { method: "POST" });
        await loadSamples();
        return r.ok ? `↺ “${name}” is back` : "It could not be brought back.";
      });
      return;
    }
    if (b.id === "restoreSamples") {
      const was = hiddenSamples.slice();
      await fetch("api/samples/restore", { method: "POST" });
      clearTimeout(restoredTimer);
      restoredExamples = was;
      restoredTimer = setTimeout(() => { restoredExamples = []; renderSamples(); }, 15000);
      return loadSamples();
    }
    if (b.id === "undoRestoreSamples") {
      const again = restoredExamples.slice();
      clearTimeout(restoredTimer);
      restoredExamples = [];
      for (const id of again) await fetch(`api/samples/${encodeURIComponent(id)}`, { method: "DELETE" }).catch(() => {});
      return loadSamples();
    }
    if (b.id === "saveSample") {
      const title = prompt("Name of this example:", form.title.value || "My story");
      if (!title) return;   // (Cancel in the question: nothing is saved)
      const same = customStories.find((s) => s.title.trim() === title.trim());
      const replaced = same ? JSON.parse(JSON.stringify(same)) : null;
      const r = await fetch("api/samples", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title, language: form.language.value, narrator: form.narratorVoice.value,
          script: currentScript(), looks: JSON.stringify(looks) }),
      });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) return alert(d.error || `Server error ${r.status}`);
      await loadSamples();
      // "↺ Undo": the saved example goes away again – or, when it replaced one with the same name, that one comes back
      undoToast(`💾 Saved as the example “${d.title}”${replaced ? " (it replaced the old one)" : ""}`, async () => {
        const u = replaced
          ? await fetch("api/samples/putback", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(replaced) })
          : await fetch(`api/samples/${encodeURIComponent(d.id)}`, { method: "DELETE" });
        await loadSamples();
        return u.ok ? (replaced ? `↺ The old “${d.title}” is back` : "↺ The example was removed again") : "It could not be undone.";
      });
      return;
    }
  });

  // ---------------------------------------------------------------- copy a video (characters + story + scenes)
  // Cancel: stops the upload (or the copying on the server – characters already made from it are removed)
  let importRun = null;   // { xhr, id, cancelled }
  $("#imCancel").addEventListener("click", async () => {
    const run = importRun;
    if (!run || run.cancelled) return;
    run.cancelled = true;
    run.xhr?.abort();
    $("#imCancel").classList.add("hidden");
    $("#imIcon").textContent = "✕";
    $("#imTitle").textContent = "Cancelled – nothing was copied";
    $("#imFill").style.width = "0%";
    $("#imMsg").textContent = "You can choose another video at any time.";
    toast(null);
    if (run.id) await fetch(`api/import-video/${encodeURIComponent(run.id)}/cancel`, { method: "POST" }).catch(() => {});
  });

  // the floating status (bottom corner): you always see how the copy goes and where the result is
  let toastTimer = 0;
  function toast(icon, title, msg, hideAfterMs = 0) {
    const t = $("#importToast");
    clearTimeout(toastTimer);
    if (!icon) { t.classList.add("hidden"); return; }
    $("#itIcon").textContent = icon;
    $("#itTitle").textContent = title;
    $("#itMsg").textContent = msg || "";
    t.classList.remove("hidden");
    if (hideAfterMs) toastTimer = setTimeout(() => t.classList.add("hidden"), hideAfterMs);
  }
  const goImport = () => {
    $('.tab[data-tab="studio"]').click();
    $("#importBox").scrollIntoView({ behavior: "smooth", block: "start" });
  };
  $("#importToast").addEventListener("click", () => {
    goImport();
    if (importRun?.finished) toast(null);
  });
  $("#imGoScenes").addEventListener("click", () => $("#board").scrollIntoView({ behavior: "smooth", block: "start" }));
  // ✅ the characters are confirmed: the video is created at once (the same as "🎥 Create video" at the bottom)
  $("#imGoCreate").addEventListener("click", async () => {
    const b = $("#imGoCreate");
    // a name still being typed is taken over first
    const typing = document.activeElement?.matches?.("#imChars input[data-imname]") ? document.activeElement : null;
    if (typing && !(await imSaveCharacter(typing.closest(".imchar"), { name: typing.value }))) return;
    b.disabled = true;
    try { form.requestSubmit(); }
    finally { setTimeout(() => { b.disabled = false; }, 1500); }
    // (a problem - no cartoon type chosen, a tool missing - is shown at the Create button)
    setTimeout(() => { if (!$("#formError").classList.contains("hidden")) $("#formError").scrollIntoView({ behavior: "smooth", block: "center" }); }, 1200);
  });

  // a copied character's name / kind of person / voice changed on its card: saved in "My characters" and, for a
  // name, changed on every scene card and line of the copied story
  async function imSaveCharacter(card, change) {
    const orig = card.dataset.orig;
    const ch = characters.find((c) => c.id === card.dataset.id) || findChar(importMap[orig] || orig);
    if (!ch) { alert("This character is not in “My characters” any more."); return false; }
    const next = { ...ch, ...change };
    if (change.name !== undefined) {
      next.name = String(change.name).replace(/[\[\]{}():：,;=@\r\n]+/g, " ").replace(/\s+/g, " ").trim().slice(0, 30);
      const input = card.querySelector("input[data-imname]");
      if (!next.name) { input.value = ch.name; return false; }
      if (norm(next.name) === norm(ch.name)) { input.value = ch.name; return true; }
      if (norm(next.name) === "narrator" || characters.some((c) => c.id !== ch.id && norm(c.name) === norm(next.name))) {
        alert(`“${next.name}” is already the name of another character. Choose a different name – or pick that character under “Played by”.`);
        input.value = ch.name;
        return false;
      }
    }
    const r = await fetch("api/characters", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(next) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) { alert(d.error || `Server error ${r.status}`); return false; }
    await loadCharacters();
    if (change.name !== undefined && (importMap[orig] || orig) === ch.name) {
      renameInStory(ch.name, next.name, orig);
      importMap[orig] = next.name;
      card.querySelector("input[data-imname]").value = next.name;
    }
    if (mode === "text") scriptBox.value = toScript(scenes);
    renderBoard();
    changed(true);
    return true;
  }
  $("#imChars").addEventListener("change", (e) => {
    const t = e.target, card = t.closest(".imchar");
    if (!card) return;
    if (t.dataset.imname !== undefined) imSaveCharacter(card, { name: t.value });
    else if (t.dataset.imbase !== undefined) imSaveCharacter(card, { base: t.value });
    else if (t.dataset.imvoice !== undefined) imSaveCharacter(card, { voice: t.value });
  });
  $("#imChars").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && e.target.dataset.imname !== undefined) { e.preventDefault(); e.target.blur(); }
  });

  $("#importFile").addEventListener("change", async (e) => {
    const file = e.target.files[0];
    e.target.value = "";
    if (!file) return;
    if (importRun && !importRun.cancelled && !importRun.finished && !confirm("A video is being copied. Cancel it and copy this one instead?")) return;
    if (importRun && !importRun.finished) $("#imCancel").click();
    const run = importRun = { xhr: null, id: "", cancelled: false, finished: false };
    const { box, show } = importUi(run);
    show("⬆", `Uploading “${file.name}”…`, 1, `${(file.size / 1048576).toFixed(0)} MB`);
    box.scrollIntoView({ behavior: "smooth", block: "center" });   // the progress is right here
    try {
      const id = await new Promise((resolve, reject) => {   // XHR for the upload progress
        const x = new XMLHttpRequest();
        run.xhr = x;
        x.open("POST", "api/import-video");
        x.upload.onprogress = (ev) => {
          if (ev.lengthComputable && !run.cancelled)
            show("⬆", `Uploading “${file.name}”…`, ev.loaded / ev.total * 8, `${Math.round(ev.loaded / ev.total * 100)} % – ✕ Cancel stops it`);
        };
        x.onload = () => {
          let d = {};
          try { d = JSON.parse(x.responseText); } catch { /* not json */ }
          x.status === 200 ? resolve(d.id) : reject(new Error(d.error || `Server error ${x.status}`));
        };
        x.onerror = () => reject(new Error("The upload failed."));
        x.onabort = () => reject(new Error("cancelled"));
        const fd = new FormData();
        fd.append("video", file, file.name);
        // 🛡 what is made new, so the copy is your own (the three boxes under the starter cards)
        fd.append("newNames", $("#copyNames")?.checked === false ? "off" : "on");
        fd.append("newLooks", $("#copyLooks")?.checked === false ? "off" : "on");
        fd.append("newScenes", $("#copyScenes")?.checked === false ? "off" : "on");
        fd.append("keepSound", $("#copySound")?.checked === false ? "off" : "on");
        // 🗣 the language of the story (the box in step 2): the speech is written down in this language's own letters
        fd.append("language", form.language.value || "");
        x.send(fd);
      });
      run.xhr = null;
      run.id = id;
      if (run.cancelled) {   // cancelled just as the upload finished
        await fetch(`api/import-video/${encodeURIComponent(id)}/cancel`, { method: "POST" }).catch(() => {});
        return;
      }
      importSaved({ id, name: file.name, applied: false });
      await followImport(run, id, show, box);
    } catch (ex) {
      if (run.cancelled) return;
      importFailed(run, show, box, ex.message);
    }
  });

  // 🎬 the copy that is running is remembered, so a reload of the page (Visual Studio refreshes it when files change,
  // or you press F5) finds it again - and a copy cut off by a restart of the website starts again by itself
  function importSaved(v) {
    try { v ? localStorage.setItem("avs-import", JSON.stringify(v)) : localStorage.removeItem("avs-import"); } catch { /* private mode */ }
  }
  function importSavedGet() {
    try { return JSON.parse(localStorage.getItem("avs-import") || "null"); } catch { return null; }
  }
  function importUi(run) {
    $("#imCancel").classList.remove("hidden");
    const box = $("#importBox");
    const show = (icon, title, pct, msg) => {
      box.classList.remove("hidden");
      $("#imIcon").textContent = icon;
      $("#imTitle").textContent = title;
      $("#imFill").style.width = Math.max(2, pct) + "%";
      $("#imMsg").textContent = msg || "";
      if (!run.finished) toast(icon, `${title} ${Math.round(pct)} %`, msg);
    };
    $("#imChars").replaceChildren();
    $("#imUnclear")?.replaceChildren();
    $("#imNotes").replaceChildren();
    $("#imSummary").classList.add("hidden");
    $("#imActions").classList.add("hidden");
    box.classList.remove("error", "done");
    return { box, show };
  }
  function importFailed(run, show, box, message) {
    run.finished = true;
    importSaved(null);
    $("#imCancel").classList.add("hidden");
    show("⚠", "The video could not be copied", 100, message);
    box.classList.add("error");
    toast("⚠", "The video could not be copied", "Click to see why", 30000);
  }
  async function followImport(run, id, show, box) {
    let missing = 0;
      for (;;) {
        await new Promise((r) => setTimeout(r, 2000));
        if (run.cancelled) return;
        let r, s;
        try {
          r = await fetch(`api/import-video/${encodeURIComponent(id)}`);
          s = await r.json().catch(() => ({}));
        } catch {
          // the website is restarting (Visual Studio, IIS …): keep asking - the copy starts again by itself
          show("⏳", "Copying the video…", 0, "The website is restarting – the copy carries on as soon as it is back…");
          continue;
        }
        if (run.cancelled || s.state === "cancelled") { importSaved(null); return; }
        if (r.status === 404) {
          if (++missing < 3) continue;
          importFailed(run, show, box, "The copy was lost (the uploaded video is no longer on the server). Please choose the video again.");
          return;
        }
        missing = 0;
        if (!r.ok) { importFailed(run, show, box, s.error || `Server error ${r.status}`); return; }
        if (s.state === "error") { importFailed(run, show, box, s.message); return; }
        if (s.state === "done") {
          run.finished = true;
          $("#imCancel").classList.add("hidden");
          await applyImport(s.result, show);
          const saved = importSavedGet();
          if (saved?.id === id) importSaved({ ...saved, applied: true, done: Date.now() });
          return;
        }
        show(s.state === "installing" ? "⬇" : "⏳", s.state === "installing" ? "Preparing (one time)…" : s.state === "queued" ? "Waiting…" : "Copying the video…",
          s.percent, s.message);
      }
  }
  // after a reload: carry on with the copy that was running (and put a finished one into the scenes once)
  (async () => {
    const saved = importSavedGet();
    if (!saved?.id) return;
    if (saved.applied) { if (Date.now() - (saved.done || 0) > 6 * 3600e3) importSaved(null); return; }
    await new Promise((r) => setTimeout(r, 1500));   // the scenes and the library are loaded first
    if (importRun && !importRun.finished) return;
    const run = importRun = { xhr: null, id: saved.id, cancelled: false, finished: false };
    const { box, show } = importUi(run);
    show("⏳", `Copying “${saved.name || "your video"}”…`, 8, "Found the copy that was running – following it again…");
    try { await followImport(run, saved.id, show, box); }
    catch (ex) { if (!run.cancelled) importFailed(run, show, box, ex.message); }
  })();

  // ✍ put other words into the lines without touching anything else (who speaks, movements, swaps, looks): the
  // texts are matched by scene and line number
  function setLineTexts(script) {
    const other = fromScript(script);
    let n = 0;
    scenes.forEach((s, si) => s.lines.forEach((l, li) => {
      const t = other[si]?.lines[li]?.text;
      if (t != null && t !== l.text) { l.text = t; n++; }
    }));
    if (mode === "text") scriptBox.value = toScript(scenes);
    renderBoard();
    changed(true);
    return n;
  }
  let imScripts = null;   // the copied video's lines: retold + as heard
  $("#imOriginal").addEventListener("click", () => {
    if (!imScripts) return;
    imScripts.using = imScripts.using === "retold" ? "original" : "retold";
    setLineTexts(imScripts.using === "retold" ? imScripts.retold : imScripts.original);
    $("#imOriginal").textContent = imScripts.using === "retold" ? "↺ Original words" : "✍ Our own words";
  });
  $("#storyRetell").addEventListener("click", async () => {
    const before = scenes.map((s) => s.lines.map((l) => l.text));
    const b = $("#storyRetell");
    b.disabled = true;
    try {
      const r = await fetch("api/story/retell", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ script: toScript(scenes), language: form.language.value }) });
      const j = await r.json();
      if (!r.ok) return alert(j.error || r.status);
      const n = setLineTexts(j.script);
      undoToast(n ? `✍ ${n} line(s) said in other words (about ${j.share} % of the words)` : "✍ No line could be said differently", async () => {
        scenes.forEach((s, si) => s.lines.forEach((l, li) => { if (before[si]?.[li] != null) l.text = before[si][li]; }));
        if (mode === "text") scriptBox.value = toScript(scenes);
        renderBoard();
        changed(true);
        return "↺ The lines are as they were";
      });
    } finally {
      b.disabled = false;
    }
  });

  async function applyImport(res, show) {
    await loadCharacters();
    imScripts = res.originalScript && res.retold > 0 ? { retold: res.script, original: res.originalScript, using: "retold" } : null;
    $("#imOriginal").classList.toggle("hidden", !imScripts);
    $("#imOriginal").textContent = "↺ Original words";
    form.title.value = res.title || form.title.value;
    if (res.language) form.language.value = res.language;
    looks = {};
    syncLooks();
    scenes = fromScript(res.script);
    if (!scenes.length) scenes.push(emptyScene());
    tagCopied(res.characters.map((c) => c.name));   // swaps change only the copied people's entries
    if (mode === "text") scriptBox.value = res.script;
    renderBoard();
    changed(true);
    const mins = Math.floor((res.duration || 0) / 60), secs = Math.round((res.duration || 0) % 60);
    const len = `${mins}:${String(secs).padStart(2, "0")}`;
    // (the copy says the lines as they are said in the video; "✍ Our own words" tells them in other words)
    if (imScripts) {
      imScripts.using = "original";
      setLineTexts(imScripts.original);
      $("#imOriginal").textContent = "✍ Our own words";
    }
    show("✅", `Video copied: ${res.scenes} scene(s), ${res.characters.length} character(s), ${len} min`, 100,
      "One step is left: check the characters below (names, kind of person, voice), then press ✅ Confirm – the video is created straight away.");
    const lines = res.lines ?? null;
    $("#imSummary").innerHTML = `
      <div><b>${res.scenes}</b><span>scene(s)</span></div>
      <div><b>${res.characters.length}</b><span>character(s) added to “My characters”</span></div>
      <div class="${lines === 0 ? "warn" : ""}"><b>${lines ?? "?"}</b><span>dialogue line(s)</span></div>
      <div><b>${len}</b><span>min long</span></div>
      <div><b>${esc(res.language === "bn-IN" ? "Bengali" : res.language === "hi-IN" ? "Hindi" : "–")}</b><span>language</span></div>`;
    $("#imSummary").classList.remove("hidden");
    $("#imActions").classList.remove("hidden");
    $("#importBox").classList.add("done");
    toast("✅", "Video copied", `${res.scenes} scene(s), ${res.characters.length} character(s) – click to see the result`, 30000);
    $("#importBox").scrollIntoView({ behavior: "smooth", block: "start" });
    // ⚠ the lines that were not heard clearly: shown once, to read and correct before the video is made. They stay
    // in the story's own language - nothing is guessed or translated; "🔎 Google" looks the words up in a new tab.
    const doubt = (res.unclear || []).filter((u) => scenes[u.scene]);
    const at = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
    $("#imUnclear").innerHTML = doubt.length ? `<p class="imhint">⚠ <b>${doubt.length} line(s) were not heard clearly</b> (music under the voice, two people at once, a mumbled word).
        They were listened to a second time; what is left is here. Read each one, correct the words in the box – in the story's own language –
        and it is corrected in the scene. Not sure of a word? <b>🔎 Google</b> opens a search for it. An empty box = nothing could be written: type the line, or leave it out.</p>` +
      doubt.map((u, n) => `<div class="imdoubt" data-n="${n}">
        <span class="muted">Scene ${u.scene + 1} · ${at(u.at)} · ${esc(u.speaker)}</span>
        <input type="text" data-imline="${n}" value="${esc(u.text)}" maxlength="600" placeholder="could not be written – type what is said here, or leave it empty" />
        ${u.text ? `<a class="ghost small" target="_blank" rel="noopener noreferrer" data-imsearch="${n}" href="https://www.google.com/search?q=${encodeURIComponent(u.text + " meaning")}" title="Search Google for these words (opens in a new tab)">🔎 Google</a>` : ""}
      </div>`).join("") : "";
    imDoubt = doubt.map((u) => ({ ...u, ref: u.line >= 0 ? scenes[u.scene].lines[u.line] : null }));
    // every person of the video can be played by one of your own stored characters instead
    importMap = {};
    swapHistory.length = 0;   // (↺ Undo of "Played by" belongs to this copy only)
    const fromVideo = new Set(res.characters.map((c) => norm(c.name)));
    const own = characters.filter((c) => !fromVideo.has(norm(c.name)));
    const ownOpts = ["people", "animals", "birds"].map((g) => `<optgroup label="My ${g}">${own
      .filter((c) => kindOf(c.base) === g)
      .map((c) => `<option value="${esc(c.name)}">${EMOJI[c.base] || ""} ${esc(c.name)}</option>`).join("")}</optgroup>`).join("");
    $("#imChars").innerHTML = res.characters.length ? `<p class="imhint">👇 <b>Check the characters – all of them are here, once each, not scene by scene.</b>
      Change a name, the kind of person or the voice and it is changed in every scene at the same time; or choose one of
      <b>your own characters</b> to play a part. Every person is drawn anew by the studio (only their build and colours were
      measured – no picture of them is used). When they are right, press <b>✅ Confirm – create the video</b> below:
      the video is made straight away, with the same scenes, lines and timing.</p>` +
      res.characters.map((c) => {
        importMap[c.name] = c.name;
        const pic = c.bodyUrl || c.photoUrl;
        return `<div class="imchar" data-orig="${esc(c.name)}" data-id="${esc(c.id || "")}">
          <button type="button" class="x imdel" data-imdel="${esc(c.name)}" title="Delete this copied character from “My characters”">🗑</button>
          ${pic ? `<img src="${esc(pic)}" alt="${esc(c.name)}" />`
            : `<div class="imdrawn" style="--top:${esc(c.top || "#6a7f9a")};--bottom:${esc(c.bottom || "#3a3a40")}"
                 title="Drawn by the studio">${EMOJI[c.base] || "🧑"}<small>✏ drawn by the studio</small></div>`}
          <label class="imfield">Name
            <input type="text" data-imname="${esc(c.name)}" value="${esc(c.name)}" maxlength="30" title="The name of this character in the story. Change it and press Enter – it is changed everywhere at once: on every scene card, on every line and in “My characters”." /></label>
          <label class="imfield">Kind of person
            <select data-imbase="${esc(c.name)}" title="What kind of person (or animal) the studio draws for this character, in every scene">${optionsHtml([...options.peopleBases, ...options.animalBases, ...options.birdBases], c.base)}</select></label>
          <label class="imfield">Voice
            <select data-imvoice="${esc(c.name)}" title="The voice this character speaks with, in every scene">${optionsHtml(engineVoices(c.voice), c.voice || "")}</select></label>
          ${c.limited ? `<small class="imlimit" title="Drawn against the body in the video, so they can't be moved">⚠ its ${esc(c.limited)} can't move – choose “Played by” for full movement</small>` : ""}
          <label class="imswap">Played by
            <select data-swap="${esc(c.name)}">
              <option value="">✏ this person (drawn by the studio)</option>${ownOpts}
            </select></label></div>`;
      }).join("") : "";
    $("#imNotes").replaceChildren(...(res.notes || []).map((n) => Object.assign(document.createElement("li"), { textContent: n })));
  }

  // ⚠ an unclear line corrected in its box: the same line on its scene card gets the words (a line that could not be
  // written at all is added to its scene when something is typed)
  let imDoubt = [];
  document.addEventListener("change", (e) => {
    const t = e.target;
    if (!t.matches?.("#imUnclear input[data-imline]")) return;
    const u = imDoubt[+t.dataset.imline];
    if (!u) return;
    const text = t.value.replace(/[\[\]{}\r\n]+/g, " ").replace(/\s+/g, " ").trim();
    const sc = scenes[u.scene];
    if (u.ref && sc?.lines.includes(u.ref)) u.ref.text = text;
    else if (text && sc) {
      u.ref = { speaker: sc.cast.some((c) => norm(c.name) === norm(u.speaker)) ? u.speaker : "Narrator", action: "", text };
      sc.lines.push(u.ref);
    }
    const link = t.parentElement.querySelector("[data-imsearch]");
    if (link) link.href = "https://www.google.com/search?q=" + encodeURIComponent(text + " meaning");
    t.classList.add("fixed");
    if (mode === "text") scriptBox.value = toScript(scenes);
    renderBoard();
    changed(true);
  });

  // ---------------------------------------------------------------- copied video: swap a person for my own character
  let importMap = {};   // name in the video -> name used in the story now

  /** the copied person's cast entries and lines carry _orig (who they were in the video): a swap changes only those –
   *  never the lines of a character of yours that has the same name now (before: "Played by Raju", then "by Tuni" also
   *  gave Raju's own lines to Tuni) */
  function tagCopied(names) {
    for (const sc of scenes) {
      for (const c of sc.cast) if (names.includes(c.name)) c._orig = c.name;
      for (const l of sc.lines) if (names.includes(l.speaker)) l._orig = l.speaker;
    }
  }

  function renameInStory(from, to, orig) {
    if (!from || !to || norm(from) === norm(to)) return;
    const tagged = orig && scenes.some((sc) => sc.cast.some((c) => c._orig === orig) || sc.lines.some((l) => l._orig === orig)
      || (sc._parked || []).some((p) => p._orig === orig));
    if (!tagged) {   // (the story was rewritten as text meanwhile: by name, as before)
      for (const sc of scenes) {
        const hasTo = sc.cast.some((x) => norm(x.name) === norm(to));
        sc.cast = sc.cast.flatMap((x) => norm(x.name) !== norm(from) ? [x] : hasTo ? [] : [{ ...x, name: to }]);
        for (const l of sc.lines) if (norm(l.speaker) === norm(from)) l.speaker = to;
      }
    } else {
      for (const sc of scenes) {
        // an entry set aside by an earlier swap (same character twice in the scene) comes back first
        if (sc._parked) {
          sc.cast.push(...sc._parked.filter((p) => p._orig === orig));
          sc._parked = sc._parked.filter((p) => p._orig !== orig);
        }
        for (const c of sc.cast) if (c._orig === orig) c.name = to;
        for (const l of sc.lines) if (l._orig === orig) l.speaker = to;
        // now twice in one scene (e.g. played by Raju, who is in it already): keep one, set the copied entry aside
        for (const c of sc.cast.filter((x) => x._orig === orig)) {
          if (sc.cast.some((o) => o !== c && norm(o.name) === norm(c.name))) {
            sc.cast.splice(sc.cast.indexOf(c), 1);
            (sc._parked ||= []).push(c);
          }
        }
      }
    }
    if (looks[from]) { looks[to] = looks[from]; delete looks[from]; syncLooks(); }
  }

  // 🗑 a copied character (e.g. after choosing "Played by" one of yours): asks first (Cancel), then "↺ Undo"
  $("#imChars").addEventListener("click", async (e) => {
    const del = e.target.closest("[data-imdel]");
    const und = e.target.closest("[data-imundo]");
    if (!del && !und) return;
    const card = (del || und).closest(".imchar");
    const orig = card.dataset.orig;
    if (del) {
      const ch = characters.find((c) => c.id === card.dataset.id) || findChar(orig);
      if (!ch) return;
      const used = (importMap[orig] || orig) === orig;   // the story still uses this person (no "Played by" chosen)
      if (!confirm(used
        ? `Delete “${orig}” from your characters? The copied story still uses this person – those scenes will show a default look. (Choose “Played by” first to replace them.)`
        : `Delete “${orig}” from your characters? (Your story uses ${importMap[orig]} instead.)`)) return;
      const gone = JSON.parse(JSON.stringify(ch));
      const r = await fetch(`api/characters/${encodeURIComponent(ch.id)}`, { method: "DELETE" });
      if (!r.ok) return alert("It could not be deleted.");
      card._gone = gone;
      card.classList.add("deleted");
      del.outerHTML = `<button type="button" class="ghost small imundo" data-imundo="1" title="Bring it back">↺ Undo</button>`;
      await loadCharacters();
      renderBoard();
      const restore = async () => {
        const u = await fetch("api/characters/restore", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(gone) });
        const d = await u.json().catch(() => ({}));
        if (!u.ok) { alert(d.error || `Server error ${u.status}`); return ""; }
        card.classList.remove("deleted");
        card.querySelector("[data-imundo]")?.replaceWith(Object.assign(document.createElement("button"),
          { type: "button", className: "x imdel", title: "Delete this copied character from “My characters”", textContent: "🗑" }));
        card.querySelector(".imdel").dataset.imdel = orig;
        delete card._gone;
        await loadCharacters();
        renderBoard();
        return `✅ ${gone.name} is back`;
      };
      card._restore = restore;
      undoToast(`🗑 ${gone.name} was deleted`, restore);
      return;
    }
    if (und && card._restore) {
      const msg = await card._restore();
      if (msg) undoToast(msg, async () => "");
      $("#undoBtn").classList.add("hidden");
    }
  });

  // "Played by" swap – with ↺ Undo: the story as it was just before (exact: a swap can merge two cast entries,
  // which choosing "this person" again could not split)
  const swapHistory = [];   // [{ scenes, looks, map, select, value, script }]
  function swapCardUpdate(sel) {
    const orig = sel.dataset.swap, card = sel.closest(".imchar"), img = card.querySelector("img");
    img.dataset.orig ??= img.getAttribute("src") || "";
    img.src = sel.value ? (findChar(sel.value)?.previewUrl || "") : img.dataset.orig;
    card.classList.toggle("swapped", !!sel.value);
    card.querySelector("[data-swapundo]")?.remove();
    if (swapHistory.some((h) => h.select === orig)) {
      const b = Object.assign(document.createElement("button"), { type: "button", className: "ghost small swapundo", textContent: "↺ Undo" });
      b.dataset.swapundo = orig;
      b.title = "Put the story back as it was before this choice";
      sel.closest(".imswap").after(b);
    }
  }

  $("#imChars").addEventListener("change", (e) => {
    const sel = e.target.closest("select[data-swap]");
    if (!sel) return;
    const orig = sel.dataset.swap;
    const now = sel.value || orig;
    swapHistory.push({
      scenes: JSON.parse(JSON.stringify(scenes)), looks: JSON.parse(JSON.stringify(looks)), map: { ...importMap },
      select: orig, value: sel.dataset.prev ?? "", script: scriptBox.value,
    });
    sel.dataset.prev = sel.value;
    renameInStory(importMap[orig], now, orig);
    importMap[orig] = now;
    swapCardUpdate(sel);
    if (mode === "text") scriptBox.value = toScript(scenes);
    renderBoard();
    changed(true);
  });

  $("#imChars").addEventListener("click", (e) => {
    const b = e.target.closest("[data-swapundo]");
    if (!b) return;
    // the newest swap of this person goes back (and any later swaps of others stay as they are only if they came before)
    let at = -1;
    for (let k = swapHistory.length - 1; k >= 0; k--) if (swapHistory[k].select === b.dataset.swapundo) { at = k; break; }
    if (at < 0) return;
    const h = swapHistory[at];
    swapHistory.splice(at);   // later swaps were made on top of this story – they are undone with it
    scenes = h.scenes;
    looks = h.looks;
    syncLooks();
    importMap = h.map;
    if (mode === "text") scriptBox.value = toScript(scenes);
    // every "Played by" list shows what the story uses now
    $$("#imChars select[data-swap]").forEach((s) => {
      const used = importMap[s.dataset.swap];
      s.value = used && used !== s.dataset.swap ? used : "";
      s.dataset.prev = s.value;
      swapCardUpdate(s);
    });
    renderBoard();
    changed(true);
  });

  // ---------------------------------------------------------------- a character's look for this video only
  let looks = {};
  let lookName = "";
  const lookDlg = $("#lookDialog");

  function syncLooks() {
    $("#looksField").value = JSON.stringify(looks);
  }

  function openLook(name) {
    const ch = findChar(name);
    if (!ch) return;
    lookName = name;
    const o = looks[name] || {};
    $("#lookTitle").textContent = `${name} – look in this video`;
    const keep = (list, saved) => `<option value="">— as saved (${esc(label(list, saved) || "default")}) —</option>${optionsHtml(list, "")}`;
    $("#lkHair").innerHTML = keep(options.hairs, ch.hair);
    $("#lkHair").value = o.hair || "";
    $("#lkOutfit").innerHTML = keep(options.outfits, ch.outfit);
    $("#lkOutfit").value = o.outfit || "";
    for (const [key, id, def] of [["hairColor", "HairColor", "#15100d"], ["top", "Top", "#3a8ee6"], ["bottom", "Bottom", "#2b3a55"], ["accent", "Accent", "#f2c14e"]]) {
      $("#lk" + id + "On").checked = !!o[key];
      $("#lk" + id).value = o[key] || ch[key] || def;
    }
    $("#lkSizeOn").checked = o.size != null;
    $("#lkSize").value = o.size ?? ch.size ?? 1;
    $("#lkSizeVal").textContent = "×" + (+$("#lkSize").value).toFixed(2);
    const ex = new Set(o.extras ?? ch.extras ?? []);
    $("#lkExtrasOn").checked = !!o.extras;
    $("#lkExtras").innerHTML = options.extras.map((x) =>
      `<label><input type="checkbox" value="${esc(x.id)}" ${ex.has(x.id) ? "checked" : ""} /> ${esc(x.label)}</label>`).join("");
    lookDlg.showModal();
  }

  // changing a value switches its "change" box on
  lookDlg.addEventListener("input", (e) => {
    const id = e.target.id;
    if (/^lk(HairColor|Top|Bottom|Accent|Size)$/.test(id)) $("#" + id + "On").checked = true;
    if (id === "lkSize") $("#lkSizeVal").textContent = "×" + (+e.target.value).toFixed(2);
    if (e.target.closest("#lkExtras")) $("#lkExtrasOn").checked = true;
  });
  $$("[data-close]", lookDlg).forEach((b) => b.addEventListener("click", () => lookDlg.close()));
  /** applies a new look for this video (null = the saved look) and offers "↺ Undo" (the look it had before) */
  function setLook(name, look, what) {
    const before = looks[name] ? JSON.parse(JSON.stringify(looks[name])) : null;
    if (look && Object.keys(look).length) looks[name] = look; else delete looks[name];
    syncLooks();
    lookDlg.close();
    renderBoard();
    changed(true);
    if (JSON.stringify(before) === JSON.stringify(looks[name] ?? null)) return;   // nothing changed
    undoToast(what, async () => {
      if (before) looks[name] = before; else delete looks[name];
      syncLooks();
      renderBoard();
      changed(true);
      return `↺ ${name}: the look is as it was before`;
    });
  }
  // 👗 the clothes in your own words, next to the character in a scene (whole video). Read on this PC from word lists
  // (English / Hindi / Bengali) – no AI service: the garment, its colours, a border / trim colour and jewellery / headwear.
  const DRESS_EXTRAS = new Set(["turban", "crown", "cap", "earrings", "necklace", "gamchha", "shawl", "janeu", "bindi", "flower", "glasses", "bandana", "tilak"]);
  const DRESS_OUTFITS = [
    [/sherwani|achkan|royal|silk robe|शेरवानी|राजसी|শেরওয়ানি|রাজকীয়/i, "royal"],
    [/lehenga|ghagra|kameez|churidar|anarkali|लहंगा|घाघरा|कमीज़|লেহেঙ্গা|ঘাগরা|চুড়িদার/i, "salwar"],
    [/\b(dress|gown)\b|ड्रेस|ড্রেস/i, "frock"],
    [/jeans|t-?shirt|jacket|coat|\bsuit\b|blazer|जींस|जैकेट|কোট|জিন্স/i, "shirt"],
    [/pajama|pyjama|पजामा|পায়জামা/i, "kurta"],
    [/banyan|बनियान/i, "dhoti"],
  ];
  const TRIM_WORDS = "border|trim|work|embroidery|lace|dupatta|belt|sash|buttons?|पल्लू|किनारी|दुपट्टा|পাড়|ওড়না";
  const GOLD = /\b(gold|golden|zari)\b|सुनहर|सोने|ज़री|সোনালি|জরি/i;
  function colourName(hex) {
    const i = COLORS.findIndex(([, c]) => c === hex);
    return i < 0 ? "" : ["red", "blue", "green", "yellow", "orange", "purple", "pink", "white", "black", "brown", "grey"][i] || "";
  }

  function applyDress(name, raw) {
    const ch = findChar(name);
    if (!ch) return;
    const text = (raw || "").replace(/\s+/g, " ").trim().slice(0, 200);
    const prev = looks[name] || {};
    if (text === (prev.dress || "")) return;
    const next = { ...prev };
    for (const k of ["dress", "dressExtras", "outfit", "top", "bottom", "accent"]) delete next[k];
    // the extras an earlier 👗 text added go away again; your own 🎨 choices stay
    let extras = next.extras ? next.extras.filter((x) => !(prev.dressExtras || []).includes(x)) : null;
    const said = [];
    if (text) {
      // a colour named before "border / dupatta / …" (and gold / zari) colours the trim, not the garment
      let accent = "";
      const rest = text.replace(new RegExp(`(\\S+)\\s+(${TRIM_WORDS})`, "gi"), (m, w) => {
        const col = COLORS.find(([rx]) => rx.test(w));
        if (col && !accent) accent = col[1];
        return col || GOLD.test(w) ? " " : m;
      });
      if (!accent && GOLD.test(text)) accent = "#e2b23a";
      const d = fromDescription(rest.replace(new RegExp(GOLD.source, "gi"), " "));
      let outfit = DRESS_OUTFITS[0][0].test(text) ? "royal" : d.outfit;
      if (!outfit) outfit = (DRESS_OUTFITS.find(([rx]) => rx.test(text)) || [])[1];
      if (outfit) { next.outfit = outfit; said.push(labelOf(options.outfits, outfit)); }
      if (d.top) next.top = d.top;
      if (d.bottom) next.bottom = d.bottom;
      if (outfit === "vest") {
        // "green vest over a grey t-shirt": the vest's colour is the top, the T-shirt's the accent
        const colBefore = (rx) => { const m = text.match(new RegExp(`(\\S+)\\s+(?:${rx})`, "i")); return m && COLORS.find(([c]) => c.test(m[1])); };
        const v = colBefore("vest|waistcoat|koti|bandi|कोटी|बंडी|কোটি"), ts = colBefore("t-?shirt|tshirt|गंजी|গেঞ্জি");
        if (v) next.top = v[1];
        if (ts) { next.accent = ts[1]; said.push(colourName(ts[1]) + " T-shirt"); }
      }
      if (d.top && d.top === d.bottom) said.push(colourName(d.top) + " clothes");
      else {
        if (d.top) said.push(colourName(d.top) + " top");
        if (d.bottom) said.push(colourName(d.bottom) + " bottom");
      }
      if (accent) { next.accent = accent; said.push((accent === "#e2b23a" ? "gold" : colourName(accent)) + " border / trim"); }
      const add = d.extras.filter((x) => DRESS_EXTRAS.has(x));
      if (add.length) {
        const base = extras ?? [...(ch.extras || [])];
        const added = add.filter((x) => !base.includes(x));
        extras = [...base, ...added];
        if (added.length) next.dressExtras = added;
        add.forEach((x) => said.push(labelOf(options.extras, x).toLowerCase()));
      }
      next.dress = text;
    }
    if (extras) {
      const same = extras.length === (ch.extras || []).length && extras.every((x) => (ch.extras || []).includes(x));
      if (same && (!prev.extras || prev.dressExtras?.length)) delete next.extras; else next.extras = extras;
    }
    setLook(name, next, !text ? `👗 ${name}: clothes as saved again`
      : said.length ? `👗 ${name}: ${said.filter(Boolean).join(" · ")}`
      : `👗 ${name}: no clothes words found – try e.g. “red saree with gold border” or “white kurta, black pajama”`);
  }

  $("#lkReset").addEventListener("click",() => setLook(lookName, null, `${lookName}: back to the saved look in this video`));
  $("#lkCancel").addEventListener("click", () => lookDlg.close());   // ✕ Cancel: nothing is changed
  $("#lkDone").addEventListener("click", () => {
    const o = {};
    if ($("#lkHair").value) o.hair = $("#lkHair").value;
    if ($("#lkOutfit").value) o.outfit = $("#lkOutfit").value;
    for (const [key, id] of [["hairColor", "HairColor"], ["top", "Top"], ["bottom", "Bottom"], ["accent", "Accent"]])
      if ($("#lk" + id + "On").checked) o[key] = $("#lk" + id).value;
    if ($("#lkSizeOn").checked) o.size = +$("#lkSize").value;
    if ($("#lkExtrasOn").checked) o.extras = $$("#lkExtras input:checked").map((x) => x.value);
    const had = looks[lookName] || {};
    if (had.dress) { o.dress = had.dress; if (had.dressExtras) o.dressExtras = had.dressExtras; }   // the 👗 words stay
    setLook(lookName, o, `🎨 ${lookName}: new look in this video`);
  });

  // previews being drawn: scene object -> AbortController (kept by scene, so moving / editing scenes keeps it right)
  const previewCtrls = new Map();

  async function previewScene(i, btn) {
    const sc = scenes[i];
    if (previewCtrls.has(sc)) {   // "✕ Cancel preview": the website stops drawing at once
      previewCtrls.get(sc).abort();
      return;
    }
    const fd = new FormData(form);
    fd.set("script", currentScript());
    fd.set("sceneIndex", String(i));
    fd.delete("backgroundImage");
    fd.delete("music");
    const ctrl = new AbortController();
    previewCtrls.set(sc, ctrl);
    btn.classList.add("danger");
    btn.textContent = "✕ Cancel preview";
    btn.title = "Stop drawing this preview";
    try {
      const r = await fetch("api/preview-scene", { method: "POST", body: fd, signal: ctrl.signal });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(data.error || `Server error ${r.status}`);
      $("#imgTitle").textContent = `Scene ${scenes.indexOf(sc) + 1} – preview`;
      $("#imgView").src = data.url;
      $("#imgDialog").showModal();
    } catch (ex) {
      if (!ctrl.signal.aborted) alert(ex.message);
    } finally {
      previewCtrls.delete(sc);
      // the scene card may have been redrawn meanwhile: reset whichever preview button it has now
      const idx = scenes.indexOf(sc);
      const b = idx >= 0 ? board.querySelector(`[data-k="preview"][data-s="${idx}"]`) : null;
      if (b) {
        b.classList.remove("danger");
        b.textContent = "🖼 Preview";
        b.title = "";
      }
    }
  }

  // ================================================================ create the video
  async function submit(e) {
    e.preventDefault();
    const err = $("#formError");
    err.classList.add("hidden");
    if (mode === "board") detachSamples();
    if (mode === "board") scriptBox.value = toScript(scenes);
    const btn = $("#submitBtn");
    btn.disabled = true;
    btn.textContent = "Sending…";
    try {
      const r = await fetch("api/jobs", { method: "POST", body: new FormData(form) });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(data.error || `Server error ${r.status}`);
      await refreshJobs();
      jobsBox.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (ex) {
      err.textContent = ex.message;
      err.classList.remove("hidden");
    } finally {
      btn.disabled = false;
      btn.textContent = "🎥 Create video";
    }
  }

  // ================================================================ character library
  let charFilter = "all";

  async function loadCharacters() {
    const r = await fetch("api/characters");
    if (!r.ok) throw new Error(`Could not load the characters (server error ${r.status}).`);
    characters = await r.json();
    $("#charCount").textContent = characters.length;
    renderCharacters();
  }

  function renderCharacters() {
    const q = norm($("#charSearch").value);
    const list = characters.filter((c) =>
      (charFilter === "all" || (charFilter === "mine" ? !c.builtin || c.modified : kindOf(c.base) === charFilter))
      && (!q || norm(c.name).includes(q) || norm(c.description).includes(q)));
    $("#charGrid").innerHTML = list.map((c) => `
      <article class="ccard ${cardDraws.has(c.id) ? "busy" : ""} ${charSel.has(c.id) ? "picked" : ""}" data-id="${esc(c.id)}">
        <label class="cpick" title="Select ${esc(c.name)} (to delete several characters at once)"><input type="checkbox" data-pick="${esc(c.id)}" ${charSel.has(c.id) ? "checked" : ""} aria-label="Select ${esc(c.name)}" /></label>
        <div class="pic">${avatar(c)}<span class="tag">${esc(label([...options.peopleBases, ...options.animalBases, ...options.birdBases], c.base))}</span></div>
        <div class="info"><b>${esc(c.name)}</b><span class="muted">${esc(c.description || "")}</span>
          <span class="muted">🔊 ${esc(label(options.voices, c.voice))}${c.pitch ? ` ${c.pitch > 0 ? "+" : ""}${c.pitch}` : ""}${c.modified ? " · changed" : ""}</span></div>
        <div class="acts">
          <button type="button" class="ghost small" data-act="edit">✏ Edit</button>
          <button type="button" class="ghost small" data-act="use" title="Add to the last scene of the story">➕ Story</button>
          <button type="button" class="ghost small" data-act="tags" title="🏷 The words that bring ${esc(c.name)} into a story – English, Hindi or Bengali. A scene whose words say one of them gets this character.">🏷</button>
          ${cardDraws.has(c.id)
            ? `<button type="button" class="ghost small danger" data-act="draw" title="Stop drawing this picture">✕ Cancel</button>`
            : c.previewUrl ? "" : `<button type="button" class="ghost small" data-act="draw" title="Draw the picture">🖼</button>`}
          ${!c.builtin ? `<button type="button" class="ghost small danger" data-act="del" title="Delete ${esc(c.name)} (↺ Undo for 15 s)">🗑</button>`
            : c.modified ? `<button type="button" class="ghost small" data-act="del" title="Back to the original look">↺</button>`
            : `<button type="button" class="ghost small danger" data-act="del" title="Remove ${esc(c.name)} from the gallery (bring back: ⚙ Settings → Clean up)">🗑</button>`}
        </div>
      </article>`).join("") || `<p class="muted">No characters match.</p>`;
    charShown = list.map((c) => c.id);
    charBulkSync();
  }

  // ☑ several characters at once: tick the cards, then one "Delete selected" (with ↺ Undo for all of them)
  const charSel = new Set();
  let charShown = [];
  function charBulkSync() {
    for (const id of [...charSel]) if (!characters.some((c) => c.id === id)) charSel.delete(id);
    const n = charSel.size;
    $("#charSelCount").textContent = n ? `${n} selected` : "Tick the box on a card to select it.";
    $("#charSelNone").classList.toggle("hidden", !n);
    $("#charSelDelete").classList.toggle("hidden", !n);
    $("#charSelDelete").textContent = `🗑 Delete selected (${n})`;
  }
  $("#charGrid").addEventListener("change", (e) => {
    const box = e.target.closest("input[data-pick]");
    if (!box) return;
    box.checked ? charSel.add(box.dataset.pick) : charSel.delete(box.dataset.pick);
    box.closest(".ccard").classList.toggle("picked", box.checked);
    charBulkSync();
  });
  $("#charSelAll").addEventListener("click", () => { charShown.forEach((id) => charSel.add(id)); renderCharacters(); });
  $("#charSelNone").addEventListener("click", () => { charSel.clear(); renderCharacters(); });
  $("#charSelDelete").addEventListener("click", async () => {
    const list = characters.filter((c) => charSel.has(c.id));
    if (!list.length) return;
    const own = list.filter((c) => !c.builtin), reset = list.filter((c) => c.builtin && c.modified), hide = list.filter((c) => c.builtin && !c.modified);
    const used = list.filter((c) => scenes.some((s) => s.cast.some((x) => norm(x.name) === norm(c.name))));
    const names = (l) => l.slice(0, 6).map((c) => c.name).join(", ") + (l.length > 6 ? ` and ${l.length - 6} more` : "");
    if (!confirm([`Delete ${list.length} character${list.length === 1 ? "" : "s"}?`,
      own.length ? `• ${own.length} of yours will be deleted: ${names(own)}` : "",
      reset.length ? `• ${reset.length} changed built-in one(s) go back to their original look: ${names(reset)}` : "",
      hide.length ? `• ${hide.length} built-in one(s) are removed from the gallery (bring back: ⚙ Settings → Clean up): ${names(hide)}` : "",
      used.length ? `\n${used.length} of them are used in the story on the first tab (${names(used)}) – those scenes show a default look until you pick someone else.` : "",
      "\n↺ Undo brings them all back for 15 seconds."].filter(Boolean).join("\n"))) return;
    const btn = $("#charSelDelete");
    btn.disabled = true;
    const gone = [], failed = [];
    for (let i = 0; i < list.length; i++) {
      btn.textContent = `Deleting ${i + 1} of ${list.length}…`;
      try {
        const r = await fetch(`api/characters/${encodeURIComponent(list[i].id)}`, { method: "DELETE" });
        (r.ok ? gone : failed).push(JSON.parse(JSON.stringify(list[i])));
      } catch { failed.push(list[i]); }
    }
    btn.disabled = false;
    charSel.clear();
    await loadCharacters();
    renderBoard();
    document.dispatchEvent(new CustomEvent("library:changed"));
    if (failed.length) alert(`${failed.length} could not be deleted (locked in the Asset Library, or the website was not reached): ${names(failed)}`);
    if (gone.length) undoToast(`🗑 ${gone.length} character${gone.length === 1 ? " was" : "s were"} deleted`, async () => {
      let back = 0;
      for (const c of gone) {
        const u = await fetch("api/characters/restore", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(c) }).catch(() => null);
        if (u?.ok) back++;
      }
      await loadCharacters();
      renderBoard();
      document.dispatchEvent(new CustomEvent("library:changed"));
      return `✅ ${back} of ${gone.length} character(s) are back`;
    });
  });

  $("#charFilters").addEventListener("click", (e) => {
    const b = e.target.closest("[data-filter]");
    if (!b) return;
    charFilter = b.dataset.filter;
    $$("#charFilters .chip").forEach((x) => x.classList.toggle("active", x === b));
    renderCharacters();
  });
  $("#charSearch").addEventListener("input", renderCharacters);

  $("#charGrid").addEventListener("click", async (e) => {
    const b = e.target.closest("[data-act]");
    if (!b) return;
    const card = b.closest(".ccard");
    const c = characters.find((x) => x.id === card.dataset.id);
    if (b.dataset.act === "edit") openEditor(c);
    else if (b.dataset.act === "del") deleteCharacter(c);
    else if (b.dataset.act === "tags") {
      // 🏷 this character's own words (kept in the Asset library under char:<id>)
      const id = "char:" + c.id;
      let tg;
      try {
        const r = await fetch("api/assets/tags?id=" + encodeURIComponent(id));
        tg = await r.json();
        if (!r.ok) throw new Error(tg.error || r.status);
      } catch (ex) { alert("🏷 The words of this character could not be loaded: " + ex.message); return; }
      const others = (tg.all || []).filter((w) => !(tg.mine || []).includes(w));
      const typed = prompt(`🏷 Words that bring ${c.name} into a story\n\nAny language – English, Hindi, Bengali – separated by commas.\nA scene whose words (or picture box) say one of them gets ${c.name}.\n\n` +
        `Code: ${tg.code}\nThe studio's own words for this character: ${others.slice(0, 12).join(", ") || "–"}`, (tg.mine || []).join(", "));
      if (typed === null) return;
      const r2 = await fetch("api/assets/tags", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id, tags: typed }) });
      const j2 = await r2.json().catch(() => ({}));
      if (!r2.ok) { alert("🏷 " + (j2.error || "The words could not be saved.")); return; }
      document.dispatchEvent(new CustomEvent("library:changed"));
      b.textContent = "🏷 ✓";
      setTimeout(() => { b.textContent = "🏷"; }, 1500);
    }
    else if (b.dataset.act === "use") {
      if (!scenes.length) scenes.push(emptyScene());
      const s = scenes[scenes.length - 1];
      if (!s.cast.some((x) => norm(x.name) === norm(c.name))) s.cast.push({ name: c.name, action: "idle" });
      renderBoard();
      changed(true);
      b.textContent = "✓ Added";
      setTimeout(() => { b.textContent = "➕ Story"; }, 1500);
    } else if (b.dataset.act === "draw") {
      if (cardDraws.has(c.id)) { cardDraws.get(c.id).abort(); return; }   // second click = cancel
      const ctrl = new AbortController();
      cardDraws.set(c.id, ctrl);
      b.textContent = "✕ Cancel";
      b.classList.add("danger");
      card.classList.add("busy");
      try { await drawPicture(c, "bangla2d", ctrl.signal); } catch (ex) { if (!ctrl.signal.aborted) alert(ex.message); }
      cardDraws.delete(c.id);
      renderCharacters();   // redraws the card (normal button again)
    }
  });

  const cardDraws = new Map();   // character id -> AbortController of the picture being drawn from its card
  const currentStyle = () => $("#styles input:checked")?.value || "bangla2d";

  /** signal: an AbortController's signal – aborting it makes the website stop drawing at once */
  async function drawPicture(c, style = "bangla2d", signal = undefined) {
    const r = await fetch(`api/characters/preview?style=${encodeURIComponent(style)}`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(c), signal,
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error || `Server error ${r.status}`);
    const hit = characters.find((x) => x.id === c.id);
    if (hit && style === "toon") hit.previewUrl = data.url;
    return data.url;
  }

  // "Draw missing pictures" – while it runs the same button stops it
  let drawAllCtrl = null;
  $("#drawAll").addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    if (drawAllCtrl) { drawAllCtrl.abort(); return; }   // ✕ Stop drawing
    const todo = characters.filter((c) => !c.previewUrl);
    if (!todo.length) { $("#drawStatus").textContent = "All characters already have a picture."; return; }
    const ctrl = drawAllCtrl = new AbortController();
    const label = btn.textContent;
    btn.textContent = "✕ Stop drawing";
    btn.classList.add("danger");
    let done = 0, failed = "";
    for (let i = 0; i < todo.length && !ctrl.signal.aborted; i++) {
      $("#drawStatus").textContent = `Drawing ${i + 1} of ${todo.length}: ${todo[i].name}… (about 5–10 s each)`;
      const card = $(`.ccard[data-id="${CSS.escape(todo[i].id)}"]`);
      card?.classList.add("busy");
      try {
        await drawPicture(todo[i], "bangla2d", ctrl.signal);
        done++;
      } catch (ex) {
        card?.classList.remove("busy");
        if (!ctrl.signal.aborted) failed = ex.message;
        break;
      }
      renderCharacters();
    }
    $("#drawStatus").textContent = ctrl.signal.aborted ? `Stopped – ${done} of ${todo.length} picture(s) drawn.`
      : failed || "Done – all pictures drawn.";
    drawAllCtrl = null;
    btn.textContent = label;
    btn.classList.remove("danger");
    renderCharacters();
    renderBoard();
  });

  // ---------------------------------------------------------------- character editor
  const dlg = $("#charDialog");
  const cf = $("#charForm");
  let editing = null;

  function fillEditorLists() {
    const base = $("#charBase");
    const keepBase = base.value;
    const allBases = [...options.peopleBases, ...options.animalBases, ...options.birdBases];
    const mine = (options.customTypes || []).map((t) => ({ id: "ct:" + t.id, label: `${t.label} (drawn like ${label(allBases, t.like)})` }));
    base.innerHTML = [["People", options.peopleBases], ["Animals", options.animalBases], ["Birds", options.birdBases]]
      .map(([g, list]) => `<optgroup label="${g}">${optionsHtml(list, "")}</optgroup>`).join("")
      + (mine.length ? `<optgroup label="➕ My types">${optionsHtml(mine, "")}</optgroup>` : "")
      + `<optgroup label="Not in the list?"><option value="__new">➕ Add a new type…</option></optgroup>`;
    if (keepBase && [...base.options].some((o) => o.value === keepBase)) base.value = keepBase;
    fill($("#charVoice"), engineVoices(), false);
    fill($("#charOutfit"), options.outfits, false);
    fill($("#charHair"), options.hairs, false);
    fill($("#charProp"), options.proportions, false);
    fill($("#charMood"), options.moods || [{ id: "", label: "Normal" }], false);
    $("#charExtras").innerHTML = options.extras.map((x) =>
      `<label><input type="checkbox" name="extra" value="${esc(x.id)}" /> ${esc(x.label)}</label>`).join("");
  }

  const DEFAULT_LOOK = {
    skin: "#c98a55", top: "#3a8ee6", bottom: "#2b3a55", accent: "#f2c14e", hairColor: "#15100d",
  };
  const ANIMAL_COLORS = {
    dog: ["#b47a40", "#f3e3c8"], cat: ["#e8913a", "#fff2de"], cow: ["#f6f2ea", "#2f2a28"], goat: ["#f0eadc", "#8a6a4a"],
    tiger: ["#f08a24", "#fff4e2"], lion: ["#e2aa4c", "#8a4b1c"], elephant: ["#9aa1ab", "#eae2d2"], horse: ["#8c5631", "#2e1a10"],
    deer: ["#c68a4b", "#fff4e0"], rabbit: ["#f2efea", "#f2a7b3"], fox: ["#e06a1e", "#fff6ea"], jackal: ["#a88a5e", "#ece0c8"],
    bear: ["#6b4426", "#c9a27a"], crocodile: ["#4f7a3a", "#c9d98a"], crow: ["#25252b", "#55555f"], parrot: ["#2fb34a", "#e83a3a"],
    sparrow: ["#9a6a3c", "#eed9b8"], peacock: ["#1f50c0", "#2f9a6a"], owl: ["#8a6a48", "#ecdcbc"], hen: ["#f6f2ea", "#d8302a"],
    duck: ["#f6f2ea", "#f0a020"],
  };

  function toForm(c) {
    cf.name.value = c.name || "";
    cf.base.value = c.base || "boy";
    fill($("#charVoice"), engineVoices(c.voice), false);
    cf.voice.value = c.voice && c.voice !== "auto" ? c.voice : "male";
    cf.size.value = c.size || 1;
    cf.proportion.value = c.proportion || "cartoon";
    cf.pitch.value = c.pitch || 0;
    cf.rate.value = c.rate || 0;
    const animal = isAnimal(cf.base.value);
    const ac = ANIMAL_COLORS[cf.base.value] || [];
    cf.skin.value = c.skin || DEFAULT_LOOK.skin;
    cf.top.value = c.top || (animal ? ac[0] : DEFAULT_LOOK.top) || DEFAULT_LOOK.top;
    cf.bottom.value = c.bottom || DEFAULT_LOOK.bottom;
    cf.accent.value = c.accent || (animal ? ac[1] : DEFAULT_LOOK.accent) || DEFAULT_LOOK.accent;
    cf.hairColor.value = c.hairColor || DEFAULT_LOOK.hairColor;
    cf.outfit.value = c.outfit || (["girl"].includes(c.base) ? "frock" : ["woman", "oldwoman", "fatwoman"].includes(c.base) ? "saree" : "kurta");
    cf.hair.value = c.hair || (["girl", "woman", "oldwoman", "fatwoman"].includes(c.base) ? "bun" : "short");
    $$("input[name=extra]", cf).forEach((x) => { x.checked = (c.extras || []).includes(x.value); });
    $("#charDesc").value = c.description || "";
    cf.mood.value = c.mood || "";
    setPhoto(c.photo || "", c.photoUrl || (c.photo ? `charphotos/${c.photo}.png` : ""), c.bodyUrl || "", !!c.bodyPhoto);
    $("#cropBox").classList.add("hidden");
    $("#photoFile").value = "";
    // (a look suggestion carries no model: keep the one being edited)
    setModel("model" in c ? (c.model || "") : editModel);
    syncEditor();
    showEditorPicture(c.previewUrl, c.base);
  }

  // 🧊 your own 3D model (.glb / .gltf / .fbx) instead of the drawn body
  let editModel = "";
  function setModel(name, msg = "") {
    editModel = name || "";
    $("#modelCurrent").classList.toggle("hidden", !editModel);
    $("#modelName").textContent = editModel ? `3D model in use (${editModel.split(".").pop().toUpperCase()})` : "";
    $("#modelMsg").textContent = msg;
    $("#modelFile").value = "";
  }
  $("#modelRemove").addEventListener("click", () => setModel("", "Removed – the drawn body is used again (press Save)."));
  $("#modelFile").addEventListener("change", async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    if (file.size > 150 * 1024 * 1024) { $("#modelMsg").textContent = "Too big – max 150 MB."; return; }
    $("#modelMsg").textContent = `Uploading ${file.name} (${(file.size / 1048576).toFixed(1)} MB)…`;
    const fd = new FormData();
    fd.append("model", file, file.name);
    try {
      const r = await fetch("api/characters/model", { method: "POST", body: fd });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.error || `Upload failed (${r.status})`);
      setModel(j.model, "✓ Uploaded. Press Save, then make a video in a 3D cartoon type (it is not shown in the 2D type).");
    } catch (err) {
      $("#modelMsg").textContent = "⚠ " + err.message;
      $("#modelFile").value = "";
    }
  });

  function fromForm() {
    return {
      id: editing?.id || "",
      name: cf.name.value.trim(),
      base: cf.base.value,
      voice: cf.voice.value,
      pitch: +cf.pitch.value,
      rate: +cf.rate.value,
      size: +cf.size.value,
      proportion: cf.proportion.value,
      skin: cf.skin.value, top: cf.top.value, bottom: cf.bottom.value, accent: cf.accent.value, hairColor: cf.hairColor.value,
      outfit: cf.outfit.value, hair: cf.hair.value,
      extras: $$("input[name=extra]:checked", cf).map((x) => x.value),
      description: $("#charDesc").value.trim(),
      mood: cf.mood.value,
      photo: editPhoto,
      bodyPhoto: !!editBodyUrl && $("#useBody").checked,
      bodyUrl: editBodyUrl || null,
      model: editModel,
    };
  }

  function syncEditor() {
    const animal = isAnimal(cf.base.value);
    cf.classList.toggle("animal", animal);
    $("#topLabel").textContent = animal ? "Main colour" : "Top / clothes";
    $("#accentLabel").textContent = animal ? "Second colour" : "Accent";
    $("#pitchVal").textContent = (cf.pitch.value > 0 ? "+" : "") + cf.pitch.value + " Hz";
    $("#rateVal").textContent = (cf.rate.value > 0 ? "+" : "") + cf.rate.value + " %";
  }

  function showEditorPicture(url, base) {
    $("#charPreview").innerHTML = url ? `<img src="${esc(url)}" alt="Character picture" />`
      : `<span class="avatar">${EMOJI[base] || "🙂"}</span>`;
  }

  function openEditor(c, fromPicker = false) {
    editing = c || null;
    draftRename = null;   // (set again right after this by "➕ Create" in the pasted-story report)
    addToSceneAfterSave = fromPicker ? pickScene : -1;
    $("#charTitle").textContent = c ? `Edit ${c.name}` : "New character";
    $("#charError").classList.add("hidden");
    cancelAnalysis(true);   // a photo still being looked at belongs to the character opened before
    $("#photoAnalysis").classList.add("hidden");
    $("#descUnderstood").textContent = "";
    const del = $("#charDelete");
    del.textContent = c?.builtin ? (c.modified ? "↺ Reset to original" : "🗑 Remove from gallery") : "🗑 Delete";
    del.classList.toggle("hidden", !c);
    toForm(c ? { model: "", ...c } : { name: "", base: "boy", voice: "boy", model: "" });
    dlg.showModal();
  }

  // (the type shown before the list was opened: "➕ Add a new type…" is not a type itself)
  const rememberBase = () => { if (cf.base.value && cf.base.value !== "__new" && !cf.base.value.startsWith("ct:")) cf.base.dataset.was = cf.base.value; };
  cf.base.addEventListener("focus", rememberBase);
  cf.base.addEventListener("pointerdown", rememberBase);
  cf.base.addEventListener("change", () => {
    let b = cf.base.value;
    if (b === "__new") { cf.base.value = cf.base.dataset.was || "boy"; openTypeDialog(); return; }
    // ➕ one of your own types: the listed type it is drawn like, in its own size and colours
    const own = b.startsWith("ct:") ? (options.customTypes || []).find((t) => "ct:" + t.id === b) : null;
    if (b.startsWith("ct:")) { b = own ? own.like : cf.base.dataset.was || "boy"; cf.base.value = b; }
    if (isAnimal(b)) {
      const ac = ANIMAL_COLORS[b] || [];
      if (ac[0]) cf.top.value = ac[0];
      if (ac[1]) cf.accent.value = ac[1];
    }
    cf.voice.value = { boy: "boy", girl: "girl", woman: "female", fatwoman: "female", oldman: "oldman", oldwoman: "oldwoman",
      parrot: "girl", hen: "girl", duck: "girl", sparrow: "boy", cat: "boy", rabbit: "boy", monkey: "boy", deer: "girl",
      cow: "female", goat: "female", peacock: "female", elephant: "oldman", owl: "oldman", bear: "oldman" }[b] || "male";
    if (["woman", "oldwoman", "fatwoman"].includes(b) && !["saree", "salwar", "royal"].includes(cf.outfit.value)) cf.outfit.value = "saree";
    if (b === "girl" && !["frock", "uniform", "salwar"].includes(cf.outfit.value)) cf.outfit.value = "frock";
    if (["woman", "oldwoman", "girl", "fatwoman"].includes(b) && ["short", "bald", "tiki", "spiky"].includes(cf.hair.value)) cf.hair.value = b === "girl" ? "pigtails" : "bun";
    if (b.startsWith("old")) cf.hairColor.value = "#e6e3dc";
    if (b === "monkey") { cf.outfit.value = "none"; cf.hair.value = "none"; cf.skin.value = "#8a5a33"; }
    if (own) {
      if (own.top) cf.top.value = own.top;
      if (own.accent) cf.accent.value = own.accent;
      cf.size.value = own.size;
      if (!cf.description.value.trim()) cf.description.value = own.label;
      $("#descUnderstood").textContent = `Your type “${own.label}”: drawn with the ${label([...options.peopleBases, ...options.animalBases, ...options.birdBases], own.like)} body, in its own size and colours.`;
    }
    syncEditor();
    showEditorPicture(null, b);
  });

  // ---------------------------------------------------------------- ➕ own types (Services/CustomTypes.cs)
  // A type that is not in the list: its name, the words that mean it, the listed type it is drawn like, its size
  // and two colours. Saved on the server; from then on in the Type list, in descriptions and in the story reader.
  const typeDlg = $("#typeDialog"), tf = $("#typeForm");
  let ownTypeRx = null;
  function drawTypeList() {
    const all = [...options.peopleBases, ...options.animalBases, ...options.birdBases];
    const list = options.customTypes || [];
    $("#typeList").innerHTML = list.length ? list.map((t) => `<div class="typerow"><span><b>${esc(t.label)}</b>
        <span class="muted small-text">– drawn like ${esc(label(all, t.like))}, size ${t.size}
        ${t.top ? `<i class="sw" style="background:${esc(t.top)}"></i>` : ""}${t.accent ? ` <i class="sw" style="background:${esc(t.accent)}"></i>` : ""}
        · words: ${esc((t.words || []).join(", "))}</span></span>
        <span class="row"><button type="button" class="ghost small" data-type-edit="${esc(t.id)}">✏ Change</button>
        <button type="button" class="ghost small danger" data-type-del="${esc(t.id)}">✕</button></span></div>`).join("")
      : `<p class="muted small-text">None yet.</p>`;
  }
  function typesChanged(all) {
    options.customTypes = all || [];
    ownTypeRx = null;
    fillEditorLists();
    drawTypeList();
  }
  let typeEditing = "";
  function openTypeDialog(t) {
    const like = $("#typeLike");
    like.innerHTML = [["People", options.peopleBases], ["Animals", options.animalBases], ["Birds", options.birdBases]]
      .map(([g, list]) => `<optgroup label="${g}">${optionsHtml(list, "")}</optgroup>`).join("");
    typeEditing = t ? t.id : "";
    tf.label.value = t ? t.label : "";
    tf.words.value = t ? (t.words || []).filter((w) => w.toLowerCase() !== t.label.toLowerCase()).join(", ") : "";
    like.value = t ? t.like : (isAnimal(cf.base.value) ? cf.base.value : "sparrow");
    tf.size.value = t ? t.size : 1;
    tf.top.value = (t && t.top) || cf.top.value || "#6f8f3a";
    tf.accent.value = (t && t.accent) || cf.accent.value || "#e6d36a";
    $("#typeSizeVal").textContent = tf.size.value;
    $("#typeSave").textContent = t ? "💾 Save the changes" : "💾 Save the type";
    $("#typeMsg").textContent = "";
    $("#typeMsg").className = "small-text";
    drawTypeList();
    if (!typeDlg.open) typeDlg.showModal();
    tf.label.focus();
  }
  tf.size.addEventListener("input", () => { $("#typeSizeVal").textContent = tf.size.value; });
  $("#typeClose").addEventListener("click", () => typeDlg.close());
  $("#typeSave").addEventListener("click", async () => {
    const msg = $("#typeMsg");
    const body = { id: typeEditing, label: tf.label.value.trim(), like: $("#typeLike").value, size: +tf.size.value, top: tf.top.value, accent: tf.accent.value,
      words: tf.words.value.split(/[,،;\n]+/).map((w) => w.trim()).filter(Boolean) };
    if (body.label.length < 2) { msg.textContent = "⚠ Write the name of the new type first."; msg.className = "small-text error"; return; }
    msg.textContent = "Saving…";
    msg.className = "small-text";
    try {
      const r = await fetch("api/types", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(d.error || `Server error ${r.status}`);
      typesChanged(d.all);
      typeDlg.close();
      // the character being made gets the new type at once
      if (dlg.open) { cf.base.value = "ct:" + d.saved.id; cf.base.dispatchEvent(new Event("change")); typeChosen = true; }
    } catch (e) { msg.textContent = "⚠ " + e.message; msg.className = "small-text error"; }
  });
  $("#typeList").addEventListener("click", async (e) => {
    const ed = e.target.closest("[data-type-edit]"), del = e.target.closest("[data-type-del]");
    if (ed) return openTypeDialog((options.customTypes || []).find((t) => t.id === ed.dataset.typeEdit));
    if (!del) return;
    const t = (options.customTypes || []).find((x) => x.id === del.dataset.typeDel);
    if (!t || !confirm(`Remove your type “${t.label}” from the list? Characters already made with it stay as they are.`)) return;
    try {
      const r = await fetch("api/types/" + encodeURIComponent(t.id), { method: "DELETE" });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(d.error || `Server error ${r.status}`);
      typesChanged(d.all);
    } catch (err) { $("#typeMsg").textContent = "⚠ " + err.message; }
  });
  /** the own type a text names (its name or one of its words), or null */
  function ownTypeIn(text) {
    const list = options.customTypes || [];
    if (!list.length || !text) return null;
    if (!ownTypeRx) {
      const L = "[\\p{L}\\p{M}]", q = (w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/\s+/g, "\\s+");
      ownTypeRx = list.flatMap((t) => [t.label, ...(t.words || [])].filter((w) => w && w.length >= 2).map((w) => ({ t, len: w.length,
        rx: new RegExp(`(?<!${L})${q(w)}(?:s|es|ের|র|টি|টা|টির|রা|কে|গুলো|গুলি|ों|ें)?(?!${L})`, "iu") })));
    }
    let best = null;
    for (const a of ownTypeRx) {
      const m = a.rx.exec(text);
      if (m && (!best || m.index < best.at || (m.index === best.at && a.len > best.len))) best = { at: m.index, len: a.len, t: a.t };
    }
    return best ? best.t : null;
  }
  cf.addEventListener("input", (e) => { if (e.target.type === "range") syncEditor(); });
  $$("[data-close]", dlg).forEach((b) => b.addEventListener("click", () => dlg.close()));

  // the character editor's picture: "🖼 Draw picture" – while drawing the button becomes "✕ Cancel drawing"
  let drawCtrl = null;
  const drawBtn = $("#charDraw");
  const drawLabel = drawBtn.textContent;

  function cancelDraw() {
    drawCtrl?.abort();
  }

  async function startDraw() {
    cancelDraw();   // a drawing started before (e.g. with older settings) is no longer needed
    const ctrl = drawCtrl = new AbortController();
    const c = fromForm();
    if (!c.name) c.name = "Preview";
    drawBtn.textContent = "✕ Cancel drawing";
    drawBtn.classList.add("danger");
    $("#charPreview").classList.add("busy");
    try {
      // every cartoon type uses the whole-body photo, so preview in the type chosen in the Story studio
      const url = await drawPicture(c, currentStyle(), ctrl.signal);
      if (!ctrl.signal.aborted) showEditorPicture(url, c.base);
    } catch (ex) {
      if (!ctrl.signal.aborted) alert(ex.message);   // cancelled: the old picture simply stays
    } finally {
      if (drawCtrl === ctrl) {
        drawCtrl = null;
        $("#charPreview").classList.remove("busy");
        drawBtn.textContent = drawLabel;
        drawBtn.classList.remove("danger");
      }
    }
  }

  drawBtn.addEventListener("click", () => (drawCtrl ? cancelDraw() : startDraw()));
  dlg.addEventListener("close", cancelDraw);   // closing the editor stops its drawing too

  // saving: the Save button shows "⏳ Saving…" and the editor's Cancel / ✕ stops it
  let saveCtrl = null;
  const saveBtn = cf.querySelector('button[type="submit"]');
  const saveLabel = saveBtn.textContent;
  dlg.addEventListener("close", () => saveCtrl?.abort());

  cf.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (saveCtrl) return;   // already saving
    const err = $("#charError");
    err.classList.add("hidden");
    const ctrl = saveCtrl = new AbortController();
    saveBtn.disabled = true;
    saveBtn.textContent = "⏳ Saving…";
    try {
      const r = await fetch("api/characters", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(fromForm()),
        signal: ctrl.signal,
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(data.error || `Server error ${r.status}`);
      saveCtrl = null;
      // (a character made from a pasted story and given another name: the scene cards follow the new name)
      const renamed = editing && editing.name !== data.name ? editing.name
        : !editing && draftRename && draftRename !== data.name ? draftRename : null;
      if (!editing && draftRename && lastDraft) {
        lastDraft.found.forEach((f) => { if (f.name === draftRename) f.name = data.name; });
        delete standIns[draftRename];
        syncStandIns();
      }
      draftRename = null;
      dlg.close();
      await loadCharacters();
      if (renamed) { // keep the storyboard pointing at the renamed character
        scenes.forEach((s) => {
          s.cast.forEach((c) => { if (c.name === renamed) c.name = data.name; });
          s.lines.forEach((l) => { if (l.speaker === renamed) l.speaker = data.name; });
        });
      }
      if (addToSceneAfterSave >= 0 && scenes[addToSceneAfterSave] && scenes[addToSceneAfterSave].cast.length < 6
          && !scenes[addToSceneAfterSave].cast.some((x) => norm(x.name) === norm(data.name))) {
        scenes[addToSceneAfterSave].cast.push({ name: data.name, action: "idle" });
      }
      addToSceneAfterSave = -1;
      renderBoard();
      changed(true);
      if (lastDraft) renderDraftReport();
      // "↺ Undo" of the save: a new character goes away again, an edited one gets its old look back
      const before = editing ? JSON.parse(JSON.stringify(editing)) : null;
      undoToast(before ? `💾 ${data.name} was saved` : `💾 New character ${data.name} was saved`, async () => {
        const u = !before || (before.builtin && !before.modified)
          ? await fetch(`api/characters/${encodeURIComponent(data.id)}`, { method: "DELETE" })
          : await fetch("api/characters/restore", {
            method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(before),
          });
        if (!u.ok) return "It could not be undone.";
        if (before && before.name !== data.name) {   // the storyboard follows the old name again
          scenes.forEach((s) => {
            s.cast.forEach((c) => { if (c.name === data.name) c.name = before.name; });
            s.lines.forEach((l) => { if (l.speaker === data.name) l.speaker = before.name; });
          });
          changed(true);
        }
        await loadCharacters();
        renderBoard();
        return before ? `↺ ${before.name} has the old look again` : `↺ ${data.name} was removed again`;
      });
      // draw its picture in the background – its card shows "✕ Cancel" meanwhile
      if (!data.previewUrl && !cardDraws.has(data.id)) {
        const draw = new AbortController();
        cardDraws.set(data.id, draw);
        renderCharacters();
        drawPicture(data, "bangla2d", draw.signal).catch(() => {}).finally(() => {
          cardDraws.delete(data.id);
          renderCharacters();
          renderBoard();
        });
      }
    } catch (ex) {
      if (ctrl.signal.aborted) {
        // cancelled: the website may already have saved it – the list shows what is really stored
        loadCharacters().then(() => renderBoard()).catch(() => {});
        return;
      }
      err.textContent = ex.message;
      err.classList.remove("hidden");
    } finally {
      if (saveCtrl === ctrl) saveCtrl = null;
      saveBtn.disabled = false;
      saveBtn.textContent = saveLabel;
    }
  });

  $("#charDelete").addEventListener("click", () => editing && deleteCharacter(editing, () => dlg.close()));

  /** 🗑 deletes one of your characters (a built-in one goes back to its original look) - from its card or from the
   *  editor - with "↺ Undo" */
  async function deleteCharacter(c, before) {
    const used = scenes.filter((s) => s.cast.some((x) => norm(x.name) === norm(c.name))).length;
    const what = c.builtin && !c.modified ? `Remove ${c.name} from the gallery? Stories will not use ${c.name} any more. (Bring back: ⚙ Settings → Clean up.)`
      : c.builtin ? `Reset ${c.name} to the original look?`
      : `Delete ${c.name}?${used ? ` (${used} scene(s) of the story on the first tab use ${c.name} – they show a default look until you pick someone else.)` : ""}`;
    if (!confirm(what)) return;
    const gone = JSON.parse(JSON.stringify(c));   // kept for "↺ Undo"
    const r = await fetch(`api/characters/${encodeURIComponent(c.id)}`, { method: "DELETE" });
    before?.();
    await loadCharacters();
    renderBoard();
    if (r.ok) undoToast(gone.builtin && gone.modified ? `↺ ${gone.name} was reset to the original look` : gone.builtin ? `🗑 ${gone.name} was removed from the gallery` : `🗑 ${gone.name} was deleted`, async () => {
      const u = await fetch("api/characters/restore", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(gone),
      });
      const d = await u.json().catch(() => ({}));
      if (!u.ok) return alert(d.error || `Server error ${u.status}`);
      await loadCharacters();
      renderBoard();
      return `✅ ${gone.name} is back`;
    });
    else if (!r.ok) alert(`${c.name} could not be ${c.builtin ? "reset" : "deleted"} (server error ${r.status}).`);
  }

  /** a small bar at the bottom: "<what happened> – ↺ Undo" for 15 s (actions that finish at once have nothing to cancel) */
  let undoTimer = 0;
  function undoToast(text, undo) {
    const t = $("#undoToast");
    clearTimeout(undoTimer);
    $("#undoText").textContent = text;
    const b = $("#undoBtn");
    b.classList.remove("hidden");
    b.disabled = false;
    b.onclick = async () => {
      b.disabled = true;
      const msg = await undo();
      clearTimeout(undoTimer);
      $("#undoText").textContent = msg || "Undone.";
      b.classList.add("hidden");
      undoTimer = setTimeout(() => t.classList.add("hidden"), 3000);
    };
    t.classList.remove("hidden");
    undoTimer = setTimeout(() => t.classList.add("hidden"), 15000);
  }
  $("#undoClose").addEventListener("click", () => { clearTimeout(undoTimer); $("#undoToast").classList.add("hidden"); });

  // ---------------------------------------------------------------- face photo (crop into an oval, mouth on the line)
  let editPhoto = "";
  let addToSceneAfterSave = -1;
  const crop = { img: null, x: 0, y: 0, s: 1, drag: null };
  const CW = 252, CH = 300, MOUTH_LINE = 0.34; // must match PHOTO_SPLIT in make_cartoon.py
  const canvas = $("#cropCanvas");

  let editBodyUrl = "";
  function setPhoto(id, url, bodyUrl = "", useBody = null) {
    editPhoto = id;
    editBodyUrl = id && bodyUrl ? bodyUrl : "";
    $("#photoCurrent").classList.toggle("hidden", !id);
    if (id) $("#photoThumb").src = url;
    $("#bodyThumb").classList.toggle("hidden", !editBodyUrl);
    $("#bodyChoice").classList.toggle("hidden", !editBodyUrl);
    if (editBodyUrl) $("#bodyThumb").src = editBodyUrl;
    if (useBody !== null) $("#useBody").checked = !!useBody && !!editBodyUrl;
    if (!editBodyUrl) $("#useBody").checked = false;
  }

  function drawCrop() {
    const g = canvas.getContext("2d");
    g.clearRect(0, 0, CW, CH);
    if (crop.img) g.drawImage(crop.img, crop.x, crop.y, crop.img.width * crop.s, crop.img.height * crop.s);
    g.save();   // darken everything outside the oval
    g.fillStyle = "rgba(0,0,0,.55)";
    g.beginPath();
    g.rect(0, 0, CW, CH);
    g.ellipse(CW / 2, CH / 2, CW / 2 - 2, CH / 2 - 2, 0, 0, Math.PI * 2);
    g.fill("evenodd");
    g.restore();
    g.strokeStyle = "#fff";
    g.lineWidth = 2;
    g.beginPath();
    g.ellipse(CW / 2, CH / 2, CW / 2 - 2, CH / 2 - 2, 0, 0, Math.PI * 2);
    g.stroke();
    g.setLineDash([6, 5]);
    g.strokeStyle = "#ffcc33";
    g.beginPath();
    const my = CH * (1 - MOUTH_LINE);
    g.moveTo(CW * 0.18, my);
    g.lineTo(CW * 0.82, my);
    g.stroke();
    g.setLineDash([]);
  }

  function openManualCrop() {
    const img = crop.img;
    if (!img) return;
    crop.s = Math.max(CW / img.width, CH / img.height) * 1.0;
    $("#cropZoom").value = 1;
    crop.base = crop.s;
    crop.x = (CW - img.width * crop.s) / 2;
    crop.y = (CH - img.height * crop.s) / 2;
    $("#cropBox").classList.remove("hidden");
    drawCrop();
  }

  $("#photoFile").addEventListener("change", (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const img = new Image();
    img.onload = () => { crop.img = img; };   // kept for "adjust the face by hand"
    img.src = URL.createObjectURL(file);
    $("#cropBox").classList.add("hidden");
    analysePhoto(file);
  });

  $("#photoManual").addEventListener("click", openManualCrop);

  // ---------------------------------------------------------------- photo analysis → character
  const KIND_LABEL = {
    face: "Face close-up", head_shoulders: "Head and shoulders", half_body: "Half body",
    three_quarter: "Body down to the knees", full_body: "Whole body", none: "No person found", unknown: "Picture",
  };
  const FEMALE = ["girl", "woman", "oldwoman", "fatwoman"];
  let analyseRun = 0;

  function anShow(icon, title, msg) {
    $("#photoAnalysis").classList.remove("hidden");
    $("#anIcon").textContent = icon;
    $("#anTitle").textContent = title;
    $("#anMsg").textContent = msg || "";
  }

  // the photo being looked at now (for "Cancel")
  let analyseCur = null;   // { run, id, ctrl }

  /** stops the photo analysis; quiet = no message (e.g. another character was opened) */
  function cancelAnalysis(quiet = false) {
    const cur = analyseCur;
    analyseCur = null;
    $("#anCancel").classList.add("hidden");
    if (!cur) return;
    analyseRun++;            // the polling loop ends, a late result is ignored
    cur.ctrl.abort();        // stops the upload
    if (cur.id) fetch(`api/characters/analyze/${encodeURIComponent(cur.id)}/cancel`, { method: "POST" }).catch(() => {});
    if (!quiet) {
      anShow("✕", "Cancelled – the character is unchanged", "Upload another photo, or adjust the face by hand.");
      $("#photoManual").classList.toggle("hidden", !crop.img);
    }
  }
  $("#anCancel").addEventListener("click", () => cancelAnalysis(false));

  async function analysePhoto(file) {
    cancelAnalysis(true);    // a photo chosen before this one is no longer needed
    const run = ++analyseRun;
    const cur = analyseCur = { run, id: "", ctrl: new AbortController() };
    anShow("⏳", "Looking at the photo…", "Uploading…");
    $("#anCancel").classList.remove("hidden");
    $("#anFound").replaceChildren();
    $("#anNotes").replaceChildren();
    $("#photoManual").classList.add("hidden");
    const finish = () => { if (analyseCur === cur) { analyseCur = null; $("#anCancel").classList.add("hidden"); } };
    try {
      const fd = new FormData();
      fd.append("photo", file, file.name || "photo.jpg");
      const r = await fetch("api/characters/analyze", { method: "POST", body: fd, signal: cur.ctrl.signal });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(data.error || `Server error ${r.status}`);
      cur.id = data.id;
      if (run !== analyseRun) {   // cancelled while uploading
        fetch(`api/characters/analyze/${encodeURIComponent(data.id)}/cancel`, { method: "POST" }).catch(() => {});
        return;
      }
      for (;;) { // poll (the first photo also installs the analysis tools)
        await new Promise((res) => setTimeout(res, 1200));
        if (run !== analyseRun) return; // cancelled, or a newer photo was chosen
        const p = await fetch(`api/characters/analyze/${encodeURIComponent(data.id)}`, { signal: cur.ctrl.signal });
        const s = await p.json().catch(() => ({}));
        if (run !== analyseRun || s.state === "cancelled") return;
        if (!p.ok) throw new Error(s.error || `Server error ${p.status}`);
        if (s.state === "error") throw new Error(s.message);
        if (s.state === "done") { finish(); applyAnalysis(s.result); return; }
        anShow(s.state === "installing" ? "⬇" : "⏳", s.state === "installing" ? "Preparing photo analysis (one time)…"
          : "Looking at the photo…", s.message);
      }
    } catch (ex) {
      if (run !== analyseRun) return;
      finish();
      anShow("⚠", "The photo could not be analysed", ex.message);
      $("#photoManual").classList.toggle("hidden", !crop.img);
    }
  }

  function applyAnalysis(res) {
    const found = res.found || [];
    const kind = KIND_LABEL[res.kind] || "Picture";
    const people = res.people > 1 ? ` · ${res.people} people` : "";
    anShow(res.kind === "none" || res.mode === "basic" ? "ℹ" : "✅", kind + people,
      res.kind === "none" ? "" : "Applied to the character below – change anything you like, or write a note.");

    // type: keep man / woman from the chosen type (or the note), take child / adult / elderly / build from the photo
    let base = cf.base.value;
    if (res.kind !== "none" && res.kind !== "unknown") {
      const female = FEMALE.includes(base);
      if (isAnimal(base)) base = "man";
      if (res.age === "child") base = female ? "girl" : "boy";
      else if (res.age === "elder") base = female ? "oldwoman" : "oldman";
      else if (res.build === "heavy") base = female ? "fatwoman" : "fatman";
      else if (res.age === "adult") base = female ? "woman" : (base === "tallman" ? "tallman" : "man");
      // age not visible (face / half-body photo): keep the chosen type
      if (base !== cf.base.value) { cf.base.value = base; cf.base.dispatchEvent(new Event("change")); }
      cf.proportion.value = "realistic";
    }
    const female = FEMALE.includes(base);
    if (res.skin) cf.skin.value = res.skin;
    if (res.hairColor) cf.hairColor.value = res.hairColor;
    if (res.top) cf.top.value = res.top;
    if (res.bottom) cf.bottom.value = res.bottom;
    if (res.accent) cf.accent.value = res.accent;
    if (res.hairLength === "none") cf.hair.value = "bald";
    else if (res.hairLength === "long") cf.hair.value = "long";
    else if (res.hairLength === "short" && ["bald", "tiki", "long", "braid", "pigtails"].includes(cf.hair.value)) cf.hair.value = female ? "bun" : "short";
    const outfit = {
      long_one_piece: female ? (base === "girl" ? "frock" : "saree") : "robe",
      top_long_skirt: female ? "saree" : "dhoti",
      top_trousers: female ? "salwar" : "shirt",
      top_shorts: female ? "frock" : "shorts",
    }[res.garment];
    if (outfit) cf.outfit.value = outfit;
    const ex = new Set($$("input[name=extra]:checked", cf).map((x) => x.value));
    if (res.beard) ex.add("beard");
    if (res.mustache) ex.add("mustache");
    $$("input[name=extra]", cf).forEach((x) => { x.checked = ex.has(x.value); });
    // a whole-body photo: animate the real person (their own body + clothes) – on by default
    if (res.photo) setPhoto(res.photo, res.photoUrl, res.bodyUrl || "", !!res.bodyPhoto);

    // what was found (colour dots for the colours)
    const dot = { "skin colour": res.skin, "hair colour": res.hairColor, "hair colour (grey / white)": res.hairColor,
      "top colour": res.top, "bottom colour": res.bottom };
    const chips = found.map((f) => {
      const s = document.createElement("span");
      if (dot[f]) { const i = document.createElement("i"); i.style.background = dot[f]; s.append(i); }
      s.append(document.createTextNode("✓ " + f));
      return s;
    });
    if (res.build && res.build !== "normal") chips.push(Object.assign(document.createElement("span"), { textContent: "build: " + res.build }));
    if (res.age && res.age !== "unknown") chips.push(Object.assign(document.createElement("span"), { textContent: "looks: " + res.age }));
    $("#anFound").replaceChildren(...chips);
    const notes = [...(res.notes || [])];
    if (res.kind !== "none" && res.kind !== "unknown") notes.push("Man / woman is not guessed from the photo – it follows the Type (or the note).");
    $("#anNotes").replaceChildren(...notes.map((n) => Object.assign(document.createElement("li"), { textContent: n })));
    $("#photoManual").classList.toggle("hidden", !crop.img || !res.photo && res.kind === "none");

    // the note always wins
    const note = $("#charDesc").value.trim();
    if (note) applyNote(note);
    showEditorPicture(null, cf.base.value);
    if (res.bodyPhoto) startDraw(); // show the real person as a character right away
  }

  $("#useBody").addEventListener("change", () => showEditorPicture(null, cf.base.value));

  $("#cropZoom").addEventListener("input", (e) => {
    if (!crop.img) return;
    const ns = crop.base * +e.target.value;
    // zoom around the centre of the oval
    crop.x = CW / 2 - (CW / 2 - crop.x) * ns / crop.s;
    crop.y = CH / 2 - (CH / 2 - crop.y) * ns / crop.s;
    crop.s = ns;
    drawCrop();
  });

  canvas.addEventListener("pointerdown", (e) => {
    if (!crop.img) return;
    canvas.setPointerCapture(e.pointerId);
    const k = CW / canvas.getBoundingClientRect().width;
    crop.drag = { x: e.clientX, y: e.clientY, ox: crop.x, oy: crop.y, k };
  });
  canvas.addEventListener("pointermove", (e) => {
    if (!crop.drag) return;
    crop.x = crop.drag.ox + (e.clientX - crop.drag.x) * crop.drag.k;
    crop.y = crop.drag.oy + (e.clientY - crop.drag.y) * crop.drag.k;
    drawCrop();
  });
  canvas.addEventListener("pointerup", () => { crop.drag = null; });
  canvas.addEventListener("wheel", (e) => {
    if (!crop.img) return;
    e.preventDefault();
    const z = $("#cropZoom");
    z.value = Math.min(4, Math.max(0.3, +z.value * (e.deltaY < 0 ? 1.06 : 0.94)));
    z.dispatchEvent(new Event("input"));
  }, { passive: false });

  function cropToBlob() {
    const W = 430, H = 512, k = W / CW;
    const out = document.createElement("canvas");
    out.width = W;
    out.height = H;
    const g = out.getContext("2d");
    g.drawImage(crop.img, crop.x * k, crop.y * k, crop.img.width * crop.s * k, crop.img.height * crop.s * k);
    g.globalCompositeOperation = "destination-in";
    g.beginPath();
    g.ellipse(W / 2, H / 2, W / 2, H / 2, 0, 0, Math.PI * 2);
    g.fill();
    return new Promise((res) => out.toBlob(res, "image/png"));
  }

  $("#photoUse").addEventListener("click", async (e) => {
    if (!crop.img) return;
    const btn = e.currentTarget;
    btn.disabled = true;
    try {
      const fd = new FormData();
      fd.append("photo", await cropToBlob(), "face.png");
      const r = await fetch("api/characters/photo", { method: "POST", body: fd });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(data.error || `Server error ${r.status}`);
      setPhoto(data.photo, data.url);
      $("#cropBox").classList.add("hidden");
      startDraw(); // show the result
    } catch (ex) {
      alert(ex.message);
    } finally {
      btn.disabled = false;
    }
  });

  $("#photoRemove").addEventListener("click", () => setPhoto("", ""));

  // average colour of a part of the original photo (coordinates in crop-canvas pixels)
  function sample(x0, y0, x1, y1) {
    const img = crop.img;
    const sx = (x) => (x - crop.x) / crop.s, sy = (y) => (y - crop.y) / crop.s;
    const a = { x: Math.max(0, sx(x0)), y: Math.max(0, sy(y0)) }, b = { x: Math.min(img.width, sx(x1)), y: Math.min(img.height, sy(y1)) };
    if (b.x - a.x < 2 || b.y - a.y < 2) return null;
    const c = document.createElement("canvas");
    c.width = 8;
    c.height = 8;
    const g = c.getContext("2d");
    g.drawImage(img, a.x, a.y, b.x - a.x, b.y - a.y, 0, 0, 8, 8);
    const d = g.getImageData(0, 0, 8, 8).data;
    let r = 0, gg = 0, bb = 0;
    for (let i = 0; i < d.length; i += 4) { r += d[i]; gg += d[i + 1]; bb += d[i + 2]; }
    const n = d.length / 4;
    return "#" + [r, gg, bb].map((v) => Math.round(v / n).toString(16).padStart(2, "0")).join("");
  }

  $("#photoColors").addEventListener("click", () => {
    if (!crop.img) return;
    const skin = sample(CW * 0.38, CH * 0.45, CW * 0.62, CH * 0.6);          // cheeks / nose
    const hair = sample(CW * 0.35, CH * 0.02, CW * 0.65, CH * 0.1);          // top of the head
    const top = sample(CW * 0.25, CH * 1.08, CW * 0.75, CH * 1.45);          // below the chin = clothes
    if (skin) cf.skin.value = skin;
    if (hair) cf.hairColor.value = hair;
    if (top) cf.top.value = top;
    $("#photoColors").textContent = top ? "✓ Colours taken" : "✓ Skin & hair taken (clothes not in the photo)";
    setTimeout(() => { $("#photoColors").textContent = "🎨 Take colours from photo"; }, 2500);
  });

  // ---------------------------------------------------------------- choose the characters of a scene
  let pickScene = -1, pickFilter = "all";
  const pickDlg = $("#pickDialog");

  let pickBefore = null;   // the scene's characters and speakers when the picker opened ("✕ Cancel" / Esc)
  function openPicker(i) {
    pickScene = i;
    const sc = scenes[i];
    pickBefore = sc ? { cast: JSON.parse(JSON.stringify(sc.cast)), speakers: sc.lines.map((l) => l.speaker) } : null;
    $("#pickTitle").textContent = `Characters in scene ${i + 1}`;
    renderPicker();
    pickDlg.showModal();
  }
  function pickUndo() {
    const sc = scenes[pickScene];
    if (sc && pickBefore) {
      sc.cast = pickBefore.cast;
      sc.lines.forEach((l, k) => { if (k < pickBefore.speakers.length) l.speaker = pickBefore.speakers[k]; });
    }
    pickBefore = null;
  }
  $("#pickCancel").addEventListener("click", () => { pickUndo(); pickDlg.close(); });
  pickDlg.addEventListener("cancel", pickUndo);   // Esc = cancel too

  function renderPicker() {
    const sc = scenes[pickScene];
    if (!sc) return;
    const q = norm($("#pickSearch").value);
    const list = characters.filter((c) =>
      (pickFilter === "all" || (pickFilter === "mine" ? !c.builtin || c.modified : kindOf(c.base) === pickFilter))
      && (!q || norm(c.name).includes(q) || norm(c.description).includes(q)));
    $("#pickGrid").innerHTML = list.map((c) => {
      const on = sc.cast.some((x) => norm(x.name) === norm(c.name));
      return `<article class="ccard ${on ? "sel" : ""}" data-name="${esc(c.name)}" title="${esc(c.description || "")}">
        <div class="pic">${avatar(c)}</div><div class="info"><b>${esc(c.name)}</b></div></article>`;
    }).join("");
  }

  $("#pickGrid").addEventListener("click", (e) => {
    const card = e.target.closest(".ccard");
    if (!card) return;
    const sc = scenes[pickScene];
    const name = card.dataset.name;
    const at = sc.cast.findIndex((x) => norm(x.name) === norm(name));
    if (at >= 0) {
      sc.cast.splice(at, 1);
      sc.lines.forEach((l) => { if (l.speaker === name) l.speaker = sc.cast[0]?.name || "Narrator"; });
    } else {
      if (sc.cast.length >= 6) { alert("At most 6 characters fit in one scene."); return; }
      sc.cast.push({ name, action: "idle" });
      if (sc.lines.length === 1 && !sc.lines[0].text.trim() && sc.lines[0].speaker === "Narrator") sc.lines[0].speaker = name;
    }
    card.classList.toggle("sel", at < 0);
  });
  $("#pickFilters").addEventListener("click", (e) => {
    const b = e.target.closest("[data-filter]");
    if (!b) return;
    pickFilter = b.dataset.filter;
    $$("#pickFilters .chip").forEach((x) => x.classList.toggle("active", x === b));
    renderPicker();
  });
  $("#pickSearch").addEventListener("input", renderPicker);
  pickDlg.addEventListener("close", () => { renderBoard(); changed(true); });
  $("#pickNew").addEventListener("click", () => {
    pickDlg.close();
    openEditor(null, true);
  });

  // ---------------------------------------------------------------- "make from description" + random
  const WORDS = [
    [/\b(king|raja|maharaja)\b|राजा|রাজা/i, { base: "fatman", outfit: "royal", extras: ["crown", "mustache", "necklace"], top: "#8e2a8a", accent: "#e2b23a" }],
    [/\b(queen|rani)\b|रानी|রানী|রাণী/i, { base: "woman", outfit: "saree", hair: "long", extras: ["crown", "necklace", "earrings"], bottom: "#b0103a" }],
    [/\b(sage|saint|sadhu|monk|rishi)\b|साधु|ऋषि|সাধু|ঋষি/i, { base: "oldman", outfit: "robe", hair: "tiki", extras: ["longbeard", "tilak", "stick"], top: "#f0832b" }],
    [/\b(minister|mantri)\b|मंत्री|মন্ত্রী/i, { base: "tallman", outfit: "kurta", extras: ["turban", "beard"] }],
    [/\b(soldier|guard|sepoy|sipahi)\b|सिपाही|সেপাই/i, { base: "man", outfit: "kurta", extras: ["turban", "mustache", "sword"], top: "#c0392b" }],
    [/\b(thief|chor)\b|चोर|চোর/i, { base: "tallman", outfit: "shirt", hair: "spiky", extras: ["cap", "bag"], top: "#3b3b4f", bottom: "#3b3b4f" }],
    [/\b(teacher|master)\b|शिक्षक|মাস্টার/i, { base: "man", outfit: "shirt", extras: ["glasses"] }],
    [/\b(demon|rakshas|monster)\b|राक्षस|রাক্ষস/i, { base: "fatman", outfit: "loincloth", hair: "spiky", extras: ["horns"], skin: "#5b8c5a" }],
    [/\b(jester|joker|clown)\b|विदूषक|ভাঁড়/i, { base: "fatman", outfit: "dhoti", hair: "tiki", extras: ["gamchha", "tilak"] }],
    [/\b(farmer|villager|kisan)\b|किसान|কৃষক|চাষি/i, { base: "man", outfit: "dhoti", extras: ["gamchha", "mustache"] }],
    [/\b(brahman|brahmin|priest|pandit|purohit)\b|पंडित|पुजारी|ব্রাহ্মণ|পুরোহিত/i, { base: "man", outfit: "dhoti", hair: "tiki", extras: ["janeu", "tilak", "shawl"], top: "#f8f1dd", bottom: "#f8f1dd" }],
    [/\b(dacoit|bandit|lootera|robber)\b|डाकू|लुटेरा|ডাকাত/i, { base: "man", outfit: "dhoti", hair: "long", extras: ["turban", "mustache", "gun", "bandana"], top: "#1e272e", bottom: "#1e272e", accent: "#c0392b" }],
    [/\b(rowdy|goon|gunda|thug)\b|गुंडा|গুন্ডা|মস্তান/i, { base: "fatman", outfit: "shirt", extras: ["mustache", "bandana"], top: "#2d3436", bottom: "#636e72" }],
    [/\b(boatman|majhi|sailor)\b|मांझी|नाविक|মাঝি/i, { base: "man", outfit: "lungi", extras: ["gamchha", "oar"], top: "#f4f1e8", bottom: "#2d6a8f" }],
    [/\b(captain)\b|कप्तान|ক্যাপ্টেন|সারেং/i, { base: "man", outfit: "uniform", extras: ["cap", "mustache"], top: "#f5f6fa", bottom: "#f5f6fa", accent: "#1e3799" }],
    [/\b(driver|chauffeur)\b|ड्राइवर|চালক|ড্রাইভার/i, { base: "man", outfit: "shirt", extras: ["cap", "steering"] }],
    [/\b(baby|infant)\b|शिशु|শিশু|খোকা/i, { base: "baby", outfit: "shorts", hair: "short" }],
    [/\b(toddler)\b/i, { base: "toddler", outfit: "shorts" }],
    [/\bteen(age)?\s*(girl)\b|किशोरी|কিশোরী/i, { base: "teengirl", outfit: "salwar", hair: "braid" }],
    [/\bteen(age)?\s*(boy)?\b|\b(teenager)\b|किशोर|কিশোর/i, { base: "teenboy", outfit: "shirt" }],
    [/\bold (man|person)|grand(father|pa)|\bdadu\b|दादा|দাদু|বুড়ো/i, { base: "oldman", hair: "bald", hairColor: "#e6e3dc" }],
    [/\bold (woman|lady)|grand(mother|ma)|thakuma|granny|दादी|नानी|ঠাকুমা|দিদিমা|বুড়ি/i, { base: "oldwoman", outfit: "saree", hair: "bun", hairColor: "#e6e3dc" }],
    [/\b(fat|round|chubby|plump)\b|मोटा|মোটা/i, { base: "fatman" }],
    [/\b(tall|thin|skinny)\b|लंबा|पतला|লম্বা|রোগা/i, { base: "tallman" }],
    [/\b(girl|daughter)\b|लड़की|मेये|মেয়ে|খুকি/i, { base: "girl", outfit: "frock", hair: "pigtails" }],
    [/\b(boy|son|kid)\b|लड़का|ছেলে|খোকা/i, { base: "boy", outfit: "shorts" }],
    [/\b(woman|lady|mother|wife)\b|औरत|महिला|माँ|মহিলা|মা\b/i, { base: "woman", outfit: "saree", hair: "bun" }],
  ];
  const PARTS = [
    [/saree|sari|साड़ी|শাড়ি/i, { outfit: "saree" }], [/dhoti|धोती|ধুতি/i, { outfit: "dhoti" }], [/kurta|कुर्ता|পাঞ্জাবি/i, { outfit: "kurta" }],
    [/frock|फ्रॉक|ফ্রক/i, { outfit: "frock" }], [/shorts|half.?pant|নিকার/i, { outfit: "shorts" }], [/uniform/i, { outfit: "uniform" }],
    [/salwar|सलवार|সালোয়ার/i, { outfit: "salwar" }], [/robe|चोगा/i, { outfit: "robe" }], [/shirt|trouser|pant/i, { outfit: "shirt" }],
    [/\b(vest|waistcoat|koti|bandi)\b|कोटी|बंडी|জ্যাকেট|কোটি|ফতুয়া/i, { outfit: "vest" }],
    [/bald|गंजा|টাক/i, { hair: "bald" }], [/\bbun\b|जूड़ा|খোঁপা/i, { hair: "bun" }], [/pigtail|চুলের ঝুঁটি/i, { hair: "pigtails" }],
    [/braid|चोटी|বেণী/i, { hair: "braid" }], [/long hair|लंबे बाल|লম্বা চুল/i, { hair: "long" }], [/curly|घुंघराले|কোঁকড়া/i, { hair: "curly" }],
    [/spiky/i, { hair: "spiky" }], [/tiki|shikha|शिखा|টিকি/i, { hair: "tiki" }],
  ];
  const EXTRA_WORDS = {
    mustache: /mustache|moustache|मूंछ|মোচ|গোঁফ/i, beard: /\bbeard|दाढ़ी|দাড়ি/i, longbeard: /long beard|white beard|लंबी दाढ़ी|লম্বা দাড়ি/i,
    glasses: /glasses|spectacles|चश्मा|চশমা/i, turban: /turban|pagri|पगड़ी|পাগড়ি/i, crown: /crown|मुकुट|মুকুট/i,
    cap: /\bcap\b|टोपी|টুপি/i, tilak: /tilak|तिलक|তিলক/i, bindi: /bindi|बिंदी|টিপ/i, earrings: /earring|झुमके|দুল/i,
    necklace: /necklace|हार|হার/i, gamchha: /gamchha|scarf|गमछा|গামছা/i, shawl: /shawl|शॉल|চাদর/i, stick: /stick|cane|लाठी|লাঠি/i,
    sword: /sword|तलवार|তলোয়ার/i, flute: /flute|बांसुरी|বাঁশি/i, bag: /\bbag\b|थैला|ঝোলা/i, flower: /flower|फूल|ফুল/i,
    horns: /horn|सींग|শিং/i,
  };
  const COLORS = [
    [/red|लाल|লাল/i, "#d63c3c"], [/blue|नीला|নীল/i, "#2e6fd6"], [/green|हरा|সবুজ/i, "#2f9a4a"], [/yellow|पीला|হলুদ/i, "#f2c14e"],
    [/orange|saffron|भगवा|केसरिया|গেরুয়া|কমলা/i, "#f0832b"], [/purple|बैंगनी|বেগুনি/i, "#8e2a8a"], [/pink|गुलाबी|গোলাপি/i, "#f25c8a"],
    [/white|सफेद|সাদা/i, "#f4f1e8"], [/black|काला|কালো/i, "#2a2a30"], [/brown|भूरा|বাদামি/i, "#8a5a33"], [/grey|gray|स्लेटी|ধূসর/i, "#8f969e"],
  ];

  // skin tone, hair colour and mood words (English / Hindi / Bengali)
  const SKIN_WORDS = [
    [/\b(fair|pale|light)[- ]?(skin|skinned|complexion)?\b|\bgora\b|गोरा|गोरी|ফর্সা/i, "#e8b896", "fair skin"],
    [/wheatish|\bsanwla\b|sanwli|सांवला|सांवली|শ্যামলা|শ্যামবর্ণ/i, "#c68a5a", "wheatish skin"],
    [/\bbrown[- ](skin|skinned|complexion)/i, "#a86b45", "brown skin"],
    [/\bdark[- ](skin|skinned|complexion)|काली त्वचा|কালো গায়ের রং/i, "#7a4a2c", "dark skin"],
  ];
  const HAIR_COLOR_WORDS = [
    [/(white|grey|gray|silver) (hair|beard)|सफेद बाल|पके बाल|পাকা চুল|সাদা চুল/i, "#e6e3dc", "white hair / beard"],
    [/black hair|काले बाल|কালো চুল/i, "#15100d", "black hair"],
    [/brown hair|भूरे बाल|বাদামি চুল/i, "#5a3a22", "brown hair"],
    [/(golden|blonde?) hair|सुनहरे बाल|সোনালি চুল/i, "#d8b46a", "golden hair"],
    [/\bred hair\b|লাল চুল/i, "#8a3020", "red hair"],
  ];
  const MOOD_WORDS = [
    [/\b(happy|smiling|cheerful|jolly)\b|खुश|हंसमुख|মুখে হাসি|হাসিখুশি|খুশি/i, "happy"],
    [/\b(sad|unhappy|crying)\b|दुखी|उदास|দুঃখী|উদাস/i, "sad"],
    [/\b(angry|furious|grumpy)\b|गुस्से|गुस्सा|क्रोधित|রাগী|রেগে/i, "angry"],
    [/\b(serious|strict|stern)\b|गंभीर|সিরিয়াস|গম্ভীর/i, "serious"],
    [/\b(scared|afraid|frightened|nervous)\b|डरा|डरी|ভীত|ভয় পাওয়া/i, "scared"],
  ];
  // a colour right before a garment colours that garment: "red saree", "white kurta and black pajama"
  const TOP_GARMENTS = /^(kurta|shirt|t-?shirt|tshirt|blouse|top|vest|jacket|coat|robe|frock|dress|uniform|कुर्ता|कमीज|शर्ट|ब्लाउज|पंजाबी|পাঞ্জাবি|জামা|শার্ট|ব্লাউজ|ফ্রক)$/i;
  const BOTTOM_GARMENTS = /^(pants?|trousers?|pajama|pyjama|jeans|dhoti|lungi|skirt|salwar|shorts|saree|sari|पजामा|पैंट|धोती|लुंगी|सलवार|साड़ी|ঘাগরা|প্যান্ট|পায়জামা|ধুতি|লুঙ্গি|সালোয়ার|শাড়ি)$/i;

  // 🐾 The animal or bird a text names - in English, Hindi or Bengali, with the same words as the story reader
  // (options.animalWords: "cat", "बिल्ली", "বিড়াল", "বিড়ালের" → cat; "bird", "tailor bird", "টুনটুনি পাখি" → the small
  // bird). The word that stands first counts; of two at the same place the longer ("tailor bird" before "bird").
  // 2026-11-30: a character described as an animal was drawn as a man - only the English list names were known.
  let animalRx = null;
  function animalIn(text) {
    const all = [...options.animalBases, ...options.birdBases];
    if (!animalRx) {
      const L = "[\\p{L}\\p{M}]", esc2 = (w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/\s+/g, "\\s+");
      const lists = [...all.map((a) => ({ base: a.id, words: [a.id, a.label.split(/[ (]/)[0]] })), ...(options.animalWords || [])];
      animalRx = lists.flatMap((a) => a.words.filter((w) => w && w.length >= 2).map((w) => ({ base: a.base, len: w.length,
        rx: new RegExp(`(?<!${L})${esc2(w)}(?:s|es|ের|র|টি|টা|টির|রা|কে|গুলো|গুলি|ों|ें)?(?!${L})`, "iu") })));
    }
    let best = null;
    for (const a of animalRx) {
      if (!all.some((x) => x.id === a.base)) continue;
      const m = a.rx.exec(text);
      if (m && (!best || m.index < best.at || (m.index === best.at && a.len > best.len))) best = { at: m.index, len: a.len, base: a.base };
    }
    return best ? best.base : (characters.find((c) => isAnimal(c.base) && c.name.length >= 3 && text.includes(c.name)) || {}).base || "";
  }

  function fromDescription(text) {
    const look = { extras: [] };
    const understood = [];
    // ➕ one of your own types comes first ("tailorbird" is yours, not the studio's plain "bird")
    const ownType = ownTypeIn(text);
    const animal = ownType ? (isAnimal(ownType.like) ? ownType.like : "") : animalIn(text);
    if (ownType) {
      look.base = ownType.like;
      if (ownType.top) look.top = ownType.top;
      if (ownType.accent) look.accent = ownType.accent;
      look.size = ownType.size;
      understood.push(`your type “${ownType.label}”`);
    }
    // (an animal is that animal and nothing of a person: "king cobra" wears no crown, "old cat" has no beard)
    if (!animal && !ownType) {
      for (const [rx, v] of WORDS) if (rx.test(text)) { Object.assign(look, { ...v, extras: [...look.extras, ...(v.extras || [])] }); break; }
      for (const [rx, v] of WORDS.slice(-6)) if (rx.test(text) && !look.base) Object.assign(look, v);
    }
    else if (!ownType) look.base = animal;
    if (look.base) understood.push(labelOf([...options.peopleBases, ...options.animalBases, ...options.birdBases], look.base));
    if (!animal) for (const [rx, v] of PARTS) if (rx.test(text)) Object.assign(look, v);
    if (look.outfit) understood.push(labelOf(options.outfits, look.outfit));
    if (look.hair) understood.push(labelOf(options.hairs, look.hair) + " hair");
    if (!animal) {
      for (const [id, rx] of Object.entries(EXTRA_WORDS)) if (rx.test(text)) look.extras.push(id);
      for (const [rx, col, label] of SKIN_WORDS) if (rx.test(text)) { look.skin = col; understood.push(label); break; }
      for (const [rx, col, label] of HAIR_COLOR_WORDS) if (rx.test(text)) { look.hairColor = col; understood.push(label); break; }
    }
    for (const [rx, mood] of MOOD_WORDS) if (rx.test(text)) { look.mood = mood; understood.push(mood); break; }

    // colours: bound to the garment named right after them, otherwise 1st = top, 2nd = bottom
    const words = text.split(/[\s,.;:!?()"“”]+/).filter(Boolean);
    let bound = false;
    words.forEach((w, i) => {
      const col = COLORS.find(([rx]) => rx.test(w));
      if (!col) return;
      for (const next of words.slice(i + 1, i + 3)) {
        if (TOP_GARMENTS.test(next)) { look.top = col[1]; bound = true; understood.push(`${w} ${next}`); return; }
        if (BOTTOM_GARMENTS.test(next)) {
          look.bottom = col[1];
          if (/saree|sari|साड़ी|শাড়ি/i.test(next) && !look.top) look.top = col[1];
          bound = true;
          understood.push(`${w} ${next}`);
          return;
        }
        if (/^(hair|beard|skin|बाल|চুল|দাড়ি)$/i.test(next)) return; // hair / skin colours are handled above
      }
    });
    if (!bound) {
      const cols = COLORS.filter(([rx]) => rx.test(text.replace(/(white|grey|gray|black|brown|golden|red) (hair|beard)/gi, "")))
        .map(([, c]) => c);
      if (cols[0]) look.top = cols[0];
      if (cols[1]) { if (isAnimal(look.base || "")) look.accent = cols[1]; else look.bottom = cols[1]; }
    }
    if (/\b(very )?tall\b|बहुत लंबा|খুব লম্বা/i.test(text)) look.size = 1.1;
    look.extras = [...new Set(look.extras)];
    look.extras.forEach((x) => understood.push(labelOf(options.extras, x).toLowerCase()));
    look.understood = [...new Set(understood.filter(Boolean))];
    return look;
  }

  function labelOf(list, id) {
    return (list.find((o) => o.id === id) || { label: id }).label;
  }

  /** Applies the note on top of the form (the note always wins over the photo) and shows what was understood. */
  function applyNote(text) {
    const look = fromDescription(text);
    // (the name can say what it is, too: "Tuni the bird" with a description of its colours only)
    if (!look.base && animalIn(cf.name.value)) look.base = animalIn(cf.name.value);
    const cur = fromForm();
    if (look.base && look.base !== cur.base) { cf.base.value = look.base; cf.base.dispatchEvent(new Event("change")); }
    const { understood, ...rest } = look;
    toForm({ ...fromForm(), ...rest, extras: [...new Set([...(fromForm().extras || []), ...look.extras])],
      name: cf.name.value, description: text, previewUrl: null, photo: editPhoto,
      photoUrl: editPhoto ? $("#photoThumb").src : "" });   // fromForm() carries bodyPhoto / bodyUrl
    $("#descUnderstood").textContent = understood.length ? "Understood: " + understood.join(" · ") : "No known words found in the note.";
    return understood;
  }

  // "↺ Undo" in the character editor: the look before "✨ Make from description", "🎲 Random look",
  // "Remove (cartoon face)" or a new photo comes back (the bottom bar can't be used inside the editor)
  let charSnap = null;
  function charSnapshot(what) {
    charSnap = {
      form: fromForm(), photoUrl: $("#photoThumb").getAttribute("src") || "", bodyUrl: editBodyUrl,
      preview: $("#charPreview").innerHTML, desc: $("#descUnderstood").textContent,
    };
    const b = $("#charUndo");
    b.textContent = `↺ Undo ${what}`;
    b.classList.remove("hidden");
  }
  $("#charUndo").addEventListener("click", (e) => {
    if (!charSnap) return;
    const s = charSnap;
    charSnap = null;
    cancelAnalysis(true);
    $("#photoAnalysis").classList.add("hidden");
    toForm({ ...s.form, photoUrl: s.photoUrl, bodyUrl: s.bodyUrl });
    $("#charPreview").innerHTML = s.preview;
    $("#descUnderstood").textContent = s.desc;
    e.currentTarget.classList.add("hidden");
  });
  dlg.addEventListener("close", () => { charSnap = null; $("#charUndo").classList.add("hidden"); });
  $("#photoRemove").addEventListener("click", () => charSnapshot("remove photo"), true);
  cf.addEventListener("change", (e) => { if (e.target.id === "photoFile" && e.target.files.length) charSnapshot("new photo"); }, true);

  // 🐾 A NEW character whose name or description names an animal or a bird is that animal at once - without
  // pressing "✨ Make from description" (it stayed the first type of the list, a man, and was saved and drawn as one).
  // A type you chose yourself in the list is never changed by this.
  let typeChosen = false;
  cf.base.addEventListener("change", (e) => { if (e.isTrusted) typeChosen = true; });
  dlg.addEventListener("close", () => { typeChosen = false; delete cf.base.dataset.own; });
  function animalFromWords() {
    if (editing || typeChosen || !options) return;
    const text = `${cf.name.value} ${$("#charDesc").value}`.trim();
    const mineType = text ? ownTypeIn(text) : null;
    if (mineType) {
      if (cf.base.dataset.own === mineType.id) return;
      cf.base.dataset.own = mineType.id;
      cf.base.value = "ct:" + mineType.id;
      cf.base.dispatchEvent(new Event("change"));
      return;
    }
    const a = text ? animalIn(text) : "";
    if (!a || cf.base.value === a) return;
    cf.base.value = a;
    cf.base.dispatchEvent(new Event("change"));
    $("#descUnderstood").textContent = `Understood: ${labelOf([...options.animalBases, ...options.birdBases], a)} – the type was set from your words` +
      ` (the nearest animal the studio can draw; choose another one under “Type” if it is not the right one).`;
  }
  cf.name.addEventListener("change", animalFromWords);
  $("#charDesc").addEventListener("change", animalFromWords);
  $("#charDesc").addEventListener("input", () => { clearTimeout(animalFromWords.t); animalFromWords.t = setTimeout(animalFromWords, 700); });

  $("#charFromDesc").addEventListener("click", () => {
    const text = $("#charDesc").value;
    if (!text.trim()) { alert("Write a short description first, e.g. “old sage with saffron robe, long white beard and a stick”."); return; }
    charSnapshot("description");
    applyNote(text);
  });

  const pick = (a) => a[Math.floor(Math.random() * a.length)];
  const NAMES = {
    boy: ["Golu", "Chintu", "Montu", "Bablu", "Pintu", "Haru", "Bishu", "Gopal", "Mohan", "Bapi"],
    girl: ["Rinki", "Puchki", "Mithu", "Sonu", "Pinki", "Khuku", "Munni", "Tia", "Rumi"],
    man: ["Haridas", "Shyamlal", "Nitai", "Kesto", "Ramu Kaka", "Bhola", "Gobinda", "Madhav"],
    woman: ["Kamala", "Lakshmi", "Malati", "Sarala", "Parvati", "Kusum", "Shanti"],
    oldman: ["Hari Dadu", "Bhola Dada", "Nana Ji", "Kanai Dadu"], oldwoman: ["Nani Ma", "Dida", "Pishima", "Boro Ma"],
    animal: ["Bhuto", "Lalu", "Tommy", "Sheru", "Bijli", "Moti", "Chhotu", "Raja"],
  };
  const PALETTE = ["#d63c3c", "#2e6fd6", "#2f9a4a", "#f2c14e", "#f0832b", "#8e2a8a", "#f25c8a", "#16a085", "#f4f1e8", "#5d6d7e"];

  function randomLook(keepName) {
    const people = ["boy", "girl", "man", "woman", "oldman", "oldwoman", "fatman", "tallman"];
    const base = Math.random() < 0.8 ? pick(people) : pick([...options.animalBases, ...options.birdBases]).id;
    const female = ["girl", "woman", "oldwoman", "fatwoman"].includes(base);
    const old = base.startsWith("old");
    const outfits = female ? (base === "girl" ? ["frock", "salwar", "uniform"] : ["saree", "saree", "salwar"])
      : base === "boy" ? ["shorts", "kurta", "dhoti", "uniform"] : ["kurta", "dhoti", "shirt", "kurta"];
    const hairs = female ? (base === "girl" ? ["pigtails", "braid", "bun"] : ["bun", "braid", "long"]) : old ? ["bald", "tiki", "short"] : ["short", "curly", "spiky", "short"];
    const extrasPool = female ? ["bindi", "earrings", "necklace", "flower", "glasses"] : ["mustache", "beard", "glasses", "turban", "gamchha", "tilak", "cap", "stick"];
    const extras = [...new Set([pick(extrasPool), ...(Math.random() < 0.5 ? [pick(extrasPool)] : [])])];
    const ac = ANIMAL_COLORS[base];
    const namePool = isAnimal(base) ? NAMES.animal : NAMES[base] || NAMES[female ? "woman" : "man"];
    let name = keepName || pick(namePool);
    if (!keepName) for (let i = 2; findChar(name); i++) name = pick(namePool) + (i > 4 ? " " + i : "");
    return {
      name, base, outfit: pick(outfits), hair: pick(hairs), extras: isAnimal(base) ? [] : extras,
      skin: pick(["#c98a55", "#d9a066", "#9a6236", "#e0ac7a"]), top: ac ? ac[0] : pick(PALETTE), bottom: pick(PALETTE),
      accent: ac ? ac[1] : pick(PALETTE), hairColor: old ? "#e6e3dc" : "#15100d", size: 1, pitch: (Math.floor(Math.random() * 9) - 4) * 4,
      rate: 0, description: "", voice: "",
    };
  }

  $("#charRandom").addEventListener("click", () => {
    charSnapshot("random look");
    const look = randomLook(cf.name.value.trim() || null);
    cf.base.value = look.base;
    cf.base.dispatchEvent(new Event("change"));
    toForm({ ...look, voice: cf.voice.value, description: $("#charDesc").value });
  });
  $("#randomChar").addEventListener("click", () => {
    openEditor(null);
    const look = randomLook(null);
    cf.base.value = look.base;
    cf.base.dispatchEvent(new Event("change"));
    toForm({ ...look, voice: cf.voice.value });
  });
  $("#newChar").addEventListener("click", () => openEditor(null));

  // ================================================================ tabs
  $$(".tab").forEach((t) => t.addEventListener("click", () => {
    $$(".tab").forEach((x) => { x.classList.toggle("active", x === t); x.setAttribute("aria-selected", String(x === t)); });
    $("#tab-studio").classList.toggle("hidden", t.dataset.tab !== "studio");
    $("#tab-characters").classList.toggle("hidden", t.dataset.tab !== "characters");
    $("#tab-resolve").classList.toggle("hidden", t.dataset.tab !== "resolve");
    $("#tab-assets")?.classList.toggle("hidden", t.dataset.tab !== "assets");
    $("#tab-guide")?.classList.toggle("hidden", t.dataset.tab !== "guide");
    $("#tab-editor")?.classList.toggle("hidden", t.dataset.tab !== "editor");
    $("#tab-clips")?.classList.toggle("hidden", t.dataset.tab !== "clips");
    $("#tab-voices")?.classList.toggle("hidden", t.dataset.tab !== "voices");
    $("#tab-transcript")?.classList.toggle("hidden", t.dataset.tab !== "transcript");
    $("#tab-refframes")?.classList.toggle("hidden", t.dataset.tab !== "refframes");
    $("#tab-stories")?.classList.toggle("hidden", t.dataset.tab !== "stories");
    if (t.dataset.tab === "stories") document.dispatchEvent(new Event("stories:open"));
    if (t.dataset.tab === "refframes") document.dispatchEvent(new Event("refframes:open"));
    if (t.dataset.tab === "voices") document.dispatchEvent(new Event("voices:open"));
    if (t.dataset.tab === "editor") document.dispatchEvent(new Event("editor:open"));
    if (t.dataset.tab === "guide") document.dispatchEvent(new Event("guide:open"));
    if (t.dataset.tab === "assets") document.dispatchEvent(new Event("assets:open"));
    if (t.dataset.tab === "studio") renderBoard();
    if (t.dataset.tab === "resolve") rvOpenTab();
    // 🔖 the page you are on is remembered: refreshing (F5) comes back to the same page, not to "Make a video"
    try {
      localStorage.setItem(TAB_KEY, t.dataset.tab);
      history.replaceState(null, "", t.dataset.tab === "studio" ? location.pathname + location.search : "#" + t.dataset.tab);
    } catch { /* private window: the page simply opens on "Make a video" */ }
  }));
  // … and opened again when the page loads - after every part of the page is ready, because each page fills itself
  // when its tab is opened. The address wins (…/#stories can be kept as a bookmark), then the page you were on last.
  const TAB_KEY = "avs.tab";
  function reopenTab() {
    const named = (n) => (n && /^[a-z]+$/i.test(n) ? $(`.tab[data-tab="${n}"]`) : null);
    let want = (location.hash || "").replace(/^#/, "");
    // (an address like …/#settings is not a page: then the page you were on last)
    try { if (!named(want)) want = localStorage.getItem(TAB_KEY) || ""; } catch { /* no storage */ }
    const tab = want !== "studio" ? named(want) : null;
    if (tab && !tab.classList.contains("active")) tab.click();
  }
  if (document.readyState === "complete") reopenTab(); else window.addEventListener("load", reopenTab);

  // ================================================================ video list
  function jobCard(j) {
    const busy = j.status === "Queued" || j.status === "Running";
    const when = new Date(j.createdUtc).toLocaleString();
    let body = "";
    if (busy) {
      const ctl = j.stopping ? `<span class="muted">⏹ Stopping…</span>`
        : `${j.paused
            ? `<button class="ghost small resume" data-jact="resume" data-id="${esc(j.id)}" title="Continue making this video">▶ Resume</button>`
            : `<button class="ghost small" data-jact="pause" data-id="${esc(j.id)}" title="Pause – your PC is free until you resume">⏸ Pause</button>`}
           <button class="ghost small danger" data-jact="stop" data-id="${esc(j.id)}" title="Stop and cancel this video">⏹ Stop</button>`;
      body = `<div class="bar ${j.paused ? "paused" : ""}"><i style="width:${j.progress}%"></i></div>
              <div class="step">${j.paused ? "⏸ Paused – " : ""}${esc(j.step)} ${j.detail ? "– " + esc(j.detail) : ""} (${j.progress}%)</div>
              <div class="eta" data-time="${esc(j.id)}"></div>
              ${j.status === "Running" ? `<div class="liveslot" data-live="${esc(j.id)}"></div>` : ""}
              <div class="actions">${ctl}<button class="ghost small" data-log="${esc(j.id)}">Log</button><a class="ghost small" href="api/genlog/${esc(j.id)}" download title="The whole story of this video as a text file: what you asked, what the computer understood, every step. It stays even when the video is deleted.">📄 Log file</a></div>`;
    } else if (j.status === "Stopped") {
      body = `<p class="muted">⏹ Stopped by you – the video was not finished. Press “Create video” again to make it.</p>
              <div class="actions"><button class="ghost small" data-log="${esc(j.id)}">See log</button>
              <a class="ghost small" href="api/genlog/${esc(j.id)}" download title="The whole story of this video as a text file: what you asked, what the computer understood, every step. It stays even when the video is deleted.">📄 Log file</a>
              <button class="ghost small danger" data-del="${esc(j.id)}">Delete</button></div>`;
    } else if (j.status === "Completed") {
      body = `<video controls preload="metadata" src="${esc(j.videoUrl)}" ${j.thumbnailUrl ? `poster="${esc(j.thumbnailUrl)}"` : ""}></video>
              <div class="actions">
                <a class="ghost small" href="${esc(j.videoUrl)}" download>⬇ Download MP4</a>
                ${j.hevcUrl ? `<a class="ghost small" href="${esc(j.hevcUrl)}" download title="The same video as H.265 / HEVC – about half the file size (some browsers can't play it, video players and YouTube can)">⬇ H.265 MP4</a>` : ""}
                <a class="ghost small" href="${esc(j.subtitleUrl)}" download>⬇ Subtitles (.srt)</a>
                <button class="ghost small" data-log="${esc(j.id)}">Log</button>
                <a class="ghost small" href="api/genlog/${esc(j.id)}" download title="The whole story of this video as a text file: what you asked, what the computer understood, every step. It stays even when the video is deleted.">📄 Log file</a>
                <button class="ghost small" data-enh="${esc(j.id)}" title="Colour, sharpness, voices, music, loudness, size, speed … as a new copy">✨ Improve</button>
                <button class="ghost small" data-rs="${esc(j.id)}" title="Edit with every DaVinci Resolve feature: separate voice / music tracks + timeline">🎬 DaVinci Resolve</button>
                <button class="ghost small" data-chars="${esc(j.id)}" title="Which version of each character this video used – re-render it with the same characters">🧑 Characters</button>
                <button class="ghost small" data-qc="${esc(j.id)}" title="${esc(j.qcSummary || "Quality report: lip-sync, sync, sound level, frozen / black picture, assets, identity")}">📋 Quality${j.qcOverall ? ` <span class="qcdot ${esc(j.qcOverall)}">${j.qcOverall === "pass" ? "✓" : j.qcOverall === "warn" ? "!" : "✕"}</span>` : ""}</button>
                <button class="ghost small" data-scenes="${esc(j.id)}" title="Change one scene (place, time, movements, objects) and draw only that scene again">🎞 Scenes</button>
                <button class="ghost small" data-compare="${esc(j.id)}" title="Measure this video against your reference videos: shot changes, light, colour, movement, detail, loudness – with pictures side by side">📊 Compare</button>
                <button class="ghost small" data-edit-job="${esc(j.id)}" title="Open in the Editing Studio: timeline, colour, effects, add characters / objects / text / music, change the background, export">🎞 Edit</button>
                <button class="ghost small" data-depth="${esc(j.id)}" title="Blender: real depth (the camera moves and near and far move differently), time-of-day light, the painted lamps lighting the characters, haze and depth of field – as a new copy">🎥 Depth &amp; light</button>
                <button class="ghost small" data-assist="${esc(j.id)}" title="Find what could look or sound better – too dark, flat, characters hard to see, music over voices … – with before / after pictures; fixes go into a new copy">🩺 Check &amp; improve</button>
                <button class="ghost small danger" data-del="${esc(j.id)}">Delete</button>
              </div>
              <div class="jobchars hidden" data-chars-box="${esc(j.id)}"></div>
              <div class="jobchars hidden" data-qc-box="${esc(j.id)}"></div>
              <div class="jobchars hidden" data-scenes-box="${esc(j.id)}"></div>
              <div class="jobchars hidden" data-compare-box="${esc(j.id)}"></div>
              <div class="jobchars hidden" data-assist-box="${esc(j.id)}"></div>
              <div class="jobchars hidden" data-depth-box="${esc(j.id)}"></div>`;
    } else {
      body = `<p class="error">${esc(j.error)}</p>
              <div class="actions"><button class="ghost small" data-log="${esc(j.id)}">See log</button>
              <a class="ghost small" href="api/genlog/${esc(j.id)}" download title="The whole story of this video as a text file: what you asked, what the computer understood, every step. It stays even when the video is deleted.">📄 Log file</a>
              <button class="ghost small danger" data-del="${esc(j.id)}">Delete</button></div>`;
    }
    const meta = [j.language, j.quality, j.aspect, j.fps && j.fps !== 24 ? `${j.fps} fps` : "",
      j.recoveries ? `↻ continued after ${j.recoveries} restart${j.recoveries > 1 ? "s" : ""}` : "",
      j.sceneCount ? `${j.sceneCount} scenes` : "",
      j.durationSeconds ? `${j.durationSeconds}s` : "", j.engineUsed || "",
      j.status === "Completed" && j.elapsedSeconds ? `made in ${clock(j.elapsedSeconds)}` : ""].filter(Boolean).join(" · ");
    return `<article class="job"><header><h3>${esc(j.title)}</h3><span class="badge ${esc(j.status)}">${esc(j.status)}</span></header>
            <div class="muted">${esc(when)} · ${esc(meta)}</div>${body}</article>`;
  }

  function clock(sec) {
    sec = Math.max(0, Math.round(sec || 0));
    const h = Math.floor(sec / 3600), m = Math.floor(sec % 3600 / 60), s = sec % 60;
    return h ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${m}:${String(s).padStart(2, "0")}`;
  }

  /** "about 12 min left": rounded so the number does not jump around */
  function leftText(sec) {
    if (sec < 60) return "less than a minute left";
    if (sec < 600) return `about ${Math.round(sec / 60)} min left`;
    if (sec < 3600) return `about ${Math.round(sec / 300) * 5} min left`;
    const h = Math.floor(sec / 3600), m = Math.round(sec % 3600 / 600) * 10;
    return `about ${h} h${m ? " " + m + " min" : ""} left`;
  }

  function timeText(j) {
    if (j.status === "Queued") return `<span class="muted">⏳ Waiting for the video before it to finish</span>`;
    const so = `<span class="muted">⏱ ${clock(j.elapsedSeconds)} so far</span>`;
    if (j.paused) return `${so} · <span class="muted">the clock is stopped while paused</span>`;
    if (j.remainingSeconds == null) return `${so} · <span class="muted">time left: estimating… (known once the drawing starts)</span>`;
    const done = new Date(Date.now() + j.remainingSeconds * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    return `${so} · <b>${leftText(j.remainingSeconds)}</b> <span class="muted">(ready ≈ ${done})</span>`;
  }

  // One polling loop only: every call cancels the pending timer first.
  let lastHtml = "";
  let jobsTimer = 0;
  async function refreshJobs() {
    clearTimeout(jobsTimer);
    let delay = 5000;
    try {
      const r = await fetch("api/jobs");
      const jobs = await r.json();
      const html = jobs.length ? jobs.map(jobCard).join("")
        : `<p class="muted">No videos yet. Build a story and press “Create video”.</p>`;
      // Only redraw when something changed, so playing videos are not interrupted
      if (html !== lastHtml) {
        // open panels (🧑 Characters, 📋 Quality, 🎬 Scenes) are moved into the new cards, so they stay open and a
        // half-filled scene form is not lost while another video's progress changes
        const open = [...jobsBox.querySelectorAll(".jobchars:not(.hidden)")];
        jobsBox.innerHTML = html;
        for (const el of open) {
          const key = ["charsBox", "qcBox", "scenesBox", "compareBox", "assistBox"].find((k) => el.dataset[k] !== undefined);
          if (!key) continue;
          const attr = "data-" + key.replace(/[A-Z]/g, (c) => "-" + c.toLowerCase());
          const slot = jobsBox.querySelector(`[${attr}="${CSS.escape(el.dataset[key])}"]`);
          if (slot) slot.replaceWith(el);
        }
        lastHtml = html;
        if (enhCardText) enhCardStatus(enhCardText);   // keep "making an improved copy … ✕ Cancel" on its card
      }
      // time so far / time left: written into the card without redrawing the list
      for (const j of jobs) {
        const el = jobsBox.querySelector(`[data-time="${CSS.escape(j.id)}"]`);
        if (el) el.innerHTML = timeText(j);
      }
      document.dispatchEvent(new Event("jobs:drawn"));   // 👁 live preview boxes go back into their cards (livepreview.js)
      const busy = jobs.some((j) => j.status === "Queued" || j.status === "Running");
      delay = busy ? 2000 : 8000;
    } catch {
      delay = 5000;
    } finally {
      jobsTimer = setTimeout(refreshJobs, delay);
    }
  }

  jobsBox.addEventListener("click", async (e) => {
    const logBtn = e.target.closest("[data-log]");
    const delBtn = e.target.closest("[data-del]");
    const enhBtn = e.target.closest("[data-enh]");
    if (enhBtn) return openEnhance(enhBtn.dataset.enh);
    const rsBtn = e.target.closest("[data-rs]");
    if (rsBtn) return openResolve(rsBtn.dataset.rs);
    const actBtn = e.target.closest("[data-jact]");
    if (actBtn) {
      const act = actBtn.dataset.jact;
      if (act === "stop" && !confirm("Stop making this video? The work done so far is thrown away.")) return;
      actBtn.disabled = true;
      const r = await fetch(`api/jobs/${encodeURIComponent(actBtn.dataset.id)}/${act}`, { method: "POST" });
      if (!r.ok) {
        const d = await r.json().catch(() => ({}));
        alert(d.error || `Server error ${r.status}`);
      }
      lastHtml = "";
      refreshJobs();
      return;
    }
    if (logBtn) {
      const r = await fetch(`api/jobs/${encodeURIComponent(logBtn.dataset.log)}`);
      const j = await r.json();
      $("#logTitle").textContent = `Log – ${j.title}`;
      $("#logText").textContent = j.log.join("\n");
      $("#logDialog").showModal();
    }
    if (delBtn && confirm("Delete this video?")) {
      const id = delBtn.dataset.del;
      const name = delBtn.closest(".job")?.querySelector("h3")?.textContent || "video";
      const r = await fetch(`api/jobs/${encodeURIComponent(id)}`, { method: "DELETE" });
      lastHtml = "";
      refreshJobs();
      // "↺ Undo": the files wait in a hidden trash folder for an hour
      if (r.ok) undoToast(`🗑 “${name}” was deleted`, async () => {
        const u = await fetch(`api/trash/${encodeURIComponent(id)}/restore`, { method: "POST" });
        lastHtml = "";
        refreshJobs();
        return u.ok ? `↺ “${name}” is back` : "It could not be brought back (the trash is emptied after an hour).";
      });
    }
  });

  // ================================================================ 🎤 tell the story with the microphone
  // The browser records; the website writes it down on this PC (Whisper, offline). Browsers allow the microphone
  // only on https:// pages and on this PC itself (localhost) – from a phone or tab on http://<IIS address> they
  // block it without asking, so the panel explains that and offers "upload a voice recording" instead.
  const mic = { target: null, stream: null, rec: null, chunks: [], t0: 0, timer: 0, ctx: null, task: "", poll: 0, cancelled: false, xhr: null };
  const micPanel = $("#micPanel");

  function micState(which, msg = "") {
    for (const id of ["micRec", "micWork", "micResult", "micInsecure"]) $("#" + id).classList.toggle("hidden", id !== which);
    $("#micMsg").innerHTML = msg;
    micPanel.classList.remove("hidden");
  }

  function micTitle() {
    const t = mic.target;
    return t?.line ? `🎤 Line for ${esc(t.line.speaker)}` : t?.dress ? `🎤 Clothes of ${esc(t.dress)}` : "🎤 Tell the story";
  }

  async function micOpen(target) {
    micStopAll();
    mic.target = target || null;
    mic.cancelled = false;
    $("#micTitle").innerHTML = micTitle();
    if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      if (!window.isSecureContext) {
        // http://<PC address> from a phone / tab: the browser blocks the microphone without asking. If the IIS site
        // has an https address (enable-phone-mic.ps1), send the person there – the browser asks for permission there.
        const h = await fetch("api/https", { cache: "no-store" }).then((r) => r.json()).catch(() => ({}));
        if (h.port) {
          const url = `https://${location.hostname}:${h.port}${location.pathname}`;
          return micState("micInsecure",
            `📱 To use the microphone of this phone / tab, open the safe address of the website:
             <a class="primary inline" href="${esc(url)}">🔒 Open ${esc(url)}</a>
             <br>The browser warns once that the certificate is self-made – choose <b>Advanced › Continue</b>. Then press 🎤 again:
             the browser <b>asks for permission to use the microphone</b> – press <b>Allow</b>.
             ${h.cert ? `<br><small>(To stop the warning for good, install <a href="phone-certificate.cer" download>this certificate</a> on the phone.)</small>` : ""}
             <br>Or record with the phone's recorder app and upload it here:`);
        }
        return micState("micInsecure",
          `The browser only allows the microphone on <b>https://</b> pages or on the PC itself (<code>localhost</code>) – this page is
           <code>${esc(location.origin)}</code>, so the browser does not even ask for permission. On the PC, run
           <code>enable-phone-mic.ps1</code> once as Administrator (it gives the IIS site an https address) and press 🎤 again here,
           or record with your phone's recorder and upload it:`);
      }
      return micState("micInsecure", "This browser can't record from the microphone. Upload a recording instead:");
    }
    micState("micRec", "🎤 The browser now asks for permission to use the microphone – press <b>Allow</b>. (On a phone / tab: allow it in the box that pops up.)");
    try {
      mic.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 } });
    } catch (ex) {
      const why = ex && ex.name === "NotAllowedError" ? "The microphone permission was refused. Click the 🔒 / 🎤 sign in the address bar, allow the microphone and press 🎤 again."
        : ex && ex.name === "NotFoundError" ? "No microphone was found. Connect one (or use the phone / tab's microphone) and press 🎤 again."
        : ex && ex.name === "NotReadableError" ? "The microphone is busy in another program. Close it there and press 🎤 again."
        : "The microphone could not be started (" + esc(ex?.message || ex) + ").";
      micState("micInsecure", "⚠ " + why + " Or upload a recording:");
      return;
    }
    const type = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"].find((t) => MediaRecorder.isTypeSupported?.(t)) || "";
    mic.rec = new MediaRecorder(mic.stream, type ? { mimeType: type } : undefined);
    mic.chunks = [];
    mic.rec.ondataavailable = (e) => { if (e.data && e.data.size) mic.chunks.push(e.data); };
    mic.rec.onstop = () => micRecorded();
    mic.rec.start(1000);
    mic.t0 = Date.now();
    // level meter + timer
    try {
      mic.ctx = new (window.AudioContext || window.webkitAudioContext)();
      const an = mic.ctx.createAnalyser();
      an.fftSize = 512;
      mic.ctx.createMediaStreamSource(mic.stream).connect(an);
      const buf = new Uint8Array(an.fftSize);
      const tick = () => {
        if (!mic.rec || mic.rec.state !== "recording") return;
        an.getByteTimeDomainData(buf);
        let peak = 0;
        for (const v of buf) peak = Math.max(peak, Math.abs(v - 128));
        $("#micLevel").style.width = Math.min(100, peak / 128 * 160) + "%";
        requestAnimationFrame(tick);
      };
      tick();
    } catch { /* no meter */ }
    mic.timer = setInterval(() => {
      const s = Math.floor((Date.now() - mic.t0) / 1000);
      $("#micTime").textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
    }, 300);
    micState("micRec", mic.target?.line ? `Say what <b>${esc(mic.target.line.speaker)}</b> says, then press Stop.`
      : `Tell your story in ${esc(form.language.selectedOptions[0]?.textContent || "your language")}. Say <i>“Raju says …”</i> /
         <i>“राजू ने कहा …”</i> / <i>“রাজু বলল …”</i> for a character's line – everything else is the narrator. Then press Stop.`);
  }

  function micStopAll() {
    clearInterval(mic.timer);
    if (mic.rec && mic.rec.state !== "inactive") { mic.rec.onstop = null; mic.rec.stop(); }
    mic.stream?.getTracks().forEach((t) => t.stop());   // the browser's "recording" sign goes off
    mic.ctx?.close?.().catch(() => {});
    mic.rec = mic.stream = mic.ctx = null;
  }

  $("#micStory").addEventListener("click", () => micOpen(null));
  $("#micStop").addEventListener("click", () => { clearInterval(mic.timer); mic.rec?.stop(); });
  $("#micCancel").addEventListener("click", () => { micStopAll(); micPanel.classList.add("hidden"); });
  $("#micClose").addEventListener("click", () => micClose());
  $("#micAgain").addEventListener("click", () => micOpen(mic.target));
  $("#micDiscard").addEventListener("click", () => micClose());
  // ✕ Cancel while the recording is being sent or written down: the upload stops at once (nothing is kept on the
  // website), or the writing-down is stopped on the server
  $("#micWorkCancel").addEventListener("click", () => micClose());

  function micClose() {
    micStopAll();
    mic.cancelled = true;
    clearTimeout(mic.poll);
    if (mic.xhr) { mic.xhr.abort(); mic.xhr = null; }
    if (mic.task) fetch(`api/dictate/${mic.task}/cancel`, { method: "POST" }).catch(() => {});
    mic.task = "";
    micPanel.classList.add("hidden");
  }

  function micRecorded() {
    const type = mic.rec?.mimeType || "audio/webm";
    const blob = new Blob(mic.chunks, { type });
    micStopAll();
    if (blob.size < 1000) return micState("micInsecure", "⚠ Nothing was recorded. Press 🎤 again, or upload a recording:");
    const ext = type.includes("mp4") ? ".m4a" : type.includes("ogg") ? ".ogg" : ".webm";
    micUpload(blob, "speech" + ext);
  }

  $("#micFile").addEventListener("change", (e) => {
    const f = e.target.files[0];
    e.target.value = "";
    if (f) micUpload(f, f.name);
  });

  async function micUpload(blob, name) {
    mic.cancelled = false;
    const mb = blob.size / 1048576;
    micState("micWork", `⬆ Sending the recording (${mb < 1 ? Math.max(1, Math.round(blob.size / 1024)) + " KB" : mb.toFixed(1) + " MB"})… – ✕ Cancel stops it`);
    $("#micFill").style.width = "2%";
    const fd = new FormData();
    fd.append("audio", blob, name);
    fd.append("language", form.language.value);
    // XHR (not fetch): it reports the upload progress and can be stopped with ✕ Cancel
    const x = mic.xhr = new XMLHttpRequest();
    const res = await new Promise((resolve) => {
      x.open("POST", "api/dictate");
      x.upload.onprogress = (ev) => {
        if (!ev.lengthComputable || mic.cancelled) return;
        const pct = Math.round(ev.loaded / ev.total * 100);
        $("#micFill").style.width = Math.max(2, pct * 0.08) + "%";   // sending = the first part of the bar
        $("#micMsg").textContent = `⬆ Sending the recording… ${pct} % – ✕ Cancel stops it`;
      };
      x.onload = () => {
        let d = {};
        try { d = JSON.parse(x.responseText); } catch { /* not json */ }
        resolve({ ok: x.status === 200, d });
      };
      x.onerror = () => resolve({ ok: false, d: {} });
      x.onabort = () => resolve({ aborted: true });
      x.send(fd);
    });
    if (mic.xhr === x) mic.xhr = null;
    if (res.aborted) return;   // ✕ Cancel: the panel is already closed, nothing was kept
    if (mic.cancelled) {       // cancelled just as the upload finished: stop the writing-down that has started
      if (res.ok && res.d.id) fetch(`api/dictate/${res.d.id}/cancel`, { method: "POST" }).catch(() => {});
      return;
    }
    if (!res.ok) return micState("micInsecure", "⚠ " + esc(res.d.error || "The recording could not be sent.") + " Try again:");
    mic.task = res.d.id;
    micPoll();
  }

  async function micPoll() {
    clearTimeout(mic.poll);
    if (!mic.task || mic.cancelled) return;
    const s = await fetch(`api/dictate/${mic.task}`).then((r) => r.json()).catch(() => null);
    if (mic.cancelled) return;
    if (s && s.state === "done") {
      mic.task = "";
      $("#micText").value = s.text || "";
      return micState("micResult", s.text ? "Check the text (you can correct it), then put it into the story."
        : "⚠ No speech was heard. Speak closer to the microphone and try again.");
    }
    if (s && (s.state === "error" || s.state === "cancelled")) {
      mic.task = "";
      return micState("micInsecure", "⚠ " + esc(s.message) + " Try again or upload a recording:");
    }
    if (s) {
      $("#micMsg").textContent = s.message;
      $("#micFill").style.width = Math.max(3, s.percent) + "%";
    }
    mic.poll = setTimeout(micPoll, 1200);
  }

  // ---- spoken names -> your characters. Speech-to-text writes "राजु" / "রাজু" for your "Raju": names are compared by
  // their consonant sound (r-j), so Hindi / Bengali / English spellings of the same name match.
  const DEVA = { "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "ch", "छ": "ch", "ज": "j", "झ": "jh", "ञ": "n", "ट": "t", "ठ": "th",
    "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n", "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh", "ष": "sh", "स": "s", "ह": "h", "ड़": "r", "ढ़": "rh", "ज़": "j", "फ़": "ph", "ं": "n", "ँ": "n",
    "ক": "k", "খ": "kh", "গ": "g", "ঘ": "gh", "চ": "ch", "ছ": "ch", "জ": "j", "ঝ": "jh", "ট": "t", "ঠ": "th", "ড": "d", "ঢ": "dh",
    "ণ": "n", "ত": "t", "থ": "th", "দ": "d", "ধ": "dh", "ন": "n", "প": "p", "ফ": "ph", "ব": "b", "ভ": "bh", "ম": "m", "য": "j", "র": "r",
    "ল": "l", "শ": "sh", "ষ": "sh", "স": "s", "হ": "h", "ড়": "r", "ঢ়": "rh", "য়": "y", "ং": "n", "ঁ": "n", "ৎ": "t" };
  function soundKey(word) {
    let s = "";
    for (const ch of String(word).normalize("NFC")) s += DEVA[ch] ?? (/[a-z]/i.test(ch) ? ch.toLowerCase() : "");
    // consonants only; spelling variants made the same (v/w, f/ph, z/j, double letters)
    return s.replace(/w/g, "v").replace(/f/g, "ph").replace(/z/g, "j").replace(/q/g, "k").replace(/x/g, "ks")
      .replace(/[aeiouy]/g, "").replace(/(.)\1+/g, "$1");
  }
  // with the vowels: राजा = "raja" (the king), राजु = "raju" – the consonants alone (r-j) can't tell them apart
  const VOW = { "ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u", "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ृ": "ri",
    "अ": "a", "आ": "a", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au",
    "া": "a", "ি": "i", "ী": "i", "ু": "u", "ূ": "u", "ে": "e", "ৈ": "oi", "ো": "o", "ৌ": "ou",
    "অ": "a", "আ": "a", "ই": "i", "ঈ": "i", "উ": "u", "ঊ": "u", "এ": "e", "ঐ": "oi", "ও": "o", "ঔ": "ou" };
  const HALANT = /[्্]/;
  function spellKey(word) {
    const chars = [...String(word).normalize("NFC")];
    let s = "";
    for (let i = 0; i < chars.length; i++) {
      const ch = chars[i], nx = chars[i + 1];
      if (VOW[ch] !== undefined) { s += VOW[ch]; continue; }
      if (DEVA[ch] !== undefined) {
        s += DEVA[ch];
        // a consonant without a vowel sign has a short "a" – except at the end of the word (राम = "ram")
        const isConsonant = !/[ंँংঁ]/.test(ch);
        if (isConsonant && nx !== undefined && VOW[nx] === undefined && !HALANT.test(nx) && !/[ंँংঁ\s]/.test(nx)) s += "a";
        continue;
      }
      if (/[a-z]/i.test(ch)) s += ch.toLowerCase();
    }
    return s.replace(/aa/g, "a").replace(/ee/g, "i").replace(/oo/g, "u").replace(/ii/g, "i").replace(/uu/g, "u")
      .replace(/w/g, "v").replace(/f/g, "ph").replace(/z/g, "j").replace(/y$/, "i").replace(/(.)\1+/g, "$1");
  }
  function speakerAt(words) {
    // the first one or two words of a clause = one of your characters?
    for (const n of [2, 1]) {
      const w = words.slice(0, n).join(" ").replace(/[,،;:।.!?]+$/, "");
      if (!w) continue;
      const first = (c) => c.name.split(" ")[0];
      const exact = characters.find((c) => norm(c.name) === norm(w));
      if (exact) return { name: exact.name, used: n };
      const sk = spellKey(w);
      const bySpelling = sk.length >= 2 ? characters.filter((c) => spellKey(c.name) === sk || spellKey(first(c)) === sk) : [];
      if (bySpelling.length) return { name: bySpelling[0].name, used: n };
      const k = soundKey(w);
      const bySound = k.length >= 2 ? characters.filter((c) => soundKey(c.name) === k || soundKey(first(c)) === k) : [];
      if (bySound.length === 1) return { name: bySound[0].name, used: n };   // only when it is clear who is meant
    }
    return null;
  }

  /** "Raju says …" / "राजू ने कहा …" / "রাজু বলল …" / "Raju: …" -> Raju's line (until the sentence ends or someone
   *  else speaks); everything else -> the narrator */
  function storyLines(text) {
    const said = /^(?:ne\s+kaha|says?|said|asks?|asked|replies|replied|shouts?|answers?|answered|ने\s+कहा|ने\s+पूछा|ने\s+बोला|ने\s+जवाब\s+दिया|बोला|बोली|बोले|कहा|कहती\s+है|कहता\s+है|पूछा|বলল|বললো|বলে|বললেন|জিজ্ঞেস\s+করল|উত্তর\s+দিল)[\s,:–-]*/i;
    const out = [];
    let cur = null;
    const push = () => { if (cur && cur.text.trim()) out.push({ speaker: cur.speaker, action: "", text: cur.text.trim() }); cur = null; };
    // clauses, remembering where a sentence ends (।.!?) – speech-to-text often uses commas only
    const parts = String(text).replace(/\s+/g, " ").match(/[^,،;।.!?]+[,،;।.!?]*/g) || [];
    for (const part of parts) {
      const ends = /[।.!?]\s*$/.test(part);
      const clause = part.trim();
      if (!clause) continue;
      const words = clause.split(" ");
      const sp = speakerAt(words);
      let cue = null;
      if (sp) {
        const after = words.slice(sp.used).join(" ").trim();
        if (/^:/.test(after) || /:$/.test(words[sp.used - 1] || "")) cue = { speaker: sp.name, rest: after.replace(/^:/, "").trim() };
        else {
          const m = after.match(said);
          if (m) cue = { speaker: sp.name, rest: after.slice(m[0].length).trim() };
          else if (/^(?:ne\s+kaha|ने\s+कहा|बोला|बोली|बोले|বলল|বললো|বললেন|says?|said)[,،;\s]*$/i.test(after)) cue = { speaker: sp.name, rest: "" };
        }
      }
      if (cue) {
        push();
        cur = { speaker: cue.speaker, text: cue.rest ? cue.rest + " " : "" };
      } else {
        if (!cur) cur = { speaker: "Narrator", text: "" };
        cur.text += clause + " ";
      }
      if (ends) push();
    }
    push();
    // tidy: no leading / trailing commas
    return out.map((l) => ({ ...l, text: l.text.replace(/^[,،;:\s]+/, "").replace(/[,،;\s]+$/, "") })).filter((l) => l.text);
  }

  $("#micUse").addEventListener("click", () => {
    const text = $("#micText").value.trim();
    if (!text) return micClose();
    const t = mic.target;
    if (t?.dress) {
      // the clothes of a character: added to what is already written in its 👗 box
      const had = looks[t.dress]?.dress || "";
      micClose();
      return applyDress(t.dress, (had ? had + ", " : "") + text);
    }
    if (t?.line) {
      // one line: the spoken words go into it (after what is already written)
      t.line.text = (t.line.text ? t.line.text.trim() + " " : "") + text;
    } else if (mode === "text") {
      const box = scriptBox, at = box.selectionStart ?? box.value.length;
      const lines = storyLines(text).map((l) => `${l.speaker}: ${l.text}`).join("\n");
      box.value = box.value.slice(0, at) + (at > 0 && box.value[at - 1] !== "\n" ? "\n" : "") + lines + "\n" + box.value.slice(at);
    } else {
      const lines = storyLines(text);
      if (!scenes.length) scenes.push(emptyScene());
      const sc = scenes[scenes.length - 1];
      if (sc.lines.length === 1 && !sc.lines[0].text.trim()) sc.lines = [];
      for (const l of lines) {
        sc.lines.push(l);
        if (l.speaker !== "Narrator" && !sc.cast.some((c) => norm(c.name) === norm(l.speaker))) sc.cast.push({ name: l.speaker, action: "idle" });
      }
    }
    micClose();
    if (mode === "board") renderBoard();
    changed(true);
    (mode === "board" ? $("#board") : scriptBox).scrollIntoView({ behavior: "smooth", block: "center" });
  });

  // ================================================================ ✨ improve a finished video
  const enhDlg = $("#enhanceDialog");
  // 🎚 one-click sound presets + 📤 Deliver profiles (shared by ✨ Improve and the 🎬 DaVinci Resolve tab): a preset /
  // profile only fills the form's controls, so anything can be changed afterwards
  let deliverCat = null;
  async function deliverSetup(form, after) {
    if (!deliverCat) deliverCat = await fetch("api/deliver").then((r) => r.json()).catch(() => null);
    if (!deliverCat || form.dataset.deliverReady) return;
    form.dataset.deliverReady = "1";
    const box = form.querySelector("[data-audio-presets]");
    if (box) box.innerHTML = deliverCat.audioPresets.map((p) =>
      `<button type="button" class="rvpreset" data-apreset="${esc(p.id)}" title="${esc(p.hint)}"><b>${p.icon} ${esc(p.name)}</b><small>${esc(p.hint)}</small></button>`).join("");
    const sel = form.querySelector("[data-profiles]");
    if (sel) sel.insertAdjacentHTML("beforeend", deliverCat.profiles.map((p) => `<option value="${esc(p.id)}">${p.icon} ${esc(p.name)} – ${esc(p.hint)}</option>`).join(""));
    const setField = (k, val) => {
      const el = form.elements[k];
      if (!el) return;
      if (el.type === "checkbox") el.checked = !!val; else el.value = String(val);
    };
    box?.addEventListener("click", (e) => {
      const b = e.target.closest("[data-apreset]");
      if (!b) return;
      const p = deliverCat.audioPresets.find((x) => x.id === b.dataset.apreset);
      // the sound controls back to their start values, then the preset's
      for (const k of deliverCat.soundFields) {
        const el = form.elements[k];
        if (!el) continue;
        if (el.type === "checkbox") el.checked = el.defaultChecked;
        else if (el.tagName === "SELECT") el.value = [...el.options].find((o) => o.defaultSelected)?.value ?? el.options[0].value;
        else el.value = el.defaultValue;
      }
      for (const [k, v] of Object.entries(p.v)) setField(k, v);
      setField("audioPreset", p.name);
      $$("[data-apreset]", box).forEach((x) => x.classList.toggle("active", x === b));
      after?.();
    });
    sel?.addEventListener("change", () => {
      const p = deliverCat.profiles.find((x) => x.id === sel.value);
      if (!p) return;
      for (const [k, v] of Object.entries(p.v)) setField(k, v);
      if (form.elements.note && !form.elements.note.value) form.elements.note.value = p.name;
      after?.();
    });
    form.addEventListener("reset", () => setTimeout(() => $$("[data-apreset].active", form).forEach((x) => x.classList.remove("active"))));
  }
  /** the new sound / delivery fields of either form */
  function deliverOptions(f) {
    const prof = deliverCat?.profiles.find((x) => x.id === f.elements.profile?.value);
    return {
      compressor: f.elements.compressor?.value || "none", limiter: !!f.elements.limiter?.checked, rumble: !!f.elements.rumble?.checked,
      deEss: !!f.elements.deEss?.checked, codec: f.elements.codec?.value || "h264", profile: prof ? prof.name : null,
      audioPreset: f.elements.audioPreset?.value || null,
    };
  }
  /** a copy in a list: a player for MP4, a note for the MOV editing masters (browsers can't play ProRes / DNxHR) */
  function copyPlayer(v) {
    return v.playable === false
      ? `<div class="masternote">🎞 Editing master (.mov, ${(v.bytes / 1048576).toFixed(0)} MB) – opens in DaVinci Resolve, Premiere or VLC, not in the browser.</div>`
      : `<video controls preload="metadata" src="${esc(v.url)}"></video>`;
  }

  const enhForm = $("#enhForm");
  let enhJob = "", enhTask = "", enhTimer = 0;
  const jobTitle = (id) => (jobsBox.querySelector(`[data-enh="${CSS.escape(id)}"]`)?.closest(".job")?.querySelector("h3")?.textContent) || "video";

  function enhShowValues() {
    $$("[data-show]", enhForm).forEach((s) => {
      const v = parseFloat(enhForm[s.dataset.show].value);
      const name = s.dataset.show;
      s.textContent = ["voiceGain", "musicGain", "bass", "treble"].includes(name) ? `${v > 0 ? "+" : ""}${v} dB`
        : name === "speed" ? `×${v}` : name === "warmth" ? (v === 0 ? "neutral" : v > 0 ? `warmer ${v}` : `cooler ${-v}`)
        : String(v);
    });
  }
  enhForm.addEventListener("input", enhShowValues);
  $$("[data-close]", enhDlg).forEach((b) => b.addEventListener("click", () => enhDlg.close()));

  async function loadLuts(selectEls) {
    const r = await fetch("api/luts", { cache: "no-store" }).catch(() => null);
    const luts = r && r.ok ? await r.json() : [];
    for (const sel of selectEls) {
      const cur = sel.value;
      sel.innerHTML = `<option value="">— none —</option>` + luts.map((l) => `<option>${esc(l)}</option>`).join("");
      sel.value = luts.includes(cur) ? cur : "";
    }
  }

  async function loadVersions() {
    const r = await fetch(`api/jobs/${encodeURIComponent(enhJob)}/versions`, { cache: "no-store" });
    const list = r.ok ? await r.json() : [];
    $("#enhVersions").innerHTML = list.length ? list.map((v) => `<div class="enhver">
        ${copyPlayer(v)}
        <div><b>Copy ${v.n}${v.note ? " – " + esc(v.note) : ""}</b><div class="muted small-text">${esc(v.summary || "")}</div>
          <div class="row wrap"><a class="ghost small" href="${esc(v.url)}" download>⬇ Download</a>
          <button type="button" class="ghost small danger" data-delver="${v.n}">🗑 Delete</button></div></div></div>`).join("")
      : `<p class="muted">None yet.</p>`;
  }
  $("#enhVersions").addEventListener("click", async (e) => {
    const u = e.target.closest("[data-undelver]");
    if (u) {   // "↺ Undo" inside the dialog (the bottom bar can't be used while a dialog is open)
      u.disabled = true;
      const r = await fetch(`api/jobs/${encodeURIComponent(enhJob)}/versions/${u.dataset.undelver}/restore`, { method: "POST" });
      if (!r.ok) alert("That copy could not be brought back.");
      return loadVersions();
    }
    const b = e.target.closest("[data-delver]");
    if (!b || !confirm("Delete this improved copy?")) return;
    const n = b.dataset.delver;
    const r = await fetch(`api/jobs/${encodeURIComponent(enhJob)}/versions/${n}`, { method: "DELETE" });
    await loadVersions();
    if (r.ok) $("#enhVersions").insertAdjacentHTML("afterbegin",
      `<p class="note undo-inline">🗑 Copy ${esc(n)} was deleted. <button type="button" class="ghost small" data-undelver="${esc(n)}">↺ Undo</button></p>`);
  });

  async function openEnhance(id) {
    enhJob = id;
    $("#enhTitle").textContent = `✨ Improve “${jobTitle(id)}”`;
    await deliverSetup(enhForm, enhShowValues);
    enhShowValues();
    await loadLuts([$("#enhLut")]);
    const p = await fetch(`api/jobs/${encodeURIComponent(id)}/resolve`).then((r) => r.json()).catch(() => ({}));
    $("#enhStemsNote").textContent = p.ready
      ? `Voices and music are mixed again from their own tracks (${p.tracks.length} voice track(s)${p.music ? " + music" : ""}) – the music ducks under the voices.`
      : "This video was made before separate tracks were kept: voice / music levels change the whole sound.";
    if (!enhTask) $("#enhProgress").classList.add("hidden");
    loadVersions();
    enhDlg.showModal();
  }

  $("#enhReset").addEventListener("click", () => { enhForm.reset(); enhShowValues(); });

  // ⬆ Add LUT: upload with progress and ✕ Cancel (nothing is kept on the website when cancelled)
  let lutXhr = null;
  function lutStatus(html, uploading) {
    const box = $("#enhLutStatus");
    box.classList.toggle("hidden", !html);
    box.innerHTML = html ? `<span>${html}</span>` + (uploading ? `<button type="button" class="ghost small danger" id="enhLutCancel">✕ Cancel</button>` : "") : "";
    $("#enhLutCancel")?.addEventListener("click", () => lutXhr?.abort());
  }
  $("#enhLutFile").addEventListener("change", async (e) => {
    const f = e.target.files[0];
    e.target.value = "";
    if (!f) return;
    lutXhr?.abort();
    const fd = new FormData();
    fd.append("lut", f, f.name);
    const x = lutXhr = new XMLHttpRequest();
    lutStatus(`⬆ Uploading “${esc(f.name)}”…`, true);
    const res = await new Promise((resolve) => {
      x.open("POST", "api/luts");
      x.upload.onprogress = (ev) => {
        if (ev.lengthComputable && lutXhr === x)
          lutStatus(`⬆ Uploading “${esc(f.name)}” – ${Math.round(ev.loaded / ev.total * 100)} %`, true);
      };
      x.onload = () => {
        let d = {};
        try { d = JSON.parse(x.responseText); } catch { /* not json */ }
        resolve({ ok: x.status === 200, d });
      };
      x.onerror = () => resolve({ ok: false, d: {} });
      x.onabort = () => resolve({ aborted: true });
      x.send(fd);
    });
    if (lutXhr === x) lutXhr = null;
    if (res.aborted) return lutStatus("✕ LUT upload cancelled – nothing was added.", false);
    if (!res.ok) return lutStatus("⚠ " + esc(res.d.error || "The LUT could not be uploaded."), false);
    await loadLuts([$("#enhLut"), $("#rsLut")]);
    $("#enhLut").value = res.d.name;
    lutStatus(`✅ LUT “${esc(res.d.name)}” added and chosen.`, false);
  });
  enhDlg.addEventListener("close", () => lutXhr?.abort());   // closing the panel stops an upload too

  function enhOptions() {
    const f = enhForm, num = (n) => parseFloat(f[n].value) || 0;
    return {
      brightness: num("brightness"), contrast: num("contrast"), saturation: num("saturation"), gamma: num("gamma"),
      warmth: Math.round(num("warmth")), lut: f.lut.value || null, denoise: Math.round(num("denoise")), sharpen: num("sharpen"),
      vignette: f.vignette.checked, burnSubtitles: f.burnSubtitles.checked, loudness: f.loudness.value,
      voiceClarity: f.voiceClarity.checked, voiceGain: num("voiceGain"), musicGain: num("musicGain"), bass: num("bass"),
      treble: num("treble"), audioDenoise: f.audioDenoise.checked, echo: f.echo.value, size: f.size.value,
      fps: parseInt(f.fps.value, 10) || 0, speed: num("speed") || 1, fadeIn: num("fadeIn"), fadeOut: num("fadeOut"),
      quality: f.quality.value, note: f.note.value.trim() || null, ...deliverOptions(f),
    };
  }

  function enhShow(icon, msg, pct) {
    $("#enhProgress").classList.remove("hidden");
    $("#enhIcon").textContent = icon;
    $("#enhMsg").textContent = msg;
    $("#enhFill").style.width = Math.max(2, pct) + "%";
    enhCardStatus(enhTask ? `✨ Making an improved copy… ${Math.round(pct)} %` : null);
  }

  /** the video's card also shows the running copy with ✕ Cancel (when the panel is closed) */
  let enhCardText = null;
  function enhCardStatus(text) {
    enhCardText = text;
    jobsBox.querySelectorAll(".enhrun").forEach((el) => el.remove());
    if (!text || !enhJob) return;
    const card = jobsBox.querySelector(`[data-enh="${CSS.escape(enhJob)}"]`)?.closest(".job");
    if (!card) return;
    const div = document.createElement("div");
    div.className = "enhrun";
    div.innerHTML = `<span>${esc(text)}</span><button type="button" class="ghost small danger" data-enhcancel="1">✕ Cancel</button>`;
    card.querySelector(".actions")?.before(div);
  }
  jobsBox.addEventListener("click", (e) => {
    if (e.target.closest("[data-enhcancel]")) $("#enhCancel").click();
  });

  $("#enhGo").addEventListener("click", async () => {
    if (enhTask) return;
    const r = await fetch(`api/jobs/${encodeURIComponent(enhJob)}/enhance`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(enhOptions()),
    });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) return alert(d.error || `Server error ${r.status}`);
    enhTask = d.id;
    keep("avs-enh", { task: enhTask, job: enhJob });
    $("#enhGo").disabled = true;
    $("#enhCancel").classList.remove("hidden");
    enhShow("⏳", "Starting…", 1);
    pollEnhance();
  });
  // a refresh of the page: the improved copy that is being made is followed again (shown on the video's card)
  function keep(key, v) { try { v ? localStorage.setItem(key, JSON.stringify(v)) : localStorage.removeItem(key); } catch { /* private mode */ } }
  function kept(key) { try { return JSON.parse(localStorage.getItem(key) || "null"); } catch { return null; } }
  {
    const s = kept("avs-enh");
    if (s?.task) {
      enhTask = s.task;
      enhJob = s.job || "";
      $("#enhGo").disabled = true;
      $("#enhCancel").classList.remove("hidden");
      setTimeout(pollEnhance, 1200);   // after the list of videos is there
    }
  }

  async function pollEnhance() {
    clearTimeout(enhTimer);
    if (!enhTask) return;
    const r0 = await fetch(`api/enhance/${enhTask}`).catch(() => null);
    if (r0 && r0.status === 404) { enhTask = ""; keep("avs-enh", null); $("#enhGo").disabled = false; $("#enhCancel").classList.add("hidden"); enhCardStatus(null); return; }
    const s = r0 ? await r0.json().catch(() => null) : null;
    if (s && (s.state === "done" || s.state === "error" || s.state === "cancelled")) keep("avs-enh", null);
    if (s && s.state === "done") {
      enhShow("✅", s.message, 100);
      enhTask = "";
      $("#enhGo").disabled = false;
      $("#enhCancel").classList.add("hidden");
      enhCardStatus(null);
      loadVersions();
      return;
    }
    if (s && (s.state === "error" || s.state === "cancelled")) {
      enhShow(s.state === "error" ? "⚠" : "✕", s.message, 100);
      enhTask = "";
      $("#enhGo").disabled = false;
      $("#enhCancel").classList.add("hidden");
      enhCardStatus(null);
      return;
    }
    if (s) enhShow("⏳", s.message, s.percent);
    enhTimer = setTimeout(pollEnhance, 1500);
  }
  $("#enhCancel").addEventListener("click", async () => {
    if (enhTask) await fetch(`api/enhance/${enhTask}/cancel`, { method: "POST" }).catch(() => {});
    pollEnhance();
  });

  // ================================================================ 🎬 DaVinci Resolve tab (simple options)
  // Any video (uploaded, or one made here) → a better copy, with the jobs of Resolve's pages as simple controls:
  // Edit (cut / speed / fades), Color, Effects, Sound (Fairlight), Export (Deliver). The work is done by the
  // website's own engine (EnhanceService), so it also runs under IIS and without DaVinci Resolve installed.
  const rvForm = $("#rvForm");
  let rvSel = null, rvTask = "", rvTimer = 0, rvXhr = null, rvItems = [];

  const RV_PRESETS = [
    { id: "auto", icon: "✨", name: "Make it better", hint: "colour, sharpness, clear sound", v: { contrast: 1.05, saturation: 1.1, sharpen: 0.5, denoise: 2, voiceClarity: true, audioDenoise: true } },
    { id: "cartoon", icon: "🌈", name: "Bright cartoon", hint: "rich colours, crisp lines", v: { brightness: 0.03, contrast: 1.08, saturation: 1.3, sharpen: 0.6, voiceClarity: true } },
    { id: "cinema", icon: "🎞", name: "Cinematic", hint: "film mood, warm, dark corners", v: { contrast: 1.12, saturation: 0.92, gamma: 0.95, warmth: 15, vignette: true, grain: 2, fadeIn: 1, fadeOut: 1.5 } },
    { id: "dark", icon: "🔆", name: "Fix a dark video", hint: "lighter, less noise", v: { brightness: 0.06, gamma: 1.25, contrast: 1.05, denoise: 4, sharpen: 0.3 } },
    { id: "phone", icon: "📱", name: "Fix a phone video", hint: "steady, clean, clear voice", v: { stabilize: true, denoise: 4, sharpen: 0.6, contrast: 1.05, saturation: 1.08, voiceClarity: true, audioDenoise: true } },
    { id: "voice", icon: "🎙", name: "Clear voice only", hint: "remove noise, even level", v: { voiceClarity: true, audioDenoise: true, loudness: "podcast" } },
    { id: "shorts", icon: "📲", name: "For Shorts / Reels", hint: "9:16, loud and crisp", v: { size: "shorts", sharpen: 0.4, saturation: 1.1, voiceClarity: true } },
    { id: "4k", icon: "🖥", name: "Big screens", hint: "crisper; 4K when the video is 4K", v: { size: "4k", sharpen: 0.6, denoise: 2 } },
    { id: "bw", icon: "🖤", name: "Black & white", hint: "classic film", v: { saturation: 0, contrast: 1.15, grain: 3, vignette: true } },
    { id: "warm", icon: "🌅", name: "Warm & cosy", hint: "golden light", v: { warmth: 35, saturation: 1.08, brightness: 0.02 } },
  ];
  $("#rvPresets").innerHTML = RV_PRESETS.map((p) =>
    `<button type="button" class="rvpreset" data-preset="${p.id}"><b>${p.icon} ${esc(p.name)}</b><small>${esc(p.hint)}</small></button>`).join("");
  $("#rvPresets").addEventListener("click", (e) => {
    const b = e.target.closest("[data-preset]");
    if (!b) return;
    const p = RV_PRESETS.find((x) => x.id === b.dataset.preset);
    rvForm.reset();
    for (const [k, val] of Object.entries(p.v)) {
      const el = rvForm[k];
      if (!el) continue;
      if (el.type === "checkbox") el.checked = !!val; else el.value = String(val);
    }
    if (!rvForm.note.value) rvForm.note.value = p.name;
    $$(".rvpreset", $("#rvPresets")).forEach((x) => x.classList.toggle("active", x === b));
    rvShowValues();
  });

  function rvShowValues() {
    $$("[data-show]", rvForm).forEach((s) => {
      const v = parseFloat(rvForm[s.dataset.show].value);
      const name = s.dataset.show;
      s.textContent = ["voiceGain", "musicGain", "bass", "treble"].includes(name) ? `${v > 0 ? "+" : ""}${v} dB`
        : name === "speed" ? `×${v}` : name === "warmth" ? (v === 0 ? "neutral" : v > 0 ? `warmer ${v}` : `cooler ${-v}`)
        : ["denoise", "grain"].includes(name) ? (v === 0 ? "off" : String(v))
        : String(v);
    });
  }
  rvForm.addEventListener("input", () => { rvShowValues(); $$(".rvpreset.active").forEach((x) => x.classList.remove("active")); });
  $("#rvReset").addEventListener("click", () => {
    rvForm.reset();
    $$(".rvpreset.active").forEach((x) => x.classList.remove("active"));
    rvShowValues();
  });

  async function rvOpenTab() {
    resolveTopBadge();
    await Promise.all([rvLoad(), loadLuts([$("#rvLut")]), deliverSetup(rvForm, rvShowValues)]);
    rvShowValues();
  }

  async function rvLoad() {
    const d = await fetch("api/studio/videos", { cache: "no-store" }).then((r) => r.json()).catch(() => ({ uploads: [], generated: [] }));
    rvItems = [...d.uploads.map((u) => ({ ...u, kind: "upload" })), ...d.generated.map((g) => ({ ...g, kind: "made" }))];
    const card = (it) => `<div class="rvitem ${rvSel?.key === it.key ? "active" : ""}" data-rvkey="${esc(it.key)}" role="button" tabindex="0">
        <div class="rvthumb" ${it.thumb ? `style="background-image:url('${esc(it.thumb)}')"` : ""}>${it.thumb ? "" : `<video src="${esc(it.url)}#t=1" preload="metadata" muted></video>`}</div>
        <b title="${esc(it.name)}">${esc(it.name)}</b>
        <span class="muted small-text">${it.duration ? clock(Math.round(it.duration)) : ""}${it.size ? " · " + esc(it.size) : ""}${it.versions.length ? ` · ✨ ${it.versions.length} better cop${it.versions.length === 1 ? "y" : "ies"}` : ""}</span>
        ${it.kind === "upload" ? `<button type="button" class="ghost small danger rvdel" data-rvdel="${esc(it.key)}" title="Delete this upload and its better copies">🗑</button>` : ""}
      </div>`;
    const ups = rvItems.filter((x) => x.kind === "upload"), made = rvItems.filter((x) => x.kind === "made");
    $("#rvList").innerHTML = (ups.length ? `<h4>⬆ Your uploads</h4>` + ups.map(card).join("") : "")
      + (made.length ? `<h4>🎬 Videos made here</h4>` + made.map(card).join("") : "")
      + (!ups.length && !made.length ? `<p class="muted">No videos yet – upload one above.</p>` : "");
    if (rvSel) {
      const fresh = rvItems.find((x) => x.key === rvSel.key);
      if (fresh) { rvSel = fresh; rvVersions(); } else rvClose();
    }
  }

  $("#rvList").addEventListener("click", async (e) => {
    const del = e.target.closest("[data-rvdel]");
    if (del) {
      e.stopPropagation();
      if (!confirm("Delete this uploaded video and all its better copies?")) return;
      await fetch(`api/studio/uploads/${encodeURIComponent(del.dataset.rvdel)}`, { method: "DELETE" });
      if (rvSel?.key === del.dataset.rvdel) rvClose();
      return rvLoad();
    }
    const it = e.target.closest("[data-rvkey]");
    if (it) rvSelect(it.dataset.rvkey);
  });
  $("#rvList").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && e.target.dataset?.rvkey) rvSelect(e.target.dataset.rvkey);
  });

  function rvSelect(key) {
    const it = rvItems.find((x) => x.key === key);
    if (!it) return;
    rvSel = it;
    $$(".rvitem", $("#rvList")).forEach((x) => x.classList.toggle("active", x.dataset.rvkey === key));
    $("#rvEditor").classList.remove("hidden");
    $("#rvTitle").textContent = `Improve “${it.name}”`;
    $("#rvOriginal").src = it.url;
    rvResult(null);
    const made = it.kind === "made";
    $("#rvSubsBox").classList.toggle("hidden", !made);            // subtitles exist only for videos made here
    $$(".rvstems", rvForm).forEach((x) => x.classList.toggle("hidden", !made));   // separate voice / music tracks: only for those too
    $("#rvRealResolve").classList.toggle("hidden", !made);
    $("#rvNoAudio").textContent = it.hasAudio ? "" : "This video has no sound – the sound settings are not used.";
    $("#rvSound").classList.toggle("hidden", !it.hasAudio);
    if (!rvTask) $("#rvProgress").classList.add("hidden");
    rvVersions();
    $("#rvEditor").scrollIntoView({ behavior: "smooth", block: "start" });
  }
  function rvClose() {
    rvSel = null;
    $("#rvEditor").classList.add("hidden");
    $("#rvOriginal").removeAttribute("src");
    rvResult(null);
  }
  function rvResult(url, caption) {
    const v = $("#rvResult");
    if (url) v.src = url; else v.removeAttribute("src");
    v.classList.toggle("hidden", !url);
    $("#rvResultEmpty").classList.toggle("hidden", !!url);
    $("#rvResultCap").textContent = caption || "Better copy";
  }

  $("#rvRealResolve").addEventListener("click", () => { if (rvSel) openResolve(rvSel.key); });

  async function rvVersions() {
    if (!rvSel) return;
    const list = rvSel.versions || [];
    $("#rvVersions").innerHTML = list.length ? list.slice().reverse().map((v) => `<div class="enhver">
        ${copyPlayer(v)}
        <div><b>Copy ${v.n}${v.note ? " – " + esc(v.note) : ""}</b><div class="muted small-text">${esc(v.summary || "")}</div>
          <div class="row wrap">${v.playable === false ? "" : `<button type="button" class="ghost small" data-rvcompare="${esc(v.url)}" data-n="${v.n}">⇆ Compare with the original</button>`}
          <a class="ghost small" href="${esc(v.url)}" download>⬇ Download</a>
          <button type="button" class="ghost small danger" data-rvdelver="${v.n}">🗑 Delete</button></div></div></div>`).join("")
      : `<p class="muted">None yet.</p>`;
  }
  $("#rvVersions").addEventListener("click", async (e) => {
    const c = e.target.closest("[data-rvcompare]");
    if (c) { rvResult(c.dataset.rvcompare, `Copy ${c.dataset.n}`); $("#rvEditor").scrollIntoView({ behavior: "smooth" }); return; }
    const b = e.target.closest("[data-rvdelver]");
    if (!b || !rvSel || !confirm("Delete this better copy?")) return;
    await fetch(`api/jobs/${encodeURIComponent(rvSel.key)}/versions/${b.dataset.rvdelver}`, { method: "DELETE" });
    rvLoad();
  });

  function rvOptions() {
    const f = rvForm, num = (n) => parseFloat(f[n].value) || 0;
    return {
      brightness: num("brightness"), contrast: num("contrast"), saturation: num("saturation"), gamma: num("gamma"),
      warmth: Math.round(num("warmth")), lut: f.lut.value || null, denoise: Math.round(num("denoise")), sharpen: num("sharpen"),
      grain: Math.round(num("grain")), stabilize: f.stabilize.checked, vignette: f.vignette.checked,
      burnSubtitles: rvSel?.kind === "made" && f.burnSubtitles.checked,
      trimStart: num("trimStart"), trimEnd: num("trimEnd"),
      loudness: f.loudness.value, voiceClarity: f.voiceClarity.checked, audioDenoise: f.audioDenoise.checked,
      voiceGain: rvSel?.kind === "made" ? num("voiceGain") : 0, musicGain: rvSel?.kind === "made" ? num("musicGain") : 0,
      bass: num("bass"), treble: num("treble"), echo: f.echo.value,
      size: f.size.value, fps: parseInt(f.fps.value, 10) || 0, speed: num("speed") || 1, fadeIn: num("fadeIn"), fadeOut: num("fadeOut"),
      quality: f.quality.value, note: f.note.value.trim() || null, ...deliverOptions(f),
    };
  }

  function rvShow(icon, msg, pct, running) {
    $("#rvProgress").classList.remove("hidden");
    $("#rvIcon").textContent = icon;
    $("#rvMsg").textContent = msg;
    $("#rvFill").style.width = Math.max(2, pct || 0) + "%";
    $("#rvCancel").classList.toggle("hidden", !running);
    $("#rvGo").disabled = !!running;
  }

  $("#rvGo").addEventListener("click", async () => {
    if (rvTask || !rvSel) return;
    const r = await fetch(`api/studio/${encodeURIComponent(rvSel.key)}/enhance`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(rvOptions()),
    });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) return rvShow("⚠", d.error || `Server error ${r.status}`, 100, false);
    rvTask = d.id;
    keep("avs-rv", { task: rvTask });
    rvShow("⏳", "Starting…", 1, true);
    rvPoll();
  });
  {
    const s = kept("avs-rv");
    if (s?.task) { rvTask = s.task; setTimeout(rvPoll, 1200); }
  }

  async function rvPoll() {
    clearTimeout(rvTimer);
    if (!rvTask) return;
    const r0 = await fetch(`api/enhance/${rvTask}`).catch(() => null);
    if (r0 && r0.status === 404) { rvTask = ""; keep("avs-rv", null); return; }
    const s = r0 ? await r0.json().catch(() => null) : null;
    if (s && (s.state === "done" || s.state === "error" || s.state === "cancelled")) {
      keep("avs-rv", null);
      rvTask = "";
      rvShow(s.state === "done" ? "✅" : s.state === "error" ? "⚠" : "✕", s.message, 100, false);
      if (s.state === "done" && s.url) rvResult(s.url + "?v=" + Date.now(), "Better copy (new)");
      return rvLoad();
    }
    if (s) rvShow("⏳", s.message, s.percent, true);
    rvTimer = setTimeout(rvPoll, 1200);
  }
  $("#rvCancel").addEventListener("click", async () => {
    if (rvTask) await fetch(`api/enhance/${rvTask}/cancel`, { method: "POST" }).catch(() => {});
    rvPoll();
  });

  // ⬆ upload with progress and ✕ Cancel (nothing is kept when cancelled); drag & drop works too
  async function rvUpload(f) {
    if (!f) return;
    rvXhr?.abort();
    const box = $("#rvUpload");
    const show = (icon, msg, pct, cancel) => {
      box.classList.remove("hidden");
      $("#rvUpIcon").textContent = icon;
      $("#rvUpMsg").textContent = msg;
      $("#rvUpFill").style.width = Math.max(2, pct) + "%";
      $("#rvUpCancel").classList.toggle("hidden", !cancel);
    };
    if (f.size > 1024 * 1024 * 1024) return show("⚠", "This video is bigger than 1 GB – make it smaller first (or cut it).", 100, false);
    const fd = new FormData();
    fd.append("video", f, f.name);
    const x = rvXhr = new XMLHttpRequest();
    show("⬆", `Uploading “${f.name}”…`, 1, true);
    const res = await new Promise((resolve) => {
      x.open("POST", "api/studio/upload");
      x.upload.onprogress = (ev) => {
        if (!ev.lengthComputable || rvXhr !== x) return;
        const p = ev.loaded / ev.total * 100;
        show("⬆", p >= 99.5 ? `Checking “${f.name}”…` : `Uploading “${f.name}” – ${Math.round(p)} %`, p, true);
      };
      x.onload = () => {
        let d = {};
        try { d = JSON.parse(x.responseText); } catch { /* not json */ }
        resolve({ ok: x.status === 200, d });
      };
      x.onerror = () => resolve({ ok: false, d: {} });
      x.onabort = () => resolve({ aborted: true });
      x.send(fd);
    });
    if (rvXhr === x) rvXhr = null;
    if (res.aborted) return show("✕", "Upload cancelled – nothing was kept.", 100, false);
    if (!res.ok) return show("⚠", res.d.error || "The video could not be uploaded.", 100, false);
    show("✅", `“${res.d.name}” is ready – choose a look below.`, 100, false);
    await rvLoad();
    rvSelect(res.d.key);
  }
  $("#rvFile").addEventListener("change", (e) => { const f = e.target.files[0]; e.target.value = ""; rvUpload(f); });
  $("#rvUpCancel").addEventListener("click", () => rvXhr?.abort());
  const rvDrop = $("#rvDrop");
  rvDrop.addEventListener("dragover", (e) => { e.preventDefault(); rvDrop.classList.add("over"); });
  rvDrop.addEventListener("dragleave", () => rvDrop.classList.remove("over"));
  rvDrop.addEventListener("drop", (e) => {
    e.preventDefault();
    rvDrop.classList.remove("over");
    rvUpload(e.dataTransfer.files[0]);
  });

  // ================================================================ 🎬 DaVinci Resolve – top bar: system check + install
  // Blackmagic gives the installer out only after its registration form, so: (1) the official page opens, the person
  // downloads it, (2) the website finds it in Downloads, unpacks it and starts the setup, (3) it checks again.
  const rsSetupDlg = $("#rsSetupDialog");
  let rsSetupTimer = 0;
  $$("[data-close]", rsSetupDlg).forEach((b) => b.addEventListener("click", () => rsSetupDlg.close()));
  rsSetupDlg.addEventListener("close", () => { clearTimeout(rsSetupTimer); resolveTopBadge(); });

  async function resolveTopBadge() {
    const st = await fetch("api/resolve/status", { cache: "no-store" }).then((r) => r.json()).catch(() => null);
    $("#resolveTopBadge").textContent = st && !st.installed ? "!" : "";
    $("#resolveTopBadge").title = st && !st.installed ? "DaVinci Resolve is not installed on this PC" : "";
    // the tab's corner: is the real DaVinci Resolve here? (the simple options below work without it)
    const box = $("#rvResolveState");
    if (!box || !st) return;
    box.innerHTML = st.installed
      ? `<span>✅ <b>DaVinci Resolve is installed</b></span><span class="muted small-text">For your own videos: “🎬 Edit in the real DaVinci Resolve”.</span>`
      : `<span>ℹ <b>DaVinci Resolve is not installed</b> <span class="muted small-text">(the options below work without it)</span></span>
         <button type="button" class="primary inline" id="rvInstall">⚙ Check this PC &amp; install DaVinci Resolve</button>`;
    $("#rvInstall")?.addEventListener("click", openResolveSetup);
  }
  resolveTopBadge();

  async function openResolveSetup() {
    $("#rsSetupState").innerHTML = `<div class="an-head">⏳ <b>Checking this PC…</b></div>`;
    $("#rsChecks").innerHTML = "";
    $("#rsSetupSteps").innerHTML = "";
    $("#rsSetupProgress").classList.add("hidden");
    if (!rsSetupDlg.open) rsSetupDlg.showModal();
    await rsSetupRefresh();
  }

  const rsSetupPost = (what) => fetch(`api/resolve/setup/${what}`, { method: "POST", headers: { "X-Studio-Action": "install" } })
    .then(async (r) => ({ ok: r.ok, d: await r.json().catch(() => ({})) }));

  async function rsSetupRefresh() {
    clearTimeout(rsSetupTimer);
    const r = await fetch("api/resolve/setup", { cache: "no-store" }).catch(() => null);
    if (!r || !r.ok) {
      $("#rsSetupState").innerHTML = `<div class="an-head">⚠ <b>${r && r.status === 403 ? "Open the website on this PC (localhost) to check and install DaVinci Resolve." : "The website did not answer."}</b></div>`;
      return;
    }
    const st = await r.json();
    const icon = { ok: "✅", warn: "⚠", bad: "❌" };
    $("#rsChecks").innerHTML = st.checks.map((c) => `<li><span>${icon[c.level] || "•"}</span><span><b>${esc(c.name)}:</b> ${esc(c.value)}</span>
      ${c.level !== "ok" && c.hint ? `<small class="muted">${esc(c.hint)}</small>` : ""}</li>`).join("");
    const busy = st.state === "unpacking" || st.state === "running";
    $("#resolveTopBadge").textContent = st.installed ? "" : "!";

    if (st.installed) {
      $("#rsSetupState").innerHTML = `<div class="an-head">✅ <b>DaVinci Resolve is installed</b></div><p class="muted small-text">${esc(st.path || "")}</p>`;
      $("#rsSetupSteps").innerHTML = "";
    } else {
      $("#rsSetupState").innerHTML = `<div class="an-head">ℹ <b>DaVinci Resolve is not installed on this PC</b></div>
        <p class="muted small-text">It's free. Blackmagic Design only gives the installer out after a short registration form,
          so you download it yourself and the website does the rest.</p>`;
      const inst = st.installer;
      const found = inst
        ? inst.downloading
          ? `⏳ Downloading: <code>${esc(inst.name)}</code> (${esc(inst.size)} so far) – this updates by itself.`
          : `✅ Found: <code>${esc(inst.name)}</code> (${esc(inst.size)})`
        : `Not found yet in <code>${esc(st.downloads)}</code> – this updates by itself when the download appears.`;
      $("#rsSetupSteps").innerHTML = `<ol class="rssteps">
          <li><b>Download</b> – on the official page press <b>Download</b> › <b>DaVinci Resolve</b> (not Studio, which costs money) › <b>Windows</b>,
            fill in the form and save the file to your Downloads folder.
            <div class="row wrap"><a class="primary inline" href="${esc(st.downloadPage)}" target="_blank" rel="noopener">⬇ Open the official download page</a></div></li>
          <li><b>Installer</b> – ${found}
            ${st.underIis ? "" : `<div class="row wrap"><button type="button" class="ghost small" id="rsOpenDownloads">📂 Open the Downloads folder</button></div>`}</li>
          <li><b>Install</b> – the website unpacks it and opens the setup. Windows asks for Administrator rights: press <b>Yes</b>.
            <div class="row wrap"><button type="button" class="primary inline" id="rsSetupInstall" ${!inst || inst.downloading || busy || st.underIis ? "disabled" : ""}>⚙ Install DaVinci Resolve</button></div>
            ${st.underIis ? `<p class="muted small-text">The website runs under IIS and can't open a setup window – double-click the installer in your Downloads folder instead.</p>` : ""}</li>
        </ol>`;
      $("#rsOpenDownloads")?.addEventListener("click", () => rsSetupPost("open-downloads"));
      $("#rsSetupInstall")?.addEventListener("click", async (e) => {
        e.target.disabled = true;
        const { ok, d } = await rsSetupPost("install");
        if (!ok) rsSetupShow("⚠", d.error || "Could not start the setup.", 100, false);
        rsSetupRefresh();
      });
    }

    if (st.state !== "idle") {
      const ic = { unpacking: "📦", running: "⚙", done: "✅", error: "⚠", cancelled: "✕" }[st.state] || "⏳";
      rsSetupShow(ic, st.message, st.percent, st.state === "unpacking");
    }
    if (st.state === "done") resolveTopBadge();
    // keep watching: the download appearing / finishing, the unpacking, the setup window closing
    if (rsSetupDlg.open && (!st.installed || busy)) rsSetupTimer = setTimeout(rsSetupRefresh, busy ? 1500 : 3000);
  }

  function rsSetupShow(icon, msg, pct, canCancel) {
    $("#rsSetupProgress").classList.remove("hidden");
    $("#rsSetupIcon").textContent = icon;
    $("#rsSetupMsg").textContent = msg;
    $("#rsSetupFill").style.width = Math.max(2, pct || 0) + "%";
    $("#rsSetupCancel").classList.toggle("hidden", !canCancel);
  }
  $("#rsSetupCancel").addEventListener("click", async () => {
    await rsSetupPost("cancel");
    rsSetupRefresh();
  });

  // ================================================================ 🎬 DaVinci Resolve
  const rsDlg = $("#resolveDialog");
  let rsJob = "", rsTask = "", rsTimer = 0;
  $$("[data-close]", rsDlg).forEach((b) => b.addEventListener("click", () => rsDlg.close()));

  async function openResolve(id) {
    rsJob = id;
    $("#rsTitle").textContent = `🎬 “${jobTitle(id)}” in DaVinci Resolve`;
    $("#rsSendMsg").textContent = "";
    const [st, p] = await Promise.all([
      fetch("api/resolve/status", { cache: "no-store" }).then((r) => r.json()).catch(() => ({})),
      fetch(`api/jobs/${encodeURIComponent(id)}/resolve`, { cache: "no-store" }).then((r) => r.json()).catch(() => ({})),
    ]);
    // is Resolve installed? (the free version is installed by you: Blackmagic gives it out after a registration form)
    const inst = $("#rsInstall");
    inst.innerHTML = st.installed
      ? `<div class="an-head">✅ <b>DaVinci Resolve is installed</b></div><p class="muted small-text">${esc(st.path || "")}</p>
         ${st.underIis ? `<p class="muted small-text">The website runs under IIS: download the import script and copy it into
           <code>%APPDATA%\\Blackmagic Design\\DaVinci Resolve\\Support\\Fusion\\Scripts\\Utility</code>.</p>`
           : st.scriptInstalled ? `<p class="muted small-text">✅ The import script is installed – in Resolve: <b>Workspace › Scripts › Animated Video Studio - import</b>.</p>`
           : ""}
         <div class="row wrap">${st.underIis ? "" : `<button type="button" class="ghost small" id="rsInstallScript">${st.scriptInstalled ? "↻ Update" : "⬇ Install"} the import script into Resolve</button>
             <button type="button" class="ghost small danger ${st.scriptInstalled ? "" : "hidden"}" id="rsRemoveScript" title="Undo: take the import script out of Resolve's Scripts menu again">🗑 Remove the script from Resolve</button>`}
           <a class="ghost small" href="api/resolve/script" download>⬇ Download the import script</a></div>
         <p class="muted small-text" id="rsScriptMsg"></p>`
      : `<div class="an-head">ℹ <b>DaVinci Resolve is not installed on this PC</b></div>
         <p class="muted small-text">The website checks this PC and installs it for you (you only fill in Blackmagic's download form).</p>
         <div class="row"><button type="button" class="primary inline" id="rsGoSetup">⚙ Check this PC &amp; install DaVinci Resolve</button></div>
         <p class="muted small-text">You can still download the package below and open it on a PC that has Resolve.</p>`;
    // installing writes one small file (instant – nothing to cancel); "↺ Undo" / "🗑 Remove" takes it out again
    const scriptCall = async (what) => {
      const r = await fetch(`api/resolve/${what}-script`, { method: "POST", headers: { "X-Studio-Action": "install" } });
      return { ok: r.ok, d: await r.json().catch(() => ({})) };
    };
    const removeScript = async () => {
      const { ok, d } = await scriptCall("uninstall");
      $("#rsScriptMsg").innerHTML = ok ? (d.removed ? "🗑 The import script was removed from Resolve (it disappears from Workspace › Scripts after restarting Resolve)." : "The script was not installed.")
        : "⚠ " + esc(d.error || "could not remove it");
      if (ok) {
        $("#rsRemoveScript")?.classList.add("hidden");
        if ($("#rsInstallScript")) $("#rsInstallScript").textContent = "⬇ Install the import script into Resolve";
      }
    };
    $("#rsInstallScript")?.addEventListener("click", async (e) => {
      const { ok, d } = await scriptCall("install");
      e.target.textContent = ok ? "✅ Installed – ↻ install again" : "⚠ " + (d.error || "failed");
      $("#rsScriptMsg").innerHTML = ok ? `✅ Installed: <code>${esc(d.path)}</code> – in Resolve: <b>Workspace › Scripts › Animated Video Studio - import</b>
        (restart Resolve if it is open). <a href="#" id="rsUndoScript">↺ Undo</a>` : "";
      $("#rsRemoveScript")?.classList.toggle("hidden", !ok);
      $("#rsUndoScript")?.addEventListener("click", (ev) => { ev.preventDefault(); removeScript(); });
    });
    $("#rsRemoveScript")?.addEventListener("click", () => { if (confirm("Remove the import script from DaVinci Resolve?")) removeScript(); });
    $("#rsGoSetup")?.addEventListener("click", () => { rsDlg.close(); openResolveSetup(); });
    $("#rsPackage").innerHTML = p.ready
      ? `<div class="muted small-text">Folder on this PC: <code>${esc(p.folder)}</code></div>
         <div class="chips">${p.tracks.map((t) => `<span class="chip">🎙 ${esc(t.replace(/^\d+_/, "").replace(/_/g, " "))}</span>`).join("")}
         ${p.music ? `<span class="chip">🎵 music</span>` : ""}<span class="chip">💬 subtitles</span><span class="chip">🎞 picture</span></div>`
      : `<p class="warning">This video has no editing package – videos made before this feature don't. Make it again to get one.</p>`;
    $("#rsZip").classList.toggle("hidden", !p.ready);
    if (rsZipJob !== id) { rsZipCancel(); $("#rsZipBox").classList.add("hidden"); }   // another video: forget the old zip
    $("#rsSend").disabled = !p.ready;
    const canDrive = st.installed && st.canDrive && p.ready;
    for (const b of ["#rsProbe", "#rsOpen", "#rsRender"]) $(b).disabled = !canDrive;
    $("#rsProbeMsg").textContent = st.studio ? (st.studio.ok ? `✅ ${st.studio.product} ${st.studio.version}` : `⚠ ${st.studio.error}`)
      : st.underIis ? "Not available while the website runs under IIS." : "";
    await loadLuts([$("#rsLut")]);
    if (!rsTask) $("#rsProgress").classList.add("hidden");
    // edition + what is automatic / one click in Resolve / by hand (said honestly)
    if (st.installed) {
      inst.insertAdjacentHTML("afterbegin", `<p class="small-text"><b>DaVinci Resolve ${esc(st.version || "")} – ${esc(st.edition || "")} edition</b>
        ${st.edition === "Free" ? "· the free edition can't be controlled from outside: the import is one click inside Resolve" : ""}</p>`);
    }
    const HOW = { auto: "✅ the website does it", script: "🖱 one click inside Resolve (import script)", manual: "✋ you, in Resolve (the guide shows how)", no: "— not possible here" };
    $("#rsCaps").innerHTML = (st.capabilities || []).map((c) => `<li><b>${esc(HOW[c.how] || c.how)}</b> – ${esc(c.task)}</li>`).join("");
    // colour presets (real LUTs) with the one that suits this video
    const pr = await fetch(`api/resolve/presets?job=${encodeURIComponent(id)}`).then((r) => r.json()).catch(() => ({ presets: [] }));
    const sel = $("#rsPreset");
    sel.innerHTML = `<option value="">— none (grade it yourself on the Color page) —</option>` +
      pr.presets.map((x) => `<option value="${esc(x.id)}" title="${esc(x.use)}">${esc(x.name)}${pr.suggestion?.id === x.id ? " ⭐ suggested" : ""}</option>`).join("");
    sel.value = pr.suggestion?.id || "";
    $("#rsPresetWhy").textContent = pr.suggestion ? `Suggested: ${pr.suggestion.name} – ${pr.suggestion.why}. A gentle look; skin tones keep their colour. Change or remove it in Resolve any time.` : "";
    $("#rsOpenSteps").innerHTML = "";
    $("#rsOpenProject").disabled = !p.ready;
    rsDlg.showModal();
  }

  // 🎬 OPEN PROJECT IN DAVINCI RESOLVE: every step with what was done and what is left for you
  $("#rsOpenProject").addEventListener("click", async (e) => {
    const btn = e.currentTarget, list = $("#rsOpenSteps");
    btn.disabled = true;
    list.innerHTML = "<li>⏳ Checking and preparing…</li>";
    try {
      const r = await fetch(`api/jobs/${encodeURIComponent(rsJob)}/resolve-open`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ preset: $("#rsPreset").value || null }),
      });
      const d = await r.json();
      if (!r.ok) throw new Error(d.error || r.status);
      const ICON = { done: "✅", manual: "✋", failed: "⚠", info: "ℹ" };
      list.innerHTML = d.steps.map((s) => `<li class="${esc(s.status)}">${ICON[s.status] || ""} ${esc(s.text)}</li>`).join("") +
        (d.confirmed ? "<li class='done'>✅ DaVinci Resolve confirmed that the project is open.</li>" : "");
    } catch (err) {
      list.innerHTML = `<li class="failed">⚠ ${esc(err.message)}</li>`;
    } finally {
      btn.disabled = false;
    }
  });

  // 📦 the package zip: packed on the server with progress and ✕ Cancel, then "⬇ Save the zip" (a normal browser
  // download – the browser's own download list can stop that too)
  let rsZipTask = "", rsZipJob = "", rsZipTimer = 0;
  function rsZipShow(icon, msg, pct, saveUrl) {
    $("#rsZipBox").classList.remove("hidden");
    $("#rsZipIcon").textContent = icon;
    $("#rsZipMsg").textContent = msg;
    $("#rsZipFill").style.width = Math.max(2, pct) + "%";
    $("#rsZipCancel").classList.toggle("hidden", !rsZipTask);
    const save = $("#rsZipSave");
    save.classList.toggle("hidden", !saveUrl);
    if (saveUrl) save.href = saveUrl;
    $("#rsZipHint").textContent = saveUrl ? "The browser saves it to your Downloads (you can stop it there too)." : "";
  }
  function rsZipCancel() {
    clearTimeout(rsZipTimer);
    if (rsZipTask) fetch(`api/resolve/zips/${rsZipTask}/cancel`, { method: "POST" }).catch(() => {});
    rsZipTask = "";
  }
  $("#rsZip").addEventListener("click", async () => {
    rsZipCancel();
    rsZipJob = rsJob;
    rsZipShow("📦", "Starting…", 1);
    const r = await fetch(`api/jobs/${encodeURIComponent(rsJob)}/resolve/zip`, { method: "POST" });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) return rsZipShow("⚠", d.error || `Server error ${r.status}`, 100);
    rsZipTask = d.id;
    rsZipPoll();
  });
  async function rsZipPoll() {
    clearTimeout(rsZipTimer);
    const id = rsZipTask;
    if (!id) return;
    const s = await fetch(`api/resolve/zips/${id}`).then((r) => r.json()).catch(() => null);
    if (id !== rsZipTask) return;   // cancelled meanwhile
    if (s && s.state === "done") {
      rsZipTask = "";
      return rsZipShow("✅", s.message, 100, `api/resolve/zips/${id}/file`);
    }
    if (s && (s.state === "error" || s.state === "cancelled")) {
      rsZipTask = "";
      return rsZipShow(s.state === "error" ? "⚠" : "✕", s.message, 100);
    }
    if (s) rsZipShow("📦", s.message, s.percent);
    rsZipTimer = setTimeout(rsZipPoll, 700);
  }
  $("#rsZipCancel").addEventListener("click", () => {
    rsZipCancel();
    rsZipShow("✕", "Cancelled – the half-made zip was deleted.", 100);
  });

  $("#rsSend").addEventListener("click", async () => {
    const r = await fetch(`api/jobs/${encodeURIComponent(rsJob)}/resolve/send`, { method: "POST" });
    const d = await r.json().catch(() => ({}));
    $("#rsSendMsg").innerHTML = r.ok
      ? `✅ Ready. In DaVinci Resolve: <b>Workspace › Scripts › Animated Video Studio - import</b> – or File › Import › Timeline… <code>${esc(d.timeline)}</code>`
      : "⚠ " + esc(d.error || `Server error ${r.status}`);
  });

  // 🔍 Check Resolve Studio – while it asks (up to a minute when Resolve hangs) the same button is "✕ Cancel check":
  // the request is dropped and the website ends its question to Resolve
  let rsProbeCtrl = null;
  const rsProbeLabel = $("#rsProbe").textContent;
  function rsProbeReset() {
    rsProbeCtrl = null;
    const b = $("#rsProbe");
    b.textContent = rsProbeLabel;
    b.classList.remove("danger");
  }
  $("#rsProbe").addEventListener("click", async () => {
    if (rsProbeCtrl) {   // ✕ Cancel check
      rsProbeCtrl.abort();
      return;
    }
    const ctrl = rsProbeCtrl = new AbortController();
    const b = $("#rsProbe");
    b.textContent = "✕ Cancel check";
    b.classList.add("danger");
    $("#rsProbeMsg").textContent = "Asking DaVinci Resolve… (it answers in a few seconds when it is open)";
    try {
      const r = await fetch("api/resolve/probe", { method: "POST", signal: ctrl.signal });
      const d = await r.json().catch(() => ({}));
      $("#rsProbeMsg").textContent = d.ok ? `✅ ${d.product} ${d.version} – ready` : `⚠ ${d.error || `Server error ${r.status}`}`;
    } catch {
      $("#rsProbeMsg").textContent = ctrl.signal.aborted ? "Check cancelled." : "⚠ The check could not be done.";
    } finally {
      if (rsProbeCtrl === ctrl) rsProbeReset();
    }
  });
  rsDlg.addEventListener("close", () => rsProbeCtrl?.abort());   // closing the window stops the check too

  function rsShow(icon, msg, pct) {
    $("#rsProgress").classList.remove("hidden");
    $("#rsIcon").textContent = icon;
    $("#rsMsg").textContent = msg;
    $("#rsFill").style.width = Math.max(2, pct) + "%";
  }

  async function rsStart(action) {
    if (rsTask) return;
    const body = { action, lut: $("#rsLut").value || null, drx: $("#rsDrx").value.trim() || null, preset: $("#rsPreset").value.trim() || null };
    const r = await fetch(`api/jobs/${encodeURIComponent(rsJob)}/resolve/studio`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) return rsShow("⚠", d.error || `Server error ${r.status}`, 100);
    rsTask = d.id;
    $("#rsCancel").classList.remove("hidden");
    rsShow("⏳", "Talking to DaVinci Resolve Studio…", 2);
    pollResolve();
  }
  $("#rsOpen").addEventListener("click", () => rsStart("open"));
  $("#rsRender").addEventListener("click", () => rsStart("render"));

  async function pollResolve() {
    clearTimeout(rsTimer);
    if (!rsTask) return;
    const s = await fetch(`api/resolve/tasks/${rsTask}`).then((r) => r.json()).catch(() => null);
    if (s && ["done", "error", "cancelled"].includes(s.state)) {
      rsShow(s.state === "done" ? "✅" : s.state === "error" ? "⚠" : "✕", s.message + (s.url ? " It is under ✨ Improve › Improved copies." : ""), 100);
      rsTask = "";
      $("#rsCancel").classList.add("hidden");
      return;
    }
    if (s) rsShow("⏳", s.message, s.percent);
    rsTimer = setTimeout(pollResolve, 1500);
  }
  // ✕ Cancel (open or render): the website stops waiting, DaVinci Resolve stops the render, the unfinished file is
  // deleted and the timeline the website had imported is removed again
  $("#rsCancel").addEventListener("click", async () => {
    const id = rsTask;
    if (!id) return;
    $("#rsCancel").disabled = true;
    rsShow("⏳", "Cancelling – undoing it in DaVinci Resolve…", 100);
    await fetch(`api/resolve/tasks/${id}/cancel`, { method: "POST" }).catch(() => {});
    rsTask = "";
    clearTimeout(rsTimer);
    // show Resolve's answer ("the render was stopped") when it comes (a few seconds)
    for (let k = 0; k < 20; k++) {
      await new Promise((r) => setTimeout(r, 1000));
      const s = await fetch(`api/resolve/tasks/${id}`).then((r) => r.json()).catch(() => null);
      if (s && !/^Cancelling/.test(s.message)) { rsShow("✕", s.message, 100); break; }
    }
    $("#rsCancel").disabled = false;
    $("#rsCancel").classList.add("hidden");
  });

  // ================================================================ status bar (required applications)
  const bar = $("#statusBar");
  const healthBox = $("#health");
  let health = null;
  let healthTimer = 0;

  function setBar(state, icon, text) {
    bar.className = `statusbar ${state}`;
    $("#sbIcon").textContent = icon;
    $("#sbText").textContent = text;
  }

  async function checkHealth(refresh) {
    clearTimeout(healthTimer);
    const btn = $("#sbRecheck");
    btn.disabled = true;
    if (!health) setBar("checking", "⏳", "Checking required applications…");
    else $("#sbText").textContent = "Re-checking…";
    try {
      const r = await fetch(`api/health${refresh ? "?refresh=1" : ""}`);
      if (!r.ok) throw new Error(`server error ${r.status}`);
      health = await r.json();
      renderHealth(health);
    } catch (ex) {
      setBar("bad", "⚠", `Could not check the applications: ${ex.message}. Is the website running?`);
      $("#sbChips").innerHTML = "";
    } finally {
      btn.disabled = false;
      healthTimer = setTimeout(() => checkHealth(false), 120000);
    }
  }

  function renderHealth(h) {
    const needed = h.items.filter((i) => !i.optional);
    const okCount = needed.filter((i) => i.ok).length;
    if (h.ready && h.missingOptional === 0) {
      setBar("ok", "✅", `Ready – all ${needed.length} required applications are installed`);
    } else if (h.ready) {
      setBar("warn", "✅", `Ready (${okCount}/${needed.length}) · ${h.missingOptional} optional missing`);
    } else {
      setBar("bad", "⛔", `${h.missingRequired} required application${h.missingRequired > 1 ? "s" : ""} missing – videos can't be made yet`);
    }

    // one compact line when all is fine: only problems get a chip (the full list is under "Details")
    $("#sbChips").innerHTML = h.items.filter((i) => i.key !== "google" && !i.ok).map((i) => {
      const cls = i.ok ? "ok" : i.optional ? "warn" : "bad";
      const mark = i.ok ? "✓" : i.optional ? "–" : "✗";
      return `<span class="sb-chip ${cls}" title="${esc(i.name)} (${esc(i.role)}): ${esc(i.detail)}">${mark} ${esc(i.name)}</span>`;
    }).join("");

    const installBtn = $("#sbInstall");
    const wantsInstall = !h.ready ||
      h.items.some((i) => i.key === "rhubarb" && !i.ok && !i.detail.startsWith("Turned off"));
    installBtn.classList.toggle("hidden", !(wantsInstall && h.canAutoInstall));
    // "Realistic people" needs MPFB + asset packs; this install needs no admin rights (works under IIS too)
    $("#sbInstallReal").classList.toggle("hidden", !h.canInstallRealistic);
    realisticMissing = !!h.realisticMissing;

    const rows = h.items.map((t) => {
      const color = t.ok ? "var(--ok)" : t.optional ? "#e0a100" : "var(--bad)";
      return `<div class="tool"><span class="dot" style="background:${color}"></span>
        <b>${esc(t.name)} <span class="muted">${esc(t.role)}</span></b>
        <span class="info"><span class="muted">${esc(t.detail)}</span>
          ${t.path ? `<span class="path">${esc(t.path)}</span>` : ""}
          ${!t.ok && t.help ? `<span class="help">${esc(t.help)}</span>` : ""}</span></div>`;
    });
    if (!h.ready && !h.canAutoInstall) rows.push(`<div class="hint">${esc(h.installHint)}</div>`);
    rows.push(`<div class="muted">Checked ${esc(new Date(h.checkedUtc).toLocaleTimeString())}</div>`);
    healthBox.innerHTML = rows.join("");
    if (!h.ready) showDetails(true);

    const warn = $("#toolWarning");
    const missingNames = h.items.filter((i) => !i.optional && !i.ok).map((i) => i.name);
    warn.textContent = missingNames.length
      ? `⚠ Not installed yet: ${missingNames.join(", ")}. See the status bar at the top.` : "";
    warn.classList.toggle("hidden", missingNames.length === 0);
  }

  function showDetails(open) {
    healthBox.classList.toggle("hidden", !open);
    $("#sbDetails").setAttribute("aria-expanded", String(open));
    $("#sbDetails").textContent = open ? "Hide details" : "Details";
  }

  // ================================================================ installer
  const installPanel = $("#installPanel");
  let installTimer = 0;
  let wasRunning = false;

  async function startInstall() {
    const btn = $("#sbInstall");
    btn.disabled = true;
    installPanel.classList.remove("hidden");
    $("#installTitle").textContent = "Installer";
    $("#installMsg").textContent = "Starting… Windows will ask for permission – click “Yes”.";
    try {
      const r = await fetch("api/install", { method: "POST", headers: { "X-Studio-Action": "install" } });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(data.error || `Server error ${r.status}`);
      $("#installMsg").textContent = data.message;
      pollInstall();
    } catch (ex) {
      $("#installMsg").textContent = ex.message;
      btn.disabled = false;
    }
  }

  let realisticMissing = false;

  async function startInstallRealistic() {
    const btn = $("#sbInstallReal");
    btn.disabled = true;
    installPanel.classList.remove("hidden");
    $("#installTitle").textContent = "Installer – realistic people";
    $("#installMsg").textContent = "Starting… (no permission prompt is needed)";
    try {
      const r = await fetch("api/install/realistic", { method: "POST", headers: { "X-Studio-Action": "install" } });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(data.error || `Server error ${r.status}`);
      $("#installMsg").textContent = data.message;
      pollInstall();
    } catch (ex) {
      $("#installMsg").textContent = ex.message;
      btn.disabled = false;
    }
  }

  // ---- installer download speed (status bar badge + progress bar in the installer panel)
  function fmtMb(bytes) {
    const mb = bytes / 1048576;
    return mb >= 100 ? mb.toFixed(0) : mb.toFixed(1);
  }
  function fmtSpeed(bps) {
    if (bps >= 1048576) return (bps / 1048576).toFixed(1) + " MB/s";
    return Math.round(bps / 1024) + " KB/s";
  }
  function fmtEta(sec) {
    if (!isFinite(sec) || sec <= 0) return "";
    if (sec < 60) return `about ${Math.ceil(sec)} s left`;
    if (sec < 3600) return `about ${Math.ceil(sec / 60)} min left`;
    return `about ${(sec / 3600).toFixed(1)} h left`;
  }
  function speedClass(bps) {
    return bps >= 1048576 ? "spd-fast" : bps >= 204800 ? "spd-ok" : "spd-slow";
  }
  function renderDownload(d) {
    const bar = $("#dlBar"), badge = $("#sbSpeed");
    if (!d || !d.name) {
      bar.classList.add("hidden");
      badge.classList.add("hidden");
      return;
    }
    const pct = d.total > 0 ? Math.min(100, (d.bytes / d.total) * 100) : null;
    const cls = d.done ? "spd-fast" : speedClass(d.speed);
    bar.classList.remove("hidden");
    $("#dlName").textContent = d.name;
    const sp = $("#dlSpeed");
    sp.className = "dl-speed " + cls;
    sp.textContent = d.done ? "✓ done" : fmtSpeed(d.speed) + (cls === "spd-slow" ? " · slow" : "");
    const track = $("#dlTrack"), fill = $("#dlFill");
    track.classList.toggle("unknown", pct === null && !d.done);
    fill.className = "dl-fill " + cls;
    fill.style.width = (d.done ? 100 : pct ?? 0) + "%";
    track.setAttribute("aria-valuenow", String(Math.round(d.done ? 100 : pct ?? 0)));
    $("#dlDone").textContent = d.total > 0
      ? `${fmtMb(d.bytes)} of ${fmtMb(d.total)} MB (${Math.round(d.done ? 100 : pct)}%)`
      : `${fmtMb(d.bytes)} MB`;
    $("#dlEta").textContent = !d.done && d.total > 0 && d.speed > 0 ? fmtEta((d.total - d.bytes) / d.speed) : "";

    // compact badge in the status bar (visible even when the installer panel is hidden)
    badge.className = "sb-speed " + cls;
    badge.replaceChildren();
    badge.append(document.createTextNode("⬇ " + (d.done ? "done" : fmtSpeed(d.speed))));
    if (pct !== null) {
      const mini = document.createElement("span");
      mini.className = "mini";
      const i = document.createElement("i");
      i.style.width = (d.done ? 100 : pct) + "%";
      mini.append(i);
      badge.append(mini, document.createTextNode(Math.round(d.done ? 100 : pct) + "%"));
    }
    badge.title = `Installer is downloading ${d.name}`;
  }

  async function pollInstall() {
    clearTimeout(installTimer);
    try {
      const r = await fetch("api/install");
      if (!r.ok) return; // not allowed from another PC
      const s = await r.json();
      if (s.running || wasRunning) installPanel.classList.remove("hidden");
      const log = $("#installLog");
      const atBottom = log.scrollTop + log.clientHeight >= log.scrollHeight - 20;
      log.textContent = (s.log || []).join("\n");
      if (atBottom) log.scrollTop = log.scrollHeight;
      renderDownload(s.running ? s.download : null);

      const cancelBtn = $("#installCancel");
      cancelBtn.classList.toggle("hidden", !s.running);
      cancelBtn.disabled = !!s.cancelling;
      cancelBtn.textContent = s.cancelling ? "⏳ Cancelling…" : "✕ Cancel install";
      if (s.running) {
        wasRunning = true;
        $("#installTitle").textContent = s.cancelling ? "⏳ Stopping the installer…" : "⏳ Installing required applications…";
        if (s.message) $("#installMsg").textContent = s.message;
        $("#sbInstall").disabled = true;
        // faster updates while something is downloading, so the speed is live
        installTimer = setTimeout(pollInstall, s.download && !s.download.done ? 1500 : 3000);
      } else if (wasRunning) {
        wasRunning = false;
        const cancelled = s.exitCode === 4 || /^Cancelled/.test(s.message || "");
        $("#installTitle").textContent = cancelled ? "✕ Install cancelled"
          : s.exitCode === 0 ? "✅ Installer finished" : "Installer finished – see the messages below";
        $("#installMsg").textContent = cancelled ? (s.message || "Cancelled.") : "";
        $("#sbInstall").disabled = false;
        $("#sbInstallReal").disabled = false;
        checkHealth(true);
      } else if (s.message && !s.started) {
        $("#installMsg").textContent = s.message;
      }
    } catch {
      installTimer = setTimeout(pollInstall, 5000);
    }
  }

  // ================================================================ cartoon types: sample picture / your sample video
  let styleSaved = "bangla2d", styleSamples = {};
  // 🗑 types of cartoon you removed from the list (kept by the website, "↺ Show all types" brings them back)
  let hiddenStyles = new Set();
  const shownStyles = () => { const v = options.styles.filter((s) => !hiddenStyles.has(s.id)); return v.length ? v : options.styles; };
  async function saveHiddenStyles() {
    try {
      const r = await fetch("api/style-hidden", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify([...hiddenStyles]) });
      if (!r.ok) alert("The change could not be saved – it lasts until the page is closed.");
    } catch { alert("The change could not be saved – it lasts until the page is closed."); }
  }

  async function loadStyleSamples() {
    try {
      const h = await fetch("api/style-hidden", { cache: "no-store" });
      if (h.ok) hiddenStyles = new Set(await h.json());
    } catch { /* offline: all types */ }
    try {
      const r = await fetch("api/style-samples", { cache: "no-store" });
      if (r.ok) styleSamples = await r.json();
    } catch { /* offline: built-in pictures */ }
    renderStyles();
  }

  function renderStyles() {
    const cur = $("#styles input:checked")?.value || styleSaved;
    $("#styles").innerHTML = shownStyles().map((s) => {
      const [title, desc] = s.label.split(" – ");
      const sm = styleSamples[s.id] || { video: null, picture: true };
      const has = !!(sm.video || sm.picture);
      const media = sm.video
        ? `<video src="${esc(sm.video)}" muted loop autoplay playsinline preload="metadata"></video>`
        : sm.picture ? `<img src="img/style-${esc(s.id)}.jpg" alt="" loading="lazy" />`
          : `<div class="nosample"><b>🎞</b>No sample</div>`;
      const undo = !sm.video && sm.picture && restoredUndo.has(s.id)
        ? `<button type="button" class="ghost small" data-sundo="${esc(s.id)}" title="Hide the built-in picture again (as before)">↺ Undo</button>` : "";
      // (no buttons on the cards any more: your sample videos are added and deleted in ONE list under the cards)
      const tools = has ? "" : `<button type="button" class="ghost small" data-srestore="${esc(s.id)}" title="Show the built-in picture again">↺ Built-in picture</button>`;
      const up = styleUploads.get(s.id);   // a sample video being uploaded / converted for this card
      const overlay = up ? `<div class="supload"><span data-supmsg="${esc(s.id)}">${esc(up.msg)}</span>
          <button type="button" class="ghost small danger" data-scancel="${esc(s.id)}" title="Stop this upload – the current sample stays">✕ Cancel</button></div>` : "";
      return `<label class="stylecard ${up ? "uploading" : ""}"><input type="radio" name="style" value="${esc(s.id)}" ${s.id === cur ? "checked" : ""} />
        <div class="media">${media}${overlay}</div><span>${esc(title)}<small>${esc(sm.drawnAs
          ? `🎞 Drawn like your sample video: by the 2D engine, in the “${sm.drawnAs}” look (not 3D people).` : (desc || ""))}</small></span>
        <div class="stools">${up ? "" : tools}${up || shownStyles().length < 2 ? "" : `<button type="button" class="ghost small danger" data-shide="${esc(s.id)}" title="Remove this type of cartoon from the list (↺ Show all types brings it back)">🗑 Delete</button>`}</div></label>`;
    }).join("");
    if (!$("#styles input:checked") && $("#styles input")) $("#styles input").checked = true;
    renderSampleBar();
    document.dispatchEvent(new CustomEvent("styles:changed"));      // (the 📚 Stories page lists the same types)
  }

  // 🎞 your sample videos: one list - "＋ Add a sample video" puts one on the type you choose, each has its 🗑 Delete,
  // and the count goes up and down with them
  function renderSampleBar() {
    const bar = $("#styleSampleBar");
    if (!bar) return;
    const name = (s) => s.label.split(" – ")[0];
    const mine = shownStyles().filter((s) => styleSamples[s.id]?.video);
    const keep = $("#sampleStyleSel")?.value || $("#styles input:checked")?.value || "";
    const free = shownStyles().filter((s) => !styleSamples[s.id]?.video && !styleUploads.has(s.id));
    const gone = options.styles.length - shownStyles().length;
    bar.innerHTML = `
      <div class="row wrap"><b>🎞 Your sample videos (${mine.length})</b>
        ${mine.map((s) => `<span class="samplerow">${esc(name(s))}
          <button type="button" class="x" data-sdel="${esc(s.id)}" title="Delete this sample video (the type shows its built-in picture again)">🗑</button></span>`).join("")
          || `<span class="muted small-text">none yet – a sample video plays on a type's card instead of its picture</span>`}</div>
      <div class="muted small-text">🎞 Every video you make with a type that has a sample video is drawn towards that sample: its brightness, contrast, strength of colour, warm / cool tone and the thickness of the drawn lines are measured and followed (no AI). The shapes of the people and places come from the type you choose.</div>
      <div class="row wrap">
        <button type="button" class="ghost small" data-sadd="1" ${free.length || mine.length ? "" : "disabled"}>＋ Add ${mine.length ? "one more" : "a"} sample video</button>
        <label class="row">for the type <select id="sampleStyleSel" aria-label="The type of cartoon this sample video shows">
          ${shownStyles().map((s) => `<option value="${esc(s.id)}" ${s.id === keep ? "selected" : ""}>${esc(name(s))}${styleSamples[s.id]?.video ? " (replaces its sample)" : ""}</option>`).join("")}</select></label>
        ${gone ? `<button type="button" class="ghost small" data-sshowall="1" title="Bring back the types of cartoon you deleted">↺ Show all types (${gone} deleted)</button>` : ""}
      </div>`;
  }
  document.addEventListener("click", async (e) => {
    const b = e.target.closest("#styleSampleBar button");
    if (!b) return;
    if (b.dataset.sshowall) {
      hiddenStyles = new Set();
      renderStyles();
      return void saveHiddenStyles();
    }
    if (b.dataset.sadd) {
      const style = $("#sampleStyleSel").value;
      if (styleUploads.has(style)) return;
      uploadStyle = style;
      $("#styleSampleFile").click();
      return;
    }
    if (b.dataset.sdel) {
      const id = b.dataset.sdel;
      if (!confirm("Delete this sample video? The type shows its built-in picture again.")) return;
      const v = $(`#styles input[value="${CSS.escape(id)}"]`)?.closest(".stylecard")?.querySelector("video");
      if (v) { v.pause(); v.removeAttribute("src"); v.load(); }
      let r = await fetch(`api/style-samples/${id}`, { method: "DELETE" });
      let d = await r.json().catch(() => ({}));
      if (!r.ok) return alert(d.error || `Server error ${r.status}`);
      r = await fetch(`api/style-samples/${id}/restore`, { method: "POST" });      // back to the built-in picture
      if (r.ok) d = await r.json().catch(() => d);
      styleSamples = d;
      renderStyles();
    }
  });

  // sample video uploads in progress: style -> { xhr, msg }
  const styleUploads = new Map();
  // "↺ Built-in picture" is instant (nothing to cancel) – the card offers "↺ Undo" for 15 s afterwards
  const restoredUndo = new Map();   // style -> timer
  function forgetUndo(style) {
    clearTimeout(restoredUndo.get(style));
    restoredUndo.delete(style);
  }
  function setUploadMsg(style, msg) {
    const up = styleUploads.get(style);
    if (!up) return;
    up.msg = msg;
    const el = $(`#styles [data-supmsg="${CSS.escape(style)}"]`);
    if (el) el.textContent = msg;
  }

  let uploadStyle = "";
  $("#styles").addEventListener("click", async (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.shide) {
      e.preventDefault();
      hiddenStyles.add(b.dataset.shide);
      renderStyles();
      return void saveHiddenStyles();
    }
    e.preventDefault();
    if (b.dataset.scancel) {   // ✕ Cancel: stops the upload (or the conversion on the server); the old sample stays
      const up = styleUploads.get(b.dataset.scancel);
      if (up) { up.cancelled = true; up.xhr.abort(); }
      return;
    }
    if (b.dataset.sup) {
      if (styleUploads.has(b.dataset.sup)) return;   // one upload per card at a time
      uploadStyle = b.dataset.sup;
      $("#styleSampleFile").click();
      return;
    }
    if (b.dataset.sundo) {   // ↺ Undo the restore: the built-in picture is hidden again (the card had no video)
      const sid = b.dataset.sundo;
      forgetUndo(sid);
      const r = await fetch(`api/style-samples/${sid}`, { method: "DELETE" });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) return alert(d.error || `Server error ${r.status}`);
      styleSamples = d;
      return renderStyles();
    }
    const id = b.dataset.sdel || b.dataset.srestore;
    if (b.dataset.sdel && !confirm("Delete this sample completely? The card stays empty until you add a new sample video.")) return;
    forgetUndo(id);
    if (b.dataset.srestore) restoredUndo.set(id, setTimeout(() => { restoredUndo.delete(id); renderStyles(); }, 15000));
    if (b.dataset.sdel) {   // stop the playing video first so nothing of it stays on the page
      const v = b.closest(".stylecard")?.querySelector("video");
      if (v) { v.pause(); v.removeAttribute("src"); v.load(); }
    }
    const r = await fetch(b.dataset.sdel ? `api/style-samples/${id}` : `api/style-samples/${id}/restore`,
      { method: b.dataset.sdel ? "DELETE" : "POST" });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) return alert(d.error || `Server error ${r.status}`);
    styleSamples = d;
    renderStyles();
  });

  $("#styleSampleFile").addEventListener("change", async (e) => {
    const file = e.target.files[0];
    e.target.value = "";
    if (!file || !uploadStyle) return;
    const style = uploadStyle;
    const mb = (file.size / 1048576).toFixed(0);
    const xhr = new XMLHttpRequest();   // XHR: upload progress + abort
    const up = { xhr, msg: `⬆ Uploading 0 % of ${mb} MB…`, cancelled: false };
    styleUploads.set(style, up);
    renderStyles();
    try {
      const d = await new Promise((resolve, reject) => {
        xhr.open("POST", `api/style-samples/${encodeURIComponent(style)}`);
        xhr.upload.onprogress = (ev) => {
          if (!ev.lengthComputable) return;
          const pct = Math.round(ev.loaded / ev.total * 100);
          setUploadMsg(style, pct < 100 ? `⬆ Uploading ${pct} % of ${mb} MB…` : "⚙ Making the sample (up to 20 s)…");
        };
        xhr.onload = () => {
          let res = {};
          try { res = JSON.parse(xhr.responseText); } catch { /* not json */ }
          xhr.status === 200 ? resolve(res) : reject(new Error(res.error || `Server error ${xhr.status}`));
        };
        xhr.onerror = () => reject(new Error("The upload failed."));
        xhr.onabort = () => reject(new Error("cancelled"));
        const fd = new FormData();
        fd.append("video", file, file.name);
        xhr.send(fd);
      });
      styleSamples = d;
    } catch (ex) {
      if (!up.cancelled) alert(ex.message);
    } finally {
      styleUploads.delete(style);
      renderStyles();
    }
  });

  // ================================================================ start
  async function loadOptions() {
    const r = await fetch("api/options");
    if (!r.ok) throw new Error(`Could not load the form options (server error ${r.status}).`);
    options = await r.json();
    maxChars = options.maxScriptCharacters || 6000;
    fill($("#language"), options.languages, false);
    fill($("#narratorVoice"), engineVoices(), false);
    // "avs-style3": the 2D story-cartoon style became the default, so older saved choices start fresh once
    let savedStyle = "bangla2d";
    try { savedStyle = localStorage.getItem("avs-style3") || "bangla2d"; } catch { /* private mode */ }
    styleSaved = savedStyle;
    await loadStyleSamples();
    $("#styles").addEventListener("change", (e) => {
      try { localStorage.setItem("avs-style3", e.target.value); } catch { /* ignore */ }
    });
    // voice engines that need a key are switched on as soon as the key is saved under ⚙ Settings (settings.js)
    // (every list of voice engines on every page: "Make a video", 📚 Stories - a copy of it - and "Text video")
    function keyOptions(google, azure, hf) {
      const set = (o, on, missing = " – add the key under ⚙ Settings", there = "") => {
        o.dataset.label ??= o.textContent;
        o.disabled = !on;
        o.textContent = o.dataset.label + (on ? there : missing);
      };
      const g = $("#ttsEngine").querySelector('option[value="google"]');
      if (g) set(g, google);
      for (const a of document.querySelectorAll('option[value="azure"]')) set(a, azure);
      // 🤗 the Hugging Face token (⚙ Settings) switches on the Indic Parler voices
      for (const h of document.querySelectorAll('option[value="indicparler"]'))
        set(h, hf, " – add the free Hugging Face token under ⚙ Settings", " ✓ token saved");
      document.dispatchEvent(new CustomEvent("engines:changed"));
    }
    // (a website copy published before this switch existed does not say: the choice stays open, the video itself asks for the token)
    keyOptions(options.googleEnabled, options.azureEnabled, options.huggingFaceEnabled ?? true);
    document.addEventListener("keys:changed", (e) => keyOptions(e.detail.google, e.detail.azure, e.detail.huggingFace));
    // 🛡 what each voice may be used for, under the choice
    const VOICE_LICENCE = {
      studio: "✅ Your own, no AI: speech built on this PC by open-source software from pronunciation rules – no recorded voice, nothing anyone can claim. Sounds synthetic. Or record your own voice per line (⏺).",
      edge: "⚠ Natural, but made by Microsoft's AI voices, and Microsoft does not clearly allow them in monetised videos (it points to its Azure service). For monetised videos use Azure, the Studio voice or your own recordings (⏺).",
      myvoice: "✅ Your own, no AI: the studio voice speaks at the pitch, speed and tone colour measured from your real voice samples (🎙 My voices tab) – each character gets the nearest sample, moved to a man, woman, child or old voice. Lines you record (⏺) stay your real voice.",
      azure: "✅ The same natural Microsoft voices through Microsoft's own Azure service (free key: 500 000 characters a month, reported as allowed for commercial use). ⚠ Made by Microsoft's AI.",
      google: "✅ Commercial use is allowed under Google Cloud's terms (your own API key; paid after the free monthly amount).",
      indicparler: "✅ 🤗 Hugging Face voices: AI4Bharat's open Indic Parler model (Apache 2.0 – the speech may be used in monetised videos), downloaded once with your free Hugging Face token and then spoken on this PC. Its own Bengali and Hindi voices – man, woman, old man, old woman, boy and girl each sound different. Slow on this PC: about 6 seconds of waiting for each second of speech. ⚠ AI-made voice.",
      edgechat: "⚠ Ava, Emma and Brian: Microsoft's conversational AI voices – the same free service and terms as the Edge voices, not clearly allowed in monetised videos. They may speak Hindi / Bengali with a slight accent.",
    };
    const showLicence = () => { $("#voiceLicence").textContent = VOICE_LICENCE[$("#ttsEngine").value] || ""; };
    $("#ttsEngine").addEventListener("change", showLicence);
    $("#ttsEngine").addEventListener("change", refreshVoiceLists);
    $("#language").addEventListener("change", refreshVoiceLists);
    showLicence();
    fillEditorLists();
    fillMusicAssets();
  }

  // songs from the asset library (⬆ Import → Music)
  function fillMusicAssets() {
    const sel = $("#musicAsset");
    const keep = sel.value;
    const songs = (options.imports || []).filter((a) => a.type === "music");
    sel.innerHTML = `<option value="">— none —</option>` +
      songs.map((a) => `<option value="${esc(a.id)}">${esc(a.name)} (v${a.version})</option>`).join("");
    sel.value = songs.some((a) => a.id === keep) ? keep : "";
    sel.closest("label").classList.toggle("hidden", songs.length === 0);
  }

  // 📝 Video → script → "Make my own animation from this": the scenes go onto the scene cards (↶ Undo brings the
  // story that was there back). The speakers that are not library characters get the kind of body chosen there.
  document.addEventListener("script:load", (e) => {
    const d = e.detail || {};
    if (!d.script) return;
    historyNow();
    if (d.title) form.title.value = String(d.title).slice(0, 120);
    if (d.language && [...form.language.options].some((o) => o.value === d.language)) form.language.value = d.language;
    looks = {};
    syncLooks();
    setMode("board");
    scenes = fromScript(d.script);
    scenes.forEach((sc) => { sc.autoCast = true; sc.autoProps = true; });       // ✨ Auto fills in places, people and objects
    if (!scenes.length) scenes.push(emptyScene());
    standIns = { ...standIns, ...(d.standIns || {}) };
    syncStandIns();
    renderBoard();
    changed(true);
    historyNow();
    document.querySelector('.tab[data-tab="studio"]')?.click();
    document.getElementById("stepStory")?.scrollIntoView({ behavior: "smooth", block: "start" });
  });

  // 📚 Asset library → "🎨 Edit look & voice": open that character in the editor on the Characters page
  document.addEventListener("character:edit", async (e) => {
    await loadCharacters();
    const c = characters.find((x) => x.id === e.detail?.id);
    if (c) openEditor(c);
  });

  // something was imported / renamed / taken out in the asset library: the scene cards, the character list and the
  // music list show it now
  document.addEventListener("library:changed", async () => {
    try {
      await loadCharacters();
      const r = await fetch("api/options");
      if (!r.ok) return;
      options.imports = (await r.json()).imports || [];
      fillMusicAssets();
      if (typeof renderBoard === "function" && scenes.length) renderBoard();
    } catch { /* the lists are refreshed on the next page load */ }
  });

  $("#musicFile").addEventListener("change", (e) => {
    const f = e.target.files[0], p = $("#musicPlayer");
    p.classList.toggle("hidden", !f);
    $("#musicRemove").classList.toggle("hidden", !f);
    if (f) p.src = URL.createObjectURL(f);
  });
  // "✕ Remove": a chosen song / background picture is taken out again
  $("#musicRemove").addEventListener("click", (e) => {
    e.preventDefault();
    const p = $("#musicPlayer");
    $("#musicFile").value = "";
    p.pause();
    p.removeAttribute("src");
    p.classList.add("hidden");
    e.currentTarget.classList.add("hidden");
    changed();
  });
  $("#bgImageFile").addEventListener("change", (e) => $("#bgImageRemove").classList.toggle("hidden", !e.target.files.length));
  $("#bgImageRemove").addEventListener("click", (e) => {
    e.preventDefault();
    $("#bgImageFile").value = "";
    e.currentTarget.classList.add("hidden");
    changed();
  });
  form.musicVolume.addEventListener("input", (e) => { $("#volVal").textContent = e.target.value + "%"; });
  form.addEventListener("submit", submit);
  form.addEventListener("change", (e) => { if (!e.target.closest("#board")) changed(); });
  $("#sbRecheck").addEventListener("click", () => checkHealth(true));
  $("#sbDetails").addEventListener("click", () => showDetails(healthBox.classList.contains("hidden")));
  $("#sbInstall").addEventListener("click", startInstall);
  $("#sbInstallReal").addEventListener("click", startInstallRealistic);
  // choosing "Realistic people" before MPFB is installed: say so right away (and offer the install button)
  $("#styles").addEventListener("change", (e) => {
    if (e.target.value !== "realistic" || !realisticMissing) return;
    const warn = $("#toolWarning");
    warn.textContent = "⚠ Realistic people need MPFB and the free human asset packs (about 450 MB, one time). " +
      "Click “🧍 Install realistic people” in the status bar at the top.";
    warn.classList.remove("hidden");
  });
  // 🌟 Perfect realistic: realistic people + Cinema quality + the film finish, in one click (any of them can still be
  // changed by hand afterwards; the bar turns green while all three are on)
  const perfectOn = () => currentStyle() === "realistic" && form.quality.value === "cinema"
    && !!form.querySelector('input[type=checkbox][name="polish"]')?.checked;
  function perfectSync() {
    const on = perfectOn();
    $("#perfectBar").classList.toggle("on", on);
    $("#perfectBtn").textContent = on ? "✕ Turn off perfect & realistic" : "🌟 Make it perfect & realistic";
    $("#perfectBtn").className = on ? "ghost danger" : "primary inline";
    $("#perfectBtn").title = on ? "Go back to the style and quality you had before (faster videos)" : "";
    $("#perfectState").innerHTML = on ? "✅ <b>On</b> – every story you write, speak or copy is made this way. Press <b>✕ Turn off</b> to go back." : "";
  }
  function pickStyle(id) {
    const r = $(`#styles input[value="${CSS.escape(id)}"]`) || $("#styles input");
    if (r && !r.checked) {
      r.checked = true;
      r.dispatchEvent(new Event("change", { bubbles: true }));   // remembers the choice (and warns if MPFB is missing)
    }
  }
  $("#perfectBtn").addEventListener("click", () => {
    if (perfectOn()) {
      // ✕ Turn off: back to what was chosen before it was switched on (or the normal defaults)
      let prev = null;
      try { prev = JSON.parse(localStorage.getItem("avs-perfect-prev") || "null"); } catch { /* ignore */ }
      const style = prev?.style && prev.style !== "realistic" ? prev.style : "bangla2d";
      const quality = prev?.quality && prev.quality !== "cinema" ? prev.quality : "fullhd";
      pickStyle(style);
      form.quality.value = quality;
      try { localStorage.setItem("avs-quality", quality); localStorage.removeItem("avs-perfect-prev"); } catch { /* ignore */ }
    } else {
      try { localStorage.setItem("avs-perfect-prev", JSON.stringify({ style: currentStyle(), quality: form.quality.value })); } catch { /* ignore */ }
      pickStyle("realistic");
      form.quality.value = "cinema";
      const polish = form.querySelector('input[type=checkbox][name="polish"]');
      if (polish) polish.checked = true;
      try { localStorage.setItem("avs-quality", "cinema"); } catch { /* ignore */ }
    }
    changed();
    perfectSync();
  });
  form.addEventListener("change", perfectSync);
  $("#styles").addEventListener("change", perfectSync);
  // the quality is remembered like the style, so "perfect & realistic" stays on for every next story
  try {
    const q = localStorage.getItem("avs-quality");
    if (q && form.quality.querySelector(`option[value="${CSS.escape(q)}"]`)) form.quality.value = q;
  } catch { /* private mode */ }
  form.quality.addEventListener("change", () => { try { localStorage.setItem("avs-quality", form.quality.value); } catch { /* ignore */ } });
  setTimeout(perfectSync, 1500);   // after the saved style is shown

  $("#installClose").addEventListener("click", () => installPanel.classList.add("hidden"));
  $("#installCancel").addEventListener("click", async () => {
    if (!confirm("Cancel the installer? What is already installed stays installed; a setup program that is running right now finishes first.")) return;
    const b = $("#installCancel");
    b.disabled = true;
    b.textContent = "⏳ Cancelling…";
    try {
      const r = await fetch("api/install/cancel", { method: "POST", headers: { "X-Studio-Action": "install" } });
      const d = await r.json().catch(() => ({}));
      $("#installMsg").textContent = d.message || d.error || "";
    } catch { /* the next status check shows it */ }
    pollInstall();
  });

  // ================================================================ 🎞 Reference frames (a guide only)
  // A video that is not the user's own, cut into its shots (Services/ReferenceFrames.cs). A frame given to a scene
  // card is that scene's 📐 reference: the studio draws its own scene in the frame's light and layout. Nothing of the
  // video itself is ever put into a video.
  (() => {
    const rf = { id: "", view: null, timer: null };
    const msg = (t) => { $("#rfMsg").textContent = t || ""; };
    const mmss = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
    const track = (pct) => {
      $("#rfTrack").classList.toggle("hidden", pct === null);
      if (pct !== null) $("#rfFill").style.width = Math.max(2, pct) + "%";
    };
    const remember = (id) => { try { id ? localStorage.setItem("avs-refvideo", id) : localStorage.removeItem("avs-refvideo"); } catch { /* ignore */ } };

    async function loadList() {
      try {
        const list = await (await fetch("api/refvideo")).json();
        $("#rfPick").innerHTML = list.length
          ? `<option value="">— choose —</option>` + list.map((v) => `<option value="${esc(v.id)}" ${v.id === rf.id ? "selected" : ""}>${esc(v.name)} (${mmss(v.duration)}${v.shots ? ", " + v.shots + " shots" : ""})</option>`).join("")
          : `<option value="">— none yet —</option>`;
        return list;
      } catch { return []; }
    }

    function show(view) {
      rf.view = view;
      rf.id = view.id;
      remember(view.id);
      $("#rfDelete").classList.remove("hidden");
      if (view.status === "detecting") {
        $("#rfResult").classList.add("hidden");
        track(view.progress);
        msg(`Looking for the cuts… ${view.progress} %`);
        clearTimeout(rf.timer);
        rf.timer = setTimeout(() => open(view.id), 1500);
        return;
      }
      track(null);
      if (view.status !== "ready") {
        $("#rfResult").classList.add("hidden");
        msg("The video could not be read" + (view.error ? ": " + view.error : "."));
        return;
      }
      msg("");
      const shots = view.shots || [];
      $("#rfResult").classList.remove("hidden");
      $("#rfTitle").textContent = `${view.name} – ${shots.length} shot${shots.length === 1 ? "" : "s"}`;
      $("#rfInfo").textContent = `${mmss(view.duration)} long, a new shot about every ${(view.duration / Math.max(1, shots.length)).toFixed(1)} s. ` +
        "Wrong cut? Join a shot with the one before it, or split a shot where the picture really changes.";
      const sceneOpts = () => scenes.map((_, i) => `<option value="${i}">Scene ${i + 1}</option>`).join("");
      $("#rfShots").innerHTML = shots.map((s, n) => `<div class="rfshot" data-n="${n}">
          <a href="api/refvideo/${esc(view.id)}/frame?t=${s.at}&w=1280" target="_blank" rel="noopener" title="Open this frame large"><img src="api/refvideo/${esc(view.id)}/frame?t=${s.at}" alt="Shot ${n + 1}" loading="lazy" /></a>
          <div class="rfmeta"><b>Shot ${n + 1}</b> <span class="muted">${mmss(s.start)} – ${mmss(s.end)} · ${(s.end - s.start).toFixed(1)} s</span></div>
          <div class="row wrap">
            <select data-rf="use" data-n="${n}" title="Give this frame to a scene card: that scene is then drawn by the studio in this frame's time of day, light, colours and layout. The frame is never shown in your video.">
              <option value="">📐 Use as reference for…</option>${sceneOpts()}<option value="new">➕ a new scene card (as long as this shot)</option></select>
            <button type="button" class="ghost small" data-rf="split" data-n="${n}" title="The picture changes inside this shot: add a cut">✂ Split</button>
            ${n > 0 ? `<button type="button" class="ghost small" data-rf="join" data-n="${n}" title="This is not a new shot: join it with the one before">⇤ Join</button>` : ""}
          </div></div>`).join("");
    }

    async function open(id) {
      if (!id) return;
      try {
        const r = await fetch("api/refvideo/" + encodeURIComponent(id));
        if (!r.ok) { remember(""); rf.id = ""; msg("That video is not on the website any more."); $("#rfResult").classList.add("hidden"); $("#rfDelete").classList.add("hidden"); return; }
        show(await r.json());
      } catch { msg("The website could not be reached."); }
    }

    async function saveCuts(cuts) {
      const r = await fetch(`api/refvideo/${encodeURIComponent(rf.id)}/cuts`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(cuts) });
      if (r.ok) show(await r.json()); else msg("The cuts could not be saved.");
    }

    // 📐 the frame of a shot becomes a reference picture; returns its id
    async function frameId(shot) {
      const r = await fetch(`api/refvideo/${encodeURIComponent(rf.id)}/use?t=${shot.at}`, { method: "POST" });
      const j = await r.json().catch(() => ({}));
      if (!r.ok || !j.id) throw new Error(j.error || "That frame could not be used.");
      return j.id;
    }

    function ensureBoard() {
      if (mode === "text") { scenes = fromScript(scriptBox.value); if (!scenes.length) scenes.push(emptyScene()); }
    }
    function boardChanged() {
      if (mode === "text") scriptBox.value = toScript(scenes);
      renderBoard();
      changed(true);
    }
    const sceneForShot = (shot, ref) => ({ ...emptyScene(), cast: [], dur: Math.max(2, Math.min(120, Math.round(shot.end - shot.start))), ref,
      lines: [{ speaker: "Narrator", action: "", text: "" }] });

    $("#rfShots").addEventListener("change", async (e) => {
      const t = e.target;
      if (t.dataset.rf !== "use" || !t.value || !rf.view) return;
      const shot = rf.view.shots[+t.dataset.n], where = t.value;
      t.value = "";
      try {
        const ref = await frameId(shot);
        ensureBoard();
        if (where === "new") { scenes.push(sceneForShot(shot, ref)); msg(`➕ Scene ${scenes.length} was added with shot ${+t.dataset.n + 1} as its reference – write its lines in “Make a video”.`); }
        else if (scenes[+where]) { scenes[+where].ref = ref; msg(`📐 Scene ${+where + 1} now follows shot ${+t.dataset.n + 1} (time of day, light, colours, layout).`); }
        boardChanged();
        show(rf.view);
      } catch (ex) { msg(ex.message); }
    });

    $("#rfShots").addEventListener("click", (e) => {
      const t = e.target.closest("[data-rf]");
      if (!t || !rf.view || t.tagName === "SELECT") return;
      const shots = rf.view.shots, n = +t.dataset.n, cuts = shots.slice(1).map((s) => s.start);
      if (t.dataset.rf === "join") return void saveCuts(cuts.filter((c) => c !== shots[n].start));
      if (t.dataset.rf === "split") {
        const s = shots[n];
        const said = prompt(`Where does the new shot start?\nType a time between ${mmss(s.start)} and ${mmss(s.end)} – as minutes:seconds (1:23) or seconds (83.5).`, mmss((s.start + s.end) / 2));
        if (!said) return;
        const m = said.trim().match(/^(?:(\d+):)?(\d+(?:[.,]\d+)?)$/);
        const at = m ? (+(m[1] || 0)) * 60 + parseFloat(m[2].replace(",", ".")) : NaN;
        if (!(at > s.start + 1 && at < s.end - 1)) { alert("That time is not inside this shot (a shot is at least 1 second long)."); return; }
        saveCuts([...cuts, at]);
      }
    });

    $("#rfAll").addEventListener("click", async () => {
      if (!rf.view?.shots?.length) return;
      const shots = rf.view.shots.slice(0, 60);
      if (!confirm(`Add ${shots.length} new scene card${shots.length === 1 ? "" : "s"} – one for each shot${rf.view.shots.length > 60 ? " (the first 60; do the rest afterwards)" : ""}?\n` +
        "Each card is as long as its shot and takes the shot's frame as its reference. The lines, people and places are yours to write.")) return;
      const btn = $("#rfAll");
      btn.disabled = true;
      try {
        ensureBoard();
        for (let i = 0; i < shots.length; i++) {
          msg(`Adding scene cards… ${i + 1} of ${shots.length}`);
          scenes.push(sceneForShot(shots[i], await frameId(shots[i])));
        }
        boardChanged();
        msg(`➕ ${shots.length} scene card(s) were added – open “Make a video” and write their lines.`);
        show(rf.view);
      } catch (ex) { boardChanged(); msg(ex.message); }
      finally { btn.disabled = false; }
    });

    $("#rfGo").addEventListener("click", async () => {
      const f = $("#rfFile").files[0];
      if (!f) { if ($("#rfPick").value) return open($("#rfPick").value); msg("Choose a video file first."); return; }
      if (f.size > 2 * 1024 * 1024 * 1024) { msg("The video is too big (2 GB at most)."); return; }
      $("#rfResult").classList.add("hidden");
      msg(`Uploading ${f.name} (${(f.size / 1048576).toFixed(0)} MB)…`);
      track(1);
      const fd = new FormData();
      fd.append("video", f, f.name);
      const xhr = new XMLHttpRequest();
      xhr.open("POST", "api/refvideo");
      xhr.upload.onprogress = (e) => { if (e.lengthComputable) { track(e.loaded / e.total * 100); msg(`Uploading… ${Math.round(e.loaded / e.total * 100)} %`); } };
      xhr.onerror = () => { track(null); msg("The upload did not get through."); };
      xhr.onload = () => {
        let j = {};
        try { j = JSON.parse(xhr.responseText); } catch { /* not JSON */ }
        if (xhr.status !== 200 || !j.id) { track(null); msg(j.error || "The video could not be uploaded."); return; }
        $("#rfFile").value = "";
        show(j);
        loadList();
      };
      xhr.send(fd);
    });

    $("#rfPick").addEventListener("change", (e) => { if (e.target.value) open(e.target.value); });
    $("#rfDelete").addEventListener("click", async () => {
      if (!rf.id || !confirm("Remove this reference video and its frames from the website?\nScene cards that already use one of its frames keep that reference.")) return;
      clearTimeout(rf.timer);
      const r = await fetch("api/refvideo/" + encodeURIComponent(rf.id), { method: "DELETE" });
      if (!r.ok) { msg((await r.json().catch(() => ({}))).error || "The video could not be removed."); return; }
      rf.id = ""; rf.view = null; remember("");
      $("#rfResult").classList.add("hidden");
      $("#rfDelete").classList.add("hidden");
      track(null);
      msg("The reference video was removed.");
      loadList();
    });

    // (opening the tab again, or the page after a refresh: the video you were looking at comes back)
    document.addEventListener("refframes:open", async () => {
      let last = rf.id;
      try { last = last || localStorage.getItem("avs-refvideo") || ""; } catch { /* ignore */ }
      rf.id = last;
      const list = await loadList();
      if (last && list.some((v) => v.id === last)) open(last);
      else if (rf.view) show(rf.view);
    });
  })();

  checkHealth(false);
  pollInstall(); // the installer may already be running (started automatically at website start)
  loadOptions()
    .then(loadCharacters)
    .then(loadSamples)
    // 💾 what you were working on comes back; the ready example only when there is nothing of yours
    .then(() => { if (!restoreDraft()) loadSample(hiddenSamples.includes("bholu") ? (customStories[0]?.id || "blank") : "bholu"); })
    .then(() => { draftReady = true; })
    .catch((ex) => {
      const err = $("#formError");
      err.textContent = ex.message;
      err.classList.remove("hidden");
    });
  refreshJobs();
})();


// 🏷 the saved channel name / logo (Services/ChannelBrand.cs): shown beside the form fields
(async function channelBrand() {
  try {
    const r = await fetch("api/channel");
    if (!r.ok) return;
    const c = await r.json();
    const name = document.getElementById("channelName");
    if (name && !name.value && c.name) name.value = c.name;
    const st = document.getElementById("channelLogoState");
    if (st) st.textContent = c.hasLogo ? "✓ your saved logo is used (choose a file to replace it)" : "no logo saved yet";
  } catch (e) { /* the form works without it */ }
})();
