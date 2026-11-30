# Voices, animals, animal sounds, haunted house and ghosts (2026-11-21)

## 1. Natural voices: the new "🗣 Indic Parler" engine (free, offline)
- AI4Bharat's Indic Parler-TTS, Apache 2.0 licence, so the speech may be used in monetised videos. It runs on your PC.
- It has its own Bengali voices (Arjun, Aditi) and Hindi voices (Rohit, Divya). Every kind of character gets a voice described in words:
  - old man and old woman: slow, low, slightly rough
  - boy and girl: high, bright and lively, with a small pitch and size lift afterwards
  - man and woman: a warm storytelling voice
  - shouting and whispering: louder or softer
  - speed: faster or slower
- One-time setup:
  1. Make a free account at huggingface.co.
  2. Open https://huggingface.co/ai4bharat/indic-parler-tts and accept its terms.
  3. In Settings → Access Tokens, make a **Read** token.
  4. In the studio, paste it under ⚙ Settings → API keys → "Hugging Face token".
  5. Choose "🗣 Indic Parler" as the voice engine.
- The first line installs torch and parler-tts (1–2 GB, into App_Data/pylibs-parler, kept apart from the other tools) and downloads the model (about 4 GB). After that it works without internet.
- Without a graphics card it is slow: roughly 5–20 seconds per line. The model loads once and stays loaded while you work, and stops after 20 idle minutes.
- Files: `Renderer2D/parler_voice.py` (the worker), `Services/TtsService.cs` (`IndicParlerAsync`), the engine lists in Program.cs, ClipsService and Prosody, the voice choice in index.html, and the `HuggingFaceToken` setting.

## 2. Realistic animals (beasts.py)
Each four-legged animal has its own build, coat, head, ears, tail and feet. A cat is no longer a small tiger. See animals_2026-11-21.jpg.

## 3. Animal and bird sounds (Services/AnimalSounds.cs)
- **When they sound:**
  - An animal calls once when it first comes into a scene.
  - It also calls when the words say so: "শিয়াল ডাকছে", "হুক্কা হুয়া", "বিড়াল মিয়াও", "कुत्ता भौंका", "शेर दहाड़ा", "the dog barked", "পেঁচার ডাক" and similar.
  - It calls even when the animal isn't in the picture, for example jackals howling far away in a ghost story.
  - Everyday words that only look like calls make no sound: মা ডাকল, ডাকাত, কাকা, কাছে, ব্যাপার, ম্যানেজার, भौंहें, and "the wind howled".
- **What you hear:**
  - **Real recordings first:** put files in `App_Data/animal-sounds/`, named after the animal (`cat.mp3`, `cat_2.wav`, `jackal.ogg`, `owl.wav` …). Use only CC0 or royalty-free sounds that allow videos.
  - Otherwise the studio makes the call itself: the right kind of call for all 33 animals and birds, but clearly a cartoon sound.
- There is a new 🐾 "animal & bird calls" tick box under 🔊 Sound effects.
- Tests: `tests/.../AnimalSoundsTests.cs`.

## 4. Haunted house (bhuter bari): a new drawing (Renderer2D/haunted.py)
It is a different house now, not the zamindar mansion made dirty:
- crooked and leaning
- a steep roof sunk in the middle, with holes showing the rafters, and a crooked chimney
- a leaning tower with a bent spire and a round attic window
- boarded windows, broken panes and a hanging shutter
- a door left ajar
- a sagging verandah with cobwebs and cracked steps
- a dead tree with claw branches
- a broken gate, a crow on the roof and dry weeds

At night two windows glow yellow-green, a figure stands in one, eyes shine in the doorway, and there are bats and mist. It is drawn from simple shapes in code, so no picture is copied. The old mansion version is kept as `old_bhuter_bari`.

## 5. Ghosts in stories (Bhoot, Petni, Brahmodoitto)
- Their eyes burn: a red glow with a hot centre.
- The lower body fades into torn, slowly swaying tails, so they hang in the air instead of standing in a sari or lungi with a straight hem.
- See haunted_ghost_before_after_2026-11-21.jpg.

## To do on your PC
`dotnet build` and `dotnet test` (C# could not be compiled here).
