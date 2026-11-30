# Fix: words missing from the made videos (2026-11-21)

## What changed

| File | Change |
|---|---|
| `PhotoAnalysis/analyze_video.py` | Speech-to-text for "copy a video": `large-v3` model (falls back to medium → small if it cannot load), gentle voice-activity filter (speech under music is kept), `condition_on_previous_text=False`, and a new `fill_gaps()` pass that listens again to gaps of 2 s+ with sound but no line (up to 80, longest first). |
| `PhotoAnalysis/transcribe_audio.py` | Microphone dictation: same gentle filter and no carried-over text. |
| `Services/VideoImportService.cs` | Passes `--whisper-model large-v3`; analysis timeout 90 → 180 min. |
| `Services/DictationService.cs` | Dictation uses the `medium` model instead of `small`. |
| `Services/ScenePlanner.cs` | `SpeakerName()`: the text before a colon is a speaker only if it is a real name. "রামু বলল:" → speaker রামু; "তারপর সে বলল:" → the whole line is spoken (before, those words became a fake character and were never heard). |
| `Services/TtsService.cs` | `CleanForSpeech()` (Unicode NFC, zero-width characters / BOM / emoji removed, ZWNJ kept). When the voice service refuses a line, it is spoken sentence by sentence (then clause by clause) and joined, so only an unreadable part becomes a pause instead of the whole line. |
| `Services/VideoPipeline.cs` | Subtitles start when each sentence is actually spoken (word times from the voice service), and no piece of text is ever dropped. Voice cache key bumped (`-trim1-clean2`) so lines that were silent before are made again. |
| `tests/.../NoLostWordsTests.cs` | New tests for all of the above. |

## First run after updating

* The first "copy a video" downloads the large-v3 speech model (about 3 GB) into `App_Data/whisper-models`. It needs about 4 GB of free RAM. A 20-minute video takes much longer to analyse than before (roughly 30–60 minutes on an 8-core CPU).
* To go back to the faster model, change `"large-v3"` to `"medium"` in `Services/VideoImportService.cs`.
* Check the job log for "found in the gaps" and "spoken in N parts". Those lines show where words would have been lost before.
