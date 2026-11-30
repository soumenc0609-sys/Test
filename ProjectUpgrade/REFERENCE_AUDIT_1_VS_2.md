# Reference audit: 1.mp4 (target) against 2.mp4 (the studio's output) – 2026-11-29

Made for `Claude_Code_Animation_Reference_Upgrade_Spec.md`. Everything here was measured or looked at on this PC; where
something is a reading and not a measurement it says so. No picture of the reference video is kept in the project
(spec rule 7): its contact sheets were made in a temporary folder and looked at there.

## 1. The two files (ffprobe)

| | 1.mp4 (target) | 2.mp4 (ours) |
|---|---|---|
| Picture | H.264, 854x480, 30 fps | H.264, 1920x1080, 24 fps, 4329 frames |
| Sound | AAC, 44.1 kHz, stereo | AAC, 48 kHz, mono |
| Length | 1881.6 s (31:21.6) | 180.375 s |
| Bit rate | 290 kb/s | 2631 kb/s |
| Same file as | `reference.mp4` in the project root (byte-identical) | the video made at 11:19 on 2026-11-29 (job 20261129-111958-298c9b) |

The job behind 2.mp4 (its generation log, read before the logs folder was emptied later that day): type `bangla2d`,
quality fullhd, landscape, **24 fps** (the page then sent "24"), language hi-IN, Edge voices, places / people / movement
all on auto, 11 scenes, a child as the main character, daytime village / road / field / room. It was drawn with the
renderer files of the 11:18 build (see `FIXES_2026-11-29_hands_sizes.md`, "Third pass") – before today's fixes to
sizes, hands, colours and close shots.

## 2. Cuts (ffmpeg `select='gt(scene,0.30)'`, 2.mp4 scaled to 854x480 first)

| | shots | median | shortest tenth | longest tenth | mean |
|---|---|---|---|---|---|
| 1.mp4 | 84 | 11.4 s | 4.5 s | 39.5 s | 22.4 s |
| 2.mp4 | 31 | 3.1 s | 1.6 s | 12.2 s | 5.8 s |

The reference holds its pictures three to four times as long. (A threshold of 0.30 misses some cuts between two dark
pictures; the earlier measurement in `REFERENCE_MATCH_2026-11-23.md` gave 7.5–8.6 s for the night stories. Both say:
longer than ours.) Action: the story look's hold in `Stage._auto_shots` 7.0 → 9.0 s.

## 3. What the reference looks like (24 shots looked at, one frame from the middle of each)

- **People:** grown men, about 6.5 heads tall, drawn **three-quarters turned** in nearly every shot (never square to the
  camera); wide shoulders; faces with strong brows, a drawn nose, moustaches / beards, a darker shadow side on face and
  neck; shirts with collar, placket, pocket; arms shaded on one side. Outline: one even dark line.
- **Places:** night – railway station, village path, eating house, boat cabin, ruined house; textured walls, deep
  shadows, pools of lamp / torch light; one daylight shot at the end (a field path, palms, clear blue sky).
- **Colour, measured on five night frames:** average R 35–58, G 36–64, B 35–60 → brightness 37–61 of 255, neutral to
  slightly blue. People are clearly brighter than the place.
- **Camera:** wide establishing shots, two-shots from the waist up, close shots of one face, inserts (plates on a
  table, hands at a door), groups of four to six. Long holds.
- **Channel mark** top-left in every frame, a narrator's studio card at the end (the studio's own bookends / logo
  options exist for this; nothing of the reference's branding is used).

## 4. What ours looked like, on the same benchmark (see §6) before today's change

- Night village: average R 83–93, G 69–84, B 54–72 → brightness 71–85, a warm brown (red 30 above blue): **twice as
  bright as the reference and brown instead of neutral.**
- People: 6.5–7 heads tall (the story look already gives grown-ups a 12 % bigger head), a mild three-quarter squeeze,
  but they read as **standing square to the camera**: symmetric shoulders, both arms hanging the same, the face nearly
  frontal. Faces: small features, no shadow side. Shirts: a placket and buttons, no collar shape, no pocket.
- Camera: the storyboard's shot kinds work (wide / whole body / two-shot / close); a "close" shot of one man still shows
  his neighbour when they stand near each other.

## 5. The spec's "confirmed issues" checked against today's source

| Spec § | Claim | What the source says today | Done |
|---|---|---|---|
| 3.1 | reference shots are discarded in `VideoPipeline.BlenderPlan` (the list is created empty) | **Deliberate, not a bug.** The comment above that line: an internet reference picture is *looked at, never shown* – the studio draws the place itself, because a photo redrawn behind drawn people "never looked like one drawing" (the user's decision of 2026-11-20/21: `Services/ReferenceFinder`, memory of the project). `ShotTimes` is still used for the log line and by `SetTimes`. Filling the list would put those pictures back behind the people. | not changed; no test asserts the opposite |
| 3.2 | acts are not timecoded | True: `LineAct` had only Id + Action; `Stage._segments` played each for the whole line. | `LineAct.At / Start / End`, `StoryToScenes.ActionSentenceAt`, `VideoPipeline.TimeActs`, plan `acts[].start/end`, renderer reads them (legacy = whole line) |
| 3.3 | word times use `line.Text` though the voice may read `line.Say` | True: a spoken word not found as written was dropped. | `VideoPipeline.WordsOf` gives such words, in order, to the written words between the two found ones |
| 3.4 | style matching is global averages only | True. | not done (see §8) |
| 3.5 | `turn_k` is a horizontal squeeze | True. | not done |
| 3.6 | flexible skin is a prototype | True (`arap_skin.py`, needs NumPy / SciPy / OpenCV). | left optional, untouched |
| 10 | a request without "fps" gets 24 | True (`Program.cs` ReadRequest). The page itself has sent "auto" since 2026-11-23. | `Catalog.ResolveFps`: missing / auto / 0 / unknown → the type's own rate |
| 11 | a stale copy of the renderer can be used silently | Was true until this morning; `StudioPaths` now prefers the project's `Renderer2D`. | renderer logs its own path, change time, Python, Pillow, look, fps |

## 6. The benchmark

`Renderer2D/benchmark_reference.py <folder> [--ffmpeg …] [--stills]` – a fixed 28-second story (two grown men, a
lantern): village at night 0–20 s (wide → whole bodies → two-shot → close → lantern / pointing → wide), fields by day
20–24 s, a room at night 24–28 s. 854x480, 30 fps. It writes the frames, `benchmark.mp4`, `contact.jpg` (one picture of
every stretch), `strip_walk.jpg` and `report.json` (time, frames a second, the renderer line). Result of the full run:
`ProjectUpgrade/reference_benchmark/`.

## 7. Changed on 2026-11-29 for this audit

1. Night places of the story look are brought down and cooled before the people are drawn into them
   (`render2d.py` `_render_scene`): the benchmark's night village now averages R 45, G 39, B 36 (was 83 / 69 / 54;
   reference 36–40 each). Bright things in the place – lit windows, lamps – keep their colour (chosen by brightness).
   Day, evening and rooms are not touched: the benchmark's field and room are the same as before.
2. Shot hold of the story look 7 → 9 s.
3. The data fixes of §5 (frame rate, word times, timed acts, renderer line) with 17 new tests.

## 8. Not matched yet (the larger part of the spec)

- **The drawing of the people** – the main difference that remains: true three-quarter / side / back drawings with
  matched landmarks (they are still a squeezed front drawing), the face (nose, jaw, shadow side), shirt collar and
  pocket, shaded arms. Nothing of §2.1–2.3 / §4 of the spec is done beyond today's earlier hand, elbow and size fixes.
- **Turning** (`turn_k`), **flexible skin**, **foot locking**, **seat-aware sitting**, **hand–object attachment**
  (door, tool, boat), **eat / cook / call** – not started.
- **Timed actions** cover one movement per person per line, starting with its sentence. A sentence with several verbs
  ("opened the door, looked out and ran") still gives one movement; there is no per-character state carried across scenes.
- **Style comparison** per shot (boxes, proportions, edge density by region), the extended **quality checks**, and
  golden-frame tests – not started.
- **Lip-sync** – unchanged apart from the word-time mapping.
- **Places of the reference** that the studio lacks or draws simply: railway station at night, eating house, boat cabin.
