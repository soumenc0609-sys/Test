"""
🗣 The Microsoft (Edge) voice for one line - and WHEN each of its words is spoken.

    python edge_words.py --voice bn-IN-TanishaaNeural --rate=-8% --pitch=+0Hz [--volume=+10%]
                         --file line.txt --write-media line.mp3 --write-words line.words.json

The same voice service the edge-tts tool uses, asked for its word boundaries: with the sound it sends the start
and length of every word (no model, nothing guessed - the service that speaks the line says when it says each
word). The studio puts what a word names into the picture at that moment (VideoPipeline: Line.Words).

words file: [{"w": "word", "t": start in seconds, "d": length in seconds}, …]   (times in the sound as sent)
On failure: the error's name and text on stderr, exit code 1 (the studio then tries the plain edge-tts tool).
"""
import argparse
import asyncio
import json
import sys


async def speak(a):
    import edge_tts
    with open(a.file, "r", encoding="utf-8") as f:
        text = f.read()
    kw = dict(rate=a.rate, pitch=a.pitch)
    if a.volume:
        kw["volume"] = a.volume
    try:
        com = edge_tts.Communicate(text, a.voice, boundary="WordBoundary", **kw)
    except TypeError:                       # (an older edge-tts: word boundaries are what it sends anyway)
        com = edge_tts.Communicate(text, a.voice, **kw)
    words = []
    with open(a.write_media, "wb") as out:
        async for chunk in com.stream():
            kind = chunk.get("type")
            if kind == "audio":
                out.write(chunk["data"])
            elif kind == "WordBoundary":
                words.append({"w": chunk.get("text", ""), "t": round(chunk["offset"] / 1e7, 3), "d": round(chunk["duration"] / 1e7, 3)})
    with open(a.write_words, "w", encoding="utf-8") as f:
        json.dump(words, f, ensure_ascii=False)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--voice", required=True)
    p.add_argument("--rate", default="+0%")
    p.add_argument("--pitch", default="+0Hz")
    p.add_argument("--volume", default="")
    p.add_argument("--file", required=True)
    p.add_argument("--write-media", required=True)
    p.add_argument("--write-words", required=True)
    a = p.parse_args()
    try:
        asyncio.run(speak(a))
    except Exception as ex:                 # the studio reads the name ("NoAudioReceived") to decide what to do
        print("%s: %s" % (type(ex).__name__, ex), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
