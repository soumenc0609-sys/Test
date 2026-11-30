"""Gives the library its ghosts in a PERSON'S shape (as Petni is): pale, see-through, glowing figures with long loose
hair that hover and glide - never the old sheet / death's-head ghost body.

    python update_ghosts.py [http://localhost:5080]

One ghost of each kind the story reader chooses between (Services/StoryMind.cs):
  Bhoot         the usual one, and the one that frightens      (extras: float)
  Old ghost     the tame one that serves, carries, obeys        (float + wraith)
  Shadow ghost  a dark shape                                    (float + shadow)
  White ghost   a white veiled figure                           (float + veiled)
Safe to run again. No AI is used."""
import json
import sys
import urllib.error
import urllib.request

SITE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:5080").rstrip("/")
KEEP = ("id", "name", "base", "voice", "pitch", "rate", "skin", "top", "bottom", "accent", "hairColor", "outfit", "hair", "extras", "size", "proportion", "description", "mood")
GHOSTS = {
    "Bhoot": dict(base="tallman", outfit="lungi", hair="long", extras=["float"], skin="#8ea69c", top="#55595c", bottom="#55595c", accent="#7a1f1f",
                  hairColor="#0d0b0a", mood="angry", size=1.08, voice="male",
                  description="👕 the ghost of a man: tall, grey-green skin, wild black hair to the shoulders, a dark worn lungi, hovering above the ground"),
    "Old ghost": dict(base="oldman", outfit="dhoti", hair="long", extras=["float", "wraith", "longbeard"], skin="#9fb0b4", top="#b9b5a4", bottom="#cfccbd",
                      accent="#cfcfc4", hairColor="#e6e3dc", mood="", size=1.0, voice="oldman",
                      description="👕 a tame spirit: the pale ghost of an old man with long white hair and beard, all in white - the ghost that serves a sorcerer, carries and obeys"),
    "Shadow ghost": dict(base="tallman", outfit="robe", hair="long", extras=["float", "shadow"], skin="#2a2f3c", top="#14161d", bottom="#14161d",
                         accent="#0e1016", hairColor="#0b0c10", mood="serious", size=1.1, voice="male",
                         description="👕 a dark shape: a tall figure in a black robe with long black hair and a dark face, hovering"),
    "White ghost": dict(base="woman", outfit="plainsaree", hair="long", extras=["float", "veiled"], skin="#a9b8b2", top="#ecebe4", bottom="#ecebe4",
                        accent="#e4e4dc", hairColor="#0d0b0a", mood="", size=1.0, voice="female",
                        description="👕 a white figure: a pale woman in a plain white saree, long loose hair, hovering"),
}


def get():
    return json.load(urllib.request.urlopen(SITE + "/api/characters", timeout=60))


def save(b):
    req = urllib.request.Request(SITE + "/api/characters", data=json.dumps(b).encode(), headers={"Content-Type": "application/json; charset=utf-8"})
    return json.load(urllib.request.urlopen(req, timeout=60))


have = {c["name"]: c for c in get()}
for name, look in GHOSTS.items():
    c = have.get(name)
    b = {k: c.get(k) for k in KEEP} if c else {"id": "bhoot" if name == "Bhoot" else "", "name": name, "pitch": -20, "rate": -8}
    b.update(look, proportion="realistic")
    try:
        r = save(b)
        print("%-13s %s, %s" % (name, r.get("base"), "+".join(r.get("extras") or [])))
    except urllib.error.HTTPError as e:
        print(name, "not saved:", e.read().decode("utf-8", "replace")[:160])
left = [c["name"] for c in get() if c["base"] == "ghost"]
print("still with the old ghost body:", ", ".join(left) if left else "none")
