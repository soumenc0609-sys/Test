// ▶ Listen: hear a choice before a video is made with it -
//   • the studio's background music in the chosen mood (next to "Music made by the studio")
//   • the narrator's voice with the chosen voice engine and language (next to "Narrator voice")
// The sample is made by the server the first time (a few seconds) and kept; clicking again stops it.
(() => {
  const $ = (s) => document.querySelector(s);
  const player = new Audio();
  let playing = null;                       // the button whose sample is playing

  function reset(btn) {
    if (!btn) return;
    btn.textContent = btn.dataset.label;
    btn.classList.remove("live");
    btn.disabled = false;
  }
  player.addEventListener("ended", () => { reset(playing); playing = null; });
  player.addEventListener("error", () => { if (playing) { reset(playing); playing = null; } });

  async function listen(btn, url, msg) {
    if (playing === btn) {                  // a second click stops it
      player.pause();
      reset(btn);
      playing = null;
      return;
    }
    if (playing) { player.pause(); reset(playing); playing = null; }
    btn.dataset.label = btn.dataset.label || btn.textContent;
    btn.textContent = btn.classList.contains("x") ? "⏳" : "⏳ Making the sample…";
    btn.disabled = true;
    if (msg) msg.textContent = "";
    try {
      const r = await fetch(url, { cache: "no-store" });
      if (!r.ok) {
        const j = await r.json().catch(() => ({}));
        throw new Error(j.error || `Server error ${r.status}`);
      }
      const blob = await r.blob();
      if (player.src.startsWith("blob:")) URL.revokeObjectURL(player.src);
      player.src = URL.createObjectURL(blob);
      await player.play();
      playing = btn;
      btn.textContent = btn.classList.contains("x") ? "⏹" : "⏹ Stop";
      btn.classList.add("live");
      btn.disabled = false;
    } catch (e) {
      reset(btn);
      if (msg) msg.textContent = "⚠ " + e.message; else alert("The voice could not be played: " + e.message);
    }
  }

  const form = $("#form");
  $("#scorePlay")?.addEventListener("click", (e) => {
    const mood = $("#scoreMood").value;
    const msg = $("#scorePlayMsg");
    if (mood === "off") { msg.textContent = "“None” has no music to play."; return; }
    if (mood === "auto") msg.textContent = "Auto picks the music scene by scene – this is the playful tune it uses most. Choose a mood to hear that one.";
    listen(e.currentTarget, `api/score/preview?mood=${encodeURIComponent(mood)}`, mood === "auto" ? null : msg);
  });
  // a new choice in the list: stop what is playing (the next ▶ plays the new one)
  $("#scoreMood")?.addEventListener("change", () => { if (playing === $("#scorePlay")) { player.pause(); reset(playing); playing = null; } $("#scorePlayMsg").textContent = ""; });

  $("#voicePlay")?.addEventListener("click", (e) => {
    const q = new URLSearchParams({ engine: form.ttsEngine.value, voice: form.narratorVoice.value, language: form.language.value });
    listen(e.currentTarget, "api/voices/sample?" + q, $("#voicePlayMsg"));
  });
  // 🔊 the ▶ beside the voice of every narrator / character line on the scene cards (app.js)
  window.listenSample = listen;
})();
