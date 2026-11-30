# Implementation plan

Written 2026-11-20 against the project as it stands (see PROJECT_INVENTORY.md, ARCHITECTURE.md, EXISTING_FEATURES.md,
DEPENDENCY_MAP.md in this folder). The existing application is kept; every stage below changes or adds to existing
files and is finished only when it builds, its tests pass and its output has been looked at.

## What "done" means here

A stage is marked done in IMPLEMENTATION_PROGRESS.md only when: the code is in the project, the solution builds, the
test project passes, and - for anything that draws - a rendered picture or a finished video was inspected. Nothing is
marked done on the strength of a script having run.

## What deterministic code can and cannot do (stated once, plainly)

- The studio composes videos from prepared assets and drawing code. It cannot produce an original photorealistic
  picture of anything a story names. Where it has no asset or drawing for a thing, it says so (scene plan check,
  generation log) and leaves the thing out; it does not invent a substitute and call it the thing.
- Rule-based reading follows what the words say. It does not know that an event is only reported, wished for or
  imagined. Where a rule cannot decide, the plan keeps the previous state and the log lists the sentence.
- The reference videos were drawn scene by scene by artists. The 2D engine can approach their composition, motion and
  clarity; it will not match them picture for picture.

## Stages

Order = what removes the most visible faults first, and what later stages depend on.

### Stage 1 - Non-AI production mode, enforced in the backend  (DONE, see progress file)
Files: Services/PictureAi.cs (the one gate), Services/StudioSettings.cs (settings endpoint), wwwroot/js/settings.js
(the switch), Services/VideoPipeline.cs (what made the video is written into its log every time).
Rule: with the mode on, `PictureAi.Ready` is false and `PictureAi.Ask` returns without sending anything, whatever key
is saved. Every AI use in the project goes through those two.
Open decision (the user's): Microsoft Edge voices are neural voices made online. The mode does not switch them off;
each video's log says which voice engine was used. See "Decisions needed".

### Stage 2 - Versioned scene plan and its check before rendering  (DONE)
Files: Services/ScenePlanDocument.cs (new: schema v1, read/write, ScenePlanCheck), Services/VideoPipeline.cs (check
after planning; document written to the work folder and beside the generation log).
A scene with an unknown place, person, movement, object or shot is put right and reported; an empty scene is removed
with the reason; one bad scene does not stop the others.

### Stage 3 - Story understanding  (IN PROGRESS - much done before this plan, listed in the progress file)
Files: Services/StoryToScenes.cs, StoryDirector.cs, ScenePlanner.cs, StoryReview.cs, KeywordDetector.cs, StoryMind.cs.
Done so far: place follows where people are and go; a sentence is cut where the place changes; sleeping/cooking/
bathing/ploughing scenarios; figurative speech; negation; who does it / who says it; every word spoken.
Still to do:
1. A persistent per-story character state (location, posture, emotion) carried through the plan and written into the
   scene plan document (today: place and "asleep" only).
2. Emotion from context (not one word): an emotion table per sentence with negation and intensity, carried across
   sentences until the story changes it; written to `timeline[].emotion`.
3. Action sequences inside one sentence ("heard a sound, turned, was frightened, ran") as ordered steps with times.
4. An uncertainty report: sentences where no rule decided the place, the doer or the speaker.
5. Common nouns that are also names (পূজা, শান্তি, মালা) only as a person in a person position.
6. Names from the user's library that are ordinary words are ignored (done); delete entries "কথাও" / "Narrator" from
   the user's library only with the user's consent.

### Stage 4 - Real movement on the 2D characters  (IN PROGRESS)
Files: Renderer2D/mocap.py, Renderer2D/mocap/*.bvh, Renderer2D/profile2d.py, Renderer2D/render2d.py, rig.py.
Done: side-view walk and run from recorded motion (CMU database); saree/robe cloth drawn to both feet per frame.
Still to do: sitting down on a seat and standing up (13_01.bvh), the turn between front and side view (36_02.bvh),
front-view walk from the same recording, joint covers at shoulder/elbow/knee, shirt/kurta/dhoti following the body.

### Stage 5 - 2D scenery and objects  (IN PROGRESS)
Files: Renderer2D/scenery.py, animals2d.py.
Done: tree crowns, bamboo clump, hut, house, ground shadows, clear (unblurred) painting, objects on the floor indoors,
real sizes of buildings and vehicles.
Still to do: palm, temple, palace, cart, boat, well and the other objects in the same manner; animals repainted;
per-leaf movement.

### Stage 6 - Asset library with metadata and validation
Files: Services/AssetLibrary.cs, AssetMaker.cs, AssetImportService.cs, PackImporter.cs, Models/Models.cs.
Plan: one metadata record per asset (id, type, file, licence, source, dimensions, format, rig, animation, quality
status, compatible scenes), validated on import and before each video; missing files reported by the scene plan check
(the check already reports missing place pictures and object pictures). No destructive schema change: new columns /
a side table added by a migration, existing rows kept.

### Stage 7 - Camera, lighting, transitions
Files: Renderer2D/render2d.py (`_auto_shots`, `camera_raw`), Services/VideoPipeline.cs.
Done: shot framing fixes (sleepers, children beside adults, jumps, floor objects, objects beside the acting area),
exit/enter camera holds. Still to do: object and hand insert shots, establishing shot without people at a new place,
fade/dissolve chosen from the story (time jump = dissolve), people entering from the frame edge.

### Stage 8 - Sound, lip-sync, quality check
Files: Services/VideoPipeline.cs, TtsService.cs, LipSyncService.cs, QualityService.cs, Renderer2D/score.py.
Done: silence trimmed from voice lines, minimum scene time, steady music across short scenes, limiter, voice-service
retries. Still to do: distinct voices for narrator and same-kind characters, quality check for black first scenes,
silence, frozen characters; sound effects only for what is on screen.

### Stage 9 - 3D route (Blender)
Files: BlenderScripts/make_realistic.py, Services/RealisticService.cs, BlenderService.cs.
Not started in this upgrade. Needs, before any code: prepared, licensed 3D characters and environments (none are in the
project), and a decision on render time (the PC has an RX 550 4 GB). The existing route is kept as it is.

### Stage 10 - UI for the plan (story analysis page, production page)
Files: wwwroot/index.html, wwwroot/js/storylib.js, app.js, new endpoints in Program.cs.
Plan: show the scene plan document of a story before rendering (characters, places, events, missing assets, check
results) on the existing Stories page, editable where the scene cards already allow it; show per-scene render status
from the existing job messages.

## Decisions needed from the user

1. Voices in non-AI mode: keep Microsoft Edge voices (natural, but neural and online), or force the offline Studio
   voice (eSpeak NG, rule-based, robotic) whenever the mode is on?
2. Library entries "কথাও" and "Narrator" (saved as people by an earlier video): delete them?
3. Motion-capture licence: CMU's own page could not be opened from this PC; the user should read it once.
4. 3D route: whether to invest in prepared 3D assets at all, given the user's choice of "2D look, real motion".
