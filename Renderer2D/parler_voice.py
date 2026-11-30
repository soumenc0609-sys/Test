"""
🗣 Natural Bengali / Hindi voices on this PC: AI4Bharat's Indic Parler-TTS (free, Apache 2.0 licence, runs offline after
the first download). The voice is described in words - who speaks (the model's own Bengali speakers Arjun / Aditi,
Hindi Rohit / Divya), how fast, how high, how expressive, how clean the recording is - so a man, a woman, an old man,
an old woman, a boy and a girl each get a voice of their own instead of one voice pitched up or down.

The model is big (about 0.9 billion numbers): loading it takes a while, so this runs as a small worker that loads it
once and then speaks line after line:

    python parler_voice.py --serve <queue folder>          (the studio starts it once and leaves it running)

A job is <queue>/<name>.job.json: {"text": ..., "lang": "bn|hi|en", "kind": "female|male|girl|boy|oldwoman|oldman",
"pace": -1..1, "loud": -1..1, "out": "<path>.wav"}. The worker writes the wav, then <name>.done (or <name>.err with
the reason). It stops by itself after 20 idle minutes.

Setup (once; the studio does it): pip install torch transformers sentencepiece soundfile and
git+https://github.com/huggingface/parler-tts.git . The model is "gated" on Hugging Face: accept its terms once at
https://huggingface.co/ai4bharat/indic-parler-tts with a free account and give the studio your token (HF_TOKEN).
"""
import json
import os
import sys
import time

MODEL = "ai4bharat/indic-parler-tts"
SPEAKERS = {"bn": ("Arjun", "Aditi"), "hi": ("Rohit", "Divya"), "en": ("Rohit", "Divya")}
IDLE_STOP = 20 * 60


def describe(lang, kind, pace=0.0, loud=0.0):
    """the words that tell the model which voice to make"""
    male_name, female_name = SPEAKERS.get(lang, SPEAKERS["hi"])
    male = kind in ("male", "boy", "oldman")
    name = male_name if male and kind != "boy" else female_name      # (a boy's voice is made from the brighter voice)
    speed = "slow" if pace < -0.3 else "fast" if pace > 0.3 else "moderate"
    if kind in ("oldman", "oldwoman"):
        who = ("%s speaks slowly with a low, deep and slightly rough voice, like an elderly %s, calm and tired, "
               % (name, "man" if kind == "oldman" else "woman"))
        speed = "slow"
    elif kind in ("boy", "girl"):
        who = "%s speaks with a high-pitched, bright and lively young voice, playful and expressive, " % name
        speed = "fast" if pace >= 0 else "moderate"
    else:
        who = "%s speaks in a warm, natural, slightly expressive storytelling voice, " % name
    volume = " loudly and forcefully" if loud > 0.3 else " very softly, almost whispering" if loud < -0.4 else ""
    return (who + "at a %s pace%s. The recording is very clear and close-up, with no background noise." % (speed, volume))


def load():
    import torch
    from parler_tts import ParlerTTSForConditionalGeneration
    from transformers import AutoTokenizer
    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    token = os.environ.get("HF_TOKEN") or None
    model = ParlerTTSForConditionalGeneration.from_pretrained(MODEL, token=token).to(device)
    tok = AutoTokenizer.from_pretrained(MODEL, token=token)
    desc_tok = AutoTokenizer.from_pretrained(model.config.text_encoder._name_or_path, token=token)
    return dict(torch=torch, model=model, tok=tok, desc_tok=desc_tok, device=device, rate=model.config.sampling_rate)


def speak(m, job):
    """one line -> a wav file (long lines in pieces of a sentence, joined with a short breath between them)"""
    import numpy as np
    import soundfile as sf
    torch = m["torch"]
    text = (job.get("text") or "").strip()
    desc = describe(job.get("lang", "bn"), job.get("kind", "female"), float(job.get("pace", 0)), float(job.get("loud", 0)))
    pieces = split(text)
    rate = m["rate"]
    parts = []
    d = m["desc_tok"](desc, return_tensors="pt").to(m["device"])
    for p in pieces:
        pr = m["tok"](p, return_tensors="pt").to(m["device"])
        torch.manual_seed(1234)          # (the same speaker sound for every line of a character)
        with torch.no_grad():
            audio = m["model"].generate(input_ids=d.input_ids, attention_mask=d.attention_mask,
                                        prompt_input_ids=pr.input_ids, prompt_attention_mask=pr.attention_mask)
        parts.append(audio.cpu().numpy().squeeze())
        parts.append(np.zeros(int(rate * 0.18), dtype="float32"))
    wav = np.concatenate(parts[:-1]) if parts else np.zeros(int(rate * 0.5), dtype="float32")
    sf.write(job["out"], wav, rate)


def split(text, most=180):
    """sentences of at most `most` letters (the model speaks short pieces best)"""
    import re
    out = []
    for s in re.split(r"(?<=[।॥.!?])\s+", text):
        s = s.strip()
        while len(s) > most:
            cut = max(s.rfind(",", 0, most), s.rfind(" ", 0, most))
            cut = cut if cut > 20 else most
            out.append(s[:cut + 1].strip())
            s = s[cut + 1:].strip()
        if s:
            out.append(s)
    return out or [text]


def serve(queue, loader=load, speaker=speak):
    os.makedirs(queue, exist_ok=True)
    m = loader()
    open(os.path.join(queue, "ready"), "w").close()
    idle = time.time()
    while time.time() - idle < IDLE_STOP:
        jobs = sorted(f for f in os.listdir(queue) if f.endswith(".job.json"))
        if not jobs:
            time.sleep(0.15)
            continue
        for f in jobs:
            path = os.path.join(queue, f)
            stem = path[:-len(".job.json")]
            try:
                with open(path, encoding="utf-8") as fh:
                    job = json.load(fh)
                os.remove(path)
            except (OSError, ValueError):
                continue                      # (still being written: next round)
            try:
                speaker(m, job)
                open(stem + ".done", "w").close()
            except Exception as e:             # one bad line must not stop the worker
                with open(stem + ".err", "w", encoding="utf-8") as fh:
                    fh.write("%s: %s" % (type(e).__name__, e))
            idle = time.time()
    try:
        os.remove(os.path.join(queue, "ready"))
    except OSError:
        pass


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--serve":
        serve(sys.argv[2])
    elif len(sys.argv) >= 2 and sys.argv[1] == "--check":
        import importlib
        for mod in ("torch", "transformers", "parler_tts", "soundfile", "sentencepiece"):
            importlib.import_module(mod)
        print("ok")
    else:
        print(__doc__)
        sys.exit(2)
