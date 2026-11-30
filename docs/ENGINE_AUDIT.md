# Engine audit – drawing, animation, effects, audio, rendering

Date: 19 November 2026. Made by reading the source code and by asking the installed ffmpeg what it supports.
Nothing in this table was judged by rendering a video, except where "tested" is written.

Short names: **SP** = the story-to-video pipeline (`Services/VideoPipeline.cs`, `Renderer2D/render2d.py`),
**ES** = the Editing Studio (`wwwroot/js/editor.js`, `Renderer2D/studio_engine.py`, `studio_fx.py`, `studio_nodes.py`,
`Services/EditStudio.cs`, `EditCatalog.cs`), **Improve** = ✨ Improve (`Services/EnhanceService.cs`).

## The installed ffmpeg

`C:\Tools\ffmpeg\bin\ffmpeg.exe`, version 9.0.2 (gyan.dev "essentials" build).

- **Filters:** all 52 filters of the list in module 21 are present (529 filters in all, with vidstab, minterpolate, lut3d,
  subtitles/ass, zoompan, xfade).
- **Encoders present:** libx264, libx265, libaom-av1, prores_ks, dnxhd, libvpx-vp9, h264_nvenc, hevc_nvenc, h264_qsv, h264_amf.
  **Missing:** libsvtav1.
- **Used by the studio today:** drawtext, overlay, crop, scale, pad, setpts, fps, fade, split, concat, hstack, vstack,
  colorbalance, eq, lut3d, boxblur, unsharp, hqdn3d, vignette, subtitles, aformat, aresample, volume, amix, loudnorm,
  equalizer, sidechaincompress, silenceremove, afade, deshake, afftdn, acompressor, alimiter, atempo, deesser, aecho, ebur128.
- **Present but not used:** drawbox, drawgrid, blend, geq, rotate, zoompan, framerate, minterpolate, tblend, tmix, xfade,
  chromakey, colorkey, alphamerge, colorchannelmixer, curves, hue, gblur, displace, ass, acrossfade, compand, vidstabdetect.
  Most of these jobs (transitions, keys, curves, hue, rotation, blur, slow motion) are done by the studio's own Python
  engine frame by frame, so the picture result exists – it is just not made by that ffmpeg filter.

## What exists and what does not

| Module | Feature | Status | Where | Note |
|---|---|---|---|---|
| 1 Drawing | Freehand, pencil, brush, eraser, drawn shapes, polygon | Not implemented | – | There is no paint canvas |
| 1 | Layers: hide, lock, mute/solo, opacity, duplicate, delete | Fully implemented | ES editor.js | Tracks and clips |
| 1 | Layer reorder, merge | Partially implemented | ES | "Move to bottom" only; no merge |
| 1 | Solid / gradient background | Fully implemented | ES "solid" node; SP plain background | |
| 1 | Transparent output | Partially implemented | Clips (WebM / ProRes 4444) | Not in the ES export |
| 1 | Pattern background, grid, guides, canvas zoom | Not implemented | – | |
| 1 | Image import, crop, resize, rotate, position, opacity, mask, blend | Fully implemented | ES place_matrix, nodes | 7 blend modes |
| 1 | Text with fonts, colour picker, undo/redo, save/load, backup | Fully implemented | ES | |
| 1 | PNG/JPEG still export | Partially implemented | ES `/still` | Preview only, no download button |
| 1 | TIFF export | Not implemented | – | |
| 2 Text | English, Bengali, Hindi text; Indic fonts | Fully implemented | ES text_image (drawtext) | Joining of Bengali letters needs ffmpeg with HarfBuzz – not verified |
| 2 | Size, align, line spacing, outline, shadow, box, rotation | Fully implemented | ES | |
| 2 | Bold / italic, letter spacing | Partially implemented | ES font list | Bold by font choice only |
| 2 | Animated titles (11), typewriter, credits, lower third | Fully implemented | EditCatalog.TextAnimations | |
| 2 | SRT import / export | Fully implemented | ES; SP BuildSrt | SP writes a separate .srt |
| 2 | Word-by-word highlight, ASS files, several subtitle tracks | Not implemented | – | |
| 3 2D animation | Frame-by-frame, image sequences, sprite sheets, onion skin | Not implemented | – | |
| 3 | Timeline, frame rate, loop, keyframes, easing | Fully implemented | ES kf / ease | 6 easings |
| 3 | Curve editor | Partially implemented | ES speed curve | No graph editor |
| 4 Characters | Built-in / saved characters, photo import, size, position | Fully implemented | Catalog, CharacterStore | |
| 4 | Walk, run, jump, sit, dance, wave, enter/exit (26 actions) | Fully implemented | Catalog.Actions, render2d | |
| 4 | Blink, eyes, mouth shapes, moods, head nods, gestures, shadows | Fully implemented | render2d, face.py | Automatic |
| 4 | Movement paths | Partially implemented | ES keyframes | SP walks left-right only |
| 5 Motion | Camera pan, zoom, roll, shake; slow / fast motion, speed ramp | Fully implemented | ES camera_matrix; SP shot planner | |
| 5 | Parallax, scrolling background | Partially implemented | DepthLightService; render2d tracking | |
| 5 | Clouds, sky, birds, stars, particles, fireflies | Fully implemented | studio_fx, render2d | |
| 5 | Moving trees / grass / water in SP backgrounds | Partially implemented | AssetMaker "sway" | Painted backgrounds are still |
| 6 Scenes | Layers, blending, masks, timeline, transitions (13), save/load | Fully implemented | ES | |
| 6 | Scene transitions in generated videos | Not implemented | render2d `D = 0.0` | Hard cuts between scenes |
| 6 | Scene templates | Partially implemented | 9 node templates, samples | |
| 7 Effects | Fog, mist, smoke, glow, light rays, flare, motion blur, blur, vignette, grain, flash, reflection, chromatic, glitch, fire, rain, snow, lightning, dust, magic, shake | Fully implemented | EditCatalog.Effects (48) | ES |
| 7 | Chroma / colour / luma key, mattes | Fully implemented | ES key / matte nodes | |
| 7 | Distortion, flicker | Partially implemented | ES lensdistort, oldfilm | |
| 7 | Box blur, pixelate, ghost trails, explosion | Not implemented | – | |
| 8 Horror | Ghost transparency, fade-in, float, glow | Fully implemented | render2d | SP |
| 8 | Haunted fog, night grading, horror looks | Fully implemented | ColorPresets "haunted" | |
| 8 | Candlelight, flickering lamps, lightning in SP | Partially implemented | ES only | SP lamps do not flicker |
| 8 | Ghost trails, sudden appear / disappear in SP | Not implemented | – | |
| 9 Blender | 3D characters from shapes, sets, light, walk cycles, camera | Fully implemented | BlenderScripts/make_cartoon.py | |
| 9 | Rigged realistic people with mouth shapes | Fully implemented | make_realistic.py | MPFB |
| 9 | Depth, parallax, lights, haze, depth of field | Fully implemented | depth_light.py | "Blender depth & light copy" |
| 9 | Cloth, hair | Partially implemented | make_realistic.py | Saree only; mesh hair |
| 9 | Particles, smoke, fire, water simulation; FBX / GLB export | Not implemented | – | Import works |
| 10 Camera | Wide / medium / close / over-the-shoulder, push-in, pan, per-line shot | Fully implemented | render2d `camera()` | |
| 11 Colour | Brightness, contrast, saturation, gamma, warmth, LUT upload, denoise, sharpen, vignette, grain | Fully implemented | Improve | |
| 11 | Exposure, highlights / shadows, curves, wheels, 14 looks, before / after | Fully implemented | ES studio_color.py | |
| 11 | Black-and-white, sepia presets | Not implemented | – | By hand only |
| 12 Audio | Voice per line, music (loop, fades, ducking), sound effects, ambience | Fully implemented | VideoPipeline, SfxService | |
| 12 | Trim, mix, gain, EQ, compressor, limiter, noise reduction, loudness, waveforms | Fully implemented | ES audio graph | |
| 12 | Audio-only export | Not implemented | – | |
| 13 Lip-sync | Text → syllables → mouth shapes (Hindi, Bengali, English), placed on each line's start | Fully implemented | LipSync/lipsync.py | Not amplitude-only |
| 13 | Manual correction | Fully implemented | `{lip:±s}`, mouth editor | |
| 14 Transitions | 13 transitions in ES | Fully implemented | EditCatalog | |
| 15 Video | Trim, speed, crop, resize, fps, stabilise, burn-in subtitles | Fully implemented | Improve | One-pass deshake |
| 15 | Split, reverse, freeze, loop, slow motion, rotate, picture-in-picture | Fully implemented | ES | |
| 16 Quality | H.264, H.265, ProRes, DNxHR; 480p–4K; 12 delivery profiles; output checks | Fully implemented | DeliverCatalog, QualityService | |
| 16 | AV1, VP9 | Not implemented | – | Encoders are installed |
| 16 | GPU encoding | Partially implemented | ES only | SP and Improve use libx264 |
| 17 Rendering | Queue, progress, time left, log, pause / resume / stop, recovery after restart | Fully implemented | Jobs.cs | |
| 18 Hardware | Tool checks, disk space | Partially implemented | HealthService | No check before a render |
| 18 | CPU / RAM / GPU monitoring | Not implemented | – | |
| 19 Timeline | Multi-track timeline with trim, split, lock, mute, zoom, autosave, versions | Fully implemented | ES | |
| 22 Security | Tools started with argument lists, timeouts, job object | Fully implemented | ToolRunner.cs | |
| 22 | Three helpers start ffmpeg directly, without timeout | Partially implemented | EnhanceAssistant.cs:563, AssetImportService.cs:238, StyleCompare.cs:495 | "Stop everything" cannot end them |
| 22 | LUT file name not cleaned | Partially implemented | EnhanceService.cs:320 | Could read a .cube file outside the folder |
| 22 | Sign-in | Not implemented | – | Open to the local network |

## Sound and picture in time

All in `Services/VideoPipeline.cs`. The voice clips are laid one after the other on one clock; every line's start time
comes from that clock, and the mouth shapes (`lipsync.py`, `off = line.start`) and the picture moments are placed on it.

| Silence | Usual | With "⏱ No gaps" (new) |
|---|---|---|
| Before the first line | 0.5 s | 0.5 s |
| Between two lines of a scene | 0.3 s | 0.12 s |
| Between two scenes | 0.6 s | 0.3 s |
| After the last line | 1.0 s | 1.0 s |

## Added on 19 November 2026

- 📚 Stories page: every story of the story sites, the complete story or chosen parts, the characters and places
  found in it, who plays a character, the voice of each character, the narrator, the look and the finish.
- "One picture moment for every sentence": every sentence is a line of its own (own voice clip, own camera shot).
- "⏱ No gaps between sentences" (table above).
- New page design (`wwwroot/css/theme.css`).

## Most useful next steps (not done)

1. Dissolves between the scenes of generated videos (they are hard cuts).
2. Flickering lamps, lightning and ghost trails inside the story pipeline.
3. Word-by-word subtitles and burning subtitles into the generated video.
4. GPU encoding in the story pipeline and in ✨ Improve.
5. Black-and-white and sepia looks; AV1 / WebM delivery.
6. Still-frame download (PNG / JPEG / TIFF); audio-only export.
7. A paint canvas (module 1) and frame-by-frame animation (module 3) – the two large parts that do not exist at all.
8. Timeouts for the three direct ffmpeg helpers; clean the LUT file name.
