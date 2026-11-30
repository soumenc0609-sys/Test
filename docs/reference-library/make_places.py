"""Puts the live places of places.json into the studio's gallery (Asset library → Places):

    python make_places.py [http://localhost:5080]

Each is one of the studio's own painted places at a time of day with a few of its own objects - the kinds of places
seen in the reference videos, never a copy of one. They are kept as "place + time + objects", not as finished pictures:
a scene set there is painted by the renderer, so its clouds, trees and water move and the people stand in it on their
own layer. The site must be running a build that has POST /api/assets/places/preset (rebuild after 19 Nov 2026).
No AI is used. Safe to run again: the same place is not added twice."""
import json
import os
import sys
import urllib.error
import urllib.request

SITE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:5080").rstrip("/")
places = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "places.json"), encoding="utf-8"))
ok = 0
for p in places:
    body = {"name": p["name"], "background": p["background"], "time": p["time"], "props": p.get("props") or [],
            "tags": ["from the reference review", p.get("seen", "")],
            # the words (English, Bengali, Hindi) that set a story's scene at this place again
            "words": p.get("words") or []}
    req = urllib.request.Request(SITE + "/api/assets/places/preset", data=json.dumps(body).encode(), headers={"Content-Type": "application/json; charset=utf-8"})
    try:
        r = json.load(urllib.request.urlopen(req, timeout=300))
        ok += 1
        print("%-38s %s%s" % (p["name"], r.get("use"), "" if r.get("picture") else "   (no picture could be drawn)"), flush=True)
    except urllib.error.HTTPError as e:
        if e.code in (404, 405):
            raise SystemExit("This site does not have the live-place feature yet: rebuild it in Visual Studio (or publish), then run this again.")
        print("%-38s not added: %s" % (p["name"], e.read().decode("utf-8", "replace")[:160]), flush=True)
print("%d of %d places are in the gallery" % (ok, len(places)))
