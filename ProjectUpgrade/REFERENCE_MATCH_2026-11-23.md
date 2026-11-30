# Matching the 7 reference videos – changes of 2026-11-23

What was measured on reference.mp4 … reference6.mp4 and what the studio did differently, fixed here.

| Measured on the references | Before | Now |
|---|---|---|
| Frame rate: night stories 30 fps (reference, reference1); folk tales and comic 25 fps (reference3-6) | 24 fps by default | "Like the reference" is the default frame rate: bangla2d 30, folktale2d / comic2d 25 (`Catalog.ReferenceFps`) |
| The king's-court cartoons (reference4, reference6) hold each drawing for 2 frames (5–12 new drawings a second); the others draw every frame | every type drew every frame | comic2d draws the characters on twos, while the camera still moves on every frame (`render2d.py` `anim_time`; option "Character drawings") |
| Shot length: night stories 7.5–8.6 s, folk tales 3.5–3.9 s, comic 3.4–4.8 s | folk tales held a shot 7 s (like the night stories) | folk tales 3.6 s, comic 3.8 s, night stories 7 s (`Stage` shot plan) |
| Night stories open with a black "সংবিধিবদ্ধ সতর্কীকরণ" warning card (0:00–0:20) | none | warning card, 6 s, in the video's language (bn / hi / en) or your own text; auto = horror / ghost stories only (`Renderer2D/bookends.py`, `VideoPipeline.AddBookendsAsync`) |
| Night stories end on an orange sunset with a pylon (30:21 / 20:21), then the channel | none | sunset ending drawn by the studio (pylon, tree line, birds, slow drift) with your channel's logo / name and "thanks for watching"; auto = horror / ghost stories |
| Every reference carries its channel's mark in a corner (night stories top-left, bright ones top-right) | none | your own logo (or channel name) in a corner of every frame, about 7 % of the height; saved once in `App_Data/channel/` (`Services/ChannelBrand.cs`, `/api/channel`) |

Already matching the references (checked, not changed): blink every 2.2–4.8 s over 3 phases, mouth shapes from the
voice with 8–10 changes a second, eyes to the speaker, breathing, side / front walks from motion capture,
loudness −14 LUFS, horror grade, fireflies, fog, lantern glow, hard cuts between scenes.

## Files

| File | Change |
|---|---|
| `Models/Models.cs` | `VideoRequest`: AnimationStep, Disclaimer, DisclaimerText, Outro, ChannelLogoPath, ChannelName, LogoCorner |
| `Services/Catalog.cs` | ReferenceFps, ReferenceStep, option lists |
| `Services/ChannelBrand.cs` (new) | saved logo + name, `/api/channel` endpoints, logo corner per type |
| `Program.cs` | reads the new form fields, `fps=auto`, saves an uploaded logo, maps ChannelBrand |
| `Services/VideoPipeline.cs` | plan.json gets `animStep` + `logo`; step 5c adds the warning card / ending; subtitles moved by the card; `<id>.story.mp4` keeps the story alone for the quality check, scene re-render and Resolve |
| `Services/ResolveExportService.cs` | the Resolve timeline / zip use the story alone (its times match the voice tracks) |
| `Services/Jobs.cs` | `.story.mp4` / `.story.json` deleted and restored with the video, not read as a job |
| `Renderer2D/render2d.py` | drawing on twos, folk-tale shot length, corner logo |
| `Renderer2D/bookends.py` (new) | draws the warning card and the sunset ending (ffmpeg drawtext joins Bengali / Hindi letters) |
| `wwwroot/index.html`, `wwwroot/js/app.js` | new options on "Make a video"; the saved channel name / logo are shown |
| `tests/.../ReferenceMatchTests.cs` (new) | frame rate, twos, logo corner, warning card on / off, subtitle shift |

The cards and the corner mark use only your own logo and name; no picture or mark from the reference channels is used.
