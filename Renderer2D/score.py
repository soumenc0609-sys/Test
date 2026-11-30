"""
🎼 The studio's own background score - composed and played by this code (no AI, no recordings, no samples):
like the reference's videos, a soft music bed runs under the whole story and is never silent, about 26 dB below
the voices (measured on reference.mp4: its quietest moments sit ~27 dB under the speech peaks, the bed is weighted
to the low frequencies and tonal).

Per scene the mood decides the music:
  day       tanpura drone + bansuri phrases in raga Bhupali (S R G P D)
  evening   tanpura + bansuri in Yaman (S R G M# P D N), a soft pad
  night     a low dark pad + sparse bansuri in a dark scale (S r g P d)
  sad       slow pad + slow phrases in Bhairavi
  happy     brighter, quicker Bhupali phrases over the drone
  tense     a low drone with a heartbeat pulse and a trembling high cluster (no melody)
The melody only plays in the pauses between lines; the whole score dips under every spoken line; the moods
cross-fade over ~1.2 s where a scene with another mood begins (a cut in the picture, a smooth change in the music).

    python score.py job.json out.wav
job.json: {"total": s, "rate": 24000, "voice": "path to the voices wav (for the level)", "seed": n,
           "scenes": [{"start", "end", "mood"}], "speech": [[start, end], ...]}
"""
import json
import math
import sys
import wave

import numpy as np

TONIC = 146.83          # D3 - the "Sa"
SCALES = {
    "day": [0, 2, 4, 7, 9],
    "happy": [0, 2, 4, 7, 9],
    "evening": [0, 2, 4, 6, 7, 9, 11],
    "night": [0, 1, 3, 7, 8],
    "sad": [0, 1, 3, 5, 7, 8, 10],
}


def hz(semi, octave=0):
    return TONIC * 2 ** (semi / 12.0 + octave)


def env_adsr(n, sr, a, r):
    e = np.ones(n, np.float32)
    na, nr = max(1, int(a * sr)), max(1, int(r * sr))
    e[:na] = np.linspace(0, 1, na)
    if nr < n:
        e[-nr:] *= np.linspace(1, 0, nr)
    return e


def tanpura(total, sr, rnd, level=1.0):
    """the drone: Pa, Sa', Sa', Sa plucked in turn, each a buzzing bloom of harmonics (jawari)"""
    out = np.zeros(int(total * sr), np.float32)
    notes = [hz(7, -1), hz(0), hz(0), hz(0, -1)]
    step = 0.95
    t0 = 0.0
    k = 0
    L = int(3.4 * sr)
    tt = np.arange(L) / sr
    cache = {}
    while t0 < total:
        f = notes[k % 4]
        if f not in cache:
            s = np.zeros(L, np.float32)
            for h in range(1, 16):
                bloom = (1 - np.exp(-tt * (3.5 + h * 0.2))) if h > 3 else 1.0
                amp = (1.0 / h ** 0.85) * np.exp(-tt * (0.45 + 0.09 * h)) * bloom
                s += (amp * np.sin(2 * np.pi * f * h * tt * (1 + 0.0004 * h) + rnd.uniform(0, 6.28))).astype(np.float32)
            cache[f] = s / 3.0
        i = int(t0 * sr)
        seg = cache[f][: max(0, len(out) - i)]
        out[i:i + len(seg)] += seg * (0.85 + 0.15 * rnd.random())
        t0 += step * (0.97 + 0.06 * rnd.random())
        k += 1
    return out * level


def pad(total, sr, semis, rnd, level=1.0, tremolo=0.0, octave=0):
    """a soft string-like pad: detuned voices with rolled-off harmonics, slowly breathing"""
    n = int(total * sr)
    t = np.arange(n) / sr
    out = np.zeros(n, np.float32)
    for s in semis:
        f = hz(s, octave)
        for det in (-0.004, 0.0, 0.0045):
            ph = rnd.uniform(0, 6.28)
            for h in range(1, 7):
                out += (np.sin(2 * np.pi * f * (1 + det) * h * t + ph * h) / (h ** 1.6)).astype(np.float32)
    breathe = 0.75 + 0.25 * np.sin(2 * np.pi * t / 9.0 + rnd.uniform(0, 6.28))
    if tremolo:
        breathe = breathe * (1 - tremolo + tremolo * (0.5 + 0.5 * np.sin(2 * np.pi * 6.5 * t)))
    return out * breathe.astype(np.float32) * level / (len(semis) * 3)


def flute_note(f0, f1, dur, sr, rnd):
    """one bansuri-like note: a breathy sine with soft harmonics, a slide (meend) from f0 to f1, late vibrato"""
    n = int(dur * sr)
    t = np.arange(n) / sr
    glide = np.clip(t / 0.09, 0, 1)
    f = f0 + (f1 - f0) * glide
    vib = 1 + 0.006 * np.sin(2 * np.pi * 5.2 * t) * np.clip((t - 0.25) / 0.3, 0, 1)
    ph = np.cumsum(2 * np.pi * f * vib / sr)
    tone = np.sin(ph) + 0.22 * np.sin(2 * ph) + 0.08 * np.sin(3 * ph)
    noise = rnd.standard_normal(n).astype(np.float32)
    # breath: noise with the pitch's rhythm, kept high and quiet
    breath = np.convolve(noise, np.ones(6) / 6, mode="same") * 0.07
    e = env_adsr(n, sr, 0.10, 0.22)
    return ((tone + breath) * e).astype(np.float32)


def melody(total, sr, scale, gaps, rnd, slow=1.0, octave=1):
    """phrases of 3-6 notes in the pauses between lines, ending on Sa or Pa"""
    out = np.zeros(int(total * sr), np.float32)
    deg = 0
    for (a, b) in gaps:
        t = a + 0.35
        if b - t < 1.1:
            continue
        nnotes = rnd.randint(3, 6)
        prev = None
        for k in range(nnotes):
            dur = rnd.choice([0.45, 0.6, 0.8, 1.1]) * slow
            if t + dur > b - 0.2:
                break
            deg = max(-2, min(len(scale) + 2, deg + rnd.choice([-2, -1, -1, 1, 1, 2])))
            if k == nnotes - 1:
                deg = rnd.choice([0, len(scale)]) if 7 not in scale else rnd.choice([0, scale.index(7)])
            semi = scale[deg % len(scale)] + 12 * (deg // len(scale))
            f = hz(semi, octave)
            seg = flute_note(prev or f, f, dur + 0.15, sr, rnd)
            i = int(t * sr)
            seg = seg[: max(0, len(out) - i)]
            out[i:i + len(seg)] += seg
            prev = f
            t += dur
        deg = 0
    return out


def heartbeat(total, sr, period=1.15):
    out = np.zeros(int(total * sr), np.float32)
    L = int(0.35 * sr)
    tt = np.arange(L) / sr
    thump = (np.sin(2 * np.pi * 52 * tt) * np.exp(-tt * 14)).astype(np.float32)
    t0 = 0.2
    while t0 < total:
        for d, a in ((0.0, 1.0), (0.26, 0.7)):
            i = int((t0 + d) * sr)
            seg = thump[: max(0, len(out) - i)] * a
            out[i:i + len(seg)] += seg
        t0 += period
    return out


def reverb(x, sr, rnd, length=2.2, wet=0.32):
    n = int(length * sr)
    t = np.arange(n) / sr
    ir = (rnd.standard_normal(n) * np.exp(-t / 0.55)).astype(np.float32)
    ir[0] = 0
    ir /= np.sqrt(np.sum(ir ** 2)) + 1e-9
    m = len(x) + n
    nfft = 1 << (m - 1).bit_length()
    y = np.fft.irfft(np.fft.rfft(x, nfft) * np.fft.rfft(ir, nfft), nfft)[: len(x)].astype(np.float32)
    return (1 - wet) * x + wet * y


def lowpass(x, sr, cutoff):
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / sr)
    X *= 1 / (1 + (f / cutoff) ** 4)
    return np.fft.irfft(X, len(x)).astype(np.float32)


# ---------------------------------------------------------------------------- 🎵 cartoon tunes (bright looks)
# Lively music for the comic / folk-tale cartoons, composed here note by note (no recordings, no samples, no AI):
# a plucked melody that repeats and answers itself like a tune (A A' B A'), a plucked bass, and hand drums.
GROOVES = {
    #            tempo  scale (semitones)        drums (16 steps: D low, t high, k tick, . rest)   bass steps      melody
    "playful": (108, [0, 2, 4, 7, 9],         "D..kt.k.D.D.t.k.", [0, None, 7, None, 0, None, 7, 4], 1.0),
    "chase":   (148, [0, 2, 4, 7, 9],         "D.ktD.ktD.ktDkkt", [0, 0, 7, 7, 0, 0, 7, 9], 1.0),
    "royal":   (88,  [0, 2, 4, 6, 7, 9, 11],  "D...t...D.D.t...", [0, None, None, 7, 0, None, 4, 7], 0.8),
    "sneaky":  (84,  [0, 2, 3, 7, 8],         "k...k..k....k...", [0, None, None, None, 3, None, None, None], 0.7),
    # 🎶 a rhyme / nursery verse: a skipping tune with a clear beat to say the verse to - bright, simple, the bass
    # stepping home - fifth - home like a clapping game
    "rhyme":   (118, [0, 2, 4, 7, 9],         "D.k.t.k.D.kkt.k.", [0, None, 4, None, 7, None, 4, 2], 1.3),
}


def pluck(f, dur, sr, bright=1.0):
    """a plucked string (santoor / dotara-like): harmonics that die away, the high ones fastest"""
    n = int(dur * sr)
    t = np.arange(n) / sr
    s = np.zeros(n, np.float32)
    for h in range(1, 9):
        s += (np.sin(2 * np.pi * f * h * t) * np.exp(-t * (2.6 + 1.7 * h / bright)) / h ** 1.1).astype(np.float32)
    s[: int(0.004 * sr)] *= np.linspace(0, 1, int(0.004 * sr))
    return s


def drum(kind, sr, rnd):
    """hand drums made from sines and noise: D = the low open stroke (a falling thump), t = the high ringing stroke,
    k = a dry finger tick"""
    if kind == "D":
        n = int(0.34 * sr)
        t = np.arange(n) / sr
        f = 62 + 70 * np.exp(-t * 26)
        return (np.sin(2 * np.pi * np.cumsum(f) / sr) * np.exp(-t * 11)).astype(np.float32) * 0.6
    if kind == "t":
        n = int(0.22 * sr)
        t = np.arange(n) / sr
        ring = np.sin(2 * np.pi * 318 * t) + 0.5 * np.sin(2 * np.pi * 642 * t)
        return (ring * np.exp(-t * 20) + rnd.standard_normal(n) * np.exp(-t * 90) * 0.5).astype(np.float32) * 0.5
    n = int(0.06 * sr)
    t = np.arange(n) / sr
    return (rnd.standard_normal(n) * np.exp(-t * 130)).astype(np.float32) * 0.28


def tune(scale, rnd, lively=1.0):
    """a 4-bar tune of 32 eighth-note slots (scale degree or None = rest), built like a song: a short idea (A), the
    same idea ending differently (A'), an answer higher up (B), and A' again to close on the home note"""
    def idea(start):
        deg, out = start, []
        for k in range(8):
            if k in (3, 7) and rnd.random() < 0.55 / lively:
                out.append(None)                       # a breath
                continue
            deg = max(-1, min(len(scale) + 3, deg + rnd.choice([-1, -1, 1, 1, 2, -2, 0])))
            out.append(deg)
        return out
    a = idea(2)
    a2 = a[:5] + [a[4] - 1 if a[4] is not None else 1, 0, None]
    b = idea(4)
    return a + a2 + b + a2


def groove_layer(mood, total, sr, rnd):
    tempo, scale, pattern, bass, lively = GROOVES[mood]
    n = int(total * sr)
    out = np.zeros(n, np.float32)
    six = 60.0 / tempo / 4                             # a sixteenth note
    eighth = six * 2
    hits = {k: drum(k, sr, rnd) for k in "Dtk"}

    def put(sig, t0, gain=1.0):
        i = int(t0 * sr)
        if i >= n:
            return
        seg = sig[: n - i]
        out[i:i + len(seg)] += seg * gain

    notes = {}

    def note(semi, octave, dur, bright):
        key = (semi, octave, round(dur, 3))
        if key not in notes:
            notes[key] = pluck(hz(semi, octave), dur, sr, bright)
        return notes[key]

    mel = tune(scale, rnd, lively)
    t0, step = 0.0, 0
    while t0 < total:
        ch = pattern[step % 16]
        if ch != ".":
            put(hits[ch], t0, 0.55 if step % 4 else 0.75)          # the beats a little stronger
        if step % 2 == 0:
            e = (step // 2)
            b = bass[e % 8]
            if b is not None:
                put(note(b, -1, 0.5, 0.7), t0, 0.36)
            d = mel[e % 32]
            if d is not None:
                semi = scale[d % len(scale)] + 12 * (d // len(scale))
                # every second time round the tune is played an octave higher and softer (it does not get tiring)
                high = (e // 32) % 2 == 1
                put(note(semi, 2 if high else 1, 0.7, 1.3), t0, 0.34 if high else 0.5)
        t0 += six
        step += 1
    # a soft drone note under it all holds the key together
    return out + pad(total, sr, [0, 7], rnd, 0.08, octave=-1)


def mood_layer(mood, total, sr, gaps, rnd):
    if mood in GROOVES:
        return groove_layer(mood, total, sr, rnd)
    if mood == "tense":
        return (tanpura(total, sr, rnd, 0.35) + pad(total, sr, [0, 1], rnd, 0.9, tremolo=0.6, octave=-1)
                + 0.9 * heartbeat(total, sr) + pad(total, sr, [13, 14], rnd, 0.12, tremolo=0.8))
    if mood == "night":
        return (pad(total, sr, [0, 7, 15], rnd, 1.0, octave=-1) + tanpura(total, sr, rnd, 0.35)
                + 0.55 * melody(total, sr, SCALES["night"], gaps, rnd, slow=1.3, octave=0))
    if mood == "sad":
        return (pad(total, sr, [0, 3, 7], rnd, 0.9, octave=-1) + tanpura(total, sr, rnd, 0.4)
                + 0.6 * melody(total, sr, SCALES["sad"], gaps, rnd, slow=1.5, octave=0))
    if mood == "evening":
        return (tanpura(total, sr, rnd, 0.7) + pad(total, sr, [0, 4, 7], rnd, 0.45, octave=-1)
                + 0.6 * melody(total, sr, SCALES["evening"], gaps, rnd, slow=1.1))
    if mood == "happy":
        return tanpura(total, sr, rnd, 0.75) + 0.7 * melody(total, sr, SCALES["happy"], gaps, rnd, slow=0.75)
    return tanpura(total, sr, rnd, 0.8) + 0.6 * melody(total, sr, SCALES["day"], gaps, rnd, slow=1.0)


def main():
    job = json.load(open(sys.argv[1], encoding="utf-8"))
    out_path = sys.argv[2]
    sr = int(job.get("rate", 24000))
    total = float(job["total"])
    n = int(total * sr)
    rnd = np.random.default_rng(int(job.get("seed", 7)))
    import random as _r
    prnd = _r.Random(int(job.get("seed", 7)))
    speech = sorted((float(a), float(b)) for a, b in job.get("speech", []))
    # pauses between lines (where the melody may play)
    gaps, t = [], 0.0
    for a, b in speech:
        if a - t > 0:
            gaps.append((t, a))
        t = max(t, b)
    gaps.append((t, total))

    class R:                           # numpy + python random together
        def __init__(self):
            self.n = rnd

        def uniform(self, a, b):
            return float(rnd.uniform(a, b))

        def random(self):
            return float(rnd.random())

        def standard_normal(self, k):
            return rnd.standard_normal(k)

        def randint(self, a, b):
            return prnd.randint(a, b)

        def choice(self, s):
            return prnd.choice(s)
    rr = R()

    mix = np.zeros(n, np.float32)
    layers = {}
    for sc in job["scenes"]:
        mood = sc.get("mood") or "day"
        if mood == "none":
            continue
        if mood not in layers:
            layers[mood] = mood_layer(mood, total, sr, gaps, rr)
        a, b = float(sc["start"]), float(sc["end"])
        e = np.zeros(n, np.float32)
        ia, ib = int(max(0, a - 0.6) * sr), int(min(total, b + 0.6) * sr)
        e[ia:ib] = 1.0
        # 1.2 s cross-fade at both ends (the music changes smoothly over the cut)
        r = int(1.2 * sr)
        if ia > 0:
            e[ia:ia + r] *= np.linspace(0, 1, min(r, ib - ia))[: len(e[ia:ia + r])]
        if ib < n:
            e[max(ia, ib - r):ib] *= np.linspace(1, 0, ib - max(ia, ib - r))
        # (🎶 a rhyme is said TO its tune: it stands well forward; mood music lies far back under a story)
        mix += layers[mood] * e * (2.4 if mood == "rhyme" else 1.0)
    if not np.any(mix):
        mix[:] = 0
    mix = lowpass(mix, sr, 5200)
    mix = reverb(mix, sr, rr)
    # dip under every spoken line (≈ -8 dB), smoothly
    duck = np.zeros(n, np.float32)
    for a, b in speech:
        duck[int(max(0, a - 0.15) * sr):int(min(total, b + 0.25) * sr)] = 1.0
    k = int(0.25 * sr)
    # a running average via cumulative sums (a direct convolution took minutes on a long video)
    cs = np.cumsum(np.concatenate([np.zeros(k // 2 + 1, np.float64), duck.astype(np.float64), np.zeros(k, np.float64)]))
    duck = ((cs[k:k + n] - cs[:n]) / k).astype(np.float32)
    mix *= (1 - 0.6 * duck).astype(np.float32)
    # level: the bed ~26 dB under the speech peaks (like the reference); fades in/out at the very ends
    target_rms = 10 ** (-40 / 20)
    if job.get("preview"):
        target_rms = 0.11              # ▶ Listen on the page: at a normal listening level (no voices to sit under)
    vp = job.get("voice")
    if vp:
        try:
            w = wave.open(vp)
            v = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
            if w.getnchannels() > 1:
                v = v.reshape(-1, w.getnchannels()).mean(axis=1)
            win = w.getframerate() // 10
            m = len(v) // win
            if m > 5:
                r_ = np.sqrt(np.mean(v[: m * win].reshape(m, win) ** 2, axis=1)) + 1e-9
                p90 = np.percentile(r_, 90)
                # (the quiet bed of the night stories: 29 dB under the voices; the cartoon tunes of the bright looks
                # are part of the fun and sit 21 dB under them - still clearly under every word)
                lively_share = sum(1 for sc in job["scenes"] if (sc.get("mood") or "") in GROOVES) / max(1, len(job["scenes"]))
                # (2026-11-17: both raised - at 29 / 21 dB the user could not hear any music under a video; now the
                # bed sits 23 dB and the tunes 16 dB under the voices' loud parts, and still dip under every line)
                target_rms = p90 * 10 ** (-(23 - 7 * lively_share) / 20)
        except Exception:
            pass
    quiet = (duck < 0.05)
    cur = np.sqrt(np.mean(mix[quiet] ** 2)) if quiet.any() else np.sqrt(np.mean(mix ** 2))
    if cur > 0:
        mix *= target_rms / cur
    fi = min(n, int(1.0 * sr))
    mix[:fi] *= np.linspace(0, 1, fi)
    mix[-fi:] *= np.linspace(1, 0, fi)
    mix = np.tanh(mix * 1.2) / 1.2
    with wave.open(out_path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(mix, -1, 1) * 32767).astype(np.int16).tobytes())
    print("SCORE ok %.1f s, %d mood layer(s)" % (total, len(layers)), flush=True)


if __name__ == "__main__":
    main()
