# Animated Video Studio – Architecture & Roadmap

This document turns the "Cinematic Animated Storytelling Video Generator" specification into an architecture for
**this** code base (an existing, working ASP.NET + Python + Blender + FFmpeg application). It records what already
exists, what is missing, the technology decisions, the database schema, the asset storage layout and the phased
roadmap. Status markers are honest: **Done** = works end to end today, **Partial** = works but below the spec,
**Missing** = not built yet.

---

## 1. Constraints that shape every decision

| Fact | Consequence |
|---|---|
| Target machine: Ryzen 5 5500GT, **AMD Radeon RX 550 (4 GB), no NVIDIA / CUDA** | No local diffusion / AI image or 3D-model generation, no GPU AI. Generated assets are **procedural** (code-drawn) or imported. AI speech recognition runs on the CPU (faster-whisper small, already installed). |
| Runs on one Windows PC, optionally under **IIS** | Single-node app. No Docker / Kubernetes. Background work runs as local processes. |
| Existing product works (≈ 30 C# services, 3 renderers, ~25k lines) | **Evolve, don't rewrite.** Every phase must leave a working website. |
| Voices: Microsoft neural voices via `edge-tts` (needs internet) | Bengali (bn-IN, bn-BD), Hindi (hi-IN); English to be added. Voice cloning is out of scope unless the user supplies a legally authorised recording. |

## 2. Technology stack (decision)

| Layer | Spec suggestion | Decision | Why |
|---|---|---|---|
| Backend API | FastAPI | **ASP.NET Core (.NET 10) minimal APIs** – existing | 70+ endpoints, job queue, IIS hosting, tool orchestration already built and working. A rewrite buys nothing. |
| Frontend | React | **Existing vanilla JS SPA** (`wwwroot/`), new modules added as tabs | No build chain to install on the PC; works under IIS. Can move to React later behind the same API. |
| Metadata DB | PostgreSQL | **SQL Server Express – database `Animation_DB`** on `RISHAN_PC\SQLEXPRESS` (`Microsoft.Data.SqlClient`, setting `Studio:DatabaseConnection`); **SQLite** file `App_Data/Animation_DB.db` as automatic fallback and for tests | The user's existing SQL Server. Plain SQL with a small dialect switch (paging, tag aggregation, DDL) – no ORM. |
| Asset files | Object storage | **File store** under `App_Data/assets/…` (content-addressed versions) | Same idea as object storage (immutable versioned blobs + metadata in the DB), no extra server. |
| 2D animation | rigged 2D framework | **Renderer2D** (Python + Pillow, own cut-out puppet rig) – existing | Matches the reference videos (2D puppet style); no GPU needed; ~1 s per Full-HD frame on 6 cores. |
| 3D | Blender | **Blender 4.5** (`make_cartoon.py`, `make_realistic.py`) – existing | Kept for the 3D styles. |
| Speech → timing | forced alignment | **faster-whisper (CPU, small model, already installed)** word timestamps + **text-driven visemes**; Rhubarb as fallback | Works offline for Hindi / Bengali / English. |
| Video / audio | FFmpeg | **FFmpeg** – existing | |

## 3. Module map

```
 Browser SPA (wwwroot)  ──HTTP/JSON──►  ASP.NET Core API (Program.cs)
                                          │
   ┌──────────────┬───────────────┬───────┴────────┬────────────────┬──────────────┐
   │ Story & plan │ Asset library │ Character store│ Job queue       │ Quality ctrl │
   │ ScenePlanner │ AssetLibrary  │ + identity lock│ Jobs/VideoPipe. │ (Phase 8)    │
   │ KeywordDet.  │ (SQLite+files)│ CharacterStore │                 │              │
   └──────┬───────┴───────┬───────┴───────┬────────┴───────┬────────┴──────────────┘
          │               │               │                │ spawns worker processes
          ▼               ▼               ▼                ▼
   TtsService (edge-tts)   LipSync (whisper + visemes / Rhubarb)   Renderer2D (python)
   SfxService              MusicService                             Blender (3D styles)
                                                                    FFmpeg (encode, mix)
```

Data flow of one video: **script → ScenePlanner (scenes, cast, actions, props) → asset resolution (library) →
voices (edge-tts, one WAV per line) → timing + visemes → plan.json → renderer (frames) → SFX + music mix →
FFmpeg (MP4, SRT, DaVinci package) → QC report (Phase 8).**

## 4. Visual style specification (from reference.mp4 … reference6.mp4)

Four groups were found; three are produced by the 2D renderer (same rig, animation and lip-sync engine):

| Style id | References | Characters | Environment | Light |
|---|---|---|---|---|
| `bangla2d` (night story) | reference, reference1 | adult realistic proportions, moustaches, strong brows, fitted clothes, three-quarter stance | painted village / station / ruins, sharp, slightly soft | deep navy nights, lamps, fireflies |
| `folktale2d` | reference3, reference5 | same people, brighter clothes | vivid cyan sky, saturated greens, crisp far hills | bright day |
| `comic2d` | reference4, reference6 | big head (×1.42), bulb nose, big round eyes, big ears, round belly, short stubby legs, thick ink (×1.6) | bright flat ornate sets (palace, room) | flat bright |
| *(not feasible)* | reference2 | AI-painted illustration per scene | – | – needs a GPU image generator |

Shared rules: lip-sync with teeth and 8–10 mouth changes per second, eyes glance at the speaker, blinks, breathing,
small relaxed gestures, three-quarter bodies toward the partner, shots alternate wide → two-shot → chest-up
close-up / over-the-shoulder, 0.35 s dissolves between scenes.

## 5. Database schema (database **Animation_DB** – SQL Server Express, SQLite fallback)

```sql
-- (SQLite types shown; on SQL Server the same tables use NVARCHAR keys / NVARCHAR(MAX) text, created by Services/AssetLibrary.cs)
-- every reusable thing: character, animal, bird, environment, prop, effect, animation, voice, music, sfx
CREATE TABLE assets (
  id           TEXT PRIMARY KEY,        -- stable id, e.g. 'char:laddu', 'env:village', 'prop:cart', 'anim:walk'
  type         TEXT NOT NULL,           -- character|animal|bird|environment|prop|effect|animation|voice|sfx|music
  name         TEXT NOT NULL,
  description  TEXT NOT NULL DEFAULT '',
  source       TEXT NOT NULL,           -- builtin|user|imported|generated
  status       TEXT NOT NULL DEFAULT 'approved',   -- draft|approved|archived
  locked       INTEGER NOT NULL DEFAULT 0,          -- 1 = identity locked: generation may not redesign it
  current_ver  INTEGER NOT NULL DEFAULT 1,
  renderer_key TEXT NOT NULL DEFAULT '',            -- what the renderers understand ('village', 'dog', 'cart', ...)
  thumb        TEXT,                                -- relative path of a thumbnail (previews/…, assets/…)
  created_utc  TEXT NOT NULL,
  updated_utc  TEXT NOT NULL
);
CREATE TABLE asset_tags (asset_id TEXT NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
                         tag TEXT NOT NULL, PRIMARY KEY (asset_id, tag));
CREATE INDEX ix_tags_tag ON asset_tags(tag);
-- immutable versions: the identity / parameters of an asset at one point in time
CREATE TABLE asset_versions (
  asset_id TEXT NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
  version  INTEGER NOT NULL,
  spec_json TEXT NOT NULL,              -- full parameters (character look, voice, size, ...)
  note     TEXT NOT NULL DEFAULT '',
  created_utc TEXT NOT NULL,
  PRIMARY KEY (asset_id, version)
);
-- files that belong to a version (thumbnails, sprites, imported models, audio, …) – the blobs live on disk
CREATE TABLE asset_files (
  asset_id TEXT NOT NULL, version INTEGER NOT NULL,
  role TEXT NOT NULL,                   -- thumbnail|model|sprite|audio|reference_image|...
  path TEXT NOT NULL,                   -- relative to App_Data/assets
  sha1 TEXT NOT NULL, bytes INTEGER NOT NULL,
  PRIMARY KEY (asset_id, version, role, path)
);
-- projects (Phase 4+): a story, its scenes and shots, and its renders
CREATE TABLE projects (id TEXT PRIMARY KEY, title TEXT, language TEXT, style TEXT, script TEXT,
                       created_utc TEXT, updated_utc TEXT);
CREATE TABLE scenes   (project_id TEXT, idx INTEGER, background TEXT, time TEXT, plan_json TEXT,
                       render_job TEXT, status TEXT, PRIMARY KEY (project_id, idx));
CREATE TABLE asset_usage (project_id TEXT, scene_idx INTEGER, asset_id TEXT, version INTEGER,
                          PRIMARY KEY (project_id, scene_idx, asset_id));
CREATE TABLE qc_reports (job_id TEXT PRIMARY KEY, created_utc TEXT, report_json TEXT);
CREATE TABLE schema_info (version INTEGER NOT NULL);
```

Search: `LIKE` over name / description / tags + type filter (fast enough for thousands of assets). A semantic
(embedding) search can be added later without schema changes (an `asset_vectors` table).

## 6. Asset storage layout

```
App_Data/
  Animation_DB.db                SQLite metadata (assets, versions, projects, QC)
  assets/<type>/<slug>/v<N>/     immutable files of version N (thumbnail.png, model.glb, sprite.png, ...)
  characters.json                existing character store (kept; mirrored into the library)
  previews/  charphotos/  charmodels/   existing caches / uploads (referenced by asset_files)
  jobs/  videos/                 render work and finished videos
```

Versions are never overwritten: changing an asset writes `v<N+1>`; projects record the version they used
(`asset_usage`), so an old project re-renders identically even after the asset changed.

## 7. Lip-sync design (Phase 5)

Viseme set (matches the spec): `rest, MBP, FV, TH, L, R, TD, SZ, KG, A/AA, E/EE, I, O/OO, U` → drawn mouth
shapes in `Renderer2D/face.py` (teeth / tongue / lip rounding per viseme) and mouth-rig values in Blender.

Pipeline per dialogue line (the text is known – it is what we sent to the voice):
1. **Word timing**: faster-whisper (CPU) word timestamps on the line's own WAV (`word_timestamps=True`, language
   given) → speech spans and pauses. Fallback: energy-based voice-activity spans.
2. **Text → phonemes**: Hindi (Devanagari) and Bengali scripts are near-phonemic: each akshara = consonant(s) +
   vowel sign → viseme pair. English: a small rule set + CMU-style exceptions.
3. **Alignment**: the line's syllables are distributed over the spoken spans in proportion to their expected
   durations (vowel length, consonant clusters), anchored to whisper's word boundaries when they match.
4. **Viseme track**: consonant onset (≈ 60 ms: MBP closed, FV teeth-on-lip, …) → vowel shape for the rest of
   the syllable; co-articulation smoothing; mouth closes at every pause and **exactly when the line ends**;
   listeners never move their mouths (already enforced).
5. **Face**: jaw drop follows vowel openness, brows / head nods follow word stress (loudness peaks).
6. **Measurement**: a test aligns viseme closures (MBP) with audio energy dips and reports the mean offset.

## 8. Roadmap

| Phase | Deliverable | Status |
|---|---|---|
| 0 | Working generator: script → voices → lip-sync (Rhubarb) → 2D / 3D render → MP4, character store, SFX, music, DaVinci export | **Done** |
| 1 | Architecture (this doc), SQLite database (`App_Data/Animation_DB.db`, full schema), versioned asset registry with tags / search / identity lock (`Services/AssetLibrary.cs`), sync of all built-ins + saved characters (a changed look = new version), API (`GET /api/assets`, `GET /api/assets/item`, `POST /api/assets/lock`, lock enforced on character save / delete), 📚 Asset library tab, xUnit tests (`tests/`) | **Done** – file storage of imported asset blobs (`asset_files`) is used from Phase 2 |
| 2 | Library population: every built-in character / animal / bird / environment / prop / animation / effect registered with tags + thumbnails; import of user assets (images, `.glb/.fbx`, audio) into versions | **Done** – thumbnails: `Services/ThumbnailService.cs` + `Renderer2D/thumbs.py` draw every built-in animal, bird, place, object (cropped to the object), movement, effect and every character without its own preview with the real 2D renderer, in the background after start-up at low priority (~2 min once), redrawn when the renderer code (stamp) or a character's look changes; things without a picture (the dissolve transition) are said, not faked; sounds / voices keep an icon. Import: `Services/AssetImportService.cs`, 📚 Asset library → ⬆ Import: a picture as a **place** (scene background) or an **object** (cut-out, transparency kept), a song as **music**; checked + re-encoded by ffmpeg (clean PNG / AAC, metadata dropped, only shrunk), stored by content hash in `App_Data/assets/<type>/<name>/<hash>/` with a thumbnail, versioned (same file = no change, changed file = v N+1, locked = refused, built-in names refused), take out / bring back. Videos use them by name: `[bg=…]` or the name in the scene's words, `[props=…:left]`, the scene-card lists (📥), Music → from the library; the version used is frozen in the video's request (re-render = same picture) and recorded in `asset_usage`. 2D renderer draws a per-scene picture background (camera + walkers kept inside the picture) and image objects with a contact shadow and the evening / night grade; the 3D types show one picture background and leave imported objects out (logged). 3D models (`.glb/.fbx`) stay in the character editor (part of the character's versions). Not done: imported sound effects |
| 3 | Character identity: lock/approve + version history (Phase 1); every finished video is recorded as a project in Animation_DB (scenes + the exact version of each character / place / object, `asset_usage`); re-render a video **with the same character versions** (pinned look + voice, even after the character was changed) or with today's; "changed since" warnings on the video card; "used in videos" per asset (`GET /api/jobs/{id}/characters`, `POST /api/jobs/{id}/rerender`, `GET /api/assets/usage`). Views: front, side (walking), three-quarter (standing), back (over-the-shoulder) exist in the 2D renderer | **Done** – still open: reference-image upload per identity, expression library editor |
| 4 | Story → scenes: free text → characters / animals / places / objects resolved **against the library first**; editable storyboard before rendering; per-scene re-render | Done – rule-based, offline (no AI service): 📝 *Paste a whole story* (English / Hindi / Bengali prose) → `StoryToScenes` splits scenes (paragraphs, time jumps, arrivals, entrances, length), finds characters / animals (library names → role words → your own characters by description → new stand-ins with the right body), counts ("two oxen"), pronouns, quotes → speakers, places / time / objects / movements → the existing scene-card storyboard for review, with a "What I found" report and ➕ Create for new characters. Per-scene re-render: Phase 8. Not done: inventing dialogue the story does not contain |
| 5 | Phoneme / viseme lip-sync for bn / hi / en (section 7, `LipSync/lipsync.py`, `Services/LipSyncService.cs`): text → syllables → visemes, timed by speech spans + faster-whisper word timestamps, m/b/p snapped to loudness dips, mouth rests in pauses and at line ends, per-line measurement report in the job log; English voices (en-IN, en-US); self-test in the test suite. Extras (`Services/Prosody.cs`): **🎭 feeling in the voices** – a line's tone (`Raju (sad): …`, `(whisper)`, `(wave, shout)`, Hindi / Bengali words, or the emotion of its movement: crying → sad) sets edge-tts speed / pitch / volume (8 tones; Microsoft's free service does not take the paid Azure "speaking styles", so prosody is the honest free way; verified: whisper −5 dB, shout +2 dB, sad 17 % slower), on by default, per line on the scene cards; **⏺ your own voice per line** – record in the browser on a scene card, cleaned (silence trimmed, rumble filter, level), stored in `App_Data/recordings`, used instead of the made voice (`{rec:id}` in the script; subtitles + lip-sync use the line's text and the recording's timing); **head nods** on stressed syllables – clear loudness peaks of each line's voice (≥ 0.9 s apart, ≤ 1 per 1.2 s) → `nods` in the plan → a 0.36 s head dip in the 2D renderer | **Done** |
| 6 | Camera: shot planner exists (wide / medium / close / OTS, slow zoom); add pans / tracking tied to story beats, extreme close-ups | **Done (2D renderer)** – `Renderer2D/render2d.py`: outdoor backgrounds repeat sideways (mirrored, seamless) so a long walk is a tracking shot with lead room instead of walking out of the picture; indoors (and on an uploaded picture) walkers stop before the wall; cast placed by body width (animals no longer overlap), followers stop behind a leader; an `enter` character who speaks after someone else comes in just before their own line, shown on an inserted wide shot with the frame waiting on their mark; extreme close-up for a scared / shouted line (once a scene); opening move at a new place (pan across the scenery outdoors, push-in indoors); smoothed camera (stateless 0.5 s look-back, cuts stay clean) with a slight hand-held drift. Self-test `Renderer2D/camera_selftest.py` in the test suite. Not done: the 3D (Blender) path, user-chosen shots per scene, depth (one animal behind another) |
| 7 | Export: 720p–4K, 24 fps (25/30/60 to add), H.264 (H.265 to add), SRT, separate stems, render queue with recovery | **Done** – 480p / 720p / 1080p / Cinema / 4K; **24 / 25 / 30 / 60 fps** (form → `VideoRequest.Fps` → `Catalog.Render`; every renderer, the lip-sync, QC, scene kit and the Resolve timeline already work in seconds / the plan's fps); **H.264 MP4 always + optional H.265 / HEVC copy** (`videos/{id}.hevc.mp4`, libx265 CRF 22, `hvc1` tag, from the same frames + finishing-touch grade, sound copied from the H.264 – about 35 % smaller in the test; ⬇ H.265 MP4 on the job card); SRT; separate voice / music stems in the DaVinci Resolve package. **Render queue survives restarts**: a job is saved the moment it is queued; after a crash or an IIS recycle every waiting / unfinished video is queued again in its old order (`JobStore.TakeRecovered`, given up after 3 restarts), a clean shutdown keeps the job's work folder; finished voice lines are reused (marker with text + voice), 2D frames drawn before are reused when the frame signature (plan + voices + mouth cues + renderer code) is unchanged – broken half-written PNGs are drawn again. Tested end-to-end: hard kill at 60 % → restart reused 3/3 voices and 248/431 frames. Not done: frame reuse for the 3D (Blender) styles (they draw again from the start), H.265 for scene re-renders |
| 8 | QC report per video: lip-sync offset, frozen-character detector, audio clipping, frame drops, missing assets; re-render one scene | Done (8 checks after every render, stored in `qc_reports` + `videos/{id}.qc.json`, 📋 Quality on the job card, problems name their scene) + re-render one scene: every video keeps a scene kit (`videos/{id}.render/`: timed story, voices WAV, lip-sync cues, render settings); 🎞 Scenes changes a scene's place / time / movements / objects, draws only its frames (+0.5 s dissolves) and splices them frame-exact into a copy (sound copied bit-identical). Dialogue changes still need a full re-render |
| 9 | Side-by-side comparison renders vs. the reference videos | **Done** – 📊 Compare on every finished video (`Services/StyleCompare.cs`, rule-based, offline, ffmpeg + arithmetic, no AI): references = `reference*.mp4` next to the website + any MP4 in `App_Data/references`; default = the references of the video's cartoon type (§4 table). Measured the same way for both (frames at 160×90, 5 per second, streamed from ffmpeg; one sound pass): shot changes per minute + median shot length (picture make-up histogram jump, dissolves via a 2-sample look-back, fades / first + last second ignored – checked by eye against reference / reference4 and against a render with known cuts), brightness, contrast, colour strength, warmth, movement inside shots, line detail, main colours, loudness (EBU R128) and time with sound. A 0–100 match score, ✅ / ⬆ / ⬇ per measure inside the references' range or tolerance, a tip per difference naming what to change in the studio (YouTube-level loudness counts as fine); a picture sheet (6 frames of the reference above 6 of yours) and a 20 s side-by-side clip (your sound). Reference profiles are cached in `App_Data/compare` (a 30-min reference takes ~40 s once); results in `videos/{id}.compare/`. Runs in the background with polling (no long request under IIS). Not measured: shot sizes (close-up vs wide), faces / lip-sync of the reference, music style |
| 10 | Deployment package + docs (IIS publish, tool installer exists) | **Done** – `make-package.ps1` (no admin): Release publish → `dist\AnimatedVideoStudio-<date version>.zip` with `app\`, `install-on-iis.ps1`, `backup-studio.ps1`, `install-tools.ps1`, `enable-phone-mic.ps1`, the guide, optional reference videos; checks the package (required files, no videos / databases / this PC's DB server inside) and starts the published site on a free port with its own SQLite data to verify version + page. `deploy\install-on-iis.ps1` (admin, target PC, also update / `-Rollback`): IIS + Application Initialization, tools, stop (running videos resume – Phase 7), keep `<Target>.previous`, robocopy /MIR that never touches `App_Data` / `logs` / `appsettings.Production.json` (verified), this PC's settings in `appsettings.Production.json`, app pool (AlwaysRunning + preload, no idle / timed / **overlapping** recycling, 2 min shutdown), rights on `App_Data`, SQL login + db_owner (database created if missing), references → `App_Data\references`, optional firewall rule, then checks `/api/about` (version, writable, SQL Server really used – not the SQLite fallback). `deploy\backup-studio.ps1`: incremental copy of `App_Data` (without temp / downloadable folders) + copy-only `BACKUP DATABASE` with `RESTORE VERIFYONLY`, keeps 10. `publish-to-iis.ps1` = package + the same installer. `GET /api/about` (local only). Guide: `docs/DEPLOYMENT.md`. Not tested here: the IIS steps themselves (need an Administrator session) |

### DaVinci Resolve module (the "professional post-production" spec) – status

This PC: **DaVinci Resolve 21.2, free edition** (Windows lists Studio as "DaVinci Resolve Studio"). The free edition can't be
driven from outside (external scripting is Studio-only); scripts started *inside* Resolve (Workspace › Scripts) do run.
So: "auto" = the website does it, "script" = one click in Resolve, "manual" = you, guided. Nothing is reported done
that wasn't.

| Acceptance point | Status |
|---|---|
| 1. A video can be prepared for Resolve | **Done** – package per video: picture, every voice on its own track, music, **sound effects (own track, new)**, subtitles, **named scene markers (new)**, two timelines: the proven one-clip FCPXML and **a per-scene timeline (new)** – one clip per scene for per-scene grading |
| 2. Media organised | **Done** – package folders (voices/, layers/, …); the import script makes a bin per video with Picture / Layers / Voices / Music / Sound effects sub-bins (script, guarded) |
| 3. Audio + video in sync | **Done** – every track starts at 0 with the video's length; layers have exactly the video's frame count (verified 272/272/272) |
| 4. Opens and edits in Resolve | **Prepared, needs your click** – "🎬 OPEN PROJECT IN DAVINCI RESOLVE" checks Resolve + edition, the package, every media file (missing ones named), sets the preset, installs the import script, starts Resolve, lists what is left; the free edition can't confirm it back (said so). Not verified inside Resolve by the website (needs the GUI) |
| 5. Character + background assets available | **Done (2D)** – optional **🎬 separate layers**: background (H.264) + characters on a see-through layer (ProRes 4444 with alpha, incl. wall shadow / front objects) from the renderer; recombine exactly except during the 0.35 s dissolves; ungraded; 3D types: finished picture only |
| 6. Effects can be added | In Resolve (Fusion / Edit) on the layered timeline – manual; **and in the website's own 🎞 Editing Studio (48 effects, see below)** |
| 7. Colour grading | **Done (presets)** – 14 presets as real 33³ .cube LUTs (gentle, skin tones protected 85 %, soft toe/shoulder), suggested per video from its scenes, used by ✨ Improve and put into Resolve's LUT list; the import script applies the chosen one (guarded). Footage analysis beyond the scene list: not yet |
| 8. Dialogue + music mixing | **Done** – separate stems in Resolve; ✨ Improve (both forms) has 10 one-click 🎚 sound presets (`Services/DeliverCatalog.cs`: clear dialogue, narration, music under voices, horror, kids, cinematic, phone speakers, TV broadcast, noisy-recording rescue, as-is) that fill the controls (new: compressor gentle / strong, peak limiter, rumble cut, de-esser); the 🎞 Editing Studio has 9 per-clip presets and loudness targets (−14 / −16 / −23 / −24 LUFS) |
| 9. High-quality export | **Done** – 12 📤 Deliver profiles for ✨ Improve and the Editing Studio export: YouTube 1080p / 1440p / 4K, Shorts / Reels (whole picture or fill), Instagram square, Facebook, WhatsApp, TV broadcast 25 fps −23 LUFS, archive H.265, ProRes 422 HQ and DNxHR HQ masters (.mov, PCM sound; listed as download-only). **Never enlarged**: every size is a maximum (`min(ih,…)`), the fill shapes crop at the video's own sharpness, the Editing Studio caps at the project's size and says so. Verified on a 480p video: "4K" stays 854×480, Shorts 1080×1920 30 fps, broadcast 25 fps −23.2 LUFS, WhatsApp −16.0, H.265 / ProRes / DNxHR checked with ffprobe |
| 10. Learning guide for every workspace | **Done** – 📘 Resolve guide tab (`wwwroot/data/resolve-guide.json`, `js/guide.js`): 12 sections (Start here, Media, Cut, Edit, Fusion, Fusion recipes, Color, the website's colour presets, Fairlight, audio recipes, Deliver, export profiles), ~85 entries each with what / why / where / step by step / recommended settings / common mistakes / example / Free-or-Studio / what this website does for it; Beginner / Intermediate / Professional (advanced tools always reachable under "More advanced tools"), search across every page, "only what the free edition can do"; shows the installed version + edition and warns when Resolve is newer / older than the guide (written for 19–21). Written from working knowledge, not from Blackmagic's manual (says so; uncertain Free/Studio facts are marked "check"). A test checks that every tool the spec names is covered. Not done: before / after previews inside the guide |
| Enhancement assistant (spec §5, §8) | **Done** – 🩺 Check & improve on every video (`Services/EnhanceAssistant.cs`, `Renderer2D/assist_measure.py`; rule-based, offline): per scene 3 frames + both ends (brightness, contrast, saturation, warmth, sharpness, detail); 2D: the scene's middle drawn again from the scene kit with layers → characters vs the place right around them (dark faces, blending in, bright characters on a dark night place); same place + time consistency; hard jumps between scenes; loudness / true peak; music between the lines vs the voices (the cut worked out on the package's separate tracks). Each finding: measured values, why, the fix here (numbers only: per-scene eq / warmth / preset LUT switched on for that scene's seconds, dips to black, sharpen, vignette, music gain, clearer voices, loudness), the DaVinci Resolve tool + steps + 📘 guide link, a before / after still. Applied only when chosen (ticked, or ⚡ all) as a new ✨ Improve copy – the original is never changed (verified by checksum). Verified end to end: dips at the right frames, the music 14 dB under the voices after the fix, preview, guide link. Not checked: shot composition / staging, lip-sync (the 📋 Quality report does that) |
| 11. Version + edition limits identified | **Done** – edition / version from Windows, a capability list per edition (+ IIS) in the Resolve dialog |
| 12. Originals preserved | **Done** – packages, layers, LUTs and improved copies are separate files; the video is never changed |

### 🎞 Editing Studio (the "professional video editing studio inside the portal" spec) – status

A real non-destructive editor in the website (main tab 🎞 Editing Studio; the 📘 Resolve guide moved behind "📘 Help").
A project is data – `App_Data/editor/<ed-id>/project.json` (tracks, clips, keyframes, colour, effects, text, audio, camera,
markers) + `media.json` (server-side list: the browser names media only by id, so a project can never point the engine at
another file) + `history/` (versions: every ~3 min, before exports, on request) + `renders/`. Undo / redo in the browser,
autosave. The engine `Renderer2D/studio_engine.py` (PyAV + numpy + OpenCV; colour `studio_color.py` + presets
`studio_presets.json` shared with the website; 48 procedural effects `studio_fx.py`; per-clip node graphs `studio_nodes.py`) makes **both** the preview stills
(a resident `serve` process) **and** the export (parallel parts, joined without re-encoding), so the export contains what
the preview shows. Text is drawn by ffmpeg drawtext (HarfBuzz: Bengali / Hindi conjuncts correct). Audio: one ffmpeg graph
(per clip trim / speed / reverse / gain / fades / EQ / compressor / limiter / FFT noise reduction / voice clarity /
dialogue isolation / reverb / echo / pan → per track volume / mute / solo → music ducked under dialogue by side-chain →
loudness −14 LUFS + limiter). Services: `EditStudio.cs` (projects, media, proxies, waveforms, stills, render queue – one at a
time, tasks with progress / cancel, background removal, tracking, characters), `EditCatalog.cs` (catalogue + 🤖 assistant),
`EditStudioEndpoints.cs` (`/api/edit/…`), static `/editfiles`. UI `wwwroot/js/editor.js`, `css/editor.css`.

| Spec part | Status |
|---|---|
| Media library, import video / picture / sound, drag & drop, record voice | **Done** (uploads ≤ 1 GB, proxies for big videos, waveforms) |
| Open a generated video | **Done** – picture + (when made with 🎬 layers) background and characters on own tracks, every voice / music / sound effects on own audio tracks, subtitles as editable text, scene markers; "🎞 Edit" on every video card |
| Timeline: multi-track, drag, trim, ripple delete, split, duplicate, copy / paste, group, snapping, zoom, lock / hide / mute / solo, markers, waveforms, keyframe diamonds, undo / redo | **Done** |
| Speed, slow / fast motion, smooth slow motion (optical flow), reverse, freeze frame, loop, crop, rotate, flip, resize, move, aspect / resolution, replace clip | **Done**. ⏱ Speed curve (time remapping) in the Clip tab: a graph of speed (0.1×–4×, log scale) over the clip, click to add a point, drag (clicks onto 1×, Shift = only up / down), double-click removes, typed speed and ease per point, 5 presets (speed up, slow down, slow in the middle, fast in the middle, slow-motion ending), "One speed again". Stored as the clip's keyframed `speed`; unless "Keep the clip's length" (`speedFree`) is ticked the clip's length follows the curve so it plays the same part of the video. Source time = the curve added up in 1/120 s steps, the same in the engine (`src_used`) and the editor (`srcMap`), so split, freeze frame, trimming, waveforms and tracking all follow the curve; reverse works with a curve. The sound follows the curve too: cut into pieces of ≤0.2 s, each at its own speed with the pitch kept (atempo), joined again (a looped clip with a curve keeps one speed for its sound) |
| Colour: exposure, brightness, contrast, highlights, shadows, whites, blacks, gamma, saturation, vibrance, temperature, tint, hue, sharpness, vignette, grain, fade, colour wheels, curves; 14 one-click looks; per clip / whole video / adjustment layer; live preview, before / after / split | **Done** |
| Effects library (lighting, weather, cinematic, fantasy, sky objects – 48) with preview, add, strength, length, place, opacity, colour, speed, fades, replace, delete, keyframed strength | **Done** (procedural 2D effects, drawn per frame; not photographic stock footage) |
| Compositing: PNG / see-through pictures and videos with alpha, characters drawn by the 2D renderer (any saved character or body type, any action, talking), library pictures, position / size / rotation / opacity / layer order, drop shadow, glow, outline, reflection, blend modes, keyframed motion | **Done** |
| Background: replace (layered generated videos: exact), blur, haze / depth, light, movement, colour / gradient backgrounds, green / blue screen, colour key (sky, with a horizon limit), luma key; cut-out of a picture's background | **Done**. 🪄 AI cut-out of an ordinary video (Background tab › “Cut out people / things”) and of a picture, with free models that run on this PC – no service, no account (`Renderer2D/studio_matte.py`): **people & characters** = MediaPipe selfie segmentation (Apache-2.0, already installed for photo analysis; ~0.09 s a 480p frame incl. refinement), **main object** = U²-Net small (Apache-2.0, 4.4 MB), **detailed objects** = ISNet general (Apache-2.0, 170 MB, ~1 s a frame), **both** = people ∪ object. The two ONNX models are the rembg project's release files, downloaded once into `App_Data/matting-models` and checked by SHA-256 (onnxruntime is installed into pylibs if missing). The soft model mask is made firm and snapped to the picture's own edges by a colour guided filter, and smoothed from frame to frame (not across cuts). A clip's cut-out is made once for the part of the video it shows (`POST …/media/{mid}/matte`, task with progress / cancel / time estimate) and kept as a small lossless grey FFV1 video in `mattes/` (~1.3 MB for 6 s of 480p; packed into 📦 backups and restored with them); `clip.matte` = {key, model, on, hard, grow, soft, invert} – the quick settings apply at render time. Outside the part that was cut out the picture shows whole, and the panel says to make it again. Measured on cartoon frames: the fast people model was the best on characters (it keeps dark hair on a dark sky; ISNet lost it); no model finds tiny far-away figures. The classic picture cut-out (colour from the edges / GrabCut) stays as the instant option |
| Motion: keyframes (x, y, size, rotation, opacity, colour, effect strength) with easing, presets (move, zoom, fade, pan, spin), camera (zoom / pan / tilt / roll / shake + presets), tracking (OpenCV MIL) → camera follows / picture sticks to it | **Done** |
| Text: titles, opening / chapter titles, lower thirds, captions, credits (rolling), watermark, logo, subtitles (import / export .srt), 25 fonts, outline, shadow, box, alignment, 11 animations | **Done** |
| AI editing assistant | **Done, rule-based** (no AI service: no paid / cloud AI allowed): ~60 instructions (light, colour looks, every effect incl. "behind the character", depth, shadows, sky, camera, speed, music / voice / noise / echo, titles); shows what it will do + before / after, applies only on ✔ (one undo step) |
| Overlays | **Done** – PNG / see-through video / **SVG** (drawn to a sharp 2000 px see-through PNG by the browser on upload – the server has no SVG renderer), blend modes for screen-type overlays, 48 effects incl. **light leaks** |
| Project safety | **Done** – autosave + version history; **📦 Backup**: one .zip with the timeline, every version and every file the project uses (also the generated videos / voices / layers it points to – works on its own, on another PC), last 5 kept; **⬆ Restore** a backup as a new self-contained project (only the known file names are extracted – nothing outside the new project); **🔗 Relink**: missing files are flagged on opening, a new file keeps every clip's time / colour / effects / moves. Restore uploads are limited to 1 GB (the site's / IIS upload limit) |
| Node compositor (spec §J) | **Done** – 🔗 Nodes tab per clip (like Resolve's Fusion page): the clip's picture is built by a node graph `clip.comp` evaluated per frame by `Renderer2D/studio_nodes.py` (preview and export alike). 15 node types (`EditCatalog.NodeTypes`): this clip, another picture / video, colour / gradient, shape mask (oval / rectangle / straight gradient, feather, invert, combine), merge (7 blend modes, opacity, position / size / angle, mask), move / size, crop, keyer (chroma / colour / luma), matte (alpha / luma, grow / shrink, soften), colour, blur, glow, negative, any of the 48 library effects, result. Optional 🟣 mask input on colour / blur / glow / effect / merge. Every number can be keyframed (◆, stored as `n.<node>.<param>` in the clip's keyframes). Panel over the timeline: drag nodes, drag ● output → input to wire, click an input to unplug, loops refused, Del deletes (the chain is rejoined), undo / redo, 9 templates (green screen + background, replace the sky, spotlight, blur around the middle, picture in picture, fog only low down, dreamy glow, cut out a shape). A node that fails or a broken wire never stops an export (the clip falls back to its own picture). Before / after ("Before") shows the clip without nodes. On-monitor handles (`drawNodeOv` / `nodeOvDrag` in editor.js) for the selected node: mask = move, width, height, both, turn (Shift = 15° steps), soft edge (straight-gradient mask: move, turn, soft edge); merge / move = frame drag, size corner, turn; library effect = position dot. They map through the clip's own place, size, turn and mirror, write keyframes when the setting is animated, and each drag is one undo step |
| Export: 720p / 1080p / 1440p / 4K, 24 / 25 / 30 / 60 fps, H.264 / H.265 / ProRes 422 HQ / DNxHR HQ, quality, progress + time left, cancel, list / download / delete | **Done**. ⚡ "Encode with": Automatic (default) / Graphics card / Processor. H.264 / H.265 are encoded on the graphics card's own video encoder when one works (NVIDIA NVENC, AMD AMF, Intel Quick Sync – found once by a tiny test encode, remembered in `App_Data/editor/gpu_encoders.json` for a week, `GET /api/edit/gpu?fresh=1` tests again); ProRes / DNxHR always on the processor; if the card fails mid-export the video is made again on the processor (`ENCODER cpu-fallback`), and the Shorts / square reshaping uses the same encoder. Drawing the frames stays on the processor: measured on this PC, OpenCL was 2–7× slower (copying pictures to the RX 550 and back) and GPU decoding no faster. Instead the drawing was made faster (no see-through map for opaque pictures, no warp for pictures sitting on whole pixels, in-place colour grading and effect mixing, one-pass 8-bit conversion – same pixels within 1 level): 10 s of 1080p, one video clip: 21.4 s → 11.7 s (processor) → 9.5 s (graphics card); with a look, rain and text: 35.6 s → 23.3 s → 18.8 s. AMF is set to the processor's quality (qp crf+3/+5/+7 ≈ x264 crf, PSNR 44.7 vs 44.4 dB) with a ~20 % bigger file. NVENC / Quick Sync settings are the makers' usual equivalents (no such card here to measure). No WebCodecs: the export is made by the server, not the browser |

Verified on an isolated copy of the site with a freshly generated video (the 12 tests of the spec, through the real UI in
headless Chrome, then the exported MP4 checked frame by frame and by sound): open the video (layers + voices on their own
tracks) · draw and add a second character (a woman waving, see-through) · a transparent PNG tree · new background picture
behind the original characters · brightness / contrast · cinematic look · fire + smoke · Bengali + English animated title ·
background music (fitted to the picture, ducked, faded) · noise reduction + clearer voice · slow camera zoom · export
1280×720 / 24 fps / H.264 / −14.1 LUFS; plus the assistant ("add fog behind the character" → between the place and the
characters), undo / redo, split / drag / trim, transition, keyframes, picture cut-out, tracking, split view, preview video,
versions. Known limit: the camera moves of a *generated* video are inside its layers, so a replaced still background does
not zoom with the characters' close-ups.

### 🎥 Blender depth & light (decision 2026-11-15: the 2D renderer keeps drawing; Blender adds camera depth and lighting)

`Services/DepthLightService.cs` + `BlenderScripts/depth_light.py`, for the 2D types. Started from "🎥 Depth & light" on a
video card (options: camera move auto / push / drift / rise / none, depth, haze, soft focus, 3D light, lamps) or
automatically after a video when "🎥 Also make a copy with Blender depth & light" is ticked (`VideoRequest.BlenderDepth`).
1. The 2D renderer draws the video again from its scene kit with the place and the characters on separate layers, and
   (plan flag `depth`) writes each frame's depth facts `dp_NNNNN.json`: the floor line on screen (`scenery.paint` now
   returns `floor` = horizon outdoors / wall base indoors, and `interior`), the characters' feet, the painted lamps /
   fires on screen.
2. Blender builds each frame as a 2.5D set seen from the original camera position, so at rest it is the drawing exactly:
   the place on a bent card (far above the floor line, ground coming towards the camera below it – the fold sits a little
   under the floor line with a soft start so huts / trees on the horizon are never torn), the characters on their own card
   at the depth of their feet (the place is never in front of them), a slow camera move per scene (parallax), a key light
   and ambient by time of day (the materials keep the drawing's brightness: emission + a calibrated lit share), the
   painted lamps as point lights that also light the characters, world haze (aerial perspective) and depth of field.
   EEVEE on the graphics card (OpenGL → Vulkan), Cycles on the processor as the fallback.
3. The frames + the finished video's own sound (✨ finishing touch grade when the video had it) → `videos/<id>.vN.mp4` with
   the note "🎥 Depth & light (Blender)", listed with the improved copies and addable in the 🎞 Editing Studio.
Measured here: 19 s draft video → 466 frames in ~3 min (0.35 s per frame in Blender on the RX 550 + the 2D layer redraw).
Test: `DepthLightTests` (Blender renders two drawn frames: frames out, camera moves, brightness kept, character on top).

Out of scope on this hardware (needs an NVIDIA GPU or a cloud service): AI-generated painted backgrounds or
characters (reference2 look), AI 3D-model generation, neural voice cloning.

## 9. Hardware requirements

| | Minimum (this PC) | Recommended |
|---|---|---|
| CPU | 6 cores (Ryzen 5 5500GT) – 2D Full HD ≈ 0.5–1 s / frame | 8–16 cores |
| RAM | 16 GB | 32 GB (Blender realistic style, 4K) |
| GPU | any (2D renderer is CPU only); RX 550 for Blender EEVEE | NVIDIA RTX (only needed for future AI generation) |
| Disk | 20 GB free (tools + work frames, cleaned after each job) | SSD, 100 GB+ for large libraries / 4K |
| Network | needed for edge-tts voices | |

**Measured against reference.mp4 (2026-11-16, a 49 s Bengali night story, 📊 Compare score 70 → 84):** clothes
muted a third toward grey in the story look (colour strength 49.7 → 40 %, reference 39.5); night palette and the
grade on the characters made neutral-warm (warmth −7.4 → −2.4, reference +1.2); the lamp rim light only on the side
facing the lamp (it drew an orange outline all round); a fat man's belly stays inside his shoulders and the far arm
of a three-quarter figure is no longer hidden; painted grain on story backgrounds and less blur on far tree lines;
gentler push-ins and drift; standing two-shots framed from the knees up (eased over a second); 🌙 an ambience bed
(`AmbienceService`: crickets / wind / eerie drone / room tone, synthesised) so the video is never silent (61 → 100 %);
Bengali lip-sync no longer times out (one Whisper pass with the line's text as hint: 20 min timeout → ≈ 45 s).
Then character design + background detail (score 84 → 88, line detail 2.3 → 2.6 %): story-look grown-ups are
≈ 6.5 heads tall (head_k 1.12, hips at 47 % instead of 50 %, the tall man less stick-like), with thicker arms,
shirts ending at the hip, heavy brows and a grown man's face lines (under the eyes, nose-to-mouth folds, cheekbone
shadow – face.py `story_lines`); a new outfit **vest** (koti over a half-sleeve T-shirt: top = vest, accent =
T-shirt; front, side and sitting views; "vest / koti / bandi" understood by the 👗 box); huts with a plastered mud
wall (patches, cracks), corner posts, a plank door in a frame and a barred window (some lit at night), layered
thatch with a ragged edge; trees with bark furrows, a lit edge, knots and roots; village footpaths, split-bamboo
fences; haunted places with a broken fence, dry scrub, stones and furrowed dead trees; less painterly blur on the
mid-ground. Still apart: the reference's sets are denser still (stone walls, plank houses, corrugated roofs),
carried props, sandals, and the fat man's kurta is still boxy.

**🛡 Own artwork only (2026-11-16).** Everything that ends up in a finished video is made by the studio's code:
- *Copy a video*: the people in the uploaded video are only **measured** (build, skin / hair / clothes colours,
  beard, hair length) and drawn anew by the renderers; their cut-out photos are deleted right after measuring and
  `CharacterStore.ToSpec` never hands a photo / face / body cut-out of a character "From the uploaded video" to a
  renderer (also for characters copied earlier). Places are the studio's painted sets, voices are made by TTS,
  sound effects and the ambience bed are synthesised, the uploaded video and its sound are deleted. What still
  comes from the original: the **words** (speech-to-text) and the scene order / timing – change the lines to tell
  it in your own words.
- *Asset library ✏ "Draw our own version"* (`AssetRedrawService`, `Renderer2D/redraw_asset.py`,
  `BlenderScripts/render_model.py`): a photo or 3D model (.glb .gltf .obj .fbx .stl .ply) is only a guide – the
  thing is cut out (own transparency / the small "object" model / GrabCut), split into parts by hue and strong
  edges, every part traced as a smooth vector shape and painted in the studio palette with three cel tones, ink
  lines and an outline; a 3D model is first pictured by Blender Workbench (three-quarter view). ≈ 3 s per photo,
  ≈ 5 s per model; test `A_photo_is_redrawn_as_the_studios_own_cartoon`.
- *✍ Own words* (`StoryRetell`, rule-based, Bengali / Hindi / English): Copy a video retells the heard lines
  automatically (synonyms, a called name moved to the end, openers, tag questions, short sentences joined; the
  words as heard stay one click away – "↺ Original words"); "✍ Own words" above the scenes does it for any story
  (`POST /api/story/retell`, ↺ Undo). It changes the wording, not the story.
- *Voices*: 🗣 **Studio voice** (`engine = "studio"`, `Renderer2D/studio_voice.py`): eSpeak NG (GPL-3, from the pip
  package espeakng-loader, installed into pylibs on first use) – formant synthesis from pronunciation rules, no
  recorded voice inside, so nobody else owns the speech; Bengali / Hindi / English, man / woman / child / old
  variants by pitch and rate; sounds robotic. Microsoft Edge voices: Microsoft does not clearly allow them in
  monetised videos (its answer points to paid Azure Speech). Google Cloud TTS: commercial use allowed under its
  terms. The page shows this under the voice choice. Your own recordings (⏺) are always yours.
- *🔔 Clips tab* (`ClipsService`, `Renderer2D/clips.py`): a Subscribe · Like · Share card (logo or initials,
  channel name, a clicked Subscribe button → "subscribed" + sparkles, ringing bell, like, share – drawn icons,
  no YouTube logo; pop / click / chime / bell sounds synthesised; up to 6 of your own sounds mixed at a time and
  volume) → see-through WebM + ProRes 4444 MOV + MP4 on green, ≈ 24 s; and Text to video (title + sentences on
  an animated background, optional voice-over, 16:9 / 9:16 / square) → MP4. Text is drawn by ffmpeg drawtext
  (Bengali / Hindi letters joined correctly – the bundled Pillow has no raqm).
- protobuf is pinned (`StudioPaths.ProtobufPin`, ≥ 4.25.8 < 5) in every pip install into App_Data/pylibs: an
  unpinned install had pulled protobuf 7 in and MediaPipe person detection (Copy a video) had stopped finding people.

**Render speed on this PC (Ryzen 5 5500GT, Radeon RX 550 4 GB), 39 s Full HD video, 938 frames:**

| Cartoon type | Engine | Time |
|---|---|---|
| Bengali 2D / folk tale / comic 2D | Python, 5 processes on the CPU | ≈ 2½ min |
| TV cartoon, comic, storybook (flat) | Blender EEVEE on the RX 550 | ≈ 10 min → **3¾ min** (8 passes instead of 24, 3 processes: 0.20 s / frame) |
| 3D movie, clay (soft shadows) | Blender EEVEE on the RX 550 | ≈ 25 min → **13 min** (10 passes instead of 16, 2 processes: 0.80 s / frame; the card is then fully busy) |
| Realistic people | Blender EEVEE on the RX 550 + MPFB humans | was 5.9 s / frame (≈ 1½ h, shown as "4 h left" at first) → **17½ min** (1.08 s / frame incl. ≈ 3 min setup) |

Realistic people below 🌟 Cinema / 4K: 6 light passes, no ray tracing, half-resolution shadow maps, and smoothing
(subdivision) only on skin and simulated saree cloth – smoothing the 23 other parts (clothes, shoes, teeth, lashes)
was recomputed on one CPU core every frame and cost ≈ 1 s per frame. Cinema and 4K keep the full settings.

Why: one Blender process spends ≈ 1.5 s per frame preparing it on one CPU core while the card waits, and EEVEE's
screen-space ray tracing + 24 light passes cost ≈ 3 s per frame on the RX 550 with no visible gain on skin and
cloth. `BlenderSplit` (BlenderService.cs) runs 2 Blender processes on halves of the frames ("renderRange" in a
copy of plan.json) for videos ≥ 10 s up to Full HD; if that fails it retries with one process on the card before
the CPU (Cycles) fallback. `Studio:BlenderProcesses` = 1 turns it off. Peak card memory with 2 realistic processes:
≈ 3.8 GB of 4 GB.

## 10. Testing

`tests/AnimatedVideoStudio.Tests` (xUnit): asset library (schema, seeding, search, versioning, locking),
lip-sync measurements (Phase 5), QC detectors (Phase 8). Renderer checks: scripted still renders compared against
expectations (`scratchpad` tools used during development become test fixtures).

## 11. Voices without AI, 🎙 My voices and the compact page (2026-11-16)

The user asked that no AI be used anywhere in new work. Voice engines and what they are:

| Engine | What makes the sound | AI? | Monetised videos |
|---|---|---|---|
| `studio` 🗣 Studio voice | eSpeak NG formant rules (`studio_voice.py`), spoken clause by clause with small pitch/speed changes, `?`/`!` intonation, real pauses; softened with plain ffmpeg EQ / de-esser / compressor (`TtsService.StudioVoiceFilter`) | no | yes |
| `myvoice` 🎙 My voices | the studio voice moved to a real sample's pitch, speed and tone colour (`voice_bank.py speak` → rubberband + firequalizer) | no | yes (your samples) |
| ⏺ recorded lines | your real recording; with **🎙 My recordings fit each character** (`FitRecordings`, on) it is shifted to the character's kind of voice (`voice_bank.py fit`: asetrate + rubberband, length unchanged so the lip-sync fits) | no | yes |
| `edge` | Microsoft's neural voices through edge-tts | Microsoft's AI | not clearly allowed |
| `azure` | the same Microsoft neural voices through Azure AI Speech with the user's key (`AzureSpeechKey`, `AzureSpeechRegion`; free F0 tier 500 000 characters a month) | Microsoft's AI | reported allowed |
| `google` | Google WaveNet with the user's key | Google's AI | allowed |

A neural local voice (Kokoro-82M) was tried and removed again because it is AI. Clipchamp has no API, so it can't be
driven from code. Its voices are the same Microsoft neural voices that the `azure` engine reaches.

**🎙 My voices** (`VoiceBankService`, tab `#tab-voices`, `voices.js`): samples live in `App_Data/voices/<12-hex id>/`
(`sample.wav`, `sample.mp3`, `voice.json` with the measured profile). `voice_bank.py analyse` measures:
- pitch, by autocorrelation on 40 ms frames (70–450 Hz, octave errors removed);
- pitch range (p10–p90, in semitones);
- syllables a second, from loudness peaks;
- 1/3-octave long-term spectrum bands (125 Hz – 6.3 kHz).

Kinds have typical pitch and formant factors: man 118 Hz / 1.00, woman 205 / 1.15, boy 255 / 1.25, girl 275 / 1.28,
old man 108 / 0.98, old woman 188 / 1.12. A character gets the sample of its kind, else the same family, else the
first sample, moved to its kind. API:
- `GET/POST /api/voices`
- `POST /api/voices/{id}` (rename or kind)
- `DELETE /api/voices/{id}`
- `POST /api/voices/{id}/try` (new text)
- `POST /api/voices/{id}/fit` (the real sample as another kind)

Measured on a 129 Hz man's sample:
- as girl: 296 Hz (target 301);
- as boy: 276 Hz (target 279);
- the same length, 12.0 s;
- new text spoken at the sample's speed, 4.7 against 4.6 syllables a second.

**Compact page (site.css "compact look (v8)", `layout.js`):**
- base font 14.5 px;
- one slim header row with the tabs;
- a sticky step bar (1 Cartoon type · 2 Settings · 3 Story · 4 Create · 🎥 Create video) that jumps and highlights;
- on/off options as tiles in columns;
- music collapsed;
- short story-start tiles;
- more cartoon-type, character and asset cards per row;
- dialogue lines in one row from 700 px.

Page height at 1366×768:

| Tab | Before | After |
|---|---|---|
| Make a video | 6 043 px | 4 542 px |
| My characters | 8 303 px | 4 228 px |
| Asset library | 4 061 px | 2 637 px |
## 12. Nothing disappears: refresh / restart safe tasks, no automatic page reloads (2026-11-16)

**Why "Copy a video" vanished at 30–40 %:** the copy kept running on the server, but the page lost track of it.
- Visual Studio's browser refresh reloaded the page whenever a file changed, and the progress existed only in the open page.
- When the app was stopped, the copy was cut off and its upload left behind.
- Speech-to-text on a 22-minute video takes several minutes.

**Fixes:**
- **No automatic page reloads.** Program.cs sets `PreventHostingStartupKey`, which keeps Browser Link and browser refresh out; launchSettings has `hotReloadEnabled: false` and `DOTNET_WATCH_SUPPRESS_BROWSER_REFRESH=1`. The page only updates its own fields.
- **Copy a video (`VideoImportService`):**
  - the upload folder name is the id;
  - `title.txt` is kept next to the video;
  - results go to `App_Data/jobs/import-results/<id>.json`;
  - an unknown id whose upload is still there is started again (`TryResume`), and `ResumeLeftovers()` restarts cut-off copies at start-up and deletes uploads older than a day;
  - a graceful stop (`IHostApplicationLifetime`) keeps the upload instead of marking it failed;
  - when another copy is running, the copy says it is waiting.
- **Copy a video (page):**
  - `localStorage` `avs-import` reconnects after a reload and puts a finished copy into the scenes once (`applied`);
  - it keeps asking while the server restarts;
  - after three 404s it reports "lost".
- **Whisper:** for audio longer than 10 minutes, beam 2 (about twice as fast).
- **Clips (`ClipsService`):** `state.json` and `request.json` are kept in the clip folder, and a clip cut off by a restart is made again. clips.js reconnects through `avs-clip-subscribe` and `avs-clip-text`.
- **Improve / DaVinci Resolve tab (`EnhanceService`):** `App_Data/jobs/enhance-tasks/<id>.json` holds the options and state, and a cut-off copy is made again. The page keeps `avs-enh` and `avs-rv`.
- **`GET /api/running`:** video jobs, copies, clips, improved copies and Editing Studio tasks. `tasks.js` shows them as a "⏳" tray in the header; click one to open its tab.

Tested on an isolated site:
- the server was killed at 25 % of a copy; after a restart the copy started again, the reloaded page followed it to 100 %, and 7 scenes and 4 characters were filled in;
- a text clip was reloaded mid-render, followed again and finished.

## 13. Less stiff movement (2026-11-16)

From frame strips of reference.mp4 (8 fps):
- the wave has the upper arm out to the side, the elbow bent, the forearm upright and an open palm rocking from the elbow;
- the body barely moves while talking;
- gesturing hands always show fingers.

Changes:
- **Hand shapes:** `people.py` draws forearm variants `larm_X@open` (open palm with spread fingers) and `larm_X@point` (index finger). `rig.draw_person` uses one when `pose["hand_X"]` asks for it.
- **Wave and point:** the poses follow the reference. They arrive with `back_ease`, a small overshoot that settles. Point keeps an elbow bend.
- **Open palms:** for the explaining gesture, clapping, namaste and celebrating.
- **Arm IK** (`arm_ik`) prefers low elbows. Namaste and clapping put the hands at the top of the chest (`down` 0.02 / 0.08) with the elbows down. Before, the forearms lay flat across the chest at shoulder height, like a robot.
- **Talking and idle head motion:** `drift()`, three unrelated slow waves instead of a steady sine, plus the existing nods on stressed syllables.
**Walking and jumping (same day).** In the reference, people walk facing the camera or at three-quarters, not in side profile, with short steps (about one every 0.5 s), a small bob and the arms by their sides, while the camera follows them.
- `Renderer.front_walk_pose` is used for walk / enter / exit of drawn people (`FRONT_WALK`); babies and monkeys keep the side view, and run / chase keep the side-view run. The legs split forward and back; the swinging leg lifts (`leg_X_dy`) and shortens (`leg_X_sy`), which reads as a bent knee. The body dips with both feet down; the arms sway a little against the legs; a skirt trails. The stride fades in and out with the speed.
- The jump is rebuilt. Crouch: the legs shorten so the feet stay planted, and the arms swing back. In the air: a parabola with the legs tucked, the arms lifting diagonally with soft elbows (celebrate: high, open hands). Landing: knees absorb. One to three jumps.
- Note: the site runs Renderer2D from the build folder (`AppContext.BaseDirectory`), so a test site needs the current scripts copied there.
**Running and other actions (same day).** Compared with reference clips:
- walking toward the camera on a jetty (12:00);
- people sitting cross-legged in a boat (13:20);
- a man thrown down and sitting on the floor, propped on his hands (20:24);
- two men scared, with both hands at the mouth and the body trembling (28:24);
- an angry pointed finger (24:32).

The changes:
- **Run / chase:** the same three-quarter front view (`front_run_pose`): longer, quicker steps with a moment in the air, the knee coming up, bent elbows with the fists pumping in front of the body, and a forward lean. The side-view run is no longer used for drawn people.
- **Fall:** the knees give, the body drops backwards, bumps once and ends sitting on the floor, leaning back on both hands, dazed and shaking the head. Before, the whole stiff body tipped over sideways.
- **Scared:** the hands rise to the mouth and cheeks (`hands_to` down -0.10, gap 2.4: side by side, forearms upright, elbows low) and tremble. Before, they were clasped at the belly; a smaller gap crossed the forearms into an X.
- **Angry:** one fist on the hip, the other hand points at the other person, wagging on the words.
**Fight and dance (same day).**
- **Fight**, modelled on the reference's punch at 28:17. A straight punch drives at the face, holds on the hit with a red star, then pulls back and repeats; the one hit has the head knocked back, a hand at the chest and a wince.
  - `punch_phase()` cycles over 1 s: guard, wind-up 0.15 s, strike 0.08 s (ease-out), hold 0.13 s, retract 0.2 s.
  - Guard: fists by the chin, elbows down (`hands_to` -0.12 / 1.7), knees bent with a light bounce.
  - The fighter steps in to arm's reach of the one in front and aims at the face from both heights (`char_height`).
  - A new `fist` hand variant (`larm_X@fist`); `impact_star()` draws a red and yellow burst at the fist during the hold.
  - `hit_by()` makes the one in front react: head snapped back, pushed back a little, eyes shut, hand to the chest.
- **Dance** (none in the reference):
  - a step-touch on the beat with the knees giving on every beat, a foot lifting and the hips swaying;
  - one hand raised (open) while the other rests on the waist, changing over every two beats;
  - the hands move on straight paths through `arm_ik`, so the arms never pass through a "T";
  - the head tilts toward the raised hand.
**Sitting, crying, laughing (same day).** Reference: cross-legged in the boat with a raised finger while talking (13:20); the villain's laugh with the head tipped back (19:42); the old woman crying with the head bowed (28:08).
- **Sit:** the knees give (`leg_sy`), the body lowers with a little forward lean and settles with a small bounce. Then it breathes and sways slightly. While talking, the right hand comes up by the chin (elbow low) with a raised finger or an open palm. At chest height the forearm lay flat across the chest.
- **Laugh:** bursts of four "ha"s with the head tipped back and the shoulders bobbing, then the body folds forward and breathes in. One hand on the belly; the other opens toward the listener.
- **Cry:** head bowed down into both open hands, held at chin level with the elbows down (raised to the eyes, the elbows stuck out sideways). The body hunches, and sobs come in bursts of three heaves. Every few seconds one hand wipes an eye while the other rests on the chest.
- **Held things:** someone holding a long thing in the right hand (walking stick, oar, gun, sword) keeps it down. A right-hand gesture moves to the left hand, mirrored, and two-hand actions use only the left hand. An old man crying had lifted his stick to his face.
- **Other bodies:** checked on an old woman in a saree, an old man in a dhoti, a round man, a king and a minister walking, jumping, dancing, fighting, sitting, crying and running.
**Talking, nodding, thinking (same day).** In the reference (1:06, 2:12), people talk with the body still and the arms down; on a phrase one hand comes up - an open palm held out toward the listener, a raised finger, or a point at them - holds about 1–2 s and drops.
- **`talk_gesture()`:** a line is taken in phrases of about 3.2 s; 7 in 10 phrases get one gesture, starting on the phrase's first stressed syllable (`act.nods`). It is held up to 1.9 s with a quick `back_ease` rise and a soft fall. Kinds: palm 40 %, finger 20 %, point 20 %, hand to chest 20 %. Lines under 1.3 s get none. The hand moves slightly with the words. The old 3.6 s clockwork cycle is gone.
- **Nod / yes:** two quick, firm nods (down fast, up softer), a pause, again.
- **No / shake:** two or three head turns that slow down, then a pause.
- **Think:** a finger on the chin (`point` hand, elbow low through `arm_ik`), the other arm across the waist under that elbow, the head tilted, the eyes up and to one side and then the other, the finger tapping now and then.
- **Flute:** added to the held things that stay in the right hand (Gopi the cowherd).
**Carrying things and faces (same day).** In the reference people walk with a red cloth bag or a clay pot in the hand, or a torch whose beam lights the road at night.
- **New extras:** `handbag` (bag in the hand), `handi` (clay pot), `torch` and `lantern`, in `Catalog.Extras` and choosable for a character. `Person._carry_sprites` draws them as their own pictures hung from the grip.
- **Drawing:** `Renderer.draw_carry` hangs the object from the left hand: it stays upright and swings behind the arm when walking (`carry_swing`). At night the torch throws a soft beam ahead and down with a pool of light on the ground; the lantern glows and flickers.
- **The carrying arm** (`carry_arm`) hangs straight, swinging little; the torch is held in front. The carrying hand keeps its object during gestures and two-hand actions (crying, clapping, namaste are done with the free hand). Sitting, sleeping and falling hide it.
- **Faces:** the plan's lines now carry the 🎭 `tone`. `face_mood()` makes the speaker show it (angry/shout → angry, happy/excited → happy, sad, scared), from just before the line to 0.6 s after. Listeners react: they smile at happy lines, look worried at angry ones, are frightened by shouting. Without a tone, the eyebrows lift on every other stressed word (new `brows` expression in face.py).
- Testing note: in PowerShell 5.1, pass JSON form fields to curl from a file (`-F "looks=<file"`); inline quotes are stripped.
**Camera and transitions (same day).** Measured on reference.mp4 (scene detection over the first 10 minutes, frames around the cuts, first and last frames of shots):
- every change of shot, place and time of day is a **hard cut**, with no dissolves;
- shots last about 9 s on average;
- the camera is locked off; a few shots open with a slow, eased pan or zoom of about 4 s and then hold.

Changes:
- **`frame()`:** the 0.35 s dissolve between scenes is off (`D = 0`). Only the fade-in at the very start and the fade-out at the end remain.
- **`camera()` / `camera_raw()`:**
  - the hand-held micro-drift is gone, along with the push-in of wide, medium and close shots;
  - the extreme close-up keeps its dramatic creep;
  - the establishing pan or push at a new place (`opening_move`) stays, and so does following people who walk.
- **`_plan_shots()`:**
  - in a dialogue, lines under 3 s that aren't strong get the two-shot that shows both people, and two-shots that follow each other merge into one held shot;
  - longer lines still get medium, over-the-shoulder or close shots, and strong moments the close-up or extreme close-up.
  - Example: 12 s of four lines gives two cuts, not four or five.
- The camera self-test passes (0 failed).
**Lighting and backgrounds (same day).** Compared frame by frame with the reference (the station at night, the night road, the forest, rooms):
- **Day (story palette):** a clear blue sky down to a light blue horizon, richer greens, warm earth, and only a little ground haze by day (0.18). The old cream horizon and pale fog looked foggy and washed out.
- **Night:**
  - the haze is darker, and two of three hut windows glow;
  - the village gets a bamboo-pole lamp (`Painter.pole_lamp`): a bulb under a tin shade, a warm cone, a small glow, and a pool of light on the ground (`Painter.pools`);
  - outdoors at night and evening, the ground is lit in soft pools where the characters stand and under big lamps, and stays darker toward the edges.
- **Evening:** a soft, low sun glow behind the far trees instead of a hard orange disc.
- **Rooms:** damp stains, small bare-brick patches high and to the side, and lamp-lit falloff to dark corners at night. The cast shadow on the wall is soft and faint (alpha 0.26, more blur).
- **Vignette:** mild (`(x-140)*0.5`; it was `(x-120)*0.9`).
- The camera self-test passes (0 failed).
**Sound effects and music (same day).** Measured on the reference's first 4 minutes (100 ms windows): the sound is never silent (8 % of windows below -40 dB); the quietest tenth sits about 27 dB under the speech peaks; the bed is weighted to the low frequencies and tonal - a soft music score plus ambience runs under everything.

- **🎼 `Renderer2D/score.py`:** the studio's own background score, synthesised in numpy with no AI, recordings or samples. Option `Score` (`score` in the form, on).
  - Moods (`VideoPipeline.SceneMood`):
    - tense: fight, scared, chase or angry, an angry, shouted or scared tone, a spooky time, or a haunted place;
    - sad: crying or a sad tone;
    - happy: laughing, celebrating, dancing or jumping, or a happy tone;
    - otherwise by the time of day.
  - Music:
    - a tanpura drone (Pa, Sa', Sa', Sa with jawari bloom);
    - pads;
    - bansuri-like phrases with meend and vibrato in Bhupali by day, Yaman in the evening, a dark scale at night and Bhairavi when sad, played only in the pauses between lines;
    - a heartbeat pulse with a tremolo cluster when tense.
  - Mixing: a 1.2 s cross-fade between moods, reverb, -8 dB under every spoken line, and the bed level set 29 dB under the voices' p90 RMS.
  - Skipped when your own song plays under the whole video; scenes with your dance song get no score.
  - Timing: 12 s of video takes about 4 s. The dip under speech uses a cumulative-sum running average (a direct convolution took minutes).
  - Measured on a test video: speech p90 -11.4 dB, median -15.1, p10 -34.9 (reference -10.5 / -16.6 / -37.9) before the 3 dB lowering.
- **🔊 Natural effects for the 2D style:** `render2d.collect_sfx` writes `sfx.json` with the exact moments from the same motion the frames show:
  - footsteps on every footfall (`step` on dirt, `step_in` on a floor, `run_` variants), 0.40 s apart when walking;
  - jump swish and landing, fall swish and body thump, sitting down;
  - punch hits (a swish when nobody is in reach), claps, and dance steps on the beat.
  - `SfxService.Make` adds the natural sounds: a soft heel thump and scuff, thuds with dust, a punch slap and thump, a hand clap, a cloth swish. Every one is slightly different.
  - The 3D cartoon styles keep the cartoon set.
- **Tests:** `tests/SoundTests.cs`.
**Picture quality and colour (same day).** Measured on 60 night frames of reference.mp4 (a frame every 25 s; the reference is almost all night) against our frames (`scratchpad/colstats.py`: luma, contrast, p2/p98 levels, saturation, R-B warmth, green tint, edge energy):
- **Problems found:** our nights had lifted blacks, dull highlights, too little contrast, too much colour and an orange cast; our night rooms were bright warm brown.
- **`Renderer.grade()` / `GRADES`:** a per-time-of-day grade of the finished frame (and the editing layers) - black point, white point, gamma, saturation, R/G/B gains:
  - night: deeper blacks, brighter highlights, about 12 % less colour, neutral balance;
  - rooms at night (`night_in`): dim, greyish and grimy;
  - evening: lightly firmed;
  - day: real blacks again, less green, slightly warmer.
- **Night room walls** are painted a darker, greyer earth (88, 76, 64).
- **The finishing touch (`PolishGrade`)** adds only +3 % colour (it was +10 %), because the renderer grades.

| | Reference | Before | After |
|---|---|---|---|
| Luma | 0.178 | 0.190 | 0.173 |
| Contrast | 0.124 | 0.088 | 0.119 |
| Black p2 | 0.038 | 0.070 | 0.036 |
| White p98 | 0.537 | 0.401 | 0.477 |
| Saturation | 0.407 | 0.471 | 0.429 |
| R-B | +1.3 | +4.8 | -0.8 |

Night rooms: luma 0.31 → 0.20, black p2 0.09 → 0.034, saturation 0.54 → 0.33.
**Character design and faces (same day).** Compared with close-ups of the reference's men (1:10, 4:16, 2:28), old man (6:24), women and ghosts:
- **Grown men** (`story_adult`):
  - a longer nose (`nose` 1.18): the bridge line starts between the brows, with a rounded tip highlight and a nostril wing;
  - smaller, darker irises (`iris_k` 0.8, `iris` (52, 32, 22)) and heavier brows (5.6);
  - no line under the eyes (it read as tired bags); softer cheek folds.
- **Moustache** (`face.draw_mustache`): thick and bushy, drooping past the mouth corners, with hair strokes (it was a thin pencil line).
- **Shoulders:**
  - the torso's shoulder line slopes from the neck to a rounded shoulder;
  - the top of each upper arm is high on the body side and rounds down outside (it was the other way round and stuck up like a shoulder pad);
  - sleeves are inked only down the sides and the hem, with no "lid" across the top.
  - Checked in the rest, wave, point and explain poses.
- **Old men:** the white side fringe is fluffy and tufted, not smooth ovals.
- Women, children and the comic caricature look are unchanged.
## 14. ✨ Auto design: the computer decides places, characters and objects from the story (2026-11-16)

The user's rule: "if I did not choose, the computer decides from the story; what I add by hand stays". No AI (section 11): word lists and rules in English, Hindi and Bengali.

- **Page:** the `#autoBar` above the scene cards (`index.html`, `app.js` "✨ Auto design") has three switches for the whole story (places & time, characters, objects). They set every scene's `bg` / `time` = `auto`, `autoCast`, `autoProps`; a mixed story shows the box as indeterminate. Switching a part off calls `freezeAuto()`: the last `/api/plan` choices become ordinary chips / places, so nothing vanishes. The scene cards keep their own ✨ Auto chips. The built-in examples load with Auto on; saved stories and copied videos come back as saved.
- **Script tags:** `toScript()` always writes `[cast=auto, …]` / `[cast=none]` and the same for `[props=…]`. The server reads a missing tag as auto, a tag without `auto` as "only what is listed" (so old videos re-render the same).
- **Characters** (`StoryToScenes.ReadCast` / `PeopleIn` / `LookFor`, used by `ScenePlanner.Plan`): the script is read once for the whole story (`BuildEntities`), so a role word in a later scene is the named person of an earlier one. `Mentions` drops the shorter of two overlapping words (राजकुमारी is not the prince) and a role word right before a name ("his sister Tuni"). `DesignFromStory` gives new characters: traits from the three words before a mention (old / fat / tall / little → body, poor / rich → clothes, huge → size), the things the sentences about them say they hold or wear (`CarryWords` + `HoldWords`; "He …" goes to the person before), and a woman's body for a woman's name (`FemaleNames`, titles, she / her). `ScenePlanner.MakeAdHoc` → `Design` dresses each role (25 new roles in `StoryToScenes.Roles`).
- **Objects:** `KeywordDetector.Props` returns them in the order the text names them and matches phrases of several words; `ScenePlanner` reads the narration (dialogue only when a scene has none), skips what the place has (`BackgroundHas`, incl. outdoor things inside rooms) or the sky has (`SkyHas`: the night's moon, the evening's sun), and fills up to `MaxAutoProps` = 4.
- **Places:** `StoryToScenes.PlaceFromWords` – the first place named; new: jungle (dense / deep forest), haunted (graveyard / শ্মশান), field (farm / खेत / ক্ষেত).
- **Drawing:** 20 story objects in `Renderer2D/scenery.py` (`STORY_PROPS`, `_sp_*`), in `Catalog.Props`; the Blender scripts skip names they do not know. Objects placed "auto" take turns on `AUTO_SLOTS` so they no longer cover each other.
- **Tests:** `StoryToScenesTests` "Auto_…" (whole-story cast, designs in three languages, objects in order, none / auto tags, catalogue ↔ renderer).
- **Limits:** no invented dialogue, no meaning beyond the word lists; a carried lantern / torch is drawn in every scene of that character.

## 15. Comic look measured against reference4.mp4, faster videos, no AI in the lip-sync (2026-11-16)

A 61 s original Bengali story (three designed characters, four places, studio voice) was made in the comic type and laid next to reference4.mp4 (`App_Data/compare/side-by-side-reference4.mp4`). 📊 Compare: 65 / 100.

- **Comic characters** (`people.py`, `face.py`, only when `LOOK == "comic"`): head `COMIC_HEAD` 1.42 → 2.05 and shorter legs (0.40); a round chubby head outline (`face_outline`, flag `flat`); big round white eyes with a small iris and a flat lid for half-closed / angry (`draw_eye`); a bigger nose; no cel shadow on face or nose; wider, taller mouths; clothes in clear colours (`_vivid`, `COMIC_CLOTH`: dull or brown cloth becomes one strong colour picked from the character's name). The shawl is two ends hanging from the neck instead of a bib (all looks).
- **Comic scenery** (`scenery.set_look`): green grass by day, a bright orange evening, blue water.
- **Speed** (61 s video at 1280×720 on the Ryzen 5 5500GT: 223 s → 75 s):
  - lip-sync runs with `--no-whisper` (`LipSyncService`): syllable rules + the voice's loudness only. 84 s → under 1 s, and no neural model is used any more;
  - sprites are resampled bilinear (`rig.RESAMPLE`), the scaled background is kept while the camera stands still and pre-shrunk for wide shots (`Renderer.sample_bg`): 182 → 50 ms a frame in one process; drawing 97 s → 49 s.
- **Auto reads every word:** the "explain your video" box is read with the script for who is who and how they look; "old" right before a person is a description, not a second person; what the narration says someone does (sat, walked) also applies to speakers; a movement word inside a spoken line no longer moves the whole scene; the one seated in a palace sits in the middle at the throne.
- **Still apart from reference4** (measured / seen): the reference cuts about twice as often (17.5 against 9.8 shots a minute), has softer colours (48 against 64) and less constant movement; its bodies are hand-drawn round shapes with side-view runs and its backgrounds are painted in more detail.

## 16. Sitting, walking, clearer studio voice, ⏹ Stop everything (2026-11-16)

- **Sitting** (`people._lap`, `render2d` sit pose + `draw_actor`): the folded legs are a real cross-legged lap - knees out wide, thigh and shin lines, a foot under each knee, a soft ground shadow - sized from hips and shoulders (`lap_h`), not from the leg length. The body goes down only until that lap rests on the ground, and what hangs below the hips of the standing drawing (a saree's skirt) is cut at the ground line. Before, the legs were one small cushion and the person looked sunk into a hole.
- **Walking** (`front_walk_pose`): wider leg swing (0.34), the lifted leg clearly shortened (reads as a bent knee), arms swinging, more bob.
- **Studio voice**: about 15 % slower and a 30 ms gap between words (`TtsService.StudioVoice`, `studio_voice.py`). It stays a rule-based voice; a real-sounding one needs the user's own recording (⏺ / 🎙 My voices) or the Microsoft Edge voices (the form's default; made by Microsoft's AI, free, no subscription).
- **⏹ Stop everything / ✕ per task** (`tasks.js`, `POST /api/running/stop-all`, `POST /api/running/{kind}/{id}/stop`): the header tray always shows "⏹ Stop everything"; every task has its own ✕ (also a copied video whose Cancel box is not on the page any more). Stop-all stops every queued / running / paused video, import, clip, improved copy and export, then ends every tool with `ToolRunner.KillAll` and `ChildProcessGuard.KillAll` (`TerminateJobObject`: also child processes whose parent already ended).
- **Realistic people (Blender 3D) speed**: not changed. On the Radeon RX 550 it draws about one frame every 1.5 s at Full HD; the 2D types are about 15× faster.
- Testing note: a second copy of the site must not share `App_Data` with the running one (it would pick up its unfinished jobs) - use its own content root.

## 17. Second comparison with reference4.mp4 (2026-11-16, late)

The same 70 s story, comic type, Edge voice, made in 85 s. 📊 Compare 65 → 90 / 100.

- **Cutting like the reference** (`Stage._plan_shots`, comic look only): short exchanges cut to the speaker instead of holding the two-shot; a line longer than 4.4 s is cut speaker → the listener's face (reaction shot) → speaker closer. Shot changes 9.8 → 16.3 a minute (reference 17.5).
- **Colour** (`Renderer.grade`, comic look): saturation × 0.84, a touch cooler; cloth colours a little softer (`_vivid`, `COMIC_CLOTH`). Colour strength 64 → 55 (reference 48), warmth 25 → 18 (reference 16).
- **Bodies / skin**: rounder comic waist, hips and shoulders; designed characters get lighter, warmer skin tones (`ScenePlanner.Design`).
- **Still apart** (the score does not measure drawing quality): the reference's bodies and backgrounds are hand-painted with more detail, its people run in side view, and it has less constant movement on screen (1.0 against our 2.8).

## 18. Round, light-skinned comic people (2026-11-16, third comparison with reference4.mp4)

Comic look only (`people.py`): the body is as wide as the big head (shoulders × 1.30, waist × 1.78 for men / 1.50 women, hips × 1.34; the fat bodies a little less extra), arms 32 % thicker, skin lifted toward a light warm peach (55 %), no cel-shadow strip on the clothes, and the three-quarter turn halved (`apply_turn(0.25)`) so a round body is not squeezed thin on one side. 📊 Compare 89 / 100 (pacing, colour, warmth and brightness all "close"; movement on screen and line detail still higher than the reference). Not done: a side-view walk / run, hand-painted detail in the backgrounds.

## 19. Side-view walk / run, bigger mouths, fuller countryside for the comic look (2026-11-16, fourth comparison)

- **Side-view walk and run** (`Renderer.side_walk`, `profile2d.ProfilePerson.comic`): in the comic look drawn people travel in side view like reference4 - the existing profile walker (thigh, shin and foot with a bending knee, feet that do not slide, arms against the legs) now has the caricature's side: round belly, chubby round head, one big round eye, big nose, flat colours, thicker arms and legs. The other looks keep the three-quarter front walk.
- **Mouths** (`people._face_params`): comic mouths 1.8× wide and 1.55× tall.
- **Countryside** (`scenery._outdoor`, comic day / evening): palms, round trees and far huts along the horizon; wild flowers and grass tufts on the ground.
- 📊 Compare 87 / 100 (the detail added to the ground raised "line detail", which the reference has less of; pacing 17.2 against 17.5 shots a minute). 70 s video in 93 s.
- Still apart: hand-painted backgrounds, softer hand-drawn bodies, less constant movement.

## 20. Turning between the side view and the front view; calmer standing (2026-11-16, fifth comparison)

- **Turn** (`Renderer.turn_k`, comic look): where a side-view walk meets standing, the drawing narrows to a sliver and opens again as the other view over 0.13 s each way (a paper-puppet turn) instead of one view jumping to the other between two frames. The side-view head is 14 % larger so both views have the same head size.
- **Calmer standing** (comic look): the weight shift is 35 % and the idle / talking head drift 40 % of the other looks' - the reference's people hold still.
- 📊 Compare 87 / 100, unchanged: "movement on screen" stayed at 3.0 against the reference's 1.0, so the idle sway was not what the measure sees (more likely the walking shots, the gestures and the larger share of the picture our characters fill). Not followed up.

## 21. Acting faces, stress-timed hands, composed cartoon music with a mood choice (2026-11-16, night)

**Less robotic talking (comic look), from 12 fps strips of reference4.mp4** - there the body holds still while the face acts:
- `face.COMIC_SHAPES`: the lip-sync mouths are big and clearly different per sound (wide toothy grin, tall open, small round, tongue up), corners up while talking.
- `Renderer.pose`: with every phrase (2.4 s) the speaker's head takes a new small tilt / lean, moves there in 0.2 s and holds it; the expression changes per phrase (plain, brows up, smile); the gesturing hand no longer wobbles on a steady sine - it flicks on the stressed words (`nod_at`) and holds.

**🎵 Music** (`score.py`, `VideoPipeline.SceneMood(scene, style, choice)`):
- New composed moods for the bright looks (comic, folk tale): `playful`, `chase`, `royal`, `sneaky` - a plucked tune built like a song (A A' B A'), a plucked bass and hand drums (`groove_layer`, `tune`, `pluck`, `drum`), all synthesised from sines and noise: no recordings, no samples, no AI. They sit 21 dB under the voices (the night-story bed stays at 29 dB) and dip under every line.
- Auto picks per scene: chase / fight / run → `chase`; a palace → `royal`; anger / fear → `sneaky`; sad and night keep their music; anything else → `playful`. The night-story look keeps its drone-and-flute bed.
- The form's 🎵 box has "Music made by the studio": ✨ Auto, eleven moods, or off (`scoreMood` → `VideoRequest.ScoreMood`), next to the upload of your own song, which now plays under the whole video by default.
- Not checked by ear: the music was verified to render, to change with the scenes and to stay under the voices; how pleasant the tunes sound is for the user to judge.

## 22. Music volume and "None"; a sweeter finish on every made voice (2026-11-16, night)

- **🎚 Music** (`index.html` 🎵 box, `VideoRequest.ScoreVolume`, `VideoPipeline`): "Background music volume" 0–250 % (100 = normal) is applied when the studio's music is mixed in; the mood list has "🔇 None – no background music in this video" right under Auto (the old tick box in the options row is gone - the list replaces it). Checked: a video made with None has no studio music.
- **🍯 Voices** (`TtsService.EdgeVoice`, `Prosody.SweetFilter`, applied where each voice line becomes a WAV): a storyteller's delivery (narrator / woman 5 % slower and 4 Hz brighter, man 4 % slower) and a radio-style finish on every made voice - rumble off, chest warmth, presence around 3 kHz, air, de-esser, gentle compression, a touch of small room. Children are made smaller with a formant-shifting pitch change (rubberband ×1.15 girl, ×1.09 boy) instead of only a higher note; old voices ×0.95 with a slight tremble and slower. Same loudness as before (measured -22 dB mean against -23 dB). Your own recordings, the eSpeak studio voice and 🎙 My voices are not touched.
- Before / after samples of the six voice kinds: `App_Data/compare/voice-samples`. Not judged by ear by the assistant - the user decides whether they are sweeter.
- Limit: the free Edge service has one man's and one woman's voice per language (Bengali: Bashkar, Tanishaa; Hindi: Madhur, Swara); boy, girl and the old voices are made from those two.

## 23. The voices measured against reference4.mp4's voice track (2026-11-16, late night)

The user found every made voice "like a robot" and asked for the reference's professional sound. The reference's voices are human actors; a text-to-speech voice cannot act a line. What could be measured and matched (`voice_measure.py` in the session scratchpad: tone balance by band, pitch, pitch range, syllables a second, dynamics; two 60 s pieces of reference4 against our voices):

| | 1.25–2.5 kHz | 2.5–5 kHz | syllables / s | soft-to-loud |
|---|---|---|---|---|
| reference4 | −9.1 … −9.4 dB | −11.1 … −13.7 dB | 5.3 | 10–12 dB |
| Edge woman, plain | −10.8 | −14.8 | 6.4 | 11.8 |
| Edge man, plain | −13.5 | −16.0 | 6.7 | 11.6 |
| Edge woman, finished | −11.0 | −13.3 | 5.9 | 7.8 |
| Edge man, finished | −11.4 | −13.7 | 5.9 | 11.0 |

- `Prosody.SweetFilter` ("sw4") is set from that: presence up at 1.8 and 3.5 kHz (more on the men), the men's boom under 160 Hz down, firmer compression, a de-esser, quiet room reflections; `TtsService.EdgeVoice` speaks 9 % slower. (An earlier "smooth" version cut the highs - the measurement showed that went away from the reference, so it was dropped.)
- New engine **edgechat** ("Microsoft conversational voices": Ava, Emma, Brian; same free service, falls back to the language's own voice when one will not speak a line). Measured in Bengali their pitch moves less than the Bengali voices' (7.6–8 semitones against 11–12), so the language's own voices stay the default.
- The music's low end is lighter (drum, bass and drone levels down): our mix had far more energy under 160 Hz than the reference.
- Samples: `App_Data/compare/voice-samples` (BEFORE, v3-like-reference, CONVERSATIONAL for six voice kinds). Two test videos: `our-comic-test-video.mp4` and `our-comic-test-video-conversational-voices.mp4`.
- Not possible with any made voice: an actor's performance (laughing inside a word, shouting, comic timing). The way to that is the user's own recordings (⏺ per line, fitted to the character's kind of voice).

## 24. Narrator and character lines in turn; Auto reads every text box; rename / delete in the library (2026-11-17)

- **Lines of a scene** (`app.js` scene card): two buttons, "＋ 🎙 Narrator line" and "＋ 🗣 Character line", and ↑ ↓ on every line, so narrator → character → narrator in any order is one click each. The "who speaks" box lists the narrator, the scene's people, every other library character and "✏ Another name…" (any new name: the computer designs that person); whoever is given a line joins the scene.
- **Auto reads every box** (`StoryToScenes.PlainNames`, `ScenePlanner`): a person is anyone the story names - names on the name lists (`MaleNames`, `FemaleNames`; Latin, Devanagari, Bengali), and words standing where only a name can stand ("Bimal said", "said Bimal", "बिमल ने कहा", "বিমল বলল"). What people SAY is read too: who and what a spoken line names joins the scene ("Mother, the monster is coming!" brings the mother and the monster). A library character written in other letters is the same person (`Skeleton`: भोलू = ভোলু = Bholu), not a second one.
- **Asset library** (`assets.js`, `POST /api/assets/rename`, `POST /api/assets/delete`): ✏ Rename and 🗑 Delete on characters and on your imported files, 🎨 Edit look & voice on characters (opens the character editor). A deleted built-in character goes back to its original look. Built-in places and objects are drawn by the studio's code under fixed names: they can't be renamed or deleted (the page says so).
- Limits: a name that is neither on the lists nor next to a "said"-word is not recognised (give it a line, or add it with ✏ Another name…); a person only talked about also appears in the scene - switch Auto off on that card to take them out.

## 25. ▶ Listen buttons, deleting clips, less processing on the changed voices (2026-11-17)

- **▶ Listen** (`listen.js`, `GET /api/score/preview?mood=`, `GET /api/voices/sample?engine=&voice=&language=`): next to "Music made by the studio" (a 16 s sample of the chosen mood), next to "Narrator voice", and a new "Try a character's voice" box (man, woman, girl, boy, old man, old woman) with the chosen voice engine and language. The server makes a sample once (`App_Data/jobs/listen`) and keeps it; a second click stops it.
- **🗑 Clips** (`clips.js`, `ClipsService.List` / `Delete`, `GET /api/clips`, `DELETE /api/clips/{id}`): the Clips tab lists every clip made, each with its downloads and Delete (the folder with its files goes; a clip still being made is refused).
- **Voices ("sw5")**: the user still heard a machine in a few voices - the ones the studio changes most. Removed: the short room echoes (all voices), the tremble on the old voices, most of the pitch change on the children (now raised mainly by the voice service: girl +24 Hz, boy +14 Hz, with a small ×1.05 / ×1.03 change of size here) and the pitch change on the old voices (slower and lower by the service only). Compression is gentler (2.2 : 1). New samples: `App_Data/compare/voice-samples/*-v4-natural.mp3`.
- The script and style files in `index.html` have new version numbers (`?v=`) so the browser loads the changed pages instead of its stored copies.

## 26. 📝 Video → script tab (2026-11-17)

Upload a video; what is said in it becomes text by speaker and by scene (no scene longer than 30 s); edit it, export everything as one .txt, or send it to the scene cards.

- **Files:** `PhotoAnalysis/video_script.py` (the analysis), `Services/VideoScriptService.cs` (task, progress, cancel, found again after a refresh, started again after a restart; the upload is deleted when the text is ready), `Program.cs` (`POST /api/video-script`, `GET /api/video-script/{id}`, `POST …/cancel`; in the ⏳ tray and in ⏹ Stop everything as kind `script`), `wwwroot/js/transcript.js` + the `tab-transcript` page.
- **Words:** faster-whisper "small", offline, the same install as "Copy a video" (a speech-recognition model - the one place this feature cannot be done by rules). Word timestamps cut the speech into pieces at pauses, sentence ends and after 9 s. The voice-activity filter is off: under background music it dropped about half of the speech. The language is chosen on the page (better than "auto", which guessed wrong on a test).
- **Speakers (no model):** per piece the median pitch (autocorrelation) and the colour of the voice (14 log bands, 150–6000 Hz, level removed); the pieces are joined closest-first until the closest two groups are more than 1.15 apart (3 semitones = 1 step, plus the mean band difference in standard deviations); at most 5 voices; a voice heard only once or twice joins its nearest. The voice that talks most in long sentences is named "Narrator". Tested on the studio's own video: the woman narrator and the men's voice came out as different speakers; three men spoken by one voice came out as one, as they must.
- **Scenes:** a new scene at a picture cut (ffmpeg `select=gt(scene,0.30)`) when the scene is at least 5 s old, and always before 30 s; scenes under 6 s join a neighbour when that stays within 30 s. Each scene gets a suggested place / time from its words (`StoryToScenes.PlaceFromWords`).
- **Page:** speakers (name, kind of character), scenes (place, time, lines with speaker and text, add / delete), "⬇ Export all as .txt" (scene by scene, UTF-8 with BOM), "🎬 Make my own animation from this" (`script:load` → the scene cards with ✨ Auto on; the speakers' kinds go along as stand-in bodies). The script being edited is kept in the browser.
- **Measured limits:** about 2 × the video's length to read it on this PC (77 s video: 110–195 s). On a 77 s test video with music under the voices the recogniser caught only part of the lines and a different part on each run, so the text has to be read and completed by hand. Similar voices come out as one speaker. A bigger Whisper model ("medium", 1.5 GB) would catch more and take about three times as long - not installed.

## 27. Voice per line, named voices, copy options, sample-video list (2026-11-17)

- **🔊 Voice per line.** Every narrator / character line on a scene card has its own voice select and ▶ beside the
  speaker (`lineVoice`, `lineVoicePlay` in `wwwroot/js/app.js`). Script syntax: `Narrator (male): …`,
  `Raju (wave, happy, voice=brian): …` – parsed in `ScenePlanner` (lines with their own voice are not touched by the
  `[voice=…]` / form override). Auto = the narrator voice from the settings / the character's own voice.
- **Named voices** `ava`, `emma`, `brian`, `andrew` (`Catalog.NamedVoices`, `Catalog.VoiceKind`): spoken by the
  Microsoft engines whatever engine variant is chosen; the other engines (studio, my voices, Azure, Google) use the
  voice's kind (woman / man). `Prosody.SweetFilter` finishes them like their kind.
- **Samples**: `wwwroot/voice-samples/*.mp3` (the user's chosen candidates) are what `/api/voices/sample` plays for
  those voices in Hindi / Bengali; everything else is made on demand as before.
- **Copy a video → new names / looks / places** (`VideoImportService.CopyOptions`, kept in `copy-options.json` beside
  the upload so a restart copies the same way): names from a per-language list, `GiveNewLook` (body type kept, clothes /
  colours / hair from the studio), `OtherPlace` (a place of the same kind). Form fields `newNames`, `newLooks`,
  `newScenes` ("off" = keep).
- **Sample videos**: no upload / delete buttons on the style cards; one list `#styleSampleBar` (`renderSampleBar`) with
  a 🗑 per sample and a single "＋ Add …" button.
- Auto: times of day, weather and counting words are never people ("Evening came to the village").

## 28. Type of cartoon: delete a type, follow the sample video (2026-11-17)

- **🗑 Delete on every type card**: hidden types are kept in `App_Data/hidden-styles.json` (`GET/POST /api/style-hidden`);
  "↺ Show all types" under the cards brings them back; the last type cannot be deleted.
- **🎞 The sample video sets the look.** `Renderer2D/style_match.py measure` looks at 30 pictures spread over the whole
  uploaded video and writes `App_Data/stylesamples/<type>.look.json` (middle values of brightness, contrast, colour
  strength, warmth, share of dark outline). `StyleSampleStore.MeasureAsync` runs it after an upload (and once at start
  for older samples); `VideoPipeline.BlenderPlan` passes it as `sampleLook`. In `render2d.py`: `draw.INK_K` is scaled
  by `style_match.ink_k`, and `Scene.sample_matrix` works out ONE colour matrix per scene from a finished picture of
  that scene (`matrix_for`, self-correcting, clamped; night scenes keep their darkness) - the same in every render
  process, so nothing flickers. Measured with reference4.mp4 as the comic sample: luma 135→131 (sample 131), warmth
  −22→+5 (sample +50, clamped), saturation 133→128 (sample 122).
- Not copied (would need AI): the sample's character shapes, backgrounds and way of moving.

## 29. Auto mode: one person per name, nobody invented, no half people at the edge (2026-11-17)

Found by making a Bengali, a Hindi and an English story with everything on Auto and looking at the frames.

- **One person per name** (`StoryToScenes.NameKey` / `SameName`, `ScenePlanner.Resolve`): a speaker written `Ramu:` and
  the `রামু` / `रामू` of the narration were two characters standing side by side. A name is now compared by how it
  sounds (consonants + every vowel but the plain "a"), so Ramu = রামু, Mina = মিনা = Meena, but Mina ≠ Moni (the old
  consonant-only `Skeleton` turned মিনা into the library's Moni). The story's description ("a poor farmer") reaches
  the speaker too (`LookFor`).
- **Words that are nobody**: "কথা বলল", "হেসে বলল", "फिर बोला", "Gold was …" no longer become people (`NotSpeakers`,
  `CanBeName`, the lower-case check in `PlainNames`). "বুড়ো সাধু" is the sage, not an extra old man (a role word of a
  library character named as a speaker now belongs to that character).
- **Only talked about = not there** (`PeopleSpokenTo`): with narration in a scene, a spoken line brings somebody only
  when it speaks to them ("Mother, …") or says they are here / coming. "A sage gave it to me", "my son", "sell your
  cow" add nobody.
- **Who moves**: the one named right before the movement word does it ("Ramu met an old sage sitting…" seats the sage).
  A denied feeling ("no more sorrow", "দুঃখ নেই", "डरो मत") makes nobody cry.
- **Place and time** come from what the narrator tells before what people say; "at night … returned home" is the room
  at night instead of the last scene's forest.
- **Camera** (`Renderer.clean_edges`): a shot on one character slides sideways (the target keeps a quarter of the
  width on each side) until no neighbour is sliced in half by the edge of the picture; the over-the-shoulder partner
  is still cut on purpose.
- Lip-sync measured on the test video: mouth track and voice agree 91 % of the time at 0 ms shift, picture and sound
  of the MP4 are aligned (10 ms). Tests: `StoryToScenesTests` "Auto_a_speaker…", "Auto_who_is_only_talked_about…",
  "Name_key…".

## 30. Comic type made through the website and laid next to reference4.mp4 (2026-11-17)

A 75 s Bengali story (four places, five characters, everything on Auto) made as `comic2d`; 📊 Compare with reference4:
91 / 100 (pacing, brightness, contrast, colour, warmth, loudness "close"; movement on screen 1.8 against 1.0 and line
detail 14 against 9 still "more"). Seen in the frames and fixed:
- **Eyes looked like spectacles** (`face.draw_face_base`, flat look): the nose's closed outline ran up between the eyes
  and joined them. The nose is now a round tip inked only around its sides and bottom, like the reference.
- **Cap** (`people.py`): the peak was one thin spike beside the head - now a real shape.
- **Grey box on white sleeves** (`people.py`): the cel-shadow strip is left out in the flat comic look.
- **Seated close-up cut the head off** (`Renderer.camera_raw`): the camera went down by a fixed 0.8 of the leg; it
  now goes down exactly as far as the sit pose does. A standing neighbour beside a seated target is kept out of the
  picture where the slide allows (`clean_edges`).
- **Tiger / lion** (`animals2d.QUAD`): hip-high beside a man instead of cat-sized.
- **"দৌড়ে যাচ্ছিল" is a run** (`StoryToScenes.ExtraActions`: running is checked before walking).
- Fewer flowers / tufts added on the comic ground (150 → 45); the measure did not move (the ground's own grass blades
  remain).
- Still apart from reference4: its people are hand-drawn round bodies (ours are boxier, the fat merchant is not fat
  enough), a king sits on his throne (ours sits cross-legged in front of it), a seated person between two standing
  ones still shows part of a neighbour.

## 31. Realistic people: faster, same picture (2026-11-17)

Asked: a 90 s video took about 3 hours. Measured here with a 90 s story (7 characters, 5 scenes, Full HD, the
default settings, website started in the Windows session): 52 min before (5.3 min preparation + 1.25 s a frame with
two Blender processes). After: about 30 min (5 min + 0.70 s a frame). Nothing about the picture was lowered.

- **People who are not in the scene are left out of its frames** (`make_realistic.py hide_offstage`): they were only
  parked far away, and Blender still worked out skeleton, skin smoothing, clothes and face shapes of all 7 for every
  frame. Their meshes now get `hide_render` / `hide_viewport` keys for exactly the frames they are off stage.
- **Cloth**: a Blender process no longer simulates the sarees of scenes that are over before its first frame.
- **A stopped try no longer throws the video away** (`RealisticService.RenderAsync`, plan flag `keepFrames`): when
  one of the two Blender processes stops half-way (the card's 4 GB were full: two realistic processes use about
  1.7 GB each, the desktop and browsers the rest), the whole frames are kept (`DropBrokenFrames` checks each PNG's
  end) and only the missing ones are drawn. Before, every try began again at frame 1.
- **The graphics card is not given up for 6 hours after one hiccup** (`RealisticService`, `BlenderService`): a way
  that drew frames is tried first again for the next video. Before, one failure sent every video of the next 6
  hours to Cycles on the processor (about 5× slower) - the likely reason for 3-hour videos.
- Tested: one Blender process killed at 78 / 389 frames → "Continuing: 78 of 389 frames are already drawn", the
  other 311 drawn on the card, video complete.
- Not changed (would cost quality): light passes, smoothing on skin, shadow settings, resolution. Not possible on
  this card: a third Blender process (memory). 🌟 Cinema / 4K stay much slower by design. The 2D types make the same
  90 s in a few minutes.

## 32. 👁 Live preview while a video is being made (2026-11-17)

Asked: see the video while it is generated, to check that the right animation is being made.

- **Server** (`Services/LivePreview.cs`, mapped by `app.MapLivePreview()`): it only reads the finished pictures in the
  job's work folder (`jobs/<id>/frames/frame_NNNNN.png`).
  - `GET /api/jobs/{id}/live` – how many pictures are drawn, the newest one, the drawn stretches (two Blender
    processes draw two parts of the video at once, so there can be several), whether the voices are there.
  - `GET /api/jobs/{id}/live/frame/{n}` – one drawn picture.
  - `GET /api/jobs/{id}/live/clip?from=n` – the drawn stretch from that picture as a small MP4 (480p, the voices
    from `full.wav` at the right moment, at most a minute; ffmpeg, kept in `jobs/<id>/live`, about 2 s to make).
- **Page** (`wwwroot/js/livepreview.js`, slot `data-live` in `jobCard`): every running video's card shows the newest
  picture (changes every 3 s) with its place in the video, and "▶ 0:00–0:12" buttons that play what is drawn so far
  with the voices - so characters, place, movement and lip-sync can be checked after the first seconds, and the video
  stopped (⏹) if it is wrong. The box is its own element that is put back after every redraw of the list, so the
  picture does not flicker and a playing clip keeps playing. No page reload.
- Works for every cartoon type (2D and Blender). Tested on a running comic video: picture served, a 9 s clip with
  sound made in 1.8 s, the render went on undisturbed; seen on the page in headless Edge.
- The clip has the voices only (music, sound effects and the finishing touch are added when the video is joined).

## 33. ⚙ Settings: API keys on the page; 📄 a log file per video (2026-11-17)

**🔑 API keys** (`Services/StudioSettings.cs` `ApiKeyStore`, `wwwroot/js/settings.js`, button "⚙ Settings" in the status bar,
or the address `…/#settings`):
- Keys: Google Cloud Text-to-Speech, Microsoft Azure Speech key + region, Google AI Studio (Gemini - only kept, no
  feature uses it: the studio stays without AI services).
- Kept in `App_Data/apikeys.json` (never served, never packed), put into the running `StudioOptions` (both the
  `IOptions` and the `IOptionsMonitor` instance) at once - no restart; an empty box keeps what is saved, "remove"
  forgets it and falls back to appsettings.json. The page only ever gets "set" + the last 4 letters.
- `GET/POST /api/settings/keys` answer only on this PC (403 from a phone). After saving, the voice engines that
  need the key can be chosen and the system check shows "API key set".
- Not done: a test call to Google / Azure when saving (a wrong key shows when the first voice line is made).

**📄 Log file per video** (`GenerationLog`): `App_Data/logs/generation/<video id>.log`, UTF-8, written as the video is
made, kept when the video is deleted (newest 300). Contents: the settings; the script exactly as sent; "what the
computer understood" per scene (place / time with ✨ auto marks, everyone on screen with body, clothes and movement,
objects, every line with speaker, movement, feeling, voice); "differences between the script and what will be
drawn" (people the computer designed or added, speakers who are not on screen, paragraph / scene count); then every
step with date and time (voices, lip-sync, drawing, sound, quality check, errors). On the page: "📄 Log file" on every
video card and a list in ⚙ Settings; `GET /api/genlog`, `GET /api/genlog/{id}`.

## 34. Realistic type: kings look like kings; people who travel stay together; unknown words looked up (2026-11-17)

From the log and frames of the user's video `20261117-100649-f2f9e9` (a man in a shirt walking in front of a European
building, then nine seconds of a dog's close-up):

- **Clothes built on the body** (`make_realistic.py make_indian_outfit`): the free MakeHuman library has 20 western
  garments, so a king, a sadhu and a farmer all wore a shirt and trousers. Men's `royal`, `robe`, `kurta`, `dhoti`,
  `lungi`, `vest`, `loincloth` are now tubes lofted over the body's own outline at every height (fits thin and fat),
  skinned to spine / hips / the leg of their side, with sleeves and pajama legs along the arm / leg bones.
  `add_headwear_and_cape`: a gold crown with points and red stones (oval, fitted to the head), a wound turban, and a
  cape with a gold border for the royal outfit. Women keep the saree path; children and western outfits keep the
  library clothes.
- **Built places** (`build_place`): palace = throne hall (marble floor, sandstone walls, gold frieze, columns, dais
  with a throne, red carpet); village / field / night village = mud huts with thatched roofs on earth; room / school =
  plaster walls, door, shelf. The sky photograph still lights the scene and shows above the set.
- **Travelling together** (staging loop): everybody in a group walk goes at the slowest one's pace, and when one stops
  for what they do while speaking, the others stop too. Before, a man and his dog walked apart.
- **Camera** (`plan_shots`, camera loop): a narrator line shows everybody (it fell back to a wide shot around whoever
  stood in the middle - once a dog alone, framed like a giant); the people, not an animal, are the middle of a group
  shot; the speaker is always in it; a small animal alone is framed at a person's scale.
- **Headless clothes** (`setup_cloth`): a simulated dress / suit is shown only during its own scene - it used to stay
  standing in the next scene after the body had left.
- **🌐 Unknown words** (`Services/WordLookup.cs`, switch in ⚙ Settings, on by default): speakers, `[cast=…]` names and
  `[bg=…]` places that neither the library nor the word lists know are looked up on Wikidata (in the word's own
  language, description in English) and, for English words, Wikipedia's summary; keyword lists turn the description
  into a role or a place the studio draws ("Sultan" / "सुल्तान" → king, "Vizier" → minister, "fort" / "किला" → palace,
  "bazaar" → city). One word per request, never the story; answers kept in `App_Data/lookup-cache.json`; the plan notes
  and the video's log file say what was looked up. No AI. `ScenePlanner.LookUpUnknownWordsAsync` runs before
  `/api/plan`, `/api/jobs` and the pipeline's own planning. A role word in a spoken line no longer adds the library's
  king when the scene already has one under another name.
- Limits: the garments are simple shapes (no folds, no cloth simulation), skin and faces are still MakeHuman's, a
  seated king sits on a stool in front of the dais, objects like sweets are still not made in this type, and a word
  whose Wikidata description has none of the keywords stays a plain man. The 2D types still draw all of this better.

## 35. Gallery that fills itself, painted places kept, India around 1960 (2026-11-17)

Asked: everything new goes into the gallery under its name and is used from there next time (made the first time,
used afterwards, deleted only by hand); more Indian everyday clothes (beggar, children, women) and village / town
places, all as around 1960; nothing that could bring a copyright claim.

- **✨ Characters keep themselves** (`VideoPipeline.KeepDesignedCharacters`): every character the computer designs for
  a story ("Haridas" the old beggar, "Putul" the girl) is saved to My characters / the asset library under its name
  when a video is made, with the note "✨ Made by the computer for the story …". The next video that names it finds it
  (also in other letters: Haridas = হরিদাস) and draws the same person. Nothing is overwritten; a stand-in called only by
  its role ("Farmer", "ভিখারি") is not saved (it is designed the same way every time); deleting is by hand.
- **Painted places are kept** (`render2d.py bg_from_gallery / bg_to_gallery`, folder `App_Data/cache/places`): a place
  painted once (same place, time of day, objects, picture size, drawing code) is stored as PNG + JSON and loaded by
  every render process and every later video instead of being painted again; the 200 used last are kept; deleting the
  folder only means painting once more. Measured on a 2-scene draft video: drawing 14 s the first time, 7-9 s after.
  Not kept: the Realistic (Blender) type's people - they are still built for every video.
- **Places** (`scenery.py`, all drawn by the studio's code, no photos, no lettering on signboards):
  `oldtown` - a small-town street around 1960 (lime-washed houses with tiled roofs and wooden shutters, open shops
  under cloth awnings, a dirt road with cart ruts, a cycle rickshaw, a hand pump, a lamp on a wooden pole);
  `haat` - the weekly village market (cloth stalls, baskets, sacks and pots on the ground, a cart, a shade tree, huts).
  Words: town / bazaar / market / बाज़ार / কসবা / গঞ্জ → old town; haat / mela / हाट / হাট → market. A place the
  computer picks itself is never the modern city any more (`city` → `oldtown`); `[bg=city]` chosen by hand stays.
  The 3D types show their village for both.
- **Costumes** (`people.py`, as ways of wearing a garment the drawing code already has, so sitting / walking work):
  `rags` (a beggar: a man's vest and lungi or a woman's saree, faded, with stitched patches and a frayed hem),
  `ghagra` (ghagra-choli with odhni, two border bands and mirror dots - girls and young women), `plainsaree` (a plain
  cotton saree with a thin border, no gold - everyday / widow). Auto design: a beggar wears rags, girls a ghagra or a
  frock, boys a kurta or shirt and shorts, old women the plain saree. The 3D types use the nearest garment.
- **Story reader**: "X नाम का बूढ़ा भिखारी" / "X নামে এক বুড়ো ভিখারি" makes X the beggar himself (the second role
  word was dropped, so "the beggar" became another person); a family word used to address somebody who is there
  ("দাদু" to the old man) no longer brings the library's grandfather.
- Copyright: every place, costume and character is drawn by this code from scratch; nothing is downloaded or traced.
  (Voices: see section 11 - the Studio voice or your own recordings are the claim-free ones.)
- Not done: more costumes than these three, period props (radio, hurricane lamp post, tram), a 1960s look for the
  Realistic type's sets beyond the huts and throne hall of section 34.

## 36. The seven reference videos looked at together; why the 3D type looks "put in a bag" (2026-11-17)

Frames from all of reference.mp4 … reference6.mp4 were laid out side by side (`App_Data/compare/reference-study/`).
- **Every reference is a drawn 2D cartoon.** reference / reference1: night village stories, cut-out people with
  natural proportions and cloth folds on painted sets. reference2: painted illustration scenes (crowds, markets,
  thatched lanes). reference3 / reference5: bright folk tales, thin ink lines, soft shading. reference4 / reference6:
  comic caricatures - big heads, round bodies, flat colour, ornate palace rooms. None of them is 3D.
- The **Realistic people** type is 3D (MakeHuman bodies in Blender). Its clothes are simple tubes around the body and
  its places are a sky photograph plus a few blocks, so a king there cannot look like the references' king. The page
  had every 2D type hidden, so only that type could be chosen. The three 2D types were switched back on
  (`App_Data/hidden-styles.json` now hides only the five older 3D cartoon types; "↺ Show all types" / 🗑 on a card
  change it; the list from before is in the session scratchpad as `hidden-styles.before.json`).
- Seen in the 2D types against the references and changed: dogs, cats, tigers, lions, foxes, jackals and wolves
  (`animals2d._quad`, "lithe") have a deep chest, a tucked-up belly, rounded shoulder and haunch, legs strong at the
  top and fine at the paw, a paler chest; the throne room with columns, arch and drapes is used in every 2D look
  (`scenery.paint`).
- Still apart from the references (drawing by hand / painting, not a rule to switch on): the fold and weight of
  cloth, hands and feet, painted light on faces, crowds in the background, shop interiors (a sweet shop is a stall
  with sweets in front of the old-town shops), carts with bullocks harnessed.

## 37. The user's own video checked again: still the 3D type; 2D made the page's starting type (2026-11-17)

The log of `20261117-111524-1bf567` says `Cartoon type: realistic`: the stiff body, the arms held out sideways and the
bare arm coming out of the sleeve when the hands go up are the 3D type's built garments (section 34) - a tube round the
trunk and a tube round each arm cannot follow a raised arm. The same story (Bholu and the dog walk through the
village, Bholu cheers) was drawn in the 2D types and the frames looked at:
- **Travelling together** (`Stage._segments`): when one of a walking group stops for what they do while speaking, the
  others stop and wait (the dog walked on out of the picture while Bholu cheered, and the camera went wide to hold both).
- **Cheering** (`pose`, celebrate): on the way up and down the elbows fold and the hands lead; with straight elbows
  the arms passed through a stiff "T" each time.
- **The page starts on the 2D story cartoon again** (`app.js`, storage key `avs-style3`): the choice kept in the browser
  was the 3D type; it starts fresh once, and whatever type is chosen after that is kept as before. Realistic people is
  still on the page.
- Not changed: the 3D type's clothes still cannot follow raised arms or sitting; making that type look like the drawn
  references is not possible with tubes on a 3D body.

## 38. Pictures for what the lines say, hands with fingers, a laugh that ends, music that is heard (2026-11-17)

From the user's first 2D video (`20261117-113842-b8fbb0`, the palace scene of "चतुर भोलू और राजा"):
- **✨ Cut-away** (`Services/StoryMoments.cs` → `insert` on the plan's line, `render2d.insert_at / insert_frame`): a line
  that speaks of the stars or the moon where they cannot be seen (a hall, a room, by day) cuts to the night sky for
  those words - "आसमान में कितने तारे हैं?" shows the starry sky with the moon, timed by where the words stand in the line.
- **🎁 Handing over** (`StoryMoments.Give` → `give` on the line; `give_at`, `draw_gift`, `camera_raw`): "यह लो इनाम" /
  "take this" / "এই নাও" - the speaker holds a tied purse out to the one the line names (else the nearest person),
  the camera shows both, and the receiver has the purse afterwards.
- **Hands** (`people._hand`, `_pray_hand`, forearm variant `pray`): the resting hand is a palm with four separate
  fingers and a thumb (it was one lump - "like a bowl"); namaste is two flat hands side by side, fingers up (two open
  hands on crossing forearms made an X on the chest).
- **Laugh** (`pose`, laugh): two bursts at the start of the line with the head well back, eyes shut and the
  shoulders shaking, then it dies down, the hand leaves the belly and the rest is spoken with a smile (it looped for
  the whole line, half as big).
- **Music** (`VideoPipeline.SceneMood`, `score.py`): the story look's daytime scenes get the composed tunes (court
  music in a palace, playful, chase …) instead of the night drone - the palace comedy was scored "tense" because the
  minister is angry; and the music is louder: the bed 23 dB (was 29) and the tunes 16 dB (was 21) under the voices'
  loud parts, still dipping under every line.
- "Bhikhari:" / "Kisan:" - a Hindi / Bengali role word typed in Latin letters as a speaker is that role (beggar,
  farmer), not a plain man (`StoryToScenes.RoleKeyFor / BaseForRole`).
- **Checked on a full video** made through the web API on a separate copy of the site (own App_Data; the user's
  site kept running): 4 scenes, 72 s, bangla2d, 1280x720, 30 fps, H.264 + H.265, layers, voices with feeling and a
  voice per line, sound effects, studio music per scene (royal, playful, sad, night), auto places / cast / objects,
  the internet look-up, the gallery. Seen in the frames: the star and moon cut-aways, namaste, the purse given to
  the beggar and kept by him, the dog waiting while Bholu cheers. 📊 Compare: 64 / 100 against reference4, 45 / 100
  against reference.mp4 (a dark night story - a bright daytime comedy is far from it in brightness and colour by
  nature). The video and a sheet of its frames are in `App_Data/compare/reference-study/`.
- Seen and not fixed: a person sitting on the floor fills the close-up with their lap; a "room" is a bare wall; the
  references cut more often in comic stories (17.5 against 10.8 shots a minute) and move less on screen.

## 39. The far arm no longer jumps behind the body and back while a hand moves (2026-11-17)

Asked: "when the Maharaja moves his hand, sometimes it shows in front, sometimes it goes back".
In the three-quarter view the far arm is drawn behind the body while it hangs and in front while it gestures
(`Renderer.part_order`). The limits for "hangs" were wide (upper arm -0.4 … 0.3, forearm ±0.5), so a hand moving with
the words crossed them again and again and the arm changed layer in the middle of a gesture.
- "Hangs" is now really at rest (within 0.12 / 0.2 of the rest angles, no hand shape, nothing being handed over) -
  and it must be at rest 0.7 s before and after the frame too (`draw_actor`, `_far_busy`), so the arm is in front for
  a whole gesture, stays in front between two gestures that are close together, and only tucks behind once it has
  come to rest.
- Measured on the palace scene (30 s, 12 pictures a second): the king's arm changes layer 4 times, each time at rest
  (0 for Bholu, 2 for the minister); every stretch lasts over a second.

## 40. A new story typed into an example's cards; village names, canal, ghat; evening for a deserted place (2026-11-17)

From the IIS log the user pasted (`20261117-123038-3764a7`, "লক্ষ্মী আচার্ষির গল্প"): the script that reached the server was
`[bg=palace] [cast=auto, Raja Mahendra] [props=auto, lamp:left]` + six narrator lines about a village canal, with the
movements think / angry / laugh on narrator lines - the scene card of the ready example "চতুর भोलू और राजा" with only
its words replaced. To the server the palace and the king were the user's own choices; the narrator's words added
"Maa" (from "বাবুর মায়ের মরা খাল", a canal's name). All lines were the narrator's, so nobody's lips moved - that is how a
narrator line works, not a lip-sync fault (a character speaks with "＋ 🗣 Character line").

- **Page** (`app.js detachSamples`, `guessSample`): a scene loaded from a ready example whose lines have ALL been
  replaced (no line shares half its words with an example line) goes back to ✨ Auto when a line box is left or the
  video is created: place and time from the words, only the people who still speak, no objects, no movements; an
  ↺ Undo toast says so and brings the example's settings back. Cards kept in the browser from before are recognised
  by their place / time / objects / people.
- **Reader** (`StoryToScenes`, `KeywordDetector`, `ScenePlanner`):
  - a village called by its own name is a village: নাডুগ্রাম, হরিহরডাঙা, ভ্যালাইগাছি, …পুর / …গঞ্জ / …পাড়া, रामपुर, Rampur
    (`VillageNameRx`; দুপুর / নূপুর are not names);
  - "X's canal / ghat / house / field" names a place - X does not appear (`OwnsAPlace`: a possessive role word
    followed within three words by a place or thing);
  - new objects **canal** (খাল, नहर, canal: a winding strip of still water with reeds) and **ghat** (ঘাট, घाट: worn
    steps into the water), drawn by `scenery._sp_canal / _sp_ghat`, in `Catalog.Props`;
  - a deserted / "dead" place told without a time of day (মরা, নির্জন, সুনসান, deserted …) is shown at evening;
    somebody saying the time now ("সন্ধ্যা হয়ে এল", "रात हो गई") sets it (`TimeSaidNow`);
  - "নিতাই মাঝি" / "रामू किसान" - a role word right after a name is that person, not a second one; Nitai = নিতাই
    (`NameKey`: "ai" / "oi" count as "i").
- **Camera**: a scene with nobody on screen shows the ground and what lies on it (the canal and ghat were cut off at
  the bottom of the picture).
- Tested on a separate copy: the six lines → village, evening, canal + ghat, nobody; a second scene with a new
  speaking character (Nitai) → his mouth moves with his line.
- The IIS site has to be published again (`publish-to-iis.ps1`, Administrator) to get any of this; its page still
  starts on the 3D "Realistic people" type until then.

## 41. The page remembers the work in progress; a picture box on every scene card (2026-11-17)

- **💾 Work in progress** (`app.js saveDraft / restoreDraft`, browser storage key `avs-work`): the story being written
  (scenes, lines, picture boxes, looks, title, board / text mode) and every setting of the form are saved a moment
  after each change and when the page is hidden or closed. Opening or refreshing the page puts exactly that back;
  the ready example is shown only when nothing of the user's is stored. Kept per browser and per address (the IIS
  copy and localhost each remember their own). A choice that no longer exists (a deleted type, a voice) keeps today's
  value. Uploaded files (music, background picture) are not kept - a browser cannot store a chosen file.
- **🖼 "What should the picture show?"** on every scene card (`sceneHtml`, tag `[show=…]`, also `[picture=…]`;
  `ScenePlanner`, `Scene.Picture`): the user's own description of that scene's picture. It is never spoken. The place,
  the time of day, the people (with what they do) and the objects are taken from it first, then from the lines; two
  more objects than usual may be shown; what is chosen in the card's own boxes still wins. The video's log file
  shows it ("🖼 picture asked for").
  Checked: "a village at evening, a dead canal with an old broken ghat, a banyan tree, an old boatman sitting" →
  village, evening, canal + ghat + banyan, the boatman sitting; "night in the forest, a tiger behind the bushes, a
  campfire" → forest, night, the tiger, a campfire.
- Limit: the description is understood through the same word lists as the story (no AI) - it picks from the places,
  people and objects the studio can draw; it does not paint a new picture from the words.

## 42. A picture box beside every dialogue line (2026-11-17)

Asked: the picture box should not be for the whole scene only - every line of dialogue needs its own, so the
picture is drawn for each line as described.
- **Page** (`sceneHtml`, `l.picture`, `toScript`, `fromScript`, `checkPlan`): under every line there is
  "🖼 Picture for this line". A line with a description starts a new part of the scene: from that line on the
  picture is the one described, until a later line describes another. The scene card goes to the server as one
  paragraph per part - `[part]` marks the later ones (reading a script back joins them into one card again),
  `[show=…] [showfirst]` carries the line's description. A later part has only the people who speak in it (+ Auto)
  and no objects of the card. The card's own "whole scene" box stays for lines without a picture of their own. The
  plan line says "1 scene (3 pictures) …"; the ✨ notes on a card show what was planned for its first part.
- **Server** (`ScenePlanner`): `showfirst` = the description's place and time of day come before the place / time
  chosen on the scene card (the card's choice stays where the description names none; a part without a place of
  its own stays where the part before it was).
- Checked: three lines described as "a village at evening, two huts, a banyan tree" / "a dead canal with reeds,
  evening" / "an old broken ghat at night, an old boatman sitting" → village evening + banyan; village evening +
  canal; river night + ghat with the boatman sitting. Each part is a cut (a scene of its own for the camera, the
  music and the log).

## 43. No length limit on the picture boxes (2026-11-17)

Asked: the 🖼 picture boxes cut the text off - the user wants to describe a picture at length.
- The two boxes ("for the whole scene" and "Picture for this line") have no `maxlength` any more.
- The descriptions do not count toward the script's length limit (`MaxScriptCharacters`, 6000): the server counts
  `ScenePlanner.SpokenLength` (the script without `[show=…]` tags) in `/api/jobs` and `/api/preview-scene`, and the
  page's "n / 6000 characters" counter leaves them out the same way. What is spoken keeps its limit.
- Checked: a description of 8 955 letters in a scene of one short line → planned (village, evening, canal + ghat +
  banyan, the boatman sitting) and accepted by "Create video".

## 44. Pictures attached to a dialogue line (2026-11-17)
- Page: "📎 Add picture(s)" beside every line (PNG / JPEG, one or many, up to 12; thumbnails with order ← and remove ×). Kept in the line as `l.imgs`, written to the script as `{img:id1,id2}` after the text (like `{rec:…}`).
- Server: `Services/LinePictures.cs` – `POST /api/linepics` (form file "picture", PNG/JPEG checked by the file's first bytes, ≤ 25 MB) → `{id}`; `GET /api/linepics/{id}`; files in `App_Data/linepics`. `ScenePlanner` puts the ids in `Line.Images`; `VideoPipeline.BlenderPlan` sends `insert = {kind:"image", files:[…]}` for that line.
- Renderer2D (`insert_at`, `_line_picture`, `_line_picture_frame`, `insert_frame`): for the whole line the screen shows exactly the uploaded files – the whole picture, never cropped or redrawn, on a blurred copy of itself; a slow camera move (94 % ↔ 100 %, small drift) and a soft change between several pictures. The 3D types do not show them yet.
- The log names the pictures of each line ("📎 … attached picture(s)").

## 45. Speakers with a number, people drawn as described (2026-11-17)
- `Villagers1 (voice=oldman): …` was not taken as a speaker (a name with a digit) – its lines were glued to the narrator's line and nobody's lips moved. `StoryToScenes.SpeakerAlias`: "Villagers1" / "Villager 1" → the story's "Villager" (the same one the narration brings in), "Villagers2" → "Villager 2"; other names "Ravi2" → "Ravi 2". Applied in `ScenePlanner.Resolve`. A voice chosen on a new speaker's line that is a kind of person (`voice=oldman`) also chooses the body.
- `StoryToScenes.ApplyDescription`: the sentences that name a person and the "He … / She … / His …" sentences after them are read for old / tall / bald / skin / colour and kind of clothes / necklace / forehead mark / beard / stick / turban / glasses / shawl. Used for newly designed characters and for gallery characters the computer made earlier ("✨ Made by the computer…" in the description) – for that video only. Note in the log: 🖼 "… is drawn the way your words describe: …".
- `[bg=shop]`, sweet shop, tea stall, bazaar → oldtown; market / haat / mela → haat (before the internet lookup).

## 46. People gathered in a ring, murmuring (2026-11-17)
- Scene card: "👥 How they stand" – Auto / Gathered in a ring / In a row → `[group=circle]` / `[group=off]` (no tag = auto: a ring when the narration or picture box speaks of gathering / whispering – `StoryToScenes.SpeaksOfGathering` – and three or more people stand there). `Scene.Formation`, plan.json `formation`.
- Renderer2D `Stage`: `gather` – people closer together, `Actor.depth` (0 front … 1 back of the ring: higher on the ground, smaller, drawn first), everybody faces the middle. `pose`: while none of them has a line, pairs take turns muttering (small mouth shapes, nods, looking at each other); whoever has a line speaks with normal lip-sync.
- Sound: `SfxService.Murmur` + `Make("murmur")` – a soft babble of three synthesised voices (no words), 3 s pieces laid 1.5 s apart under the whole scene.
- A card with `group = on` keeps its whole cast in every `[part]`.

## 47. Attached pictures in every cartoon type, with camera angles (2026-11-17)
- Problem: with "🌟 Make it perfect & realistic" (and the other 3D types) the pictures attached to lines were ignored – the video showed the type's own people instead. Only the 2D types showed them.
- `Renderer2D/linepics.py` (new, shared): `Pictures` (load, `interest` = the two parts of a picture with most contrast / colour, `views` = key views per camera mode, `shot`, `air` = breathing light + drifting dust / sparks), `spans(scene)`, and a command line: `python linepics.py plan.json` overwrites the frames of picture lines. `render2d.py` uses the same class while it draws.
- `VideoPipeline` step "Putting your pictures in": for every non-2D type the script runs after the frames are rendered (log: "📎 Your attached pictures are shown during their lines: N frame(s)…"). The 3D renderer still draws those frames first (not skipped yet).
- Camera per line: `{cam:whole|in|out|left|right}` after `{img:…}` (none = auto: whole picture → closer on its main part → across to a second part → a cut on long lines → back to the whole). Page: a select next to the thumbnails (`l.cam`). `Line.ImageCamera`, plan `insert.camera`.

## 48. An attached picture is a reference for the scene (2026-11-17)
- The user's rule: a picture attached to a line is a reference for generating the scene – it is not published in the video (unless chosen).
- `LinePictures.TakeCamera`: no `{cam:…}` = "reference" (the default); `{cam:angles}` = show the picture itself with camera angles (was the default in §47); `whole / in / out / left / right` = show it with one move; `{cam:scene}` = the picture is the place and the line's people act in front of it (`Scene.BackgroundImage`).
- Reference: `ScenePlanner` sets `Scene.ReferenceImage` (plan `refImage`, `autoTime`) and takes the picture off the line. `render2d.Stage`: `linepics.reference(path)` → time of day from brightness / warm sky (unless the time was chosen by hand), a "fog" object when the picture is misty; `render_scene` brings every frame of the scene towards the picture's average colour and contrast (`linepics.grade_lut`, one table per scene measured on its opening picture). Colour arithmetic only – what is IN the picture (people, things) is not recognised; that comes from the words and the picture box.
- Showing the picture itself now also moves what can move (`Pictures.read_life` / `alive`): green sways, small lights and fires flicker in dark pictures, mist drifts in dark ones.
- Page: the box next to the thumbnails starts with "📐 Reference only"; a line with a reference / place picture starts its own `[part]`.
- Not yet in the 3D types (they ignore `refImage`).

## 49. The reference picture is read before the scene is drawn (2026-11-17)
- `Renderer2D/picread.py` (new, colours and layout on a 96×54 grid, no AI): time of day; sky and horizon; green (fields / leaves); water = pale smooth sky-coloured or blue areas under the horizon, with its side; houses = warm textured areas in daylight; trees against the sky; fires / red lamps / the moon in dark pictures; mist; "glows red all over". Output: `{time, place (village | field | forest | null), props:[{name,pos}], summary}`.
- `LinePictures.ReadingOf(id)`: runs the reader once per picture (kept as `App_Data/linepics/<id>.read.json`, redone when the reader script is newer). `LinePictures.Python` / `ReaderScript` are set in Program.cs.
- `ScenePlanner` (scenes with `ReferenceImage`): place from the picture when the place is auto and generic, time from the picture when auto, the picture's objects added on the picture's side (an object the words also name moves to that side). Note in the log and on the page: "📐 Scene N – read from your picture: … Taken into the scene: …".
- Cannot be read without AI: who the people are, what they do, faces, animals, objects without a colour signature (a palanquin, a tree in the dark). Those still come from the line's words and the 🖼 picture box.

## 50. The attached picture is redrawn as a cartoon and animated – nothing left out (2026-11-17)
- The user's rule: everything in the uploaded picture must be in the animation. Reading by colour (§49) can never promise that, so the default changed: `{img:…}` without `{cam:…}` = "redraw".
- `linepics.py toon <in> <out>` (`toon()`): the whole picture as a cartoon drawing – grain smoothed away (median), colours brought down to 44 (median cut) with a little of the smooth picture kept for soft skies, dark ink lines where areas meet. `LinePictures.ToonOf(id)` makes it once (`App_Data/linepics/<id>.toon.png`).
- `ScenePlanner`: a scene with a redraw picture adds nobody and nothing from the word lists (`autoCast` off, no auto objects). Narrator lines show the drawing full screen with the camera angles and moving parts of §47/48; if somebody speaks, the drawing is the scene's place (`Background = image`) and only the speakers stand in it, lit by the picture's time of day (picread). A following `[part]` without a picture stays in the drawing before it (`prevToon`).
- Page: first choice in the box next to the thumbnails; `{cam:reference}` keeps §48/49, `{cam:angles|whole|in|out|left|right}` shows the original picture, `{cam:scene}` uses the original as the place.
- Known limits: the things inside the drawing move only as a whole (camera, sway, flicker, mist) – a person in the picture does not walk or talk; a speaker's close-up shows a small, soft part of the drawing behind them.

## 51. Optional AI for attached pictures – off unless switched on (2026-11-17)
- The studio works without AI. `Services/PictureAi.cs` is used ONLY when both are true: a Google AI Studio key is saved (⚙ Settings) and the switch "🤖 Let AI read the pictures I attach" is ticked (`App_Data/ai.json`: `{pictures, model}`; default off, model `gemini-2.5-flash`, editable). `GET/POST /api/settings/ai`.
- When on: `{img:…}` without `{cam:…}` = "ai". `PictureAi.Read(id)` sends the picture alone (no story, no title, nothing about the user) to `generativelanguage.googleapis.com/v1beta/models/<model>:generateContent` with a fixed question and the studio's own id lists (places, bodies, movements, objects); the JSON answer is kept as `App_Data/linepics/<id>.ai.json` (each picture is sent once). Unknown ids in the answer are dropped.
- `ScenePlanner`: the AI's people join the scene left → right with their movement (a speaker of the same body kind IS that person; others are designed with `ApplyDescription` from the AI's "look"), place / time / objects go through the 📐 block of §49, the picture is the colour reference (§48). Word-list auto cast is off for that scene. Notes start with 🤖.
- If the AI cannot be reached or answers badly: note in the log and the scene falls back to "redraw" (§50). `{cam:redraw}` chooses the no-AI way for one line while AI is on.
- Tested with a stored sample answer (no key was available): the live call to Google is unverified.

## 52. Every word of the dialogue is read; words typed in English letters (2026-11-17)
- `Services/RomanWords.cs`: Hindi / Bengali words typed in English letters ("gram", "bot gach", "khal", "pukurer", "raja", "bhoot", "sondhya" …) get their English word added in the copy the readers look at (never in what is spoken): places, things, times of day, people and animals; Bengali / Hindi endings (-er, -e, -te, -ke …) are allowed on words of four letters or more; everyday English look-alikes (math, hat, bat, rat) are left out. Hooked into `KeywordDetector.Tokens` and the public readers of `StoryToScenes`.
- Objects: `StoryToScenes.ObjectsNamed(text, spoken)` reads every line sentence by sentence – the narrator's and the characters' – and leaves out only "it is not there" sentences and, in spoken lines, wishes / searches ("I will find the treasure"). `MaxAutoProps` 4 → 7, `KeywordDetector.Props` limit 5 → 9.

## 53. Clean up, delete in the gallery, scenes kept as assets (2026-11-17)
- ⚙ Settings → 🧹 Clean up (`Services/Cleanup.cs`, `GET/POST /api/cleanup`, this PC only): logs, all finished videos, left-over working files, drawing cache, scenes kept in the gallery, pictures attached to lines, comparison / test files – each with file count and size; never characters, imports, recordings, voices or keys; a running video is left alone.
- Gallery delete: a built-in character that was not changed can now be removed (`CharacterStore.Delete` hides it – `App_Data/hidden-characters.json`; not offered, not found by name, not used by stories); other built-in gallery entries can be removed from the list (archived; they are code, so a story naming them still draws them). "↺ Bring back" in Clean up (`BringBackBuiltins`, `AssetLibrary.RestoreBuiltins`).
- After every video each drawn scene is registered in the Asset Library (`env:scene-<hash>`, source "scene", name = place – time (objects), small picture in `App_Data/previews/scenes`). Deletable; the painted background itself is reused from the place cache.

## 54. Optional AI: Claude or Google, story text and pictures (2026-11-17)
- Standard = no AI. `Services/PictureAi.cs` runs only with: a provider chosen (⚙ Settings → 🤖 AI: No AI / Claude / Google), that provider's key saved (`AnthropicApiKey` / `GoogleAiStudioKey`), and a job ticked ("story text" and / or "pictures"). Removing the key or choosing "No AI" returns to the studio's own rules at once. `App_Data/ai.json`, `GET/POST /api/settings/ai`.
- Claude: official `Anthropic` NuGet SDK (13.9.0), `client.Messages.Create`, model `claude-opus-5-5` (editable), effort low for a picture / medium for a story, image as `ImageBlockParam` + `Base64ImageSource`; a refusal counts as "no answer" (no server-side fallback model is configured). Google: REST `generateContent` as in §51.
- Story reader: `PictureAi.ReadStory(paragraphs, mayAsk)` – one request per story, answer kept in `App_Data/cache/ai-story/<hash>.json`; `VideoRequest.AiDirector` is true only when a video is made (the page's plan check while typing never calls the AI, it only uses a kept answer). Per scene the AI gives place, time, people (label, body, movement, side, look) and objects from the studio's own id lists; `ScenePlanner` applies it like a picture reading (§51). The AI only reads – all drawing and animation stay the studio's.
- Tested with stored sample answers; no live call to Claude or Google was made (no key).

## 55. My words – the user's own Bengali / Hindi dictionary (2026-11-17)
- ⚙ Settings → 📖 My words (`Services/MyWords.cs`, `App_Data/my-words.json`, `GET/POST /api/words`): rows of word (own letters or typed in English letters) → means in English → say it as (optional).
- Meaning: `MyWords.Explain` runs at the start of `RomanWords.Expand` (so in every reader): the English meaning is read right after the word wherever it stands in a line or picture box; a word in its own letters may carry an ending of up to three letters / signs. A speaker whose name is one of these words is that kind of person (`MeaningOf` in `RoleKeyFor` / `BaseForRole`), so narration and speaker are one character.
- Speech: `MyWords.Spoken` in `TtsService.SynthesizeAsync` replaces the word by its "say it as" spelling for the voice only (subtitles keep the user's spelling).
- 🌐 `GET /api/words/lookup?word=`: English Wiktionary first (first meaning under the Bengali / Hindi part of the page), then Wikidata without single places / people. Only that word is sent. Nothing found → the user types the meaning.
- "Try it" (`GET /api/words/try?text=`): what the studio understands of a word or sentence now (place, time, who, things, spoken form).

## 56. Built-in Bangla stock dictionary (2026-11-17)
- `Data/bangla-dictionary.json`: the English → Bangla word list (about 13,500 English words) from github.com/zakariahossen/English-Bangla-Dictionary, MIT licence, unchanged; notice in `Data/bangla-dictionary.LICENSE.txt`. Copied to the build / publish output by the csproj.
- `Services/StockDictionary.cs` reads it the other way round (Bangla → English) and keeps only: English words the studio's own lists can show (`Drawable`: object, place, role / animal, time of day), where the Bangla word is the first or second meaning, has three signs or more and is not on the small `NotThings` list (pronouns, verb forms: তারা, কাল, …). About 250 Bangla words remain. A noun ending (-ের, -টা, -গুলো, -তে …) is allowed when at least three signs stay.
- Hooked into `RomanWords.Expand` after `MyWords.Explain` (the user's own words win). Switch: ⚙ Settings → My words → "Also use the built-in Bangla dictionary" (`App_Data/dictionary.json`, `GET/POST /api/words/stock`), on by default.
- Removed English look-alikes from the romanised list (pool, deep, nag, sham, bone, hate).

## 57. Hindi words: the two proposed repositories, and the bulk look-up (2026-11-17)
- Not added: github.com/shabdkosh/shabdkosh (a Chrome-extension pop-up, no word data, no licence) and github.com/Shreeshrii/hindi-hunspell (a spell-check list of about 500,000 Hindi spellings without meanings, GPL). Neither can tell the studio what a word means.
- Instead: ⚙ Settings → My words → "🌐 Look up a list of words" (`POST /api/words/lookup-many`, up to 40 words, one after the other): each word comes back with its English meaning (Wiktionary, then Wikidata), whether the studio understands the word already, and whether it can draw the meaning. Found, not-yet-known words are filled into the My words list for the user to check and save.

## 58. The hindi-hunspell word list: base forms and the unknown-word finder (2026-11-17)
- On the user's request the Hindi word list of github.com/Shreeshrii/hindi-hunspell is used: `Data/hindi/hi_IN.dic` (about 229,000 base words, unchanged; GNU GPL – `COPYING.txt`, `LICENSES-hi.txt`, `README.txt` beside it). It is a separate data file read at run time; the studio works without it. It has no meanings.
- `Services/HindiWords.cs`: `BaseOf` takes a noun ending off (-ों, -ें, -ियाँ, -ियों, -ाओं, -े → -ा, कुओं / कुएँ → कुआँ …) only when what is left is a word of the list (three signs or more); `Explain` adds that base form after the word in the copy the readers look at (first step of `RomanWords.Expand`), so the studio's lists and My words match every form.
- `POST /api/words/unknown` + "🔎 Find unknown Hindi words in my story" (⚙ Settings → My words): the real Hindi words of the story on the first tab that the studio does not understand (no small words, no verb forms, no names) are looked up (§57) and the ones it can draw are filled into My words for checking.

## 59. Words the picture boxes asked for that were still missed (2026-11-18)
From the log of video 20261117-235507-1a4133 (Bengali picture descriptions per line):
- Place: "ফাঁকা মাঠ" / মাঠ / ময়দান / प्रान्तर / मैदान / "open field" → field (`StoryToScenes.PlaceWords`).
- New object: palanquin (`Catalog.Props`, words palanquin / palki / doli / পালকি / पालकी / डोली in `KeywordDetector.PropWords`, drawn by `scenery._sp_palanquin`; placed in the middle behind the people).
- Several of a kind: `StoryToScenes.HowMany` – "several / many / কয়েকটি / অনেক / कई" → three, "two / দুটি / दो" or a plain plural ("ghosts", "ভূতেরা", "भूतों") → two; `ScenePlanner` adds "Name 2", "Name 3" with the same movement. Ghost words: ছায়ামূর্তি, অশরীরী, প্রেত, "shadow figures", "spirits".
- Time: রাত্রিবেলা, রাত্রে, মাঝরাতে, "গভীর রাত", সন্ধ্যাবেলা, গোধূলি … (`KeywordDetector.TimeWords`); a time the line says outright now beats a time the picture box only hints at ("abandoned" → evening).
- Movements told in a description: bow (মাথা নিচু, সির झुका), pray / chant → namaste (জপ কর, प्रार्थना कर), warn / point (সতর্ক কর, इशारा). Bengali plural endings -েরা / -রাও are accepted on a name.
- A designed speaker whose line chooses a person voice ("Villagers1 (voice=oldman)") is that kind of person even when the scene's cast list named them first.
- Still open: the ghosts' bow is not applied (they stay idle); camera directions in a description ("the camera comes down from the sky") are not followed; a person is drawn beside the palanquin, not inside it.
