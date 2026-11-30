# Story words → scene, place, action, objects (2026-11-21)

## What was found (tested on 1,331 sentences of the project's own test stories + 40 everyday sentences)

1. **Copied videos ignored the words for the place.** `VideoImportService.BuildScript` wrote a fixed `[bg=…]` from the
   frame colours only. The colour guess can never say palace, temple, haunted place, school or river - so palace and
   jungle scenes became "room" / "village".
2. **Copied videos never played the narrator's actions.** The cast was written as names only (`[cast=A, B]`), which
   turns off the automatic per-line actions - everybody stood still.
3. **Talking people only acted feelings.** A speaker's own words brought laugh / cry / anger / fear / celebrate /
   namaste / wave only - never pointing, nodding, shaking the head, thinking, bowing.
4. **Missing words.** 31 of 39 everyday action sentences found no movement at all (eating, cooking, hugging, running
   away "পালিয়ে", "भाग गया", crying out, opening a door, nodding, bowing, entering, going out …).
5. **Objects.** English plurals were not found ("cars", "bikes"); a car needed the exact word "car" ("গাড়ির টায়ার"
   was dropped because "গাড়ি" alone may be a bullock cart); there was no bicycle at all.

## What changed

| File | Change |
|---|---|
| `Services/VideoImportService.cs` | Place from the narrator's words first, then the colours (a place people name counts when the colours only said village / room / sky / night). Cast written as `[cast=auto, …]`. |
| `Services/ScenePlanner.cs` | A speaker also points, nods, shakes the head, thinks, bows, claps when the line says so. |
| `Services/KeywordDetector.cs` | ~250 new words for 22 movements, 8 movements that had no words (enter, exit, push, point, bow, nod, no, pat); English plurals; car words (tyre, puncture …); bicycle words. |
| `Services/StoryToScenes.cs` | Going / coming back in clear phrases ("ফিরে এল", "लौट आया", "went into" …); more palace words (রাজসভায়, অন্দরমহল, राजदरबार …); a car is confirmed by its tyre / puncture / driver words. |
| `Renderer2D/vehicles.py` + `scenery.py` | 🚲 the bicycle (a black roadster with carrier, mudguards, bell, lamp at night). |
| `tests/.../StoryWordsTests.cs` | New tests. |

Regression check: of the 1,331 test sentences only 19 read differently, all of them for the better (listed in the chat).
Run `dotnet test` to confirm on Windows.

## Not yet

* A character does not RIDE the bicycle or DRIVE the car - the vehicle stands in the scene.
* Things the studio has no drawing for are still left out silently.

## Water, sleeping, going somewhere (same day, later)

| File | Change |
|---|---|
| `Renderer2D/water.py` | A river FLOWS sideways (short ripples drifting downstream, glinting) - drawn by the studio, no Blender needed. Before, the sea's Blender swell rolled its crests down the picture: "a waterfall in the ground". The sea keeps the swell. |
| `Renderer2D/scenery.py` (bg_river) | A bend of the river coming from the distance, soft reflections instead of a jagged dark band; always moving. |
| `Renderer2D/waterways.py` | New objects: a river crossing the scene, a pond (uneven grassy rim, mud bank, lily pads, lotus, reeds), an irrigation canal running to the horizon between mud bunds and paddy, with a sluice. |
| `Renderer2D/render2d.py` | Going to sleep: stands by the bed → sits on it → lies down (somebody already asleep in the scene before stays lying). |
| `Services/StoryDirector.cs` | "went to bed", "ঘুমোতে গেল", "বিছানায়", "सोने चला", "बिस्तर" … always mean the bed at home, by day too. |
| `Services/StoryToScenes.cs` | A line that says somebody GOES somewhere plays them walking while it is told (not appearing there). |
| `Renderer2D/vehicles.py` | 🚏 bus stop (shelter, bench, sign) + words "bus stop", "বাসস্ট্যান্ড", "बस अड्डा" … |
