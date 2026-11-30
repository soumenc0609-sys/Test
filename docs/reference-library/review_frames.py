"""Looks through the frames of the reference videos with the user's Google AI Studio key and writes down, in words
only, what kinds of characters, places and objects appear (types and style - never names, logos or text).
    python inventory.py <frames root> <apikeys.json> <out dir>
Only the frames and the question are sent. Resumable: a batch already answered is not sent again."""
import base64
import glob
import json
import os
import sys
import time
import urllib.error
import urllib.request

ROOT, KEYFILE, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
KEY = json.load(open(KEYFILE, encoding="utf-8-sig"))["GoogleAiStudioKey"].strip()
MODELS = ["gemini-3.5-flash", "gemini-3.7-flash", "gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.1-flash-lite-preview", "gemini-3-flash-preview"]
PER_VIDEO, BATCH = 96, 24
os.makedirs(OUT, exist_ok=True)

QUESTION = """These are frames from one 2D cartoon story video (an Indian village story channel). I am building my OWN original
asset library for my own cartoons in a similar style. Do NOT copy anything: describe TYPES, not individuals - no names,
no logos, no on-screen text, no watermarks.

Look at every frame carefully and list, as JSON, every distinct thing that is drawn:

{
 "style": "2-3 sentences: line weight, shading, head/body proportions, colour palette, how backgrounds are painted",
 "characters": [ { "role": "e.g. old farmer / village woman / king / ghost woman / schoolboy / priest / shopkeeper",
     "gender": "man|woman|boy|girl|other", "age": "child|teen|adult|old",
     "build": "thin|average|fat|strong", "skin": "fair|wheatish|brown|dark|pale ghostly|green ...",
     "hair": "style and colour", "face": "moustache / beard / bindi / glasses / wrinkles ... or none",
     "clothes": "every garment with its colour, e.g. white dhoti, faded blue kurta, red-bordered white saree",
     "wears_or_carries": "turban, gamcha, stick, pot, basket, jewellery, bag ... or none",
     "mood": "usual expression" } ],
 "animals": [ { "kind": "cow / dog / cat / crow / tiger ...", "look": "colour, size, anything special" } ],
 "places": [ { "name": "short name, e.g. mud hut courtyard at night", "where": "indoor|outdoor",
     "time": "day|evening|night", "description": "what the background shows: ground, sky, buildings and what they are made of, trees, water, light sources, mood",
     "things_in_it": ["hut", "well", "banyan tree", "..."] } ],
 "objects": [ { "name": "one thing, e.g. clay water pot / bullock cart / hurricane lantern / charpai",
     "look": "shape, material, colours", "moves": "how it moves if it does (flickers, sways, rolls) or none" } ]
}

List each distinct type once per answer. Be specific about colours and materials. Only what is really visible."""


DEAD = set()          # models whose free allowance for today is used up (or that are gone): not asked again in this run


def ask(parts):
    body = json.dumps({"contents": [{"parts": parts}], "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2}}).encode()
    last = ""
    for model in MODELS:
        if model in DEAD:
            continue
        for attempt in range(3):
            if attempt:
                time.sleep(20 * attempt)
            req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % model, data=body,
                                         headers={"x-goog-api-key": KEY, "Content-Type": "application/json", "User-Agent": "cartoon-studio/1.0"})
            try:
                with urllib.request.urlopen(req, timeout=300) as r:
                    d = json.load(r)
                for p in d["candidates"][0]["content"]["parts"]:
                    if p.get("text") and not p.get("thought"):
                        t = p["text"]
                        return json.loads(t[t.index("{"):t.rindex("}") + 1]), model
                last = "empty answer"
                break
            except urllib.error.HTTPError as e:
                msg = e.read().decode("utf-8", "replace")
                last = "HTTP %d" % e.code
                if e.code in (401, 403):
                    raise SystemExit("the key was refused (%d)" % e.code)
                if e.code == 429 and "per day" in msg:
                    DEAD.add(model)
                    print("   (%s: today's free allowance is used up)" % model, flush=True)
                    break
                if e.code == 404:
                    DEAD.add(model)
                    break
                if e.code not in (429, 500, 502, 503, 504):
                    break
            except Exception as e:  # timeout, bad JSON
                last = type(e).__name__
    raise RuntimeError(last)

jobs = []
for video in sorted(os.listdir(ROOT)):
    frames = sorted(glob.glob(os.path.join(ROOT, video, "*.jpg")))
    if not frames:
        continue
    if len(frames) > PER_VIDEO:
        frames = [frames[int(i * len(frames) / PER_VIDEO)] for i in range(PER_VIDEO)]
    # (the first run asked 12 pictures at a time: what it answered stays; the rest goes 24 at a time - fewer questions)
    left = [f for i, f in enumerate(frames) if not os.path.exists(os.path.join(OUT, "%s_%02d.json" % (video, i // 12)))]
    for b in range(0, len(left), BATCH):
        out = os.path.join(OUT, "%s_x%02d.json" % (video, b // BATCH))
        if not os.path.exists(out):
            jobs.append((video, b // BATCH, left[b:b + BATCH], out))
print("%d questions to ask" % len(jobs), flush=True)
for video, n, frames, out in jobs:
    parts = [{"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(open(f, "rb").read()).decode()}} for f in frames]
    parts.append({"text": QUESTION})
    try:
        d, model = ask(parts)
        json.dump(d, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("%s part %d: %d characters, %d animals, %d places, %d objects (%s)" % (
            video, n, len(d.get("characters", [])), len(d.get("animals", [])), len(d.get("places", [])), len(d.get("objects", [])), model), flush=True)
    except RuntimeError as e:
        print("%s part %d: no answer (%s)" % (video, n, e), flush=True)
        if len(DEAD) >= len(MODELS):
            print("every model's free allowance for today is used up - run again tomorrow", flush=True)
            break
print("done")
