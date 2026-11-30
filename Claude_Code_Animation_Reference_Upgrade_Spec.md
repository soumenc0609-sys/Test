# Claude Code implementation brief: upgrade AnimatedVideoStudio to match reference video 1.mp4

## 0. Role, objective and non-negotiable rules

Act as a senior .NET 10 / C# / Python Pillow animation-engineering team working inside my EXISTING `AnimatedVideoStudio` repository. You must inspect and modify the existing codebase. Do not create a separate replacement application, sample-only renderer, or parallel animation pipeline.

My two visual references are:

- `1.mp4` = the target reference animation style.
- `2.mp4` = the current output produced by my project.

The two videos tell different stories and have different characters, locations and durations. Do NOT try to copy their story content or force the new story to have the same runtime. Match the visual language and animation craft of `1.mp4` while rendering different stories, characters and locations from my supplied scripts.

The target `1.mp4` is 854x480, 30 FPS, 1,881.6 seconds (31:21.6), 56,448 frames. The generated `2.mp4` is 1920x1080, 24 FPS, 180.375 seconds (3:00.375), 4,329 frames. `2.mp4` and the uploaded `2(1).mp4` are byte-identical. The different durations are not proof of a renderer defect because the stories differ. Duration must follow the actual narration/script unless the user expressly sets a target duration.

The target look is a detailed, shaded, outlined 2D illustrated story-cartoon style. The target sample contains predominantly dark village/night and interior/horror scenes, adult human characters with more natural proportions, clear facial construction, clothing details, layered backgrounds, shadows, atmospheric lighting, a variety of camera framings and character reactions. The current output is a much brighter, flatter folk-tale/vector-like style with simpler shapes, a child protagonist, repeated front-facing compositions and less detailed shading/background surfaces. Some colour difference is legitimately caused by the different story's daytime scenes. Do not make every new story dark: preserve the correct time of day and mood stated by each story, but use the target's illustration quality and rendering language for all scenes.

### Required rules

1. **No generative AI for story understanding, character/image/video generation, drawing, animation, or style conversion.** Use deterministic C# rules, Python code, authored vector/raster assets, motion curves, rigging, Pillow, and the existing rendering stack. Do not add diffusion/video-generation models, online LLM calls, AI image APIs, or AI animation APIs.
2. Preserve the existing non-AI production gate and all existing optional integrations. Do not silently remove the optional AI features already in the app; just do not add new AI dependencies or invoke them for this target-style implementation. Do not alter the user's selected TTS provider without permission. Log clearly which existing voice engine was used; a voice provider being neural/online is separate from using a generative animation model.
3. Preserve all current features: story drafting, Bengali/Hindi/English support, character library, asset library, narration/dialogue, lip-sync, scene re-render, reference frames, music/SFX, export, Resolve integration, Blender routes, IIS publishing, existing APIs, database data and UI options.
4. Do not rewrite the whole project. Make small, testable, backward-compatible changes in the existing modules. Reuse existing classes and systems where possible.
5. Do not claim a feature is complete because code was written. A drawing/movement change is complete only after rendering a test image/clip and visually inspecting it.
6. Do not delete user assets, generated projects, saved characters, database tables, App_Data, or existing configuration.
7. Do not commit the reference videos, derived thumbnails, copyrighted third-party logos, or any reference-channel branding into the application. Use my own logo/name if the existing channel-brand feature is enabled.
8. Before changing anything, inspect the current files; earlier audit notes may be stale. The current source code is authoritative. Search for the named functions rather than trusting old line numbers.
9. Keep Python's current Pillow-only main-renderer path working. Several other scripts optionally use NumPy/OpenCV/SciPy, but do not introduce a hard dependency into `render2d.py` without an installer, runtime check, health status and a working fallback. The project has previously run on a Python 3.12 installation without NumPy.
10. Maintain deterministic frame rendering: the same plan and same source assets must produce the same frame, regardless of worker order. Preserve the existing `PYTHONHASHSEED=0` handling and stable per-character seeds.

## 1. First action: inspect the actual repository and benchmark before editing

At repository root:

- Read `README.md`.
- Read `ProjectUpgrade/ARCHITECTURE.md`, `PROJECT_INVENTORY.md`, `DEPENDENCY_MAP.md`, `EXISTING_FEATURES.md`, `IMPLEMENTATION_PLAN.md`, `IMPLEMENTATION_PROGRESS.md`, `REFERENCE_MATCH_2026-11-23.md`, `FIXES_2026-11-29_hands_sizes.md`, and `STORY_WORDS_FIX_2026-11-21.md`.
- Treat these documents as helpful history, not proof that the current code still matches them. Verify every important claim against the current source.
- Inspect `AnimatedVideoStudio.csproj`, `AnimatedVideoStudio.slnx`, `tests/AnimatedVideoStudio.Tests/AnimatedVideoStudio.Tests.csproj`, and the Python files used by the production renderer.
- Confirm the actual paths of `1.mp4` and `2.mp4`. If they are not in the workspace, ask me for their paths after checking likely project/reference folders. Do not guess.
- Use `ffprobe` (or `ffmpeg -i`) to record codec, duration, frame rate, width, height, audio sample rate, channels and bitrate for both files.
- Create reference contact sheets that sample the opening, middle, ending, important scene changes and representative wide/medium/close shots. Also create short motion strips around walking, turning, sitting, pointing, talking, reactions and any prop interactions visible in the target. Sample around detected cuts, not just every arbitrary N seconds.
- Run the existing C# tests and Python self-tests before editing. Save the baseline command output and note any failures that were already present.
- Inspect the generated video's actual `plan.json`, `.sceneplan.json`, job log and generation metadata if available. Determine which style ID, FPS, quality, animation step, camera rules, background/time-of-day and assets were actually used for `2.mp4`. Do not assume the selected style from appearance alone.

Create a baseline report at `ProjectUpgrade/REFERENCE_AUDIT_1_VS_2.md` with:

- verified media properties;
- the exact sampled timestamps and contact sheets;
- a visual comparison by drawing, character, clothing, background, colour, lighting, camera, motion, timing and sound;
- confirmed code causes versus hypotheses that still need a render test;
- the actual style/profile settings used by the generated job.

Do not start broad refactoring until the baseline report and current test state exist.

## 2. Target visual specification: reproduce the style, not the story

Create or improve a deterministic `bangla2d` reference profile for the target video. Inspect existing style IDs and preserve `folktale2d` and `comic2d` behaviour. Do not make a global change that breaks those styles.

### 2.1 Character artwork

The target characters are illustrated humans, not realistic 3D humans and not simple geometric stick figures. They have readable adult anatomy, stable head/body ratios, clear noses, brows, eyes, mouths, ears, hair, moustaches where appropriate, neck/shoulder anatomy, clothing and footwear. Their faces and bodies remain recognisably the same across different camera angles and scenes.

Upgrade reusable authored character artwork with:

- character-type-specific proportions for adult man, adult woman, elderly man/woman, teenager and child; do not scale one generic child's face into every body type;
- detailed facial landmarks: skull shape, cheek/jaw, nose bridge/tip, eye sockets, eyelids, irises, brows, ears, mouth and chin;
- consistent hairstyles, moustaches, beards, hairline, glasses and accessories;
- natural hand/palm/finger proportions, correct hand orientation and readable grips;
- multi-plane shading (base, shadow, highlight) on face, neck, arms, hands and clothing;
- deliberate line hierarchy: outer silhouette stronger than internal details; stable line width at the final output resolution;
- clothing folds and seams appropriate to shirts, kurtas, lungis, dhotis, sarees, shawls, trousers and robes;
- a reusable character identity record so skin tone, face, hair, body dimensions, costume and accessories do not drift across scenes.

Prefer authored editable layered artwork (SVG/path or high-resolution RGBA layers) and a deterministic import/rasterise path. If using Pillow path drawing, implement smooth Bézier curves by deterministic path sampling and supersampling. Do not assume that adding more random polygons creates the target look. Do not add procedural random facial variation frame-to-frame.

### 2.2 Character view set and continuity

Every important character must have compatible front, three-quarter-left, side-left, three-quarter-right and back views. Define common landmarks (top of head, eye line, nose, chin, neck, shoulders, elbows, wrists, hips, knees, ankles) for each view. Keep face identity, outfit and height consistent.

Do NOT use horizontal squeeze/scale as the primary method of turning a front-facing cut-out into a side view. The present `Renderer.turn_k()` in `Renderer2D/render2d.py` mainly interpolates X-scale; it cannot create real perspective changes. Replace/augment it with a view-aware turn transition using matched drawings/landmarks and pose interpolation. The turn must not collapse into a paper-thin sliver or pop between unrelated designs.

### 2.3 Shading and drawing finish

Build a consistent illustration treatment:

- controlled outlines and internal contour lines;
- face/neck/body cast shadows;
- clothing folds and material-specific shading;
- light direction consistent within a shot;
- soft contact shadows at feet and objects;
- ambient occlusion-like contact darkening implemented deterministically;
- subtle texture/noise only where it improves surfaces and does not flicker;
- clean antialiasing and stable detail during close-ups;
- no excessive blur, glow, bloom, sharpening, grain or vignette that makes lines swim or faces muddy.

Use high-resolution internal drawing/supersampling where affordable, then downsample once with a high-quality filter. Calibrate outline thickness and detail at the final 854x480 reference benchmark, not only on a large source canvas.

### 2.4 Environments

Create coherent layered environments with foreground, midground and distant background. Use depth and perspective appropriate to the location. Improve the target-relevant environments first:

- Bengali village roads, mud houses, tiled/thatch roofs, doors, windows, courtyards and fences;
- dense tree lines, bamboo, bushes, grass, leaf litter and forest paths;
- railway station, platform, rails, benches, signs and lights;
- small shops and interiors with believable furniture/object placement;
- riverbanks, ghats, boats, oars, water reflections and moving ripples;
- abandoned/haunted houses, damaged walls, doors, windows, floors and interior shadows;
- roads, fields, markets and other places already catalogued by the story planner.

Do not replace an unsupported place with an unrelated generic background without logging it. Use existing asset metadata, `ScenePlanCheck`, catalog IDs and generation-log reporting. Build missing assets as authored drawings or report them as missing. Do not claim a prop is present if the plan check removed it.

### 2.5 Colour, time of day and lighting

The target sample is mostly night/dark interior, with dark blue/charcoal environments, neutral brown earth/walls, muted greens, restrained warm lamp/lantern pools, moon/street lighting, readable skin tones and controlled highlights. Horror/supernatural scenes are more desaturated and contrasty. Day scenes use daylight, green vegetation and blue sky without orange/yellow/green colour casts.

Important: match the lighting treatment, not one fixed colour cast. The new story determines day/evening/night/spooky. A daytime scene must remain daylight; do not turn every video into night. Keep skin colours stable under scene grading. Never derive the whole scene's hue from the average colour of a tree/house reference picture. The recent `style_match.py` logic intentionally limits colour changes to protect skin; preserve that safety and improve the measurements.

Use scene-aware light sources (moon, street lamp, lantern, fire, indoor lamp, window), with falloff, contact shadows and consistent direction. Do not paint the light source on one side while shadows point the other way.

### 2.6 Camera and editing language

Support a deliberate shot grammar:

- wide establishing shot for a new location;
- wide group shot for multiple characters and geography;
- full-body shot for movement and prop interaction;
- medium two-shot for conversation;
- speaker close-up;
- listener reaction close-up;
- over-the-shoulder dialogue shot;
- object insert (door handle, lantern, boat, letter, tool, etc.);
- environmental cutaway;
- horror reveal and reaction shot.

The target night-story reference profile uses approximately 30 FPS and longer shot holds than the bright folk/comic profiles. Existing reference notes measured night-story holds around 7.5–8.6 seconds; the current `Stage._auto_shots()` uses a 7.0-second hold for the story look. Re-measure the actual uploaded target using cut detection and use measured distributions (median, 10th/90th percentile) rather than blindly setting a fixed hold. Preserve dialogue-driven cuts and action-specific full/wide shots.

Do not make every shot a centred frontal close-up. Keep screen direction, eyelines, character screen positions, geography, and continuity between adjacent shots.

## 3. Confirmed code issues and precise work to do

### 3.1 Reference-image shot data is discarded in final plan construction

Current `Services/VideoPipeline.cs`, inside `BlenderPlan(...)`, constructs:

```csharp
var shots = new List<(double Start, double End, string File)>();
bool pictured = shots.Count > 0, alone = pictured && s.Cast.Count == 0;
```

This list is empty and is not populated from the scene's `s.Shots`. The helper `ShotTimes(Scene s)` already exists later in `VideoPipeline.cs` and converts the existing scene shots to timed entries, filtering missing files and applying the word timing/shot lead. Verify the current call sites, then populate the final-plan list from `ShotTimes(s)` (or a corrected helper) rather than creating an empty list. Keep the file paths and start/end timestamps. Add tests proving a scene with valid timed reference images serialises non-empty `shots`/`insert` information and that scenes without shots remain unchanged. Also test `alone` scenes and no-valid-file scenes so no `Last()`/index errors can occur.

Do not just set `pictured = true`; the actual file/timing data must reach Python.

### 3.2 The C# scene timeline has acts, but acts are not timecoded

The project already has:

- `Models/Models.cs`: `Line.Acts`, `LineAct`, `Line.Words`, `WordTime`;
- `Services/ScenePlanner.cs`: populates `Line.Acts` from the storyboard and `StoryToScenes.LineActions`;
- `Services/ScenePlanDocument.cs`: schema v1 `PlanLine.Meanwhile` / `PlanAct`;
- `Services/VideoPipeline.cs`: serialises `acts` into the renderer plan;
- `Renderer2D/render2d.py`: `Stage._segments()` applies each `acts` action over the entire dialogue line.

Do NOT create a duplicate general action system without inspecting and extending these existing objects. The current issue is temporal granularity: most actions from a line run for the entire `Line.Start` to `Line.End`, rather than at the actual word/event that describes them.

Extend the existing model compatibly. Preferred design:

- add optional relative-to-line timing fields to `LineAct` (or a scene-level `AnimationEvent` if a scene-level timeline proves cleaner): `StartOffset`, `EndOffset` or equivalent, plus optional `TargetObject`, `TargetCharacter`, `Hand`, `Facing`, `Emotion`, and stable event ID;
- define absolute-time semantics clearly when serialising: renderer receives absolute soundtrack seconds, or an explicitly documented line-relative offset, never an ambiguous mix;
- extend `PlanAct`/`PlanLine` and the scene-plan document schema. Bump `ScenePlanDocument.Version` to 2 if the serialized contract changes, while retaining a tested schema-v1 reader/adapter. Do not break saved prior `.sceneplan.json` files;
- make `render2d.py` validate event times, clamp only where safe, report invalid events and ignore malformed optional events without crashing the whole render;
- keep legacy `LineAct` entries working by treating a missing timing as the original line-wide interval.

Implement deterministic word/action alignment using `Line.Words` when present and a deterministic text-position estimate only when actual word timing is absent. The `VideoPipeline` already logs whether the selected voice produced word-boundary events. Use those times for the matching action verb, not for every word indiscriminately.

For a sentence like “Ramu opened the door, looked outside and ran away”, produce a sequence such as reach → grip → pull/open → head/eye turn → fear reaction → turn body → run. Each action must have start/end, character, target object and hand where relevant. Do not invent any event that the text does not support. Respect negation, reported speech, wishes, metaphor, quoted dialogue, tense and subject/object roles. If rules cannot confidently determine who acts or which object is involved, keep the previous state and report uncertainty instead of guessing.

### 3.3 Spoken-text/word timing alignment needs to use the actual speech text

`VideoPipeline` synthesises `line.Say` when non-empty, otherwise `line.Text`. The current word-timing assignment calls `WordsOf(line.Text, ...)`. Inspect the `.words.json` writer and exact TTS behavior. Where the timing file corresponds to `line.Say`, map those spoken-word timestamps back to source-text word/action indices through an explicit token mapping; do not assume the displayed text and spoken spelling have identical offsets. This matters for Bengali pronunciation spelling, words changed in “say as”, lip-sync and per-word props/actions. Add tests for a Bengali line whose `Say` differs from `Text`, plus punctuation and compound words.

### 3.4 Style matching measures only basic global picture properties

`Renderer2D/style_match.py` currently measures average luma, contrast, saturation, warmth and dark-pixel/ink share from sampled images and returns a colour matrix/ink multiplier. `Services/StyleCompare.cs` measures video-level properties such as cut frequency, shot duration, brightness, contrast, saturation, warmth, movement, line detail and audio. These are useful but cannot tell whether the character anatomy, face, pose, clothing, background composition or camera framing matches.

Extend the deterministic analysis with scene/frame-level visual descriptors:

- character bounding boxes, screen occupancy and centres;
- silhouette/shape proportion metrics (head/body ratio, shoulder/hip width, total height);
- approximate face region and facial-feature spacing where the deterministic detector can safely locate it;
- edge density/outline thickness by foreground/background region;
- local contrast and shading distribution, not only global average;
- background edge/detail density and layer occupancy;
- shot type and subject count;
- subject screen position and eye-line consistency;
- frame-to-frame character centroid/pose trajectory and foot-slide indicators;
- shot-cut timing distributions;
- colour distributions separated by time-of-day and scene class so night scenes are not compared with day scenes.

Do not invent a single “similarity percentage” from unrelated stories. Compare style dimensions individually and provide per-shot evidence. Pixel PSNR/SSIM may be used only when two frames depict the same composition/content; for different stories, compare structural/style descriptors, not raw pixel equality.

### 3.5 Front-to-side turning is not a true view change

`Renderer2D/render2d.py`: `Renderer.turn_k()` primarily changes horizontal scale between `TURN_MIN_FRONT`/`TURN_MIN_SIDE` and 1.0. It does not generate true intermediate perspective or alter face/body landmarks. Replace the squash/stretch illusion with matched view drawings and a controlled pose/view transition. If a full multi-view asset is not available for a minor character, use a conservative turn and do not distort the face. Add golden-frame tests for front → three-quarter → side → three-quarter → front.

### 3.6 Skin/cloth deformation prototype is not production-ready

`Renderer2D/arap_skin.py` and `flex_skin_test.py` contain an experimental flexible-skin path. `ProjectUpgrade/IMPLEMENTATION_PROGRESS.md` describes known artefacts: sleeve bulging, shirt-side rippling, crotch notch when legs separate, hands-in-front-of-body not handled as separate layered skin, and a face bundled into the skin unless redrawn separately. It also requires NumPy/SciPy/OpenCV and is substantially slower than the existing rig.

Do not switch the whole renderer to this prototype unchanged. First inspect its current state and test results. Implement a safer hybrid:

- keep the existing 2-bone/part rig as the default/fallback;
- integrate flexible skin only for body regions where it removes visible seams without introducing bulges/ripples;
- draw the head/face independently above the body skin so current expressions and lip-sync remain functional;
- keep forearms/hands as independent foreground layers when they cross the torso;
- preserve correct draw ordering, joint covers and sleeve contours;
- if NumPy/SciPy/OpenCV are unavailable, the renderer must still work using the current Pillow rig;
- only enable the mesh path by character/profile after it passes deformation tests and a render-time budget.

### 3.7 Known movement and interaction faults to revisit

Read `ProjectUpgrade/IMPLEMENTATION_PROGRESS.md` and `FIXES_2026-11-29_hands_sizes.md`. The documented unfinished/known areas include (verify current source before editing):

- front-view clothing (shirt/kurta/dhoti) not following body deformation correctly;
- long sleeves/saree blouse/kurta need reshaping with arm/body pose;
- front/side turning remains flat;
- sitting on chair/bench/step needs real seat-aware pose (not floor sit); standing up must reverse naturally;
- character-object interaction is incomplete: hammer may move without reaching the wood; props may stand beside a character rather than being held/used;
- eat/cook/call and some work actions lack complete animation;
- walk-in/late entrance cases can place a character inside frame or ignore intended entrance timing;
- fight / push-then-fall needs better anticipation, contact and recovery;
- arm/hand poses can be occluded by sleeves or other arm layers;
- arm gestures need anticipation, overshoot, follow-through and different rhythms rather than uniform starts/stops;
- front-facing idle characters can look square to camera where a three-quarter stance is needed;
- portrait aspect framing is known to need attention.

Fix only issues that still exist in the current code; do not reapply completed fixes or regress the 2026-11-29 improvements to hands, houses, sizes, colour safety and memory limits.

## 4. Python character and rig work

Primary files:

- `Renderer2D/people.py` — `Person`, body-part artwork, face/head sprites, torso, arms, hands, legs, clothing and back image;
- `Renderer2D/face.py` — face outline, eyes, brows, mouth, nose, age/stubble, moustache, glasses;
- `Renderer2D/rig.py` — transforms, `blit`, `blit_bend`, `joint_cover`, `draw_person`, draw order;
- `Renderer2D/profile2d.py` — profile/side-view person, leg curves, IK, walking/running and vehicle riding/driving;
- `Renderer2D/render2d.py` — `Stage`, `Actor`, `_segments`, `_plan_shots`, `_auto_shots`, `turn_k`, `natural_pose`, `pose`, `draw_actor`, camera and frame composition;
- `Renderer2D/mocap.py` and `Renderer2D/mocap/*.bvh` — motion-capture clips already included in the project.

Required changes:

1. Define a stable per-character rig schema with proportions, view landmarks, joint positions, body-part layer names, clothing attachments and face geometry. Validate it when character profiles/assets are loaded.
2. Correct shoulder, elbow, wrist, hip, knee and ankle joins. Joint covers must follow the limb's material and outline. Verify no background wedges, square elbows or sleeve outline breaks in extreme poses.
3. Improve arm IK so a hand can reach the chest, face, door handle, lantern, book, tool or another character without the elbow popping through the torso. Support front-of-body and behind-body ordering.
4. Improve hands: hand size relative to body; palm orientation; finger count/shape; thumb direction; grip shape; hand-object contact. Test open palm, pointing, fist, chest gesture, prayer, holding a pot/lantern/book/tool and releasing it.
5. Use foot locking during stance. A planted foot must stay at the same world position while the body passes over it. Separate stance and swing phases; avoid foot sliding, knee popping and abrupt cycle resets.
6. Improve weight transfer, pelvis motion, knee flexion, heel/toe roll, arm counter-swing, shoulder sway, head follow, breathing and facial micro-motion.
7. Use motion curves with ease-in/ease-out and damped follow-through. Add anticipation before large actions, impact timing, overshoot, settling and recovery. Do not apply the same smooth curve to every action.
8. Make transitions walk→stop, stop→turn, turn→talk, stand→sit, sit→stand, reach→grip, hold→release and scare→run continuous. Blend joint angles/positions over time; do not jump to the next pose.
9. Use existing motion-capture assets (`mocap.py`, `.bvh`) as reference data where their license is documented. Do not download unknown/licence-restricted motion packs. If a BVH is not licensed for redistribution, do not include it in shipped output; keep license records.
10. Draw clothing after the underlying body movement is evaluated. Use cloth lag only as secondary motion; cloth must remain attached to shoulders/waist and not detach, penetrate the legs or change colour unexpectedly.
11. Character positions and scales must respect scene perspective and ground plane. Adults should not be drawn child-sized; children should not be adult-scaled. Compare the target's character-height-to-frame ratios per shot type.
12. Add golden image strips for every major action and view direction. Make tests for body proportions, foot contacts, joint gaps, hand placement, view transitions and costume continuity.

## 5. Python story/action timeline and scene continuity

Primary C# files:

- `Models/Models.cs` (`Scene`, `CastMember`, `Line`, `LineAct`, `WordTime`);
- `Services/StoryToScenes.cs`;
- `Services/StoryDirector.cs`;
- `Services/ScenePlanner.cs`;
- `Services/ScenePlanDocument.cs`;
- `Services/VideoPipeline.cs`.

Primary Python file: `Renderer2D/render2d.py` (`Plan`, `Actor`, `Stage._segments`, `Stage._plan_shots`, `Renderer.actor_state`, `Renderer.natural_pose`).

Implement a deterministic per-character state carried across the story and scene boundaries:

- current location and ground position;
- body facing/view direction;
- posture (standing, sitting-on-specific-seat, lying, crouching, etc.);
- current action and completed action;
- emotion and its intensity;
- gaze target;
- left/right hand occupancy and held object;
- relation to nearby characters/props;
- entrance/exit state;
- continuity from the previous scene when the story remains in the same place.

Use a finite-state/event model rather than unrelated per-frame keyword checks. Every event should be reproducible from the plan and current time. Events should be sorted and validated. Avoid impossible simultaneous actions (e.g. both hands holding separate objects while the character claps, or a character walking while a planted-foot pose is specified).

Build/extend deterministic Bengali, Hindi and English rule dictionaries for action verbs and their inflections. Reuse `KeywordDetector`, `StoryDirector`, `StoryToScenes` and `StoryPlanner` logic. Do not add a second competing lexicon. Cover subject/object resolution, negation, tense, reported speech, quotations, figurative language and passive constructions. If uncertain, log the sentence for manual correction and keep the last valid state.

The event timeline must include:

- absolute start/end seconds after the actual audio timeline is known;
- character ID;
- action ID;
- optional target character/object;
- left/right hand if relevant;
- start/end pose or keyframe parameters if needed;
- facing direction and gaze target;
- emotion/intensity;
- transition/overlap rules;
- source word index or line ID for diagnostics.

The renderer must support a legacy fallback: if no event timing is present, old line-wide `Action`/`Meanwhile` behaviour continues exactly as before.

## 6. Object and environmental interactions

Use `Renderer2D/objects.py`, `things.py`, `vehicles.py`, `water.py`, `waterways.py`, `scenery.py`, `houses.py`, `haunted.py`, `nature.py`, `wind.py` and `render2d.py` as applicable. Confirm the actual object registry/catalog before adding duplicates.

Create attachment anchors and object interaction definitions:

- each handheld prop has a grip point and local orientation;
- each character hand has an attachment transform;
- attach/release events are timecoded;
- the held object follows wrist/hand orientation and perspective;
- props cast contact shadows and do not float;
- doors rotate around hinges and the handle is reachable;
- books/pots/lanterns/tools remain stable in the correct hand;
- eating/drinking use appropriate hand-to-mouth and prop timing;
- hammering/sawing/cooking must target the actual table/work surface/tool, not mime in empty space;
- rowing coordinates both hands, oar and boat motion;
- vehicles must carry riders/drivers with correct contact points and wheel/ground movement.

For seats, model seat height, depth and position. The pelvis must reach the seat; knees and feet must fit the space; the person must not sit in the floor or float above a chair. Use a dedicated sit-down and stand-up transition.

Environmental animation must be subtle, deterministic and coherent: tree/bamboo sway, leaves, river ripples, boat drift, fog, fireflies, lantern flicker, rain and moving shadows. Do not animate every background element at once. Keep the background stable between frames and avoid texture flicker.

## 7. Camera, composition and scene transitions

Primary files: `Renderer2D/render2d.py` and C# `Services/ScenePlanner.cs` / `Services/VideoPipeline.cs`.

Represent camera shots as a validated timeline. Each shot should include:

- start/end seconds;
- shot type (`wide`, `full`, `medium`, `close`, `ecu`, `ots`, object insert / cutaway if supported);
- subject target(s);
- camera centre and framing/scale;
- screen position of target(s);
- camera move (static, pan, push, pull, track) and start/end values;
- transition type;
- reason/story event;
- shot continuity metadata (screen direction, eyeline, previous shot).

Use scene context:

- new place → establish geography first;
- dialogue → speaker/other-person coverage and reaction shots;
- walking/running → show full body and travel direction;
- important prop → insert shot when the story names/uses it;
- fear/suspense → controlled reaction and reveal, not random zoom;
- group dialogue → maintain readable group composition;
- narration → show the place/action being described.

Do not over-cut or hold every shot the same length. Calibrate the bangla2d target profile from cut detection on `1.mp4`; compare distribution and shot categories. Existing current story profile uses ~7.0-second generated hold logic in `Stage._auto_shots()`; adjust based on verified analysis rather than guesswork. Keep `folktale2d` and `comic2d` shot cadence independent.

For every cut, validate screen direction, character positions, eye lines, background orientation and prop location. Camera zoom must not amplify small drawing imperfections into distracting jitter. The previous project notes mention close-up scale issues and have adjusted close-up framing; do not undo those fixes.

Transitions: use hard cuts for normal dialogue/action where the target does; dissolve/fade only for meaningful time/place changes or the reference's actual pattern. Do not insert decorative transitions at every scene boundary.

## 8. Face, expression and lip-sync

Keep the existing face and lip-sync architecture. Relevant files:

- `Renderer2D/face.py`;
- `LipSync/lipsync.py`;
- `Services/LipSyncService.cs`;
- `Services/VideoPipeline.cs`;
- `Models/Models.cs` (`Line.Say`, `Line.Words`, `WordTime`, `Line.Nods`).

The current Python lip-sync already supports Bengali/Hindi phonetic rules, syllables, visemes and voice-activity spans; C# invokes it with `--no-whisper` and can fall back to Rhubarb or volume cues. Do not replace this with a generative model. Improve:

- exact spoken-text/token mapping (`Say` vs `Text`);
- phoneme/viseme duration rules for Bengali/Hindi/English;
- consonant closure (m/b/p) timing;
- pauses and closed-mouth rest states;
- smooth interpolation between viseme shapes;
- jaw, lips and cheeks in addition to a simple mouth aperture;
- eye gaze and brows tied to the speaking/listening character;
- mouth motion strictly within speech boundaries;
- head nods/emphasis on stressed words where timed word information exists;
- listener reactions without making every non-speaker idle.

Test lip-sync with real audio and close-up output frames, including Bengali conjuncts, punctuation, long vowels, nasal sounds, m/b/p closures, short words, pauses and user-edited pronunciation.

Do not assume a 24/30 FPS conversion is enough: mouth cues must be evaluated against the actual soundtrack timebase.

## 9. Reference analysis and quality control

Extend `Services/StyleCompare.cs`, `Renderer2D/style_match.py` and `Services/QualityService.cs` rather than creating disconnected duplicate tools.

The comparison process must:

1. Analyse 1.mp4 once into a reusable local reference-profile JSON (only on the user's machine; do not upload it).
2. Analyse generated output using the same sampling method.
3. Exclude title cards, black frames, logos and end cards from character/style statistics where appropriate.
4. Separate daytime, evening, night and interior samples.
5. Detect shot boundaries and compare cut distributions.
6. Create side-by-side contact sheets and short motion strips for matched shot categories.
7. Output measured differences and the exact time/frame IDs behind every finding.
8. Avoid claiming “exact match” based on average colour or one image.

Add quality checks for:

- black/blank frames and missing opening frames;
- frozen characters / repeated frames where movement is expected;
- character disappearing unexpectedly;
- severe body/limb deformation or visible joint holes;
- feet sliding during stance;
- props floating/not attached when held;
- character/background scale errors;
- missing required scene objects;
- camera framing cutting off intended action;
- word/action events outside scene bounds;
- lip-sync after speech has ended;
- audio silence/clipping/loudness and soundtrack duration;
- incorrect FPS/dimensions/codec;
- renderer warnings and missing assets.

QC must not reject an intentionally static scene or an intentional hold. Use the plan's expected movement state to avoid false positives.

## 10. Output profile and defaults

The target file 1.mp4 is 854x480, 30 FPS. Use that as the A/B benchmark render profile first. A Full HD export can be tested after the style is correct; increasing resolution alone does not improve the artwork.

The project already contains:

- `Services/Catalog.cs`: `ReferenceFps()` returns 30 for `bangla2d`, 25 for `folktale2d` and `comic2d`, otherwise 24; `ReferenceStep()` uses twos for `comic2d` and ones otherwise;
- `Program.cs` / `ReadRequest()`: currently an omitted/invalid `fps` value falls back to 24, while explicit `fps=auto` or `0` maps through `Catalog.ReferenceFps()`;
- `Models/Models.cs`: `VideoRequest.Fps` is initially 24;
- `Renderer2D/render2d.py`: `Plan.look` maps `folktale2d` to folktale, `comic2d` to comic and other 2D styles to story/bangla2d.

Inspect the actual web form default and saved job values. Ensure the default/auto selection for `bangla2d` actually reaches 30 FPS even when the user leaves the control untouched. Add tests for missing, auto, 0, explicit 24, explicit 25 and explicit 30. Do not remove user ability to explicitly choose another supported rate.

For the first comparison render, use 854x480, 30 FPS, H.264 and the bangla2d look. Preserve audio sample rate/channel choices unless the reference comparison requires a measured change. Do not extend a 3-minute story to 31 minutes just because 1.mp4 is 31 minutes. The story's own speech duration determines the output.

Opening warning card, channel logo and ending are present in the target. The project already has bookend/channel-brand support (`Renderer2D/bookends.py`, `Services/ChannelBrand.cs`, `VideoPipeline.cs`, `VideoRequest`). Use my own text/logo and the existing options; never copy a third-party channel's logo or exact branded graphics.

## 11. Performance, reliability and deployment

- Preserve the current multiprocess frame renderer and memory-aware worker limiting. Project notes record a prior `MemoryError` when character source drawings were enlarged too much and multiple workers rendered at once.
- Cache immutable character art, face sprites, background layers, masks, rig meshes and precomputed curves between frames where safe.
- Do not cache time-varying layers under a key that omits time/state.
- Do not share mutable Pillow images across worker processes unless copied/read-only safely.
- Keep deterministic seeds and stable drawing regardless of worker scheduling.
- Render missing/retry frames without deleting successful frames during memory-pressure recovery.
- Log the exact Python executable, Python version, Pillow version, `Renderer2D/render2d.py` path, renderer file hash/modified time, plan path, selected style, quality, dimensions, FPS, animation step, worker count, optional dependency status and frame count for each job.
- Verify `Services/Jobs.cs` `StudioPaths.Renderer2DScript` resolves the project/published renderer path correctly under Visual Studio Debug, Release and IIS. Prevent stale copied Python files from being used silently.
- If a dependency is required, add it to the existing installer/health-check mechanism, document its licence, pin a compatible version and provide a fallback. Do not install packages silently during each video render.
- Preserve `Renderer2DService`'s failure reporting and improve it with the relevant last log lines and the actual renderer path.
- Preserve the .NET 10 project, SQL Server/SQLite configuration, IIS publishing scripts, Resolve package generation and existing API contracts. Do not migrate the database just for this animation work.

## 12. Tests and acceptance criteria

### C# tests

The test project is separate from the main solution and must be run by its explicit path:

```powershell
dotnet test tests/AnimatedVideoStudio.Tests/AnimatedVideoStudio.Tests.csproj
```

Add/extend tests in the existing test project (do not create a second test harness) for:

- reference-shot entries survive `ShotTimes` and final `plan.json` creation;
- invalid/missing reference-image files are filtered and reported;
- scene-plan v1 remains readable after schema v2 is introduced;
- new timed acts serialise to the expected absolute/relative time fields;
- legacy untimed acts retain line-wide behaviour;
- timecode sorting, overlaps, bounds and zero-length rejection;
- `Say` vs `Text` word-to-event mapping in Bengali/Hindi/English;
- negation, reported speech, subject/object, quotations and multiple action verbs;
- event state carries across scenes without duplicating/teleporting characters;
- FPS default/auto selection for `bangla2d` is 30 and explicit overrides remain valid;
- no unrelated UI/API/asset/Resolve behaviour regresses.

### Python tests

Run all existing relevant self-tests and any test files discovered in the repo, including where available:

```powershell
py -3 Renderer2D/camera_selftest.py
py -3 Renderer2D/sleep_selftest.py
py -3 Renderer2D/storyboard_selftest.py
```

Add deterministic tests for:

- character construction at multiple scales;
- front/three-quarter/side/back transitions;
- shoulder/elbow/knee joins;
- hands in front of and behind torso;
- stance foot locking and walk/run cycle repeatability;
- walk→stop→turn→talk and stand→sit→stand transitions;
- held object grip and release;
- door, tool, lantern/book and boat interaction;
- timecoded events and overlapping events;
- camera continuity and frame bounds;
- repeat render of the same timestamp is pixel-identical across worker counts.

### Visual benchmark

Create a deterministic 15–20 second benchmark scene using adult characters (not only a child character) and the kinds of shots in 1.mp4:

1. 0–3 s: nighttime village establishing view with house, trees, road, practical lamp/moon lighting and two adult characters;
2. 3–6 s: full-body walk, stop, turn into three-quarter view and face the other character;
3. 6–10 s: medium two-shot conversation with one speaker gesturing and listener reacting;
4. 10–13 s: close-up with correct face detail, mouth, brows and eye direction;
5. 13–16 s: prop interaction (lantern/door/object) with correct hand contact and shadow;
6. 16–20 s: camera returns to a wider environment shot and characters retain position/continuity.

Also render one daylight scene and one interior scene to prove the colour pipeline does not force every story to night. Compare against matched target shot categories, not unrelated story content.

Acceptance gates:

- The solution builds without errors.
- All existing tests pass, plus new tests.
- Main Pillow renderer still works without optional NumPy/SciPy/OpenCV packages.
- 30 FPS is selected by default for bangla2d/auto.
- Character identity/proportions/clothing do not change between views or scenes.
- No obvious joint holes, square elbows, broken sleeve outlines, sliding stance feet or floating held props in the benchmark strips.
- The camera uses the storyboard and has varied, purposeful shots rather than a repeated centred frontal close-up.
- Day/night/indoor colour is appropriate and skin tones remain stable.
- Every word in the script remains present in narration/subtitles; events and mouth cues stay within the correct audio times.
- No AI image/video generation or external LLM calls have been introduced.
- A short benchmark video has been rendered and visually inspected at 854x480 / 30 FPS.
- Performance and memory use are recorded; no previous memory safeguard is removed.

Do not claim the whole 31-minute reference has been reproduced merely because the benchmark passes. Report what is matched, what remains different and why.

## 13. Required working order

Work in this order. Complete and verify one phase before moving to the next:

**Phase 0 – Baseline and project safety**
- inspect source/docs/media/plan/logs;
- establish test baseline;
- create a backup/branch or patch set;
- write `REFERENCE_AUDIT_1_VS_2.md`.

**Phase 1 – Correct data and configuration**
- fix reference shots being discarded in `VideoPipeline.BlenderPlan`;
- fix `Say`/`Text` word-time mapping;
- make FPS auto/default work correctly for bangla2d;
- log renderer version/path/config and verify actual plan values.

**Phase 2 – Timecoded action/state model**
- extend existing `LineAct`/`PlanAct` and scene-plan schema compatibly;
- map supported story verbs to timecoded events;
- adapt `Stage._segments()` to consume events and retain legacy behavior;
- test Bengali/Hindi/English, negation and uncertain parsing.

**Phase 3 – Character artwork and rig quality**
- improve adult/child/elderly character artwork proportions and details;
- implement coherent view set;
- repair joints, hands, clothing, skin deformation and layer order;
- keep experimental mesh path optional until proven.

**Phase 4 – Natural motion and object interaction**
- implement foot locking, weight transfer and action transitions;
- improve gestures and reactions;
- connect hand/object attachments;
- implement seat-aware sitting/standing and the highest-value interactions.

**Phase 5 – Backgrounds, lighting and camera**
- improve the most frequent target environments first;
- add coherent shadow/light layers and environmental motion;
- make camera decisions from the event timeline;
- preserve per-story day/night and profile-specific cut rhythm.

**Phase 6 – Lip-sync and visual/audio QC**
- correct word mapping and refine viseme timing;
- extend the reference comparison and QC metrics;
- create contact sheets/motion strips and inspect.

**Phase 7 – Final regression and documentation**
- run full C# tests;
- run relevant Python self-tests;
- render the 20-second benchmark;
- inspect frames and motion;
- update `ProjectUpgrade/IMPLEMENTATION_PROGRESS.md` and relevant architecture docs;
- provide exact file changes and known remaining limitations.

If any phase fails a test or visual gate, fix it before continuing. Do not pile later features on top of a broken phase.

## 14. Required final report from Claude Code

At completion, provide:

1. **Confirmed problems found** – each with file, class/function and evidence.
2. **Files changed** – every added/modified file and reason.
3. **Implementation details** – what changed in C#, Python, plan schema, assets, rig, motion, camera, audio and QC.
4. **Backward compatibility** – how old scene plans, saved characters and API requests still work.
5. **Tests run** – exact commands, pass/fail counts and any tests not run.
6. **Visual results** – paths to contact sheets, motion strips and benchmark video; what was inspected and what still does not match 1.mp4.
7. **Performance** – render duration, worker count, peak memory if available, output FPS and dropped/failed frames.
8. **Deployment notes** – any new files/dependencies and how they are copied/published to IIS; confirm Resolve features remain operational.
9. **Remaining work** – explicitly list unresolved items; do not call them complete.

Do not stop after giving me another suggestion list. Make the changes in the repository, run the tests, render the benchmark and report the real result. If a change is too large or cannot be completed safely, implement the highest-priority working subset, document the blocker and do not break existing features.
