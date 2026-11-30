# Fixes of 2026-11-29: hands, reading, houses, real sizes

From the generated video 20261129-111958-298c9b.mp4 and the user's eight pictures, compared with reference.mp4.

| Problem in the video | Cause | Fix |
|---|---|---|
| Trees and a house half see-through, the field's lines running through the trunks (1:04, 1:29) | When a word named something new, the place's drawing melted from the old drawing into the new one over 0.7 s: two drawings at half strength | One clean cut, on the camera's own cut when one is within 0.8 s, else on the word (`render2d.py` `set_at`, `shot_at`, `_cut_time`) |
| Characters taller than houses and trees ("like monsters") | Huts, trees and palms of the painted places were a third to half of their real size for the depth they stand at; wide shots framed people knees-up at 75 % of the picture's height | Never smaller than real proportion to a person at the same depth: hut ≥ 1.7×, tree ≥ 2.4×, palm ≥ 2.2× (`scenery.py` `TRUE_SIZE`, `true_scale`); story-named houses / trees bigger (`BIG_PROPS`); outdoor wide shots show whole bodies, a grown-up about half the picture high (`render2d.py` camera) |
| Hand a pale glove, a different colour from its arm | The palm was mixed 42 % toward pale pink | 10 % (`people.py` `_open_hand`) |
| Thin ink ring at every elbow | The forearm's round top was smaller than the upper arm's inked elbow | Forearm cap covers it (`people.py` `_forearm`) |
| "Think": finger beside the cheek with the hand cut off; the other hand floating at the waist | The hand aimed at shoulder height in the middle; the other hand at an empty spot | Fingertip on the side of the chin with the forearm upright; the other hand closes round the thinking arm's elbow (`render2d.py` `think`) |
| Reading: the book floating above two hands clasped on the lap | The book stood on the hands (its foot at the grips) | Hands hold the book by its sides, the book's foot below them, thumbs over the covers, elbows at the sides (`render2d.py` reading pose, `draw_book`) |
| The saw hanging in the air over the wood | Blade drawn 64 units above the top plank | Teeth in the cut of the top plank (`things.py` `wood`) |
| Hard box across the neck in close-ups | The jaw's shadow was a straight-edged band | A soft curve following the chin (`people.py` `_torso`) |
| Tree tops like a hand with spread fingers | Six branches left the trunk at one height, all equally thin | Branches fork at different heights and taper (`scenery.py` `tree`) |
| See-through band across the near tree on the road | The horizon haze was painted over the near trees | Haze painted behind them (`scenery.py` `bg_road`) |

Checked: camera_selftest, sleep_selftest, storyboard_selftest pass; frames rendered before / after for village, forest village,
road, haat, field, river, the thinking pose (wide and close) and the reading pose.

## Second pass, same day (after the user's new video: "still not fixed")

Checked on frames rendered from the user's own story (গরম চা আর উষ্ণ কম্বল), before and after.

| Problem seen on the frames | Cause | Fix |
|---|---|---|
| A grown-up's head reached the eave of a hut, the door came to the chest | `TRUE_SIZE` hut ratio 1.7 was the whole house against a person; half of the house is roof | 2.62: the door is as tall as a person standing at the house, the eave 1.65×, the ridge about 3× (`scenery.py`); the village's two houses stand further apart (±1340), the forest village keeps one; `DOORS` moved with them |
| A hut the story names (object "hut" / "ruin") stayed small | It was drawn by `houses.village_house` directly, past the true-size rule | `draw_prop` uses `true_scale` too; named town houses, mansions, palace, temple half as big again (`BIG_PROPS`) |
| Trees among the houses reached a person's shoulder-and-a-half | ratio 2.4 at every depth | 3.3 for trees standing back (2.4 near the front, so the crown stays in the picture), palms 3.0 |
| The sky and trees behind a house showed through a slit under its thatch | The roof's front edge curves up 50 units above the wall's top; nothing was drawn between | The wall continues up into the roof, in shadow (`houses.py` `village_house`) |
| Explaining / pointing: one straight rod held out from the shoulder | fixed angles with a nearly straight elbow | elbow by the ribs, forearm lifted (palm); upper arm half up, forearm on to the finger (point) (`render2d.py` talking gestures) |
| Hand to chin / chest / a sign: the forearm grew out of the middle of the chest | full-length 2-bone IK can only reach a spot in front of the body with the elbow in front of the chest | `Renderer.arm_nat`: the elbow stays at the side, the forearm folds up to the hand, foreshortened when the hand is nearer than its length; used for think, hand signs (thumb, numbers, quiet, stop, come), raised finger, hand on chest |
| Outdoor wide shot | a grown-up half the picture high left no room for the roofs | 2.15× the tallest person |

## Third pass, same day

**Why the fixes "did nothing" in the videos:** a site started from `bin\Debug` drew with the copy of `Renderer2D` beside the
program, which only a build refreshes. The videos of 12:15 and 12:36 were drawn with the Python files of the 11:18 build.
`StudioPaths` (`Services/Jobs.cs`) now takes the project's own `Renderer2D` folder first.

| Asked / seen | Fix |
|---|---|
| Walk like the 8-pose walk-cycle reference (arms never straight rods) | side-view walk: the elbow keeps a soft bend and folds as the arm comes forward, a little more swing (`profile2d.py`); every body type uses it |
| A square step at every elbow in close-ups | the forearm's top was a fifth wider than a child's upper arm (`people.py` `_forearm`: `aw * 0.9`) |
| Hand on the chest lay flat across the belly | hand on the upper chest, the forearm slanting up to it |
| Reading: the book low on the lap at arm's length, then elbows out like wings | the open book held up in front of the chest, upper arms by the ribs, forearms toward the viewer, head bowed; a taller book (`render2d.py` reading pose via `arm_nat`, `draw_book`) |
| A bookshelf | new object `bookshelf` (wooden case, five shelves of upright books, some leaning, flat piles, gaps): `scenery.py` `_sp_bookshelf`; words bookshelf / bookcase / library / bookshop / বইয়ের তাক / বইয়ের দোকান / किताबों की अलमारी … in `KeywordDetector.cs`; in the object list of "Make a video" (`Catalog.cs`) |

The hand-pose picture (Instagram) and the two Magnific search pages (reading, bookshelves) could not be opened from here;
the reading pose and the bookshelf follow the common pattern of such drawings, not those exact pictures.

## Fourth pass, same day (the user on the 13:05 video: "the folded hand looks inside the dress, the palm is the wrong way")

| Seen | Cause | Fix |
|---|---|---|
| A hand brought in front of the chest was half hidden by the dress | the parts were drawn one whole arm after the other, so the second arm's sleeve was painted over the first arm's hand | both upper arms (with sleeves) first, then both forearms and hands (`rig.py` `ORDER`, `render2d.py` seated order) |
| Hand on the chest showed its palm to the viewer | the open-palm drawing was used | the back of the hand, straight fingers with nails, turned toward the other shoulder (`render2d.py` "chest" gesture) |

## 🔍 AI look-over (2026-11-29, the user: "draw, then verify with Google AI Studio or whatever AI is in Settings, and improve")

With an AI key saved in ⚙ Settings **and Non-AI production mode switched off**, every 2D video is shown to that AI twice
(`Services/AiReview.cs`, `VideoPipeline.AiLookOverAsync`, `Renderer2D/proof_sheet.py`):

1. **Before drawing** – one small picture of every scene (up to 18, on numbered sheets of six: one request a sheet) with the
   scene's words. A wrong place / time of day, a missing thing the words name, a thing that does not belong are put right in
   the plan – only where the computer chose; what you chose by hand, an attached picture and the picture box stay. The video
   is drawn from the corrected plan.
2. **After drawing** – the same moments from the finished frames; remarks go to the video's log (👁 lines).

Remarks about the drawing itself (sizes, hands, something floating) cannot be repaired by a plan change: they are written
to the log (✏ lines) and to `App_Data/logs/generation/<video id>.aireview-before.json` / `-after.json` (findings + the AI's
raw answers), to be worked into the drawing code. Tested for real on 2026-11-29 with gemini-3.5-flash-lite (two test videos
in a separate test folder): the answers are read; that small model called both test scenes fine.

## Fifth pass, same day (the user on the 13:43 video, and on "Copy a video")

| Asked / seen | Cause | Fix |
|---|---|---|
| Close shots "not clear", black lines seem to move, "hypnotising" | a close shot showed 0.46 of the body: the head filled over half the picture, the drawing (made for 2.4 px a unit) and the place (1 px a unit) were enlarged 2-3 times, every small head movement became a large one; the extreme close-up crept 6 % toward the face | close shot 0.58 of the body, extreme close-up 0.32 (was 0.21) with a 2.5 % creep; characters drawn at up to 3 px a unit (`render2d.py`) |
| A palm bigger than natural | half a palm was 3.7 % of the body's height | 3.0 % (`people.py` `_hu`) |
| Some scenes very reddish | at its real size the mud house fills the picture; its wall, plinth and pots were orange-brown / terracotta | a pale clay wall and plinth, dull brown pots, a thinner border line (`houses.py`) |
| Copy a video: keep everything, only the people the studio's own drawings | a copy changed names, looks and places by default; places came from a guess of 18 kinds; voices were always the studio's | defaults: names and places stay, looks new; **the place of every scene** is taken from the video (middle colour of up to 11 frames of the scene - what moves disappears - then people who stood still are painted over), redrawn as a cartoon drawing and used as that scene's place (`analyze_video.py` `scene_plates`, `LinePictures.AddScenePlate`, `{img:…} {cam:scene}`); **the video's own voice** of every line is cut from its sound and used like a recording (`{rec:…}`, new box "🔊 Keep the voices of the video") (`VideoImportService`) |
| A real person's video must come out as animation only | a `{cam:scene}` picture was put behind the people as it was | it is always redrawn as a cartoon drawing first (`ScenePlanner`, `LinePictures.ToonOf`); the people were already only measured and drawn anew |

Not copied yet: how the people move inside a scene and the camera's distance per scene (the analysis now records
`size`, the height people stand at, but nothing uses it), and the music between the lines. People who stand still are
painted out roughly (a smear) - cleanly only where the detector sees the whole person; cartoon figures are often missed.

## Memory (2026-11-29, "The 2D renderer stopped … MemoryError" at 2281 / 3066 frames)

My own change of the fifth pass caused it: characters drawn at `k_wide * 4.2` px a unit took 2.25 times the memory in each of
11 worker processes on a 14 GB PC. Now `k_wide * 3.2` (1.3 times the old size); the renderer starts no more workers than the
free memory carries (about 0.9 GB each, 1.5 GB left for the PC: `render2d.py` `free_memory_gb`), and when memory still runs
short it keeps the frames already drawn and draws the missing ones with half the workers instead of stopping the video.

## Colours (2026-11-29, the user: "it was reddish, now it is greenish - real colours, not reddish, greenish, yellow")

Cause: a scene with a 📐 reference picture was brought 60 % of the way to that picture's own average red, green and blue
(`linepics.grade_lut`): a picture full of trees turned the whole scene green, a sunset or a mud wall red, a lamp-lit room
yellow - a different cast in every scene. Now only the picture's LIGHT is taken (brightness and contrast, at most ±30 levels,
36 % of the way), the same for all three colours, so nothing changes hue. Daylight grade neutral (`render2d.py` `GRADES`
"day": no red push, softer black point); the day room's wall a paler clay (`scenery.py` `_interior`).

## 🦯 Walking with a stick (2026-11-29, the user: "when dadu walks with his lathi …"; the reference link did not arrive)

Side view (`profile2d.py` `draw`): the stick was a short twig drawn into the hand, swinging with the arm. Now, for anybody
with the extra "stick" who walks or stands in side view: a stick as long as the leg, drawn every frame from a knob above the
hand down to the ground; its foot is put down ahead together with the opposite foot, stays ahead of the body and is lifted
with that foot's next step; the near hand rides on its top with the elbow bent behind (two-bone reach); the back is bent
forward (+0.10) and the steps are a fifth shorter. The front view's stick (`people.py`) is unchanged.

## Evening: house size, roof, rail gari, running frock

- Houses "very big": hut ratio 2.62 → 2.15 (`scenery.TRUE_SIZE`), named buildings 3.0-3.4 (`BIG_PROPS`), village houses at ±1200, far trees a little lower.
- "Cloud on the roof": the straw lines on the roof's side were drawn see-through straight on the layer, which cut see-through slits - sky and drifting clouds showed through. Solid lines now (`houses.py`).
- "rail gari" drew a car: train words with a space added, and a train in the sentence removes car / cart (`KeywordDetector.Props`; `RailGariTests.cs`).
- Running frock "fixed like a banner": the skirt is drawn each frame from the waist of the leaning body out to the front and back thigh, trailing in a run (`profile2d._draw_frock`).

## Sounds per line, music per scene (2026-11-29, the user: "sounds must be after every dialogue … background music scene-wise")

- Every dialogue line has "🔔 Sound after this line" (15 studio-made sounds): script tag `{snd:clap}`, `Line.SoundAfter`,
  `Storyboard.TakeSound`, `SfxService.LineSounds / LineEvents`; played 0.08 s after the line ends, the pause after the line is
  at least the sound's length (max 1.6 s); always played, whatever sound kinds are ticked off.
- Every scene card has "🎼 Music of this scene": script tag `[score=sad]`, `Scene.Score`; it comes before the whole-video
  choice in `VideoPipeline.SceneMood`, and a short scene keeps it (`SteadyMoods`).
- Page: `wwwroot/js/app.js` (LINE_SOUNDS, SCENE_SCORES, lineSnd / score handlers). Tests: `LineSoundTests.cs`.
- Not done: own sound files per line, "no music in this scene", per-line volume.

## Sounds written in words, on every line (2026-11-29, late)

- Every dialogue line (Make a video and Stories pages) has, beside "🔔 Sound for this line", a text box: "walking from “word” to
  “word”; rest laughing", "jump after “word”", also in Bengali / Hindi. Script tag `{sfx:…}`, `Line.SoundPlan`,
  `Storyboard.TakeSoundPlan`, `SfxService.PlanEvents` (times from the voice's word times, else from the word's place in the
  line); what cannot be read is named in the video's log, nothing is guessed. Tests: `SoundPlanTests.cs`.
- Page look: picture rows blue, sound rows amber, "More for this line" grey, scene music violet; each dialogue line is its own
  card; scene cards have a header band (`wwwroot/css/theme.css`, end of file).

## Place per line, line numbers, compact look (2026-11-29, late)

- "📍 Place for this line" on every dialogue line (Make a video, Stories): a list of places and a text box. Page only
  (`app.js` toScript / parse, `storylib.js`): such a line starts a new part of the scene with its own `[bg=…]`, or with
  `[place=words]` whose words go first into `[show=…]` so the studio's own reader picks the place. No C# change.
- Every dialogue shows its number in the scene (CSS counter). Smaller fields; colours taken from the reference page the user
  named (violet #7562f4, cyan, ink #31304a); place rows green.

## People per dialogue, how a scene opens (2026-11-29, night) - page only, no C# change

- "👥 People in this line" on every dialogue (pick from the characters or type names): such a line starts a part of the scene
  whose `[cast=…]` also has them; `[extra=Names]` keeps them apart from the scene's own people when the script is read back.
- "🎬 How this scene opens" on every scene card: a paragraph of its own before the scene, `[opening] [dur=3] [show=words]`, no
  lines - a silent picture, then the dialogues. Stories page: the same two fields (text boxes).
- The place written in words now uses `[spot=…]` (the server reads `[place=…]` / `[where=…]` as a place ID and `[with=…]` /
  `[people=…]` as the cast - do not use those names for new tags). "Dialogue N" labels on every line. Cache stamps on the CSS / JS links.
- Each added person of a dialogue has its own movement (goes into the part's `[cast=Name:action]`), clothes (the same
  `applyDress` as the scene's characters - whole video) and "what they do" in words (appended to `[show=…]` for the story
  reader, kept in `[extranote=Name=words; …]`). Stories page: "Name: what they do; Name: …" in the people box.

## Who does what to whom (2026-11-29, night)

- Every dialogue (Make a video, Stories): "🤼 Who does what to whom" - who, verb (fights / pushes / pulls / gives / shakes hands /
  pats / points), whom or what, what the other does (falls, is scared, fights back, cries, runs, gets angry, laughs), or one
  sentence in words ("Raju pushes Thakuma; Thakuma falls") that fills the choices (`app.js` `readAct`). Script: the two
  movements as `{do:Name=action}` / the speaker's own movement, plus `{act:Who>verb>Whom>react>words}` for the card
  (`Storyboard.LineTags` knows `act`, so it is never spoken - needs the rebuilt site).
- Renderer: new movement `pull` (fists out, leaning back, heave after heave); a pusher and a puller step in to arm's reach;
  whoever stands in front of them rocks back / is drawn forward in the same rhythm (`Renderer.shoved_by`). C#: action `pull`
  in the catalogue with English / Bengali / Hindi words.
- Not done: pushing / pulling a THING moves the person's arms only - the thing does not move and the person does not walk to it.
