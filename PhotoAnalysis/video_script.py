"""
📝 Video → script: what is SAID in a video, as text, by speaker and by scene.

    python video_script.py <video> <out.json> --ffmpeg <ffmpeg.exe> [--model small] [--max-scene 30] [--language auto|hi|bn|en]

  1. the sound is taken out of the video (16 kHz mono)
  2. the speech becomes text with faster-whisper (offline on this PC: the model in STUDIO_WHISPER_DIR), every piece
     with its start and end time
  3. WHO speaks is told apart by the voice itself - no model: the pitch of every piece is measured (autocorrelation)
     and the pieces are grouped into voices by how high they are (a man's, a woman's, a child's voice). Two people
     whose voices are equally high come out as one speaker - give their lines to the right person on the page.
  4. scenes: a new scene where the picture cuts (ffmpeg scene detection) at a pause in the speech, and always before
     a scene would get longer than --max-scene seconds

out.json: {"language", "duration", "speakers": [{"id", "name", "kind", "pitch", "seconds", "lines"}],
           "scenes": [{"start", "end", "lines": [{"speaker", "start", "end", "text"}]}], "notes": [...]}
Progress lines: "SCRIPT: <percent> <message>". A fatal problem -> {"error": "..."} and exit code 1.
"""
import json
import math
import os
import re
import subprocess
import sys
import wave


def say(pct, msg):
    print("SCRIPT: %d %s" % (int(max(0, min(100, pct))), msg), flush=True)


def run(cmd):
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")


def duration_of(ffmpeg, video):
    m = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", run([ffmpeg, "-hide_banner", "-i", video]).stderr)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0


def picture_cuts(ffmpeg, video):
    """times (s) where the picture changes to another shot"""
    r = run([ffmpeg, "-hide_banner", "-i", video, "-an", "-vf", "scale=160:-2,select='gt(scene,0.30)',showinfo", "-f", "null", "-"])
    return sorted(float(x) for x in re.findall(r"pts_time:([\d.]+)", r.stderr))


def load_wav(path):
    import numpy as np
    w = wave.open(path)
    sr = w.getframerate()
    x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768.0
    if w.getnchannels() > 1:
        x = x.reshape(-1, w.getnchannels()).mean(axis=1)
    return x, sr


BANDS = 14
# the voice-activity filter in front of the recogniser: off - under background music it threw away about half of the speech
VAD = "--vad" in sys.argv


def pitch_of(x, sr, a, b):
    """(median pitch in Hz, the colour of the voice) of the voiced part of x[a..b] seconds. The colour is the shape
    of the spectrum in 14 bands from 150 to 6000 Hz (how the energy is spread - a deep chesty voice against a thin
    nasal one), without the loudness. (0, None) when no clear voice is in the piece."""
    import numpy as np
    seg = x[int(a * sr):int(b * sr)]
    win, hop = int(0.040 * sr), int(0.020 * sr)
    if len(seg) < win * 2:
        return 0.0, None
    lo, hi = int(sr / 420), int(sr / 70)
    rms_all = math.sqrt(float((seg ** 2).mean())) + 1e-9
    f0, spec = [], []
    freqs = np.fft.rfftfreq(win, 1.0 / sr)
    edges = np.geomspace(150, 6000, BANDS + 1)
    hann = np.hanning(win)
    for i in range(0, len(seg) - win, hop):
        fr = seg[i:i + win]
        fr = fr - fr.mean()
        if math.sqrt(float((fr ** 2).mean())) < rms_all * 0.5:
            continue
        ac = np.correlate(fr, fr, "full")[win - 1:]
        if ac[0] <= 0:
            continue
        k = lo + int(np.argmax(ac[lo:hi]))
        if ac[k] / ac[0] > 0.45:
            f0.append(sr / k)
            p = np.abs(np.fft.rfft(fr * hann)) ** 2
            spec.append([float(np.log(p[(freqs >= edges[j]) & (freqs < edges[j + 1])].sum() + 1e-12)) for j in range(BANDS)])
    if len(f0) < 3:
        return 0.0, None
    shape = np.mean(np.array(spec), axis=0)
    return float(np.median(f0)), (shape - shape.mean())


def kind_of(hz):
    return "male" if hz < 165 else "female" if hz < 300 else "girl"


def group_voices_by_sound(pitches, shapes, max_voices=5, limit=1.15):
    """Groups the pieces into voices by how high they are AND by the colour of the voice (see pitch_of): pieces are
    joined, closest first, until the closest two groups are further apart than `limit`. Works when the people have
    clearly different voices; two similar voices come out as one. Returns a group number per item (None = could not
    be worked out: fall back to the pitch alone)."""
    import numpy as np
    idx = [i for i, p in enumerate(pitches) if p > 0 and shapes[i] is not None]
    if len(idx) < 4:
        return None
    S = np.array([shapes[i] for i in idx])
    S = (S - S.mean(axis=0)) / (S.std(axis=0) + 1e-6)                   # every band counts the same
    P = np.array([12 * math.log2(pitches[i]) for i in idx])
    groups = [[k] for k in range(len(idx))]

    def dist(g, h):
        dp = abs(P[g].mean() - P[h].mean()) / 3.0                       # 3 semitones = one step
        ds = float(np.abs(S[g].mean(axis=0) - S[h].mean(axis=0)).mean())
        return dp + ds
    while len(groups) > 1:
        best, pair = None, None
        for a_ in range(len(groups)):
            for b_ in range(a_ + 1, len(groups)):
                d = dist(groups[a_], groups[b_])
                if best is None or d < best:
                    best, pair = d, (a_, b_)
        if best > limit and len(groups) <= max_voices:
            break
        a_, b_ = pair
        groups[a_] += groups.pop(b_)
    # a voice heard only once or twice is somebody already known speaking differently (a shout, a laugh)
    small = max(1, len(idx) // 20)
    while len(groups) > 1 and min(len(g) for g in groups) <= small:
        gi = min(range(len(groups)), key=lambda q: len(groups[q]))
        near = min((q for q in range(len(groups)) if q != gi), key=lambda q: dist(groups[q], groups[gi]))
        tiny = groups[gi]
        groups[near] = groups[near] + tiny
        del groups[gi]
    out = [-1] * len(pitches)
    for gi, g in enumerate(groups):
        for k in g:
            out[idx[k]] = gi
    last = -1
    for i in range(len(out)):                    # a piece without a clear voice: whoever spoke just before
        if out[i] < 0:
            out[i] = last
        else:
            last = out[i]
    nxt = -1
    for i in range(len(out) - 1, -1, -1):
        if out[i] < 0:
            out[i] = nxt if nxt >= 0 else 0
        else:
            nxt = out[i]
    return out


def group_voices(pitches, max_voices=5):
    """groups pitches (Hz, 0 = unknown) into voices: sorted by height, a new voice where the next one is clearly
    higher (2.5 semitones); too many groups -> the closest neighbours are joined. Returns a group number per item."""
    known = sorted((p, i) for i, p in enumerate(pitches) if p > 0)
    if not known:
        return [0] * len(pitches)
    semi = [12 * math.log2(p) for p, _ in known]
    groups = [[0]]
    for k in range(1, len(known)):
        if semi[k] - semi[k - 1] > 2.5:
            groups.append([k])
        else:
            groups[-1].append(k)

    def centre(g):
        return sum(semi[k] for k in g) / len(g)
    # a tiny group next to a big one is the same person speaking a little higher / lower
    changed = True
    while changed and len(groups) > 1:
        changed = False
        for gi, g in enumerate(groups):
            if len(g) <= max(1, len(known) // 25):
                near = min((x for x in range(len(groups)) if x != gi), key=lambda x: abs(centre(groups[x]) - centre(g)))
                if abs(centre(groups[near]) - centre(g)) < 6:
                    groups[near] += g
                    del groups[gi]
                    changed = True
                    break
    while len(groups) > max_voices:
        groups.sort(key=centre)
        j = min(range(len(groups) - 1), key=lambda x: centre(groups[x + 1]) - centre(groups[x]))
        groups[j] += groups.pop(j + 1)
    groups.sort(key=centre)
    out = [-1] * len(pitches)
    for gi, g in enumerate(groups):
        for k in g:
            out[known[k][1]] = gi
    # a piece without a clear pitch: the voice that spoke just before it (or the first one after)
    last = -1
    for i in range(len(out)):
        if out[i] < 0:
            out[i] = last
        else:
            last = out[i]
    nxt = -1
    for i in range(len(out) - 1, -1, -1):
        if out[i] < 0:
            out[i] = nxt if nxt >= 0 else 0
        else:
            nxt = out[i]
    return out


def main():
    args = sys.argv[1:]
    if len(args) < 2:
        raise SystemExit(__doc__)
    video, out = args[0], args[1]
    opt = {"--ffmpeg": "ffmpeg", "--model": "small", "--max-scene": "30", "--language": "auto"}
    for i, a in enumerate(args):
        if a in opt and i + 1 < len(args):
            opt[a] = args[i + 1]
    ffmpeg, max_scene = opt["--ffmpeg"], max(8.0, float(opt["--max-scene"]))
    notes = []

    def fail(msg):
        json.dump({"error": msg}, open(out, "w", encoding="utf-8"), ensure_ascii=False)
        say(100, "ERROR " + msg)
        return 1

    say(3, "Taking the sound out of the video…")
    total = duration_of(ffmpeg, video)
    wav = os.path.splitext(out)[0] + ".wav"
    r = run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", video, "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", wav])
    if r.returncode != 0 or not os.path.exists(wav) or os.path.getsize(wav) < 2000:
        return fail("This video has no sound that could be read.")

    say(8, "Finding where the picture changes…")
    try:
        cuts = picture_cuts(ffmpeg, video)
    except Exception:
        cuts = []

    say(14, "Listening: turning the speech into text (this is the long part)…")
    try:
        from faster_whisper import WhisperModel
    except Exception:
        return fail("Speech-to-text (Whisper) is not installed. Use “Copy a video” once on the first tab – it installs it – and try again.")
    cache = os.environ.get("STUDIO_WHISPER_DIR") or os.path.join(os.path.dirname(os.path.abspath(out)), "whisper-models")
    try:
        model = WhisperModel(opt["--model"], device="cpu", compute_type="int8", download_root=cache,
                             cpu_threads=max(1, (os.cpu_count() or 4) - 1))
        lang = None if opt["--language"] in ("", "auto") else opt["--language"]
        # (the sound is given as numbers, not as a file: reading a file needs a PyAV version this install may not have)
        audio, _sr = load_wav(wav)
        # careful settings: with a quick search (beam 2) it lost most of the speech under music and guessed the
        # language wrong; every piece is judged on its own so one bad guess does not spoil what follows
        segments, info = model.transcribe(audio, language=lang, vad_filter=VAD, beam_size=5, word_timestamps=True,
                                          condition_on_previous_text=False)
        pieces = []

        def flush(words):
            text = re.sub(r"\s+", " ", "".join(w.word for w in words)).strip()
            if text:
                pieces.append({"start": round(float(words[0].start), 2), "end": round(float(words[-1].end), 2), "text": text})

        for s in segments:
            # one piece = what one person says in one breath: cut at a pause, at the end of a sentence, and before a
            # piece gets long (whisper's own pieces run up to 30 s across several speakers)
            words = list(getattr(s, "words", None) or [])
            if not words:
                text = re.sub(r"\s+", " ", s.text or "").strip()
                if text:
                    pieces.append({"start": round(float(s.start), 2), "end": round(float(s.end), 2), "text": text})
            else:
                cur_w = []
                for w in words:
                    if cur_w:
                        gap = float(w.start) - float(cur_w[-1].end)
                        ended = cur_w[-1].word.strip()[-1:] in ("।", "?", "!", ".", "॥")
                        long_ = float(w.end) - float(cur_w[0].start) > 9.0
                        if gap >= 0.45 or (ended and gap >= 0.12) or long_:
                            flush(cur_w)
                            cur_w = []
                    cur_w.append(w)
                if cur_w:
                    flush(cur_w)
            if total > 0:
                say(14 + 66 * min(1.0, float(s.end) / total), "Listening… %d:%02d of %d:%02d" % (s.end // 60, s.end % 60, total // 60, total % 60))
        language = getattr(info, "language", "") or ""
    except Exception as e:
        return fail("The speech could not be turned into text: %s" % str(e)[:300])
    if not pieces:
        return fail("No speech was found in this video.")

    say(82, "Telling the voices apart…")
    x, sr = load_wav(wav)
    measured = [pitch_of(x, sr, p["start"], p["end"]) for p in pieces]
    pitches = [m[0] for m in measured]
    voice = group_voices_by_sound(pitches, [m[1] for m in measured]) or group_voices(pitches)
    order = []                                   # voices numbered in the order they first speak
    for v in voice:
        if v not in order:
            order.append(v)
    speakers = []
    for n, v in enumerate(order):
        mine = [i for i in range(len(pieces)) if voice[i] == v]
        ps = sorted(p for p in (pitches[i] for i in mine) if p > 0)
        hz = ps[len(ps) // 2] if ps else 0.0
        secs = sum(pieces[i]["end"] - pieces[i]["start"] for i in mine)
        words = sum(len(pieces[i]["text"].split()) for i in mine) / max(1, len(mine))
        speakers.append({"id": "v%d" % (n + 1), "name": "Voice %d" % (n + 1), "kind": kind_of(hz) if hz else "male",
                         "pitch": round(hz), "seconds": round(secs, 1), "lines": len(mine), "_words": words, "_v": v})
    # the storyteller: the voice that talks most in long sentences (a story video usually has one)
    if len(speakers) > 1:
        best = max(speakers, key=lambda s: s["seconds"])
        if best["_words"] >= 9 and best["seconds"] >= 0.3 * sum(s["seconds"] for s in speakers):
            best["name"] = "Narrator"
    elif speakers:
        notes.append("Only one voice could be told apart – every line is given to it. If several people speak, give their lines to them below.")
    sid = {s["_v"]: s["id"] for s in speakers}
    for s in speakers:
        del s["_words"], s["_v"]

    say(92, "Putting the lines into scenes…")
    scenes, cur = [], None
    prev_end = 0.0
    for i, p in enumerate(pieces):
        new = cur is None
        if cur is not None:
            length_if_added = p["end"] - cur["start"]
            cut_here = any(prev_end - 0.4 <= c <= p["start"] + 0.4 for c in cuts)
            if length_if_added > max_scene or (cut_here and p["start"] - cur["start"] >= 5.0):
                new = True
        if new:
            if cur is not None:
                scenes.append(cur)
            cur = {"start": p["start"], "end": p["end"], "lines": []}
        cur["lines"].append({"speaker": sid[voice[i]], "start": p["start"], "end": p["end"], "text": p["text"]})
        cur["end"] = p["end"]
        prev_end = p["end"]
    if cur is not None:
        scenes.append(cur)
    k = 0
    while k < len(scenes) and len(scenes) > 1:
        s = scenes[k]
        if s["end"] - s["start"] < 6.0:
            # with the next scene if that fits, else with the one before
            if k + 1 < len(scenes) and scenes[k + 1]["end"] - s["start"] <= max_scene:
                scenes[k + 1] = {"start": s["start"], "end": scenes[k + 1]["end"], "lines": s["lines"] + scenes[k + 1]["lines"]}
                del scenes[k]
                continue
            if k > 0 and s["end"] - scenes[k - 1]["start"] <= max_scene:
                scenes[k - 1]["end"] = s["end"]
                scenes[k - 1]["lines"] += s["lines"]
                del scenes[k]
                continue
        k += 1
    too_long = [k + 1 for k, s in enumerate(scenes) if s["end"] - s["start"] > max_scene + 0.5]
    if too_long:
        notes.append("Scene %s has one unbroken piece of speech longer than %d s – split it by hand if you need shorter scenes."
                     % (", ".join(map(str, too_long)), int(max_scene)))
    try:
        os.remove(wav)
    except OSError:
        pass
    json.dump({"language": language, "duration": round(total, 1), "speakers": speakers, "scenes": scenes, "notes": notes},
              open(out, "w", encoding="utf-8"), ensure_ascii=False)
    say(100, "Done")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # never leave the website without an answer
        try:
            json.dump({"error": str(e)[:400]}, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False)
        except Exception:
            pass
        print("SCRIPT: 100 ERROR %s" % e, flush=True)
        sys.exit(1)
