"""
Text-driven, audio-timed lip-sync (docs/ARCHITECTURE.md §7).

For every dialogue line we know the exact text (it is what the voice read) and have the line's own WAV. This script:
  1. finds where speech is in the audio (loudness / voice-activity spans; pauses become a closed, resting mouth)
  2. optionally asks faster-whisper (CPU, offline) for word timestamps - when its words match the text's words,
     every word is pinned to its real time
  3. turns the text into syllables and every syllable into visemes: Hindi (Devanagari) and Bengali scripts are
     near-phonemic (consonant + vowel sign), English uses spelling rules
  4. spreads the syllables over the speech by their expected length, starts each syllable with its consonant shape
     (lips shut for m/b/p, lip on teeth for f/v, ...) and holds its vowel shape (wide aa, round o, pursed u ...)
  5. snaps lip closures (m/b/p) onto the dips in loudness where the lips really close
  6. writes Rhubarb-compatible mouth cues (A-H, X) that the 2D and 3D renderers already draw, plus the full viseme
     track and a measurement report

usage:  python lipsync.py manifest.json out.json [--no-whisper]
        python lipsync.py --selftest
manifest: {"total": seconds, "lines": [{"wav": path, "text": str, "lang": "hi-IN"|"bn-IN"|"bn-BD"|"en-IN"|..., "start": s}]}
"""
import json
import math
import os
import re
import sys
import wave

# ----------------------------------------------------------------------------- visemes
# the spec's viseme set -> the mouth drawings both renderers have (Rhubarb letters):
#   A closed (m b p)   B teeth, slightly open (most consonants, ee)   C open (e, schwa)   D wide open (aa)
#   E rounded (o)      F puckered (u, oo, w)   G lip on teeth (f v)   H tongue up (l, th)   X rest
VISEME_TO_MOUTH = {
    "MBP": "A", "FV": "G", "TH": "H", "L": "H", "R": "B", "TD": "B", "SZ": "B", "KG": "B", "Y": "B", "H": "C",
    "W": "F", "N": "B",
    "AA": "D", "A": "D", "SCHWA": "C", "AW": "E", "E": "C", "I": "B", "O": "E", "U": "F", "rest": "X",
}
LONG_VOWELS = {"AA", "O", "AW"}       # a little longer than the short ones (plus the explicitly long matras)

# ----------------------------------------------------------------------------- Devanagari (Hindi)
DEVA_CONS = {}
for cp, cls in zip(range(0x0915, 0x093A), [
        "KG", "KG", "KG", "KG", "KG",            # क ख ग घ ङ
        "SZ", "SZ", "SZ", "SZ", "SZ",            # च छ ज झ ञ
        "TD", "TD", "TD", "TD", "TD",            # ट ठ ड ढ ण
        "TD", "TD", "TD", "TD", "TD", "TD",      # त थ द ध न ऩ
        "MBP", "MBP", "MBP", "MBP", "MBP",       # प फ ब भ म
        "Y", "R", "R", "L", "L", "L",            # य र ऱ ल ळ ऴ
        "FV", "SZ", "SZ", "SZ", "H"]):           # व श ष स ह
    DEVA_CONS[cp] = cls
DEVA_CONS.update({0x0958: "KG", 0x0959: "KG", 0x095A: "KG", 0x095B: "SZ", 0x095C: "R", 0x095D: "R", 0x095E: "FV",
                  0x095F: "Y"})
DEVA_NUKTA = {0x092B: "FV", 0x091C: "SZ", 0x0921: "R", 0x0922: "R", 0x0915: "KG", 0x0916: "KG", 0x0917: "KG"}
DEVA_MATRA = {0x093E: ("AA", True), 0x093F: ("I", False), 0x0940: ("I", True), 0x0941: ("U", False), 0x0942: ("U", True),
              0x0943: ("RI", False), 0x0945: ("E", False), 0x0946: ("E", False), 0x0947: ("E", True), 0x0948: ("E", True),
              0x0949: ("O", False), 0x094A: ("O", False), 0x094B: ("O", True), 0x094C: ("O", True)}
DEVA_VOWEL = {0x0905: ("SCHWA", False), 0x0906: ("AA", True), 0x0907: ("I", False), 0x0908: ("I", True),
              0x0909: ("U", False), 0x090A: ("U", True), 0x090B: ("RI", False), 0x090F: ("E", True), 0x0910: ("E", True),
              0x0911: ("O", False), 0x0913: ("O", True), 0x0914: ("O", True)}
DEVA = dict(cons=DEVA_CONS, nukta=DEVA_NUKTA, matra=DEVA_MATRA, vowel=DEVA_VOWEL, virama=0x094D, nukta_cp=0x093C,
            nasal={0x0901, 0x0902}, visarga=0x0903, inherent="SCHWA", final_schwa_drop=True)

# ----------------------------------------------------------------------------- Bengali
BENG_CONS = {}
for cp, cls in zip(range(0x0995, 0x09BA), [
        "KG", "KG", "KG", "KG", "KG",            # ক খ গ ঘ ঙ
        "SZ", "SZ", "SZ", "SZ", "SZ",            # চ ছ জ ঝ ঞ
        "TD", "TD", "TD", "TD", "TD",            # ট ঠ ড ঢ ণ
        "TD", "TD", "TD", "TD", "TD", None,      # ত থ দ ধ ন (09A9 unused)
        "MBP", "FV", "MBP", "MBP", "MBP",        # প ফ(f) ব ভ ম
        "SZ", "R", None, "L", None, None, None,  # য(j) র - ল - - -
        "SZ", "SZ", "SZ", "H"]):                 # শ ষ স হ
    if cls:
        BENG_CONS[cp] = cls
BENG_CONS.update({0x09DC: "R", 0x09DD: "R", 0x09DF: "Y", 0x09CE: "TD", 0x09F0: "R", 0x09F1: "FV"})
BENG_MATRA = {0x09BE: ("AA", True), 0x09BF: ("I", False), 0x09C0: ("I", True), 0x09C1: ("U", False), 0x09C2: ("U", True),
              0x09C3: ("RI", False), 0x09C7: ("E", False), 0x09C8: ("E", True), 0x09CB: ("O", True), 0x09CC: ("O", True)}
BENG_VOWEL = {0x0985: ("AW", False), 0x0986: ("AA", True), 0x0987: ("I", False), 0x0988: ("I", True), 0x0989: ("U", False),
              0x098A: ("U", True), 0x098B: ("RI", False), 0x098F: ("E", False), 0x0990: ("E", True), 0x0993: ("O", True),
              0x0994: ("O", True)}
BENG = dict(cons=BENG_CONS, nukta={}, matra=BENG_MATRA, vowel=BENG_VOWEL, virama=0x09CD, nukta_cp=0x09BC,
            nasal={0x0981, 0x0982}, visarga=0x0983, inherent="AW", final_schwa_drop=True)


def indic_word(word, T):
    """one Hindi / Bengali word -> phones [("C", class) | ("V", class, long)]"""
    phones = []
    cps = [ord(ch) for ch in word]
    i = 0
    while i < len(cps):
        cp = cps[i]
        if cp in T["cons"]:
            cls = T["cons"][cp]
            if i + 1 < len(cps) and cps[i + 1] == T["nukta_cp"]:
                cls = T["nukta"].get(cp, cls)
                i += 1
            phones.append(("C", cls))
            nxt = cps[i + 1] if i + 1 < len(cps) else None
            if nxt in T["matra"]:
                v, lg = T["matra"][nxt]
                if v == "RI":
                    phones += [("C", "R"), ("V", "I", False)]
                else:
                    phones.append(("V", v, lg))
                i += 2
                continue
            if nxt == T["virama"]:
                i += 2              # no vowel: part of a consonant cluster
                continue
            # the inherent vowel - dropped at the end of a word ("kamal" not "kamala")
            last = all(c not in T["cons"] and c not in T["vowel"] for c in cps[i + 1:])
            if not (T["final_schwa_drop"] and last and len(phones) > 1):
                phones.append(("V", T["inherent"], False))
            i += 1
            continue
        if cp in T["vowel"]:
            v, lg = T["vowel"][cp]
            if v == "RI":
                phones += [("C", "R"), ("V", "I", False)]
            else:
                phones.append(("V", v, lg))
        elif cp == T["visarga"]:
            phones.append(("C", "H"))
        # anusvara / chandrabindu: a nasalised vowel - the mouth shape stays the vowel's
        i += 1
    return phones


# ----------------------------------------------------------------------------- English (spelling rules)
EN_DIGRAPHS = [("tch", "SZ"), ("th", "TH"), ("sh", "SZ"), ("ch", "SZ"), ("ph", "FV"), ("wh", "W"), ("ng", "KG"),
               ("ck", "KG"), ("qu", "KG"), ("gh", None)]
EN_CONS = {"b": "MBP", "p": "MBP", "m": "MBP", "f": "FV", "v": "FV", "l": "L", "r": "R", "t": "TD", "d": "TD", "n": "TD",
           "s": "SZ", "z": "SZ", "c": "KG", "j": "SZ", "k": "KG", "g": "KG", "q": "KG", "x": "KG", "h": "H", "w": "W",
           "y": "Y"}
EN_VGROUPS = {"oo": "U", "ou": "O", "ow": "O", "ee": "I", "ea": "I", "ie": "I", "ai": "E", "ay": "E", "ei": "E", "ey": "E",
              "oa": "O", "au": "O", "aw": "O", "oi": "O", "oy": "O", "ue": "U", "ui": "U"}
EN_V1 = {"a": "A", "e": "E", "i": "I", "o": "O", "u": "U", "y": "I"}


def english_word(word):
    w = word.lower()
    if len(w) > 3 and w.endswith("e") and w[-2] not in "aeiouy" and w[-3] in "aeiou":
        w = w[:-1]                      # silent final e (make, home, time)
    phones, i = [], 0
    while i < len(w):
        two = w[i:i + 2]
        hit = next(((d, c) for d, c in EN_DIGRAPHS if w.startswith(d, i)), None)
        if hit:
            if hit[1]:
                phones.append(("C", hit[1]))
                if hit[0] == "qu":
                    phones.append(("C", "W"))
            i += len(hit[0])
            continue
        if two in EN_VGROUPS:
            phones.append(("V", EN_VGROUPS[two], True))
            i += 2
            continue
        ch = w[i]
        if ch in EN_V1 and not (ch == "y" and i == 0):
            phones.append(("V", EN_V1[ch], False))
        elif ch in EN_CONS:
            phones.append(("C", EN_CONS[ch]))
        i += 1
    return phones


# ----------------------------------------------------------------------------- text -> syllables
WORD_RE = re.compile(r"[ऀ-ॿ]+|[ঀ-৿]+|[A-Za-z']+|\d+")
PAUSE_RE = re.compile(r"[,;:।॥.!?…—–]")


def script_of(word):
    c = ord(word[0])
    if 0x0900 <= c <= 0x097F:
        return "deva"
    if 0x0980 <= c <= 0x09FF:
        return "beng"
    if word[0].isdigit():
        return "digit"
    return "latin"


def syllables(phones):
    """phones -> [(onset consonant classes, vowel class, long, coda classes)] (every vowel makes a syllable)"""
    out, onset = [], []
    for p in phones:
        if p[0] == "C":
            onset.append(p[1])
        else:
            out.append([onset, p[1], p[2], []])
            onset = []
    if onset:
        if out:
            out[-1][3] = onset          # trailing consonants close the last syllable
        else:
            out.append([onset, "SCHWA", False, []])   # a word without a vowel letter (e.g. "hmm")
    return [tuple(s) for s in out]


def text_units(text):
    """the line as words with their syllables + pause marks after words. -> [(word, [syllables], pause_after)]"""
    units = []
    for m in WORD_RE.finditer(text):
        word = m.group(0)
        sc = script_of(word)
        if sc == "deva":
            ph = indic_word(word, DEVA)
        elif sc == "beng":
            ph = indic_word(word, BENG)
        elif sc == "digit":
            ph = [("V", "A", False)] * max(1, len(word))
        else:
            ph = english_word(word)
        syl = syllables(ph) or [([], "SCHWA", False, [])]
        rest = text[m.end():m.end() + 3]
        units.append((word, syl, bool(PAUSE_RE.search(rest[:2]))))
    return units


def syl_weight(s):
    onset, v, lg, coda = s
    return 1.0 + 0.18 * max(0, len(onset) - 1) + (0.35 if lg or v in LONG_VOWELS else 0.0) + 0.15 * len(coda)


# ----------------------------------------------------------------------------- audio
def read_wav(path):
    """mono float samples + rate (16-bit PCM WAV, any rate)"""
    with wave.open(path, "rb") as w:
        n, rate, ch, sw = w.getnframes(), w.getframerate(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(n)
    import array
    if sw != 2:
        raise ValueError("expected 16-bit audio")
    a = array.array("h", raw)
    if ch > 1:
        a = a[::ch]
    return [v / 32768.0 for v in a], rate


def rms_track(samples, rate, hop=0.01):
    step = max(1, int(rate * hop))
    out = []
    for i in range(0, len(samples), step):
        seg = samples[i:i + step]
        out.append(math.sqrt(sum(v * v for v in seg) / max(1, len(seg))))
    return out


def speech_spans(rms, hop=0.01, min_gap=0.13, min_len=0.06):
    """voice-activity spans [(start, end)] in seconds from the loudness track"""
    if not rms:
        return []
    peak = max(rms)
    srt = sorted(rms)
    floor = srt[int(len(srt) * 0.1)]
    thr = max(peak * 0.06, floor * 3.0, 0.004)
    spans, on = [], None
    for i, v in enumerate(rms):
        if v >= thr and on is None:
            on = i
        elif v < thr and on is not None:
            spans.append([on * hop, i * hop])
            on = None
    if on is not None:
        spans.append([on * hop, len(rms) * hop])
    merged = []
    for s in spans:
        if merged and s[0] - merged[-1][1] < min_gap:
            merged[-1][1] = s[1]
        else:
            merged.append(s)
    return [(a, b) for a, b in merged if b - a >= min_len]


# ----------------------------------------------------------------------------- whisper (optional)
_MODEL = {}


def whisper_words(samples, rate, lang, text=""):
    """word timestamps from faster-whisper, or None when it is not available. The line's own text is given as the
    hint (we know what is said, only the timing is wanted) and it decodes once: with its default retries at higher
    "temperatures" a Bengali line took about 2 minutes instead of a few seconds."""
    try:
        from faster_whisper import WhisperModel
        import numpy as np
    except Exception:
        return None
    if "m" not in _MODEL:
        cache = os.environ.get("STUDIO_WHISPER_DIR") or ""
        kw = dict(device="cpu", compute_type="int8", cpu_threads=max(1, (os.cpu_count() or 4) - 1))
        if cache:
            kw["download_root"] = cache
        try:
            _MODEL["m"] = WhisperModel("small", local_files_only=True, **kw)
        except Exception:
            try:
                _MODEL["m"] = WhisperModel("small", **kw)
            except Exception:
                _MODEL["m"] = None
    model = _MODEL["m"]
    if model is None:
        return None
    x = np.asarray(samples, dtype=np.float32)
    if rate != 16000:
        n = int(len(x) * 16000 / rate)
        x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)
    try:
        base = dict(language=(lang or "")[:2] or None, word_timestamps=True, beam_size=1, vad_filter=False,
                    condition_on_previous_text=False)
        # one pass, no retries; never more text than the line can hold (Bengali needs ~3 tokens per letter group)
        fast = dict(base, temperature=0.0, initial_prompt=(text or None),
                    max_new_tokens=max(48, min(400, 3 * len(text or "") + 24)))
        try:
            segs, _ = model.transcribe(x, **fast)
            segs = list(segs)
        except TypeError:   # an older faster-whisper without these options
            segs, _ = model.transcribe(x, **base)
        words = []
        for s in segs:
            for w in (s.words or []):
                if (w.word or "").strip():
                    words.append((float(w.start), float(w.end), w.word.strip()))
        return words
    except Exception:
        return None


# ----------------------------------------------------------------------------- alignment
def place_syllables(units, spans, wwords):
    """-> [(t0, t1, syllable)] in the line's own time"""
    flat = [(wi, s) for wi, (_, syl, _) in enumerate(units) for s in syl]
    if not flat or not spans:
        return []
    out = []
    word_count = len(units)
    if wwords and len(wwords) == word_count:
        # whisper heard exactly as many words as the text has: pin every word to its time
        for wi, (word, syl, _) in enumerate(units):
            a, b = wwords[wi][0], wwords[wi][1]
            # whisper's word edges reach into the silence around a word: keep the word where the voice is
            ov = [(s0, s1) for s0, s1 in spans if min(b, s1) > max(a, s0)]
            if ov:
                a, b = max(a, ov[0][0]), min(b, ov[-1][1])
            b = max(b, a + 0.06)
            tot = sum(syl_weight(s) for s in syl)
            t = a
            for s in syl:
                d = (b - a) * syl_weight(s) / tot
                out.append((t, t + d, s))
                t += d
        return out
    # otherwise spread the syllables over the speech spans by their weights (pauses stay closed)
    total_w = sum(syl_weight(s) for _, s in flat)
    total_t = sum(b - a for a, b in spans)
    k = total_t / total_w
    si, pos = 0, spans[0][0]
    for _, s in flat:
        need = syl_weight(s) * k
        t0 = pos
        while need > 1e-6 and si < len(spans):
            room = spans[si][1] - pos
            if need <= room + 1e-6:
                pos += need
                need = 0
            else:
                need -= room
                si += 1
                if si < len(spans):
                    pos = spans[si][0]
                    t0 = pos if need > room else t0       # a syllable mostly in the next span starts there
        out.append((t0, max(pos, t0 + 0.04), s))
    return out


def fit_to_spans(placed, spans, min_len=0.04):
    """
    whisper's word times often run on through the silence after a word ("लड्डू! … लड्डू!"): the last vowel would
    stay open during the pause. Every syllable is trimmed to the speech span it mostly lies in, so pauses rest.
    """
    out = []
    for t0, t1, s in placed:
        best, a, b = 0.0, t0, t1
        for s0, s1 in spans:
            ov = min(t1, s1) - max(t0, s0)
            if ov > best:
                best, a, b = ov, max(t0, s0), min(t1, s1)
        out.append((a, max(b, a + min_len), s) if best > 0 else (t0, t1, s))
    return out


def snap_closures(placed, rms, hop=0.01, win=0.05):
    """m/b/p: the lips are shut where the sound dips - move the syllable start onto the nearest loudness minimum"""
    out = []
    for i, (t0, t1, s) in enumerate(placed):
        if "MBP" in s[0] and rms:
            lo, hi = max(0, int((t0 - win) / hop)), min(len(rms) - 1, int((t0 + win) / hop))
            if hi > lo:
                j = min(range(lo, hi + 1), key=lambda k: rms[k])
                nt = j * hop
                prev_end = out[-1][1] if out else 0.0
                if prev_end - 1e-6 <= nt < t1 - 0.04:
                    # the syllable before only reaches the closure when they touch (never across a pause)
                    if out and nt - prev_end < 0.08:
                        out[-1] = (out[-1][0], max(out[-1][0] + 0.03, nt), out[-1][2])
                    t0 = nt
        out.append((t0, t1, s))
    return out


def visemes_for(placed):
    """syllables -> [(t0, t1, viseme)]: the consonant onset first (lip shapes win), then the vowel; codas at the end"""
    vis = []
    for t0, t1, (onset, v, lg, coda) in placed:
        d = t1 - t0
        if onset:
            pick = next((c for c in ("MBP", "FV", "W", "TH", "L") if c in onset), onset[-1])
            od = min(0.075, 0.38 * d)
            vis.append((t0, t0 + od, pick))
            t0 += od
        if coda:
            cpick = next((c for c in ("MBP", "FV", "TH", "L") if c in coda), coda[-1])
            cd = min(0.07, 0.3 * (t1 - t0))
            vis.append((t0, t1 - cd, v))
            vis.append((t1 - cd, t1, cpick))
        else:
            vis.append((t0, t1, v))
    return vis


def to_cues(vis_abs, total, min_len=0.045):
    """absolute visemes -> continuous Rhubarb mouth cues covering 0..total (rest 'X' in the gaps)"""
    cues = []
    t = 0.0
    for a, b, v in sorted(vis_abs):
        if a - t > 0.03:
            cues.append([t, a, "X"])
        elif cues and a > t:
            cues[-1][1] = a
        a = max(a, t)
        if b - a <= 1e-4:
            continue
        cues.append([a, b, VISEME_TO_MOUTH.get(v, "B")])
        t = b
    if total - t > 1e-4:
        cues.append([t, total, "X"])
    # merge same shapes and absorb flickers shorter than a frame or two into the neighbour
    merged = []
    for c in cues:
        if merged and (merged[-1][2] == c[2] or (c[1] - c[0] < min_len and c[2] != "X")):
            merged[-1][1] = c[1]
        else:
            merged.append(c)
    return [{"start": round(a, 3), "end": round(b, 3), "value": v} for a, b, v in merged if b > a]


# ----------------------------------------------------------------------------- one line + measurements
def analyse_line(line, use_whisper):
    samples, rate = read_wav(line["wav"])
    dur = len(samples) / float(rate)
    rms = rms_track(samples, rate)
    spans = speech_spans(rms)
    units = text_units(line.get("text") or "")
    if not units or not spans:
        return [], dict(words=len(units), spans=len(spans), method="silent", duration=round(dur, 2))
    ww = whisper_words(samples, rate, line.get("lang"), line.get("text") or "") if use_whisper else None
    # keep whisper words inside the spoken part
    if ww:
        ww = [(max(a, spans[0][0]), min(b, spans[-1][1]), t) for a, b, t in ww if b > spans[0][0] and a < spans[-1][1]]
    placed = place_syllables(units, spans, ww)
    placed = fit_to_spans(placed, spans)
    placed = snap_closures(placed, rms)
    vis = visemes_for(placed)
    # never open the mouth outside the speech: clip to the first / last spoken moment
    s0, s1 = spans[0][0], spans[-1][1]
    vis = [(max(a, s0), min(b, s1), v) for a, b, v in vis if b > s0 and a < s1]
    method = "whisper-words" if ww and len(ww) == len(units) else ("whisper+vad" if ww else "vad")
    # measurements: m/b/p closures vs loudness dips, mouth open after the voice stopped
    offs = []
    for a, _, v in vis:
        if v == "MBP":
            k = int(a / 0.01)
            lo, hi = max(0, k - 6), min(len(rms) - 1, k + 6)
            if hi > lo:
                j = min(range(lo, hi + 1), key=lambda q: rms[q])
                offs.append(abs(j * 0.01 - a))
    last_open = max((b for a, b, v in vis), default=0.0)
    rep = dict(words=len(units), syllables=sum(len(u[1]) for u in units), spans=len(spans), method=method,
               duration=round(dur, 2), speech_end=round(s1, 3), mouth_end=round(last_open, 3),
               mbp=len(offs), mbp_offset_ms=round(1000 * sum(offs) / len(offs), 1) if offs else None)
    return vis, rep


def main():
    if len(sys.argv) >= 2 and sys.argv[1] == "--selftest":
        return selftest()
    man = json.load(open(sys.argv[1], encoding="utf-8-sig"))
    out_path = sys.argv[2]
    use_whisper = "--no-whisper" not in sys.argv
    total = float(man.get("total") or 0)
    vis_abs, reports = [], []
    lines = man.get("lines", [])
    for n, line in enumerate(lines):
        try:
            vis, rep = analyse_line(line, use_whisper)
        except Exception as e:      # one bad line must not stop the video
            vis, rep = [], dict(error=str(e))
        off = float(line.get("start") or 0)
        vis_abs += [(a + off, b + off, v) for a, b, v in vis]
        rep["line"] = n
        reports.append(rep)
        print("LIPSYNC %d/%d %s" % (n + 1, len(lines), rep.get("method", "?")), flush=True)
        total = max(total, off + rep.get("duration", 0) if isinstance(rep.get("duration"), (int, float)) else total)
    cues = to_cues(vis_abs, total)
    offs = [r["mbp_offset_ms"] for r in reports if r.get("mbp_offset_ms") is not None]
    late = [round(r["mouth_end"] - r["speech_end"], 3) for r in reports if "mouth_end" in r]
    summary = dict(lines=len(lines), cues=len(cues), cues_per_second=round(len(cues) / max(0.1, total), 2),
                   mbp_offset_ms=round(sum(offs) / len(offs), 1) if offs else None,
                   mouth_open_after_speech_s=max(late) if late else 0.0,
                   methods=sorted({r.get("method", "error") for r in reports}))
    json.dump({"metadata": {"generator": "studio-lipsync", "duration": round(total, 3)},
               "mouthCues": cues,
               "visemes": [{"start": round(a, 3), "end": round(b, 3), "viseme": v} for a, b, v in sorted(vis_abs)],
               "report": {"summary": summary, "lines": reports}},
              open(out_path, "w", encoding="utf-8"), ensure_ascii=False)
    print("LIPSYNC done %s" % json.dumps(summary), flush=True)
    return 0


# ----------------------------------------------------------------------------- self test
def selftest():
    def vs(word):
        return [(s[0], s[1]) for _, syl, _ in text_units(word) for s in syl]
    checks = [
        # Hindi: कमल = ka-mal (final schwa dropped), मुफ़्त = muft, पानी = paa-nii
        (vs("कमल"), [(["KG"], "SCHWA"), (["MBP"], "SCHWA")]),
        (vs("पानी"), [(["MBP"], "AA"), (["TD"], "I")]),
        (vs("मुफ़्त"), [(["MBP"], "U")]),
        # Bengali: বাবা = baa-baa, মা = maa, ফুল = ful (f), দোকান = do-kaan
        (vs("বাবা"), [(["MBP"], "AA"), (["MBP"], "AA")]),
        (vs("ফুল"), [(["FV"], "U")]),
        (vs("দোকান"), [(["TD"], "O"), (["KG"], "AA")]),
        # English: mama = ma-ma, food = f-oo-d
        (vs("mama"), [(["MBP"], "A"), (["MBP"], "A")]),
        (vs("food"), [(["FV"], "U")]),
    ]
    bad = 0
    for got, want in checks:
        if [(list(a), b) for a, b in got] != want:
            bad += 1
            print("FAIL", got, "!=", want)
    # the coda of मुफ़्त is f + t
    coda = text_units("मुफ़्त")[0][1][0][3]
    if coda != ["FV", "TD"]:
        bad += 1
        print("FAIL coda", coda)
    # cues: closed rest outside speech, continuous coverage
    cues = to_cues([(0.5, 0.6, "MBP"), (0.6, 0.9, "AA")], 1.5)
    if cues[0]["value"] != "X" or cues[-1]["value"] != "X" or abs(cues[-1]["end"] - 1.5) > 1e-6:
        bad += 1
        print("FAIL cues", cues)
    for a, b in zip(cues, cues[1:]):
        if abs(a["end"] - b["start"]) > 1e-6:
            bad += 1
            print("FAIL gap", a, b)
    # a word whose time runs on into the pause after it is trimmed to the speech (the mouth rests in the pause)
    fit = fit_to_spans([(2.0, 3.3, "u"), (3.3, 3.6, "a")], [(1.8, 2.4), (3.0, 3.8)])
    if [(round(a, 2), round(b, 2)) for a, b, _ in fit] != [(2.0, 2.4), (3.3, 3.6)]:
        bad += 1
        print("FAIL fit", fit)
    # an m/b/p after a pause does not pull the syllable before it across the pause
    rms = [0.3] * 50 + [0.0] * 100 + [0.0, 0.3] + [0.3] * 50          # voice 0–0.5 s, silence, voice from 1.51 s
    snapped = snap_closures([(0.1, 0.5, (["TD"], "U", 1, [])), (1.52, 1.8, (["MBP"], "E", 1, []))], rms)
    if snapped[0][1] > 0.55:
        bad += 1
        print("FAIL snap across pause", snapped)
    print("selftest: %d failed of %d" % (bad, len(checks) + 5))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
