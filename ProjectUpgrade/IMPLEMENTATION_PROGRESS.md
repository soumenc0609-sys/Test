# Implementation progress

Resume from here. Update this file at the end of every working session. A line is "done" only if it was built, tested
and - where it draws - looked at.

Last update: 2026-11-21 (evening). Test project: 370 tests, all passing (run with `--artifacts-path` to a scratch folder
because the project's own Debug program was running). Renderer self-tests (sleep, storyboard, camera): passing.

## Baseline (before this upgrade's stages)

- Solution builds; test project passes.
- External tools found on this PC: Python 3.12 (no numpy), ffmpeg (C:\Tools\ffmpeg), Blender 4.2, edge-tts.
- The project's Debug program is usually running from Visual Studio: do not build into bin\Debug while it runs.

## Done

| Stage | What | Files | Checked by |
|---|---|---|---|
| 1 | Non-AI production mode, on by default, enforced at the one gate every AI call uses; saved in App_Data/ai.json ("nonAi"); switch in Settings; each video's log states what made it and which voice engine | Services/PictureAi.cs, StudioSettings.cs, VideoPipeline.cs, wwwroot/js/settings.js | NonAiAndScenePlanTests (new); AiAssetTests adjusted to switch the mode off for its AI-on path |
| 2 | Scene plan check before rendering + versioned document (schema v1) written to the work folder and as `<video id>.sceneplan.json` beside the generation log | Services/ScenePlanDocument.cs (new), VideoPipeline.cs | NonAiAndScenePlanTests (5 tests) |
| 3 (part) | Director: place follows people, sentence cut at place change, sleep/cook/bathe/fish/plough scenarios, sleeper kept in bed until waking, negation, figurative speech, who does / who says, thing-as-doer, every word spoken | Services/StoryDirector.cs (new), StoryToScenes.cs, ScenePlanner.cs, StoryReview.cs, KeywordDetector.cs, StoryMoments.cs | StoryDirectorTests (new, 12 tests); full videos rendered on a test copy and frames inspected |
| 4 (part) | Recorded human walk and run on the side-view people; saree/robe cloth to both feet; skirt/cloth swing; both arms in front | Renderer2D/mocap.py (new), mocap/*.bvh, profile2d.py, render2d.py | stride strips rendered and inspected |
| 5 (part) | Tree, bamboo, hut, house repainted; ground shadows; clear painting (blur, grain, glow, rim, sharpening reduced); indoor objects on the floor; outdoor-only objects kept out of rooms; real sizes for buildings/vehicles | Renderer2D/scenery.py, render2d.py, people.py, Services/VideoPipeline.cs | check sheets rendered and inspected |
| 7 (part) | Camera: sleepers, child beside adult, jumps, babies, floor objects, objects beside the acting area, exit/enter hold; walking out goes away from the others; blocked walkers stand | Renderer2D/render2d.py | verification sheet inspected |
| 8 (part) | Voice silence trimmed; minimum scene time; steady music; limiter; voice-service retries; "Narrator" never saved as a character | Services/VideoPipeline.cs, TtsService.cs | two full test videos; durations from the logs |
| - | Sleeping drawn lying down (charpai indoors, mat outdoors); sitters on a mat; animals lie down; birds fly in the air (bird flight not re-rendered) | Renderer2D/render2d.py, animals2d.py, sleep_selftest.py (new) | self-test + sheets |
| - | Stories page: who speaks each line; several steps in one picture box (`>>`) | wwwroot/js/storylib.js, app.js, index.html, css/theme.css | headless-browser test on a test copy |

| 4 (part) | Joint covers: a disc in the limb's own colour drawn on shoulder, elbow and knee before the limb when it is turned | Renderer2D/rig.py | before/after sheet inspected: the wedge at the shoulder is filled; the improvement is small, the sleeve edge still shows a corner |

| 2 (more) | The auditor in the scene plan check: sun at night, moon by day, rainbow at night, outdoor things in a room, a second water at the river are left out and said; a boat / ship / ghat with no water gets a stretch of river; only birds and ghosts fly | Services/ScenePlanDocument.cs | NonAiAndScenePlanTests (auditor test) |
| 3 (more) | Word by word: an object a line names comes into the picture just before its word is spoken, timed from the words themselves (it used to need an internet reference picture). Open-air scenes only; a room stays one drawing (existing test) | Services/VideoPipeline.cs (SetTimes) | NonAiAndScenePlanTests (new test); not yet seen in a finished video |
| 5 (more) | Pond / river set into the ground (bank, wet edge, depth, sky streaks, rings, stones, reeds, lotus); far wall of trees made of lit crowns; forest with a second row of trees, haze, light shafts, leaf litter; leaves with gaps and sunlit single leaves | Renderer2D/scenery.py | sheet rendered and inspected (2026-11-21) |

| 8 (more) | Rhymes: a scene whose lines rhyme (or the whole video, by choice) gets the studio's rhyme tune (new field Rhymes: Auto / On / Off; music mood "rhyme"). New situation sounds placed from the picture: sleeper's breath, heartbeat when frightened, eerie swell at a spooky / haunted / abandoned place. Each kind of sound (footsteps, moves, fighting, scary, sleeping) has its own tick | Services/SoundDirector.cs (new), SfxService.cs, VideoPipeline.cs, Models/Models.cs, Program.cs, Renderer2D/score.py, render2d.py (collect_sfx), wwwroot/index.html, css/theme.css | NonAiAndScenePlanTests (2 new tests); rhyme tune composed and measured, sound moments listed from a test plan; NOT listened to, no full video made |

| 10 (part) | Stories page shows every setting of Make-a-video that applies to a story video (27 fields: language, voices, background music, rhymes, music volume, own song, each kind of sound, frames per second, format, length, living places, layers …); they are the same fields, changed in one place = changed in the other | wwwroot/index.html, wwwroot/js/storylib.js | headless-browser test on a test copy: all 27 in step, a choice made on the Stories page is what a video is sent with |

| 3 (more) | A story told by "I" is spoken by a child on screen (the one the story names, else a library girl / boy) instead of the narrator; the planner reads the teller's lines like narration (who is there, movements line by line). One spelling for every letter: text typed with one-sign "য় / ড়" is normalised where it comes in - before, words such as ময়ূর, বাড়ি, মায়ের in such a text were not recognised at all | Services/StoryToScenes.cs (ToldByI, DefaultTeller, ReadCast, StoryCast.Tells), ScenePlanner.cs (Told), StoryReview.cs | StoryTellerTests (new, 5 tests); a real story from the generation log re-read on a test copy |
| 3 (more) | Word sense: a name in quotes stays in its sentence (not cut out as speech); kitchen / a meal given = at home; a part that only inherited a room and speaks of open-air things plays outside; "খেতে দেন" is eating, not the field; "রাগ" sung is a raga; a smell / sound / cloud that "comes running" moves nobody; a dance that is watched is the dancer's; things that "look happy" make nobody rejoice; মাটি is not মা, হাঁসি is not হাঁস; somebody's court / kingdom / time brings nobody; people inside "X said that ..." are not put in the scene | Services/StoryDirector.cs (Senses, SeenNotDone, NobodyGoes, ThingDoesIt, Scenarios), StoryToScenes.cs (Mentions, EndingOk, ActionWordAt, TermRx) | StoryTellerTests |
| 5 (more) | Far wood made of single trees (trunk, lobed crown, different kinds / heights / greens, palms) instead of round discs; rock mountains (peaks, sunlit and shadow face, gullies, snow, forest at the foot, haze) and wooded hills instead of smooth green waves; leaves are pointed leaf shapes; a tree's crown is several masses at the ends of its boughs; the forest is closed: tall tree walls, a canopy overhead, tall trunks with bark / roots / creepers, ferns, moss floor | Renderer2D/nature.py (new), scenery.py (treeline, hills, mountains, foliage_clump, tree, bg_forest, bg_mountain) | backdrops and a 4-scene sheet with people rendered through the renderer and inspected (day, evening, night); sleep self-test passes. NOT yet seen in a finished video; windy (swaying) scenes not re-rendered |

| 3 (more) | Who speaks, checked on all 22 stories of App_Data/story-cache: the teller of an "I" story is only somebody the story SAYS "I" am (grandfather / grandmother no longer tell the child's story); Hindi verb forms decide boy or girl for the default teller; speech written with a dash ("বল্লেন—…", a paragraph starting with "—") is spoken by the one who says it | Services/StoryToScenes.cs (TellerOf, DefaultTeller, DashSpeech) | StoryTellerTests (2 more); survey script over the cached stories before / after |

| 5 (more) | Skin stays skin: the colour change toward a type's sample video is only a nudge now (was 85 % of the way to a dark, heavily coloured sample: faces went orange, everything darker). Measured on a rendered frame with that sample: cheek (183,115,66) -> (187,114,61) | Renderer2D/style_match.py | measured; NOT yet seen in a finished video |
| 3 (more) | From the video "চটপটে সোনা": a person's name is never a thing ("সোনা" drew a heap of gold); whoever has a father / mother in the story is a child of it; "X's father" is another person, not X; a toy cart ("কাঠের গাড়ি") is a toy through the whole story - no car, no highway; the doer is not the one looked at or owned ("বাবাকে দেখে সোনা হাসতে ..." - Sona laughs) | Services/StoryToScenes.cs (StorySense, WithoutNames, SubjectFirst, ChildOfRx, ChildrenOfTheStory, Mentions) | StoryTellerTests (1 more) |
| 5 / 4 (more) | New objects: wooden toy cart, hammer and nails, planks with a saw, wheel, pencil, reel of thread. New movement "work" (making, hammering, sawing) with a tap sound | Renderer2D/things.py (new), scenery.py, render2d.py, Services/Catalog.cs, KeywordDetector.cs, ScenePlanDocument.cs | sheet rendered and inspected; the worker stands and hammers in the air - he does not go to the thing he works on |

| 4 (more) | Three more movements for doing-words that had no picture: "search" (খুঁজতে, looking for, ढूँढ), "give" (বের করে দিল, handed, थमा दिया), "pat" (আদর করে, হাত বুলিয়ে, stroked, सहलाया) | Renderer2D/render2d.py, Services/Catalog.cs, KeywordDetector.cs | sheet rendered and inspected (ProjectUpgrade/movements_check_2026-11-21.jpg); no test of their words in a full story yet |

| 3 (more) | REAL word times: the Edge voice is asked (through its own library, no model) when it speaks each word; every line carries them (Line.Words) and objects / picture moments are placed on them (Line.TimeAt). Other voices: estimated from the place of the word, as before. Each video's log says which | Renderer2D/edge_words.py (new), Services/TtsService.cs, VideoPipeline.cs (WordsOf, SetTimes), Models/Models.cs | WordTimeTests (new, 3 tests); the script run live for Bengali and Hindi exactly as the studio calls it (12 / 16 words timed). NOT yet run inside a full video |

| 5 (more) | Grass grows over the bare earth of every open-air place (patches thinning into the earth, blades in them); the river: far grassy bank mirrored in the water, water paler toward the far side, reeds, wet sandy shore, a Bengal country boat with its hood and pole; the field: rice plots between earth bunds running to the horizon (young, full grown, ripe, flooded), rice in rows, people on a broad bund | Renderer2D/nature.py (turf, reeds, country_boat, paddy), scenery.py (_outdoor, bg_river, bg_field) | backdrops and a 4-scene sheet with people rendered and inspected (day, evening, night; ProjectUpgrade/river_field_check_2026-11-21.jpg); sleep self-test passes. Not in a finished video yet; moving water not watched in motion |

| 10 (more) | "🧹 Free up space" button in the top bar (the clean-up was hidden far down in ⚙ Settings). The list now also has the old safety copies (backup-…), internet reference pictures, layer exports, preview pictures and the listening models; biggest first, with a total and what the ticked kinds would free. The drawing cache is not deleted while a video is being made | Services/Cleanup.cs, wwwroot/js/settings.js, index.html | CleanupTests (new, 2 tests, on a temp folder); the list read from a test copy against the real App_Data (nothing deleted there); button found on the rendered page |

| 4 (more) | Bodies against reference1.mp4 (30 frames of it looked at, and 12 of the user's latest video): the half sleeve is one cloth with the shirt (own colour, wide at the shoulder, loose flared hem, no darker strip, inked on the outer side and hem only); the neck is narrower and comes out of the dress with no ink bar across the throat (closed dresses get a round collar line); people stand at ease - arms a little away from the body, hands beside the thighs, a slight sway, each person a little different - instead of both hands meeting in front; the shoulder joint disc no longer stands up as a hump | Renderer2D/people.py (_torso, _arms), render2d.py (pose), rig.py (draw) | before / after sheets (ProjectUpgrade/body_before_…, body_after_…) and a sheet of 12 other movements inspected; sleep self-test passes. Front view only |

| 3 / 10 (more) | Characters speak by default: what a story TELLS about somebody is given to that one (own voice, moving mouth); only a sentence about nobody stays with the narrator. New tick on the Stories page "🎙 The narrator tells the story" reads the story the old way. "I asked X …": the asker asks and X answers (also when question and answer stand side by side); দিদা / দিদুন / ঠাম্মা are known as grandmother | Services/StoryToScenes.cs (Draft narratorTells, Tell / Subject, IsObjectForm, answerFrom), Program.cs, Models.cs, wwwroot/js/app.js, storylib.js, index.html | StoryTellerTests (1 more), StoryToScenesTests (1 changed; its older quote tests run in narrator mode); both modes read on a test copy for "চটপটে সোনা"; all 22 cached stories surveyed; the tick found on the page, NOT clicked through by hand |

## Tested, NOT yet in the renderer

- Flexible skin (2026-11-21): one character's artwork as a single mesh bent as rigidly as possible by pins at and along
  its joints. Files: Renderer2D/arap_skin.py (own implementation of the published method, Igarashi 2009 - the method
  Meta's AnimatedDrawings uses; nothing downloaded is executed), Renderer2D/flex_skin_test.py, picture
  ProjectUpgrade/flex_skin_test.jpg (old rig above, flexible skin below, five poses).
  Result: shoulders and sleeves join without gaps; limbs straight; legs separate. Still wrong: a lifted arm bulges the
  sleeve and ripples the side of the shirt; a small notch at the crotch when the legs step apart; hands in front of the
  body are not handled (one flat skin); the face is part of the skin (no expressions / lip-sync yet).
  Cost: about 0.2 s per pose per character at this size (the old rig: a few ms). Needs numpy, scipy and OpenCV from
  App_Data/pylibs.
  To put it into the renderer: head drawn on top by the existing face code; arms as their own skins for poses in
  front of the body; one mesh per character kept in memory; side view the same way.

## Not done / known faults (do not report these as working)

- Joint covers fill the gap but do not redraw the sleeve's outline round the lifted arm.
- Shirts, kurtas, dhotis do not follow the body in front view.
- Turn between front and side view is still a flat flip.
- Sitting on a chair, bench or step is not possible (floor only).
- Eat, cook, call have no movement of their own.
- People who "come in later" can appear inside the picture; late entrance is ignored for walkers.
- Fights and push-then-fall are weak; a king sits on the floor in front of the throne.
- Portrait format frames badly.
- Quality check misses a black first scene, silence, frozen characters.
- Narrator and same-kind characters share one voice.
- Common words that are also names can become a person.
- From the four reference repositories (2026-11-21): worth adding, not started - blending between two movements (slerp / damped, so idle -> walk -> sit does not jump), foot lock (stance foot pinned), per-word gesture / head / emphasis table chosen by rules. Not usable: ai4animationpy (neural, non-commercial), synctoon's LLM choices, code of synctoon (GPL) and pytoon (no licence).
- A name in its "of" form can become a second person in dash speech ("শঙ্করের").
- People do not hold or use the objects (hammer in the hand, pulling the cart): objects stand beside them.
- A quote with nobody named goes to the last speaker's partner - "কিন্তু আমি সুতো ... কোথায় রাখলাম?" (the father, the next sentence shows) went to the child.
- "My characters" holds a wrongly made "সোনা" (a grown man) from an earlier video; a saved character wins over the story reader.
- Second list of repositories (2026-11-21): the video models (Wan2.2, HunyuanVideo, AnimateDiff, Mochi, Stable Video) need 13-80 GB of graphics memory and CUDA; this PC has a 4 GB AMD card - not runnable, and they are generative AI. Manim / Code2Video / manim-video-generator make maths explainer graphics, Animato animates 3D rigs through an LLM. Worth doing from them: REAL word times. Today a word's moment is estimated from its place in the text (VideoPipeline.WordStart); the Edge voice can report the true start of every word (word-boundary events, no model), and for other voices a forced aligner could - WhisperX's Bengali / Hindi alignment models were not confirmed.
- Word times are used for objects and picture moments only; movements still last their whole line (not started on their own word), and the Studio voice (eSpeak) has no word times yet.
- Still unlike reference1.mp4: the SIDE view (walking) keeps the old tube sleeve; hands hang with the palm to the viewer; arm movements start and stop evenly (no anticipation, overshoot or follow-through except where written by hand); long sleeves, saree blouse and kurta were not reshaped; the reference stands people three-quarter turned with one shoulder nearer, ours stand square.
- A told sentence spoken by its subject is still in the third person ("বাবা চাকা লাগাতে শুরু করলেন" said by Baba): the words of the story are not rewritten.
- Unquoted speech ("X বলল যে ...", "X said that ...") is still told by the narrator / teller, not spoken by X.
- The far range in the mountain place keeps snow only on its highest tips. Places not repainted yet: road, beach, sea, city, old town, haat, station, temple, the rooms.
- A see-through shape drawn onto a painting sheet replaces what is under it (PIL): veils must go on their own sheet (see nature.py). Older scenery code was not checked for this.
- Reported / wished events are drawn as if they happen.
- Seams near swaying trees: fix made, windy scene not re-rendered to confirm.
- Stages 6 (asset metadata), 9 (3D route), 10 (plan UI): not started.
- The audit documents in this folder were written by inspection only (nothing was run for them).

## Found by the audit (2026-11-20), not yet acted on

- Non-AI mode covers the LLM calls only (all through Services/PictureAi.cs). It does NOT cover: the default voice
  engine `edge` and `edgechat` / `azure` / `google` (neural, online); faster-whisper in "Copy a video", "Video to
  script" and dictation; MediaPipe in photo / video analysis; U2-Net / ISNet matting in the editor. Those run only when
  the user starts those features. Decide with the user whether non-AI mode should block them too.
- HealthService marks edge-tts and Internet as required, so the studio reports "not ready" offline even for the 2D
  renderer with the Studio voice. To fix for a truly offline workflow.
- The test project is not in AnimatedVideoStudio.slnx (it is run by its own path).
- appsettings.json points at SQL Server (RISHAN_PC\SQLEXPRESS) and App_Data/Animation_DB.db (SQLite) also exists;
  which one the live site uses was not determined by inspection. No schema change has been made in this upgrade.
- Stale comments: VideoPipeline class summary, Program.cs:75 ("studio.db"), Models.cs:22.
- No authentication on the site (only settings / install endpoints are limited to this PC).

## Next session, in this order

1. (done 2026-11-20: joint covers, first version)
2. Sit on a seat and stand up from the recording 13_01.bvh; turn from 36_02.bvh.
3. Scene plan shown on the Stories page before rendering (stage 10, first part).
4. Character state and emotion carried through the plan (stage 3, items 1-2).

## 2026-11-29 – reference upgrade (spec `Claude_Code_Animation_Reference_Upgrade_Spec.md`): what is done, what is not

Audit and measurements: `REFERENCE_AUDIT_1_VS_2.md`. Benchmark: `Renderer2D/benchmark_reference.py`, result in
`ProjectUpgrade/reference_benchmark/` (benchmark.mp4, 854x480, 30 fps, 28 s; contact.jpg; report.json).

Done and tested:
- Phase 0: both videos measured, cuts detected, 24 reference shots looked at, baseline benchmark, backup of the source
  folders (`..\backup_before_reference-upgrade_2026-11-29`).
- Phase 1: `Catalog.ResolveFps` (a request without "fps" gets the type's own rate: 30 for bangla2d);
  `VideoPipeline.WordsOf` keeps a time for words the voice read from another spelling; the renderer logs its own
  path / change time / Python / Pillow / look / fps. Spec §3.1 (empty reference-shot list) is deliberate – not changed.
- Phase 2 (first step): `LineAct.At / Start / End`, `StoryToScenes.ActionSentenceAt`, `VideoPipeline.TimeActs`,
  `acts[].start / end` in the plan, `Stage._segments` reads them; an untimed act keeps the whole line.
- Phase 5 (first step): night places of the story look measured against the reference and brought to it; shot hold 9 s.
- Tests: `ReferenceUpgradeTests.cs` (17 cases).

Not done (do not read as complete): matched front / three-quarter / side / back drawings and a real turn; face, collar,
pocket and arm shading of the reference; flexible skin; foot locking; seat-aware sitting; hand-object attachment;
several timed movements per sentence and a per-character state across scenes; per-shot style comparison and the extra
quality checks; golden-frame tests; the reference's missing places (station at night, eating house, boat cabin).

## 2026-11-29 (second round) – the six remaining items of the reference upgrade

Checked together: build 0 errors, 572 C# tests pass, the three renderer self-tests pass, benchmark re-rendered
(`ProjectUpgrade/reference_benchmark/`, 840 frames in 32 s). Night shots against 1.mp4 (`Renderer2D/shot_compare.py`):
brightness 56.8 / 50.3, contrast 31.5 / 37.2, colour strength 95.9 / 109.9, warmth +8.6 / +1.3.

Done and looked at on rendered frames:
- Places: `station` redrawn, `eatinghouse` and `boatcabin` new (`scenery.py`, Catalog, KeywordDetector, interior lists).
- Movement: turn in about 0.3 s with the drawing switched in the middle (`render2d.py` turn_k, TURN_* constants); planted
  feet fixed to the ground (`profile2d.py` `_nail`, `stride`, `ground_x`; slide 5-28 % of a leg → 0 in the model);
  sitting ON a chair / bench / bed (`Stage._seats`, `Renderer.seat_hips`, `Person.seat_legs`).
- Interaction: eat, drink, cook, call, knock, sawing at the wood pile with the hand on the thing (`Stage._stations`,
  `Renderer.use_pose`, `draw_tool`, `draw_held`); ids and words added (`Catalog.Actions`, `KeywordDetector`).
- Story timing: several timed movements per line (`StoryToScenes.LineActionSteps`, `VideoPipeline.TimeActs`), posture
  carried into the next scene at the same place (`ScenePlanner`).
- Checks: `shot_compare.py`; QualityService checks acts / cast / mouth-end / format.
- Artwork (small): shirt pocket + shoulder seam, forearm shadow side, body turned further (0.8) in the story look.

NOT done: true three-quarter / side / back character drawings and the reference's face (the people still read as
nearly square to the camera); flexible skin; lip-sync refinement; rowing; door opening, reaching for the door when
entering; stool / charpai / step seats and a side-view seated pose; a "hold the last posture" rule in `_segments`
(a sitter stands again after the line); hammer on the wood; golden-frame tests. Untested: running after the foot fix,
walking into the boat cabin, the new place words on real stories, a full video through the website.
