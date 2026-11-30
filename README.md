# Animated Video Studio (Hindi & Bengali)

A local website (ASP.NET Core on IIS, edited in VS Code). You type a story in **Hindi or
Bengali**, explain the scene, pick a voice (male, female, child, elderly), and it makes an
**animated cartoon MP4 with a talking, lip-synced character**. It uses only free tools.

```
Your script ──► edge-tts / Google TTS ──► voice WAV ──► Rhubarb ──► mouth shapes
                                                     └────────────► 2D renderer (Python + Pillow) or Blender ──► PNG frames
                                                                          ffmpeg ──► MP4 + subtitles + thumbnail
```

## Which of your tools are used, and how

| What you listed | What the website does |
|---|---|
| **Microsoft Clipchamp / Edge Read Aloud** | Uses the **same Microsoft neural voices** through the free `edge-tts` tool: Hindi Swara/Madhur, Bengali Tanishaa/Bashkar (India) and Nabanita/Pradeep (Bangladesh). No account or key is needed, but it needs internet. Clipchamp itself can't be controlled by a website. |
| **Google Cloud Text-to-Speech** | Optional. Paste an API key in `appsettings.json` to use the WaveNet Hindi/Bengali voices. There is a monthly free tier, but Google asks for a billing account. |
| **TTSFree** | Website only, with no API, so the website uses edge-tts (the same kind of neural voices) instead. |
| **D-ID** | Paid credits only, so it is not built in. The website draws its own talking cartoon instead. |
| **Blender** (free) | Runs in the background. It builds the characters and backgrounds, animates them and renders the frames. |
| **Adobe Express "Animate Audio"** | Has no API, so it can't be automated. It is replaced by **Rhubarb Lip Sync** (free, offline, works with any language). |

**Child voices**: Microsoft and Google don't offer free Hindi or Bengali child voices, so
child and elderly voices are made from the adult voices by changing pitch and speed. This is
the usual free approach.

---

## The "Bengali 2D story cartoon" style (default)

This style makes videos that look like the hand-made Bengali/Hindi story channels on YouTube
(for example the village ghost-story cartoons): drawn characters with realistic Indian
proportions, bold outlines and cel shading, painted misty backgrounds, and TV-style camera work.
It is drawn by `Renderer2D/render2d.py` with **Python + Pillow**. **Blender is not needed** for
this style, and it works under IIS without a graphics card. Pillow is installed automatically on
the first 2D video, or by `install-tools.ps1`. You can also install it by hand with
`py -m pip install pillow`.

What it does automatically from your script:

| Like the reference videos | How the website does it |
|---|---|
| Realistic Indian 2D characters | Every character in your library (built-in or yours) is drawn from its settings: body type, skin, clothes (saree with border and pallu, blouse with puff sleeves, dhoti, kurta, salwar, frock, royal robe...), hair (open wavy hair, bun, braid...), extras (sindoor, bindi, gold necklaces, shakha-pola bangles, glasses, mustache, turban, crown...). |
| Talking scenes face the camera, walking is in side view | Front-view puppet for talking and actions; profile puppet for walk / run / enter / exit. Animals and birds are drawn in side view. |
| Camera work | Wide establishing shot → waist-up shot of whoever speaks → chest-up close-ups for strong moments (cry, angry, scared, laugh) → over-the-shoulder shots in two-person dialogue. Slow push-in during each shot. Dissolves between scenes. |
| Lip-sync, blinking, small head moves | Mouth shapes from Rhubarb (or the voice loudness), random blinks, head tilts while talking, eyes look at the speaker, breathing, hand-to-chest / open-palm gestures. |
| Moods and actions | wave, namaste, jump, celebrate, dance (on the music beat), fight, push, fall, sit, sleep, laugh, cry, angry, scared, think, point, clap, bow, nod, no. |
| Natural walking | Legs have thigh, shin and foot with real knee bends (inverse kinematics). The walk is driven by the distance moved, so planted feet never slide: heel strike, then foot flat, then heel lift and toe-off, then the swing. The hips bob with each step, arms swing opposite the legs with bending elbows, and the saree sways while only the feet step out from the hem. Running has a longer stride, forward lean and high knees. Characters speed up from standing and slow down to stop on their mark. |
| Smooth movement | Moves blend into each other (no snapping). Forearms and hair trail behind the movement. Standing characters shift their weight. Jumps crouch before take-off and absorb the landing. A fall buckles the knees first, then tips over like gravity, with a small bounce. Sitting folds the legs cross-legged and the camera follows the character down. Jumps, falls, dances and fights are shown in a full-body shot. |
| Dark, misty, soft backgrounds | Painted village, forest, bamboo, river, field, mountain, beach, temple, palace, school, mud-wall room... with day / evening / night / spooky colours and a blurred background in close shots. |
| Lamp-lit rooms | The character's soft shadow falls on the wall, and a warm rim light outlines them near lamps and fires. |
| Ghosts | Characters with the extra "Floats in the air (ghost)" are pale, float, and fade in at night. |

Choose it in **Cartoon type → Bengali 2D story cartoon** (it is selected by default). The other
cartoon types still use Blender exactly as before.

Note: the reference channels draw every character by hand. This website draws them
automatically, so it follows the same style, framing and movement, but it will not be a
pixel-perfect copy of an artist's drawing. Uploaded face photos are used only by the Blender styles.

Speed: on an 8-core PC, one minute of Full HD video takes roughly 1–2 minutes to draw. It uses
all CPU cores except one.

## The "Realistic people" type (real-looking humans, Blender + MPFB)

Choose **Cartoon type → Realistic people**. Every character becomes a real-looking 3D human made with
**MPFB** (MakeHuman for Blender, free, GPL) and the free **CC0 MakeHuman asset packs**: real skin with
subsurface light, eyes, eyebrows, eyelashes, teeth, hair and clothes. Rendered by
`BlenderScripts/make_realistic.py`.

| You decide | What the website does |
|---|---|
| Who the character is (man, woman, boy, girl, old man/woman, round, tall) | Body shape, age and height of a real human. Skin colour picks the closest real skin texture and face type. |
| Hair style + hair colour, clothes colours | The closest MakeHuman hair and clothes, recoloured to your colours (fabric detail is kept). Indian clothes (saree, kurta, dhoti…) are not in the free packs – the closest outfit is used, and the job log says so. |
| What each character does in each scene | Human motion, not cartoon motion: a real walking / running gait (heel strike, toe-off, knee bend, arm swing, hip sway) whose speed matches the stride so feet don't slide; breathing, weight shifts, blinks; wave, namaste, point, clap, bow, nod, no, think, laugh, cry, angry, scared, celebrate, dance, jump, fight, push, sit (a stool is added), sleep (a mat is added), fall, enter, exit. A seated person stays seated while waving, thinking, laughing… |
| What each character says | Lip-sync with real mouth shapes (visemes) from Rhubarb, head nods and hand gestures while talking; listeners turn to the speaker and nod. |
| The place and time | A real photo sky / room (HDRI shipped with Blender) per place and day / evening / night, a sun, and a soft key light that follows the camera. Some objects are built (table, bench, bed, stool, rock, pot, ball, chest, lamp, campfire, fence, well, pillar, throne, basket); the rest is shown by the photo background. Your uploaded background image works too. |
| Short (YouTube Shorts 9:16) or long (YouTube 16:9) video, resolution | **Shape**: landscape 16:9, portrait 9:16 or square. **Quality**: 480p test, 720p, 1080p, or 4K 2160p. The camera framing adapts to the shape. |

Camera: wide establishing shot → waist-up / close shots of whoever speaks, cut at each line, slow push-in,
a little hand-held movement and depth of field (background softly blurred).

**Install (once, from the website):** click **🧍 Install realistic people** in the status bar. It downloads
MPFB and the asset packs (about 450 MB) in the background – **no Administrator rights and no permission
prompt**, so it also works when the website runs under **IIS**. Progress is shown on the page and written to
`App_Data\install.log`. Where it goes:
* `C:\Tools\BlenderExtensions` when the website may write there (desktop run, or after `install-tools.ps1 -WithIis`), so
  every copy of the website shares it;
* otherwise (IIS app pool) the website's own `App_Data\BlenderExtensions`. Note: if you publish with
  "delete existing files", App_Data is wiped and you have to click the button again (the same is true for your videos).

You can also install it from a terminal: `install-tools.ps1` (installs everything incl. realistic people) or
`install-tools.ps1 -RealisticOnly`. `-SkipRealistic` leaves it out.

**Speed:** this is the slowest type. Each video first builds the humans (about 10–40 s per character), then
renders every frame. On an entry-level graphics card (e.g. Radeon RX 550) expect several seconds per 1080p frame
with EEVEE, and much more with Cycles on the CPU (used under IIS). Use the 480p test quality while writing the
story, then render 1080p once. 4K is many times slower again.

## 1. Quick start (tools are installed automatically)

Double-click **`start-website.cmd`**. That is all.

It runs `install-tools.ps1`, which checks every required application and installs the missing
ones (Windows asks once for Administrator rights, only if something is missing). Then it starts the
website at http://localhost:5080.

The **status bar at the top of every page** always shows whether each application is installed:
green = ready, red = a required tool is missing. Click **Details** for paths and help, **↻ Re-check**
after you change something, or **⬇ Install missing tools** to run the installer from the page.
When you start the site with `dotnet run` and a tool is missing, the installer also starts by itself
(at most once every 12 hours; turn it off with `"AutoInstallMissingTools": false`).

| Tool | What it does | Installed to |
|---|---|---|
| .NET 10 SDK | runs the website | winget `Microsoft.DotNet.SDK.10` |
| Python 3.12 (all users) | needed by edge-tts | `C:\Program Files\Python312` |
| edge-tts | Microsoft neural voices | `pip install edge-tts` → `...\Python312\Scripts\edge-tts.exe` |
| Blender 4.5 LTS (newest 4.5.x) | animation + rendering | `C:\Tools\Blender` |
| ffmpeg (gyan.dev essentials) | MP4, sound, thumbnail | `C:\Tools\ffmpeg` |
| Rhubarb Lip Sync (optional) | accurate mouth shapes | `C:\Tools\Rhubarb-Lip-Sync` |
| .NET 10 Hosting Bundle (`-WithIis` only) | IIS hosting | winget `Microsoft.DotNet.HostingBundle.10` |

Manual use:
```
powershell -ExecutionPolicy Bypass -File .\install-tools.ps1              # install what is missing
powershell -ExecutionPolicy Bypass -File .\install-tools.ps1 -CheckOnly   # only report
powershell -ExecutionPolicy Bypass -File .\install-tools.ps1 -WithIis     # also IIS parts
```
It is safe to run again: installed tools are skipped. The log is in `App_Data\install.log`.

Enable IIS (only if you want it) via *Control Panel → Programs → Turn Windows features on or off →
Internet Information Services*, **before** running the script with `-WithIis`.

## 2. Configure (optional)

The tool paths in `appsettings.json` → `Studio` can stay empty (`""`). The website then finds the
tools by itself in `C:\Tools`, Program Files and PATH. The installer also fills them in. Change them
only if you put a tool somewhere else:

```json
"EdgeTtsPath":  "",        // "" = find automatically
"BlenderPath":  "",
"RhubarbPath":  "",        // "off" = don't use Rhubarb (volume-based mouth)
"FfmpegPath":   "",
"ToolsFolder":  "C:\\Tools",
"AutoInstallMissingTools": true,
"GoogleTtsApiKey": "",     // optional
"RenderEngine": "auto"     // auto | eevee | cycles
```

Paths are looked up again for each video, so you don't need to restart after installing a tool.

## 3. Test in VS Code

```
dotnet run
```
Open http://localhost:5080. Wait for the status bar to turn green, then press
**Hindi sample** → **Create video**. A 20-second Draft video takes about 1–3 minutes.

## 4. Put it on IIS (this PC or another one)

Full guide: **[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)** (install, update, roll back, back up, troubleshoot).

On **this PC**, open an **Administrator** terminal in this folder and run:

```
powershell -ExecutionPolicy Bypass -File .\publish-to-iis.ps1 -SqlServer "RISHAN_PC\SQLEXPRESS"
```

For **another PC**: `make-package.ps1` (no Administrator needed) makes `dist\AnimatedVideoStudio-<version>.zip`;
on the other PC unzip it and run `install-on-iis.ps1` in an Administrator PowerShell. That PC needs no .NET SDK
and no source code.

Both use the same installer. It installs the tools (`install-tools.ps1 -WithIis`), copies the site to
`C:\inetpub\AnimatedVideoStudio` and keeps the previous version for `-Rollback`. It never overwrites your
`App_Data` or `appsettings.Production.json` (this PC's database setting).

It also sets up the app pool and site (port **8085**): no idle stop, no timed or overlapping recycling, always
running with preload so waiting videos continue after a reboot. It gives the pool `App_Data` and database access,
then checks the running site via `/api/about`. Back up with `backup-studio.ps1` (videos, characters and the
`Animation_DB` backup).

The VS Code task *"Publish to local IIS"* runs `publish-to-iis.ps1`.

### Important IIS notes
* **App pool identity.** The default `IIS AppPool\AnimatedVideoStudio` identity can't run
  programs inside *your* user folder. Install Python "for all users", or in IIS Manager →
  Application Pools → AnimatedVideoStudio → Advanced Settings → **Identity** → *Custom
  account*, and enter your own Windows user. The custom account is the simplest choice.
* **GPU under IIS.** IIS runs like a Windows service, and services often can't use the GPU,
  so Blender EEVEE may fail there. With `"RenderEngine": "auto"` the site then switches
  automatically to **Cycles on the CPU**. This always works but is slower. Use Draft quality
  for quick tests. Under `dotnet run` (your desktop session), EEVEE normally works and is fast.
* Rendering speed (approximate, 30 s video): EEVEE GPU ≈ 1–3 min · Cycles CPU 720p ≈ 10–25 min.

---

## 5. Characters and stories

### Characters page
The **🧑‍🎨 Characters** tab is your character library: 39 built-in characters (Raju, Tuni, Maa, Dadu,
Thakuma, Bholu the jester, Raja Mahendra, Rani, Mantri, Sipahi, Sadhu Baba, Chor, Rakshas…, animals
such as Kalu the dog, Gauri the cow, Bagha the tiger, Hathi Dada, Shiyal Pandit the jackal and Kumir the
crocodile, and birds such as Kaka the crow, Mitthu the parrot and Mor the peacock).
**➕ New character**: give it a name, choose body type, clothes, colours, hair, extras (crown,
turban, beard, saree, stick…), voice, voice pitch and speed. **✨ Make from description** turns text
like *“fat old man with white beard, saffron robe and stick”* into a look; **🎲 Random** invents one.
**🖼 Draw picture** renders it in Blender (5–10 s). Characters are saved in `App_Data\characters.json`
and keep the same look and voice in every video.

### Story studio
Build the story scene by scene: place (village, palace, forest, jungle, river, mountains, temple, …),
time (day/evening/night), the **characters in the scene with their movement** (walk, run, walk
in/out, fight, dance, jump, sit, sleep, laugh, cry, angry, scared, namaste, wave, point, clap, fly…),
**objects** (trees, banyan, palm, huts, well, boat, river, cave, campfire, treasure, throne, rainbow,
flock of birds…) and the **dialogue** (who speaks, what they do while speaking).
**🖼 Preview** draws one picture of a scene in a few seconds before you make the whole video.

### ✨ Auto design (the computer decides from the story)
Above the scene cards is the **✨ Auto design** bar with three switches for the whole story:
**🏞 Places & time of day**, **🧑 Characters & animals** and **🪔 Objects**. Ticked = the computer reads the
story and chooses and designs that part by itself. Everything you choose yourself always stays; untick a switch
to do that part by hand (what was chosen so far is kept on the cards for you to change). Every scene card also
has its own **✨ Auto** chips and a **✨ Auto – from the story** place, and shows "✨ Auto chose: …".

What Auto does (rules and word lists in English, Hindi and Bengali on this PC – no AI, nothing to download):
* **Places / time:** the place a scene names first (village, forest, thick jungle, farm fields, river, palace,
  market street, graveyard …) and its time of day (night, evening, "next morning", ghost words → spooky night);
  a scene that names no place stays where the story was.
* **Characters:** the whole story is read once, so "the farmer" in scene 3 is the Ramu of scene 1. Characters
  from your library come first; new ones are **designed for their role** (farmer, woodcutter, merchant, prince,
  princess, hunter, shepherd, beggar, witch, policeman, landlord, moneylender, student, traveller, …) and for
  **how the story describes them**: old / fat / tall / little → the body, poor / rich → the clothes, "with a
  stick / lantern / sword / bag / turban / beard …" → what they hold or wear, a woman's name → a woman.
* **Objects:** the things the narration tells about, in the order it names them (at most 4 a scene, none that
  the place shows anyway). New drawn objects: axe, sacks, bucket, ladder, drum, bell, flag, tent, bridge, chair,
  clay stove, plough, fishing net, books, bird cage, swing, shop stall, gate, gold coins, umbrella (2D cartoon
  types; the Blender 3D types leave these out).
* In **Script text**: leave a tag out or write `auto` in it (`[cast=auto, Raju]`, `[props=auto]`);
  `[cast=none]` / `[props=none]` = nothing by itself.

What it cannot do (it is not an AI): invent dialogue, understand hints or irony, or draw a thing that is not in
its lists – add those by hand, or import your own picture in the 📚 Asset library.

### Type of cartoon, HD, length
* **Type of cartoon** (top of the page): Realistic people · Bengali 2D story cartoon · 2D TV cartoon ·
  3D animated movie (real light, soft shadows) · Comic/anime · Storybook · Clay animation.
* **Quality**: Full HD 1080p (default), HD 720p, a quick 480p test, or 4K 2160p (very slow). 24 frames per second.
  The 3D movie type is the slowest (entry-level graphics cards: several seconds per Full HD frame).
* **Length (seconds)** per scene: the scene lasts at least that long (`[dur=8]`); without dialogue the
  characters just move (walk, dance…). The page shows the estimated video length.

### Make a character from a photo (+ a note)
In the character maker: **📷 Upload a photo** – any photo: just a face, head and shoulders, half body or the
whole body. The website first finds out **what the photo shows** (face close-up / half body / whole body, how
many people, or no person at all) and then takes from it:

* the **face** (cut out automatically, mouth on the talking line) – the cartoon styles wear it as the face, and
  **Realistic people** project it onto the 3D head (lined up on the eyes and mouth; the real 3D eyes still blink
  and the lips move with the lip-sync)
* **skin colour**, **hair colour and length** (grey / white hair → elderly), **beard / mustache**
* **clothes**: top and bottom colours and the kind of garment (long one-piece like a saree / robe, top + trousers,
  top + shorts, long skirt / dhoti)
* **build** (heavy → round man / woman) and **child / adult** (whole-body photos)

Man / woman is not guessed from the photo – it follows the **Type** you choose (or the note). With several people
in the photo the biggest face / the person in front is used.

**Whole-body photos (head to feet): the real person becomes the character.** The person is cut out of the photo
and split at the joints (head, body, upper arms, forearms with hands, legs with feet), so the **Bengali 2D story**
style animates the real person with **their own body, clothes and face**: walking (stepping in front view),
waving, pointing, talking (the mouth opens with the lip-sync), blinking, sitting and every other action. Where an
arm covered the body in the photo, the body is filled with the clothes colour. Long one-piece clothes (saree,
long dress, robe) stay one piece. This is on by default (**🧍 Use the whole body from the photo**); switch it off
to put only the face on a drawn body.

In **Realistic people** the same photo is painted onto the 3D human: the 3D clothes of the matching kind
(trousers, dress, saree…) and the skin get the photo's clothes and skin **piece by piece** – the photo's upper arm
on the 3D upper arm, forearm on forearm, thighs on thighs, the body between the shoulders and hips (with the
photo's arms taken off it) – and the face is lined up on the eyes and mouth. So the 3D person walks, sits and
talks in any camera angle wearing the clothes from the photo. The photo has no back: the back of the clothes
repeats the front, and the 3D hair stays (coloured like the photo's hair).

In the **3D cartoon types** (2D TV cartoon, 3D animated movie, comic, storybook, clay) the person is the same
cut-out puppet as in the 2D story style, standing in the 3D scene: the photo pieces (body, arms, legs, head)
hang on the joints the cartoon animation moves, so they walk, wave, dance, fight and talk (the jaw drops with the
lip-sync) next to the drawn characters. Being flat, they turn only a little towards where they walk (like a
photo face).
Best results: one person, standing straight, facing the camera, arms a little away from the body, plain background.

**The note wins:** write anything in **Note / describe the character** (English, हिन्दी or বাংলা), e.g.
*"old man, white beard, blue kurta and white pajama, glasses, serious face"* or *"লাল শাড়ি, হাসিখুশি"*. It is read
offline: type, clothes, colours bound to the garment named after them, hair style and colour, skin tone, extras,
size and the **usual face (mood)**. The page shows what it understood. A note alone (no photo) also works.

The first photo installs the analysis tools (MediaPipe, about 150–250 MB, into `App_Data\pylibs`, no
Administrator rights – also under IIS). Without internet / if that fails, only the main colours are taken. The
uploaded photo is deleted after the analysis; only the face crop is kept. **✋ Adjust the face by hand** still
opens the manual oval cropper.

### Music & dancing
Choose a song in **🎵 Music** and switch on **🎵 Dance to the music** in a scene (`[music]` in the script).
Everybody in that scene dances on the beat (the beat is found automatically), each with its own moves.
The song plays in the dance scenes (or quietly under the whole video) and gets quieter while someone speaks.

### Copy a video
Step 3 → **🎬 Copy a video**: upload any video. The website finds its scenes, places, people and speech
(speech-to-text with Whisper, installed by itself the first time, about 600 MB) and fills in the story for you.
The progress and the result appear right under the card, and a small status box in the bottom corner shows
how far it is wherever you are on the page (click it to jump to the result). When it is done you see how many
scenes, characters and dialogue lines were copied, and you can choose **Played by** one of your own characters
for each person. **✕ Cancel** stops it at any moment (characters already made from it are removed again).

### While a video is being made
Every video card has **⏸ Pause / ▶ Resume** (the programs are frozen, your PC is free) and **⏹ Stop**, and
shows the time so far and an estimate of the time left. If the website itself is stopped (Visual Studio
"Stop", an IIS recycle), the programs it started are ended too.

### 🎤 Tell the story with the microphone
Step 3 → **🎤 Tell the story** (or the 🎤 next to any dialogue line). Speak; press **Stop & write it down** – the
words are written down **on this PC** (Whisper, the same speech-to-text as *Copy a video*; Hindi, Bengali, English).
Check / correct the text, then **Put it into the story**: *“Raju says …”*, *“राजू ने कहा …”*, *“রাজু বলল …”* or
*“Raju: …”* becomes Raju's line (until the sentence ends or someone else speaks), everything else is the narrator.
Hindi / Bengali spellings of your characters' names are recognised (राजु → Raju, राजा → Raja). **✕ Cancel** stops
the recording or the writing-down at any time.

The browser asks for permission to use the microphone the first time. **Browsers only allow the microphone on
`https://` pages or on this PC (`http://localhost/...`).** From a phone or tab on `http://<PC address>/...` the
browser blocks it without asking – the panel then says so and offers **📁 Upload a voice recording** (record with
the phone's recorder app). To use the microphone directly on a phone / tab, give the IIS site an https address –
`publish-to-iis.ps1` does it automatically, or run it on its own (Administrator PowerShell):

```powershell
powershell -ExecutionPolicy Bypass -File .\enable-phone-mic.ps1      # -HttpsPort 8443 (default)
```

It makes a self-signed certificate for this PC's name and network addresses, adds an **https binding on port 8443**,
opens that port in the firewall (private networks only) and tells the website its https port. From then on, pressing
🎤 on `http://<PC address>/` shows a button **🔒 Open https://<PC address>:8443/**. The phone warns once that the
certificate is self-made – *Advanced › Continue* (or install `phone-certificate.cer` from the site to stop the
warning). Press 🎤 again: the browser **asks for permission to use the microphone** – press *Allow*. Run the script
again when the PC gets a new network address.

### ✨ Finishing touch (every new video)
Step "Shape / length" has **✨ Finishing touch (DaVinci Resolve-style)**, on by default: while the MP4 is made the
picture gets a little more contrast and colour and crisper lines, the voices are cleaned up and evened out, the
sound is set to YouTube loudness (−14 LUFS) and the video is encoded at a higher quality – in the same pass, so
nothing is encoded twice. This applies to written, spoken and *Copy a video* stories alike.

### 🌟 Perfect realistic video
Step 1 has **🌟 Make it perfect & realistic**: one click picks *Realistic people* (Blender + MPFB humans, Rhubarb
lip-sync), the **🌟 Cinema** quality and the ✨ finishing touch. Cinema = Full HD with real-camera motion blur, 48
EEVEE light passes (Cycles: 64 samples), 2 shadow rays and an f/2.0 depth of field, plus a film grade in the finish
(warm highlights / cool shadows, soft vignette, fine grain). About 2× slower than Full HD (on a Radeon RX 550 about
8.5 s per frame, i.e. ~3.5 minutes of rendering per second of video). Style and quality are remembered, so every
next story – written, spoken or copied – is made the same way until you change them.

### 🎬 DaVinci Resolve tab (simple)
The **🎬 DaVinci Resolve** tab improves **any video**: upload one (phone, camera … up to 1 GB, drag & drop) or pick
one made here. Press a one-click look (*Make it better, Bright cartoon, Cinematic, Fix a dark video, Fix a phone
video, Clear voice only, For Shorts / Reels, Upscale to 4K, Black & white, Warm & cosy*) or change anything on the
pages named like Resolve's: **Edit** (cut start / end, speed, fades, subtitles), **Color** (light, contrast, colour,
gamma, warmth, LUT), **Effects** (sharpen, noise removal, film grain, steady a shaky video, vignette), **Sound**
(clear voices, background noise, voice / music levels, bass, treble, echo, loudness), **Export** (720p … 4K, Shorts,
square, fps, quality). The original and the better copy play side by side. This runs on the website's own engine,
so it works under IIS and without DaVinci Resolve installed. The tab also checks whether DaVinci Resolve is on this
PC and offers **⚙ Check this PC & install DaVinci Resolve** (system check; you download the installer on
Blackmagic's page, the website finds it in Downloads, unpacks it and starts the setup).

### ✨ Improve a finished video
Every finished video has **✨ Improve**: brightness, contrast, colour, mid tones, warmer / cooler, your own
**LUT (.cube)**, noise removal, sharpening, vignette, burned-in subtitles; clearer voices, voice and music level
(mixed again from the separate tracks – the music ducks under the voices), bass, treble, noise removal, echo,
loudness (YouTube −14 LUFS, podcast, TV); size (720p, 1080p, 4K, **Shorts 9:16** / square with blurred sides
or filled), frame rate, speed, fades, quality. It makes a **copy** (`videos\<id>.v1.mp4` …) – the original stays.

### 🎬 DaVinci Resolve
Every new video keeps an editing package (`videos\<id>.resolve\`): **one track per character's voice**, the music
alone, the subtitles and a timeline (`.fcpxml`). In the video's **🎬 DaVinci Resolve** window:
* **Download the package (.zip)** – for any PC with DaVinci Resolve (import the .fcpxml, then *Relink Media*).
* **Send to Resolve** – then in Resolve: *Workspace › Scripts › Animated Video Studio - import* (install the script
  once with the button in that window, or download it and copy it into
  `%APPDATA%\Blackmagic Design\DaVinci Resolve\Support\Fusion\Scripts\Utility`), or *File › Import › Timeline…*.
  Everything in Resolve then works on it: Edit, Fusion, Color, Fairlight, Deliver.
* **DaVinci Resolve Studio** only (open on this PC, *Preferences › System › General › External scripting using:
  Local*, website not under IIS): **Open in Resolve Studio**, or **Render in Resolve Studio** with a LUT / saved grade
  (.drx) / render preset – the result comes back as an improved copy.

DaVinci Resolve itself is installed by you: Blackmagic Design gives the free version out after a registration form
(the window links to the official page), and only **Studio** allows other programs to control it.

### Ghost stories
Characters **Bhoot** (sheet ghost), **Petni** and **Brahmodoitto** (floating ghosts), the place **Haunted
village** and the time **Spooky night**, objects bare tree, grave, broken hut, fog. Any character can float
(extra "Floats in the air"), and **Body proportions: Realistic** gives a normal-sized head.

### Script text (the same story as text)
```
[bg=palace] [cast=Raja Mahendra, Bholu:namaste, Mantri] [props=lamp:left]
Raja Mahendra: भोलू! बताओ, आसमान में कितने तारे हैं?
Bholu (think): महाराज, उतने ही जितने मंत्री जी की दाढ़ी में बाल हैं!
Narrator: और सब हँस पड़े।

[bg=forest] [time=night] [cast=Raju:walk, Tuni:walk, Kalu:run] [props=tree*2:left, campfire]
Raju: चलो, आगे चलते हैं!
```
* Blank line = new scene. `Name: text` = that character speaks (only its mouth moves, the others look at it).
  `Name (laugh): text` = it laughs while speaking. `Narrator:` = voice over (voice set in the form).
* Names can also be words like `राजा`, `বাঘ`, `dog`, `king`. An unknown name gets a default look (the page tells you).
* Old scripts still work: `[character=boy] [bg=sky] [action=wave]` + plain text.
* Without tags the website guesses the place, time and objects from words like *जंगल, रात, नदी, মন্দির…*

You get: an **MP4** (H.264 + AAC, plays everywhere and can be uploaded to YouTube), an
**.srt** subtitle file in Hindi/Bengali, and a thumbnail.

---

## Project layout

```
AnimatedVideoStudio/
├─ Program.cs                  web API + static files
├─ appsettings.json            tool paths and settings
├─ web.config                  IIS hosting (ASP.NET Core Module V2)
├─ install-tools.ps1           checks + installs all required applications
├─ start-website.cmd           double-click: install missing tools, then start the website
├─ publish-to-iis.ps1          one-click publish to local IIS
├─ Models/Models.cs            request, scene, job
├─ Services/
│  ├─ ScenePlanner.cs          script → scenes, cast, objects, dialogue lines
│  ├─ CharacterStore.cs        character library (built-in + App_Data/characters.json)
│  ├─ PreviewService.cs        character pictures + scene previews
│  ├─ KeywordDetector.cs       English / Hindi / Bengali keyword lists (add your own here)
│  ├─ TtsService.cs            edge-tts + Google TTS, child/elderly voices
│  ├─ LipSyncService.cs        Rhubarb lip-sync
│  ├─ BlenderService.cs        runs Blender, EEVEE → Cycles fallback (hands the 2D style to Renderer2DService)
│  ├─ Renderer2DService.cs     runs the 2D story-cartoon renderer, installs Pillow if needed
│  ├─ RealisticService.cs      runs the "Realistic people" renderer (Blender + MPFB)
│  ├─ VideoPipeline.cs         whole process, ffmpeg, subtitles
│  ├─ Jobs.cs                  queue, background worker, history
│  ├─ ToolLocator.cs           finds edge-tts / Blender / ffmpeg / Rhubarb automatically
│  ├─ HealthService.cs         the checks behind the status bar
│  ├─ InstallerService.cs      runs install-tools.ps1 from the page / at startup
│  ├─ ToolRunner.cs, WavUtil.cs, Catalog.cs
├─ BlenderScripts/make_cartoon.py   3D styles: builds characters, backgrounds, lip-sync, actions, renders
├─ BlenderScripts/make_realistic.py "Realistic people": MPFB humans, human motion, visemes, HDRI light, film camera
├─ Renderer2D/                 "Bengali 2D story cartoon" style (Python + Pillow)
│  ├─ render2d.py              camera shots, poses, lip-sync, effects, writes the frames
│  ├─ people.py, face.py       front-view characters (faces, hair, clothes, jewellery)
│  ├─ profile2d.py             side-view characters for walking
│  ├─ animals2d.py             animals, birds, sheet ghost
│  ├─ scenery.py               painted backgrounds and objects
│  └─ draw.py, rig.py          drawing toolkit + cut-out puppet joints
└─ wwwroot/                    the web page (index.html, css, js)
```

## Troubleshooting

| Problem | Fix |
|---|---|
| Status bar is red | Click **⬇ Install missing tools**, or run `install-tools.ps1`. Click **Details** to see what is wrong. |
| "Install missing tools" button is not shown | The site runs under IIS (a service can't show the permission prompt). Run `install-tools.ps1 -WithIis` in an Administrator PowerShell. |
| Installer asks for permission at every start | A tool keeps failing to install. Read `App_Data\install.log`, or install it by hand and set its path. |
| "Could not start '…edge-tts.exe'" | Wrong path, or the app pool user can't reach it (see *App pool identity*). |
| Voice generation failed | edge-tts needs internet. Test in a terminal: `edge-tts --voice hi-IN-SwaraNeural --text "नमस्ते" --write-media t.mp3` |
| Mouth moves but doesn't match well | Install Rhubarb and set `RhubarbPath`. |
| Render very slow under IIS | Cycles CPU fallback is being used. Choose Draft quality, or set the app pool identity to your user and try `"RenderEngine": "eevee"`. |
| "Realistic people" says MPFB / asset packs are missing | Click **🧍 Install realistic people** in the status bar and wait until it says ready (see `App_Data\install.log`). The MakeHuman download servers are community-run; if a download fails, try again later. |
| Realistic character has the wrong clothes / no glasses | The free MakeHuman packs only have western clothes and a few accessories; the job log lists what was replaced or left out. |
| Animal or bird missing in a realistic video | The realistic type only makes people; animals and birds are left out (the job log says so). Use a cartoon type for animal stories. |
| HTTP 500.19 / 500.30 in IIS | The Hosting Bundle is missing. Install it and run `iisreset`. |
| Copy a video: no dialogue lines | Read the notes in the result box. "Speech-to-text is missing or broken": it is installed again with the next copy (needs internet). "No speech was found": the video has no clear speech. |
| Copy a video: "nothing happens" | The result is shown right under the **Copy a video** card and in the box at the bottom right of the page. The first copy also downloads speech-to-text (several minutes). |
| Voice error with Hindi text and Language = Bengali | Not needed any more: each line is read by a voice that matches its letters (Hindi or Bengali). |
| Realistic people very slow | About 5–10 s per Full HD frame on a small graphics card (e.g. RX 550). Use **HD 720p** or **Quick test** while trying a story; the job log shows the seconds per frame. |
| Want to see the temp files | Set `"KeepWorkFiles": true`. They are kept in `App_Data\jobs\<id>`. |
| Have .NET 8 instead of 10 | Change `<TargetFramework>` in the `.csproj` to `net8.0`. |
