"""
🗣 The studio's own voice: speech made on this PC by eSpeak NG (open source, GPL-3; the espeak-ng library comes from
the pip package espeakng-loader). eSpeak NG builds the sound from pronunciation rules (formant synthesis) - no AI,
no neural network, not trained on and not playing back anybody's recorded voice, so the speech belongs to nobody
else: nothing for a copyright claim to match.

To sound less mechanical (still rules only) the text is spoken clause by clause: each clause gets its own small
pitch / speed variation the way people speak, questions rise, the last clause of a sentence falls and slows a
little, and real pauses separate clauses and sentences. The sound itself is softened afterwards (in TtsService).

    python studio_voice.py out.wav --lang bn|hi|en --voice m|f [--pitch 50] [--rate 160] [--volume 100] --file text.txt

Prints "VOICE ok <seconds>".
"""
import argparse
import ctypes
import os
import re
import sys
import wave

ESPEAK_LANG = {"bn": "bn", "hi": "hi", "en": "en-us"}
# clause ends (Bengali and Hindi "।" is a full stop)
CLAUSE = re.compile(r"([^,.;:!?।॥…—\n]+)([,.;:!?।॥…—\n]*)")


def clauses(text):
    out = []
    for m in CLAUSE.finditer(text):
        words, punct = m.group(1).strip(), m.group(2)
        if words:
            out.append((words, punct))
    return out


def synth(text, lang="bn", voice="m", pitch=50, rate=160, volume=100):
    """speak the text with eSpeak NG -> (16-bit mono PCM bytes, sample rate)"""
    try:
        import espeakng_loader as L
    except ImportError:
        raise SystemExit("VOICE-ERROR the studio voice is not installed (espeakng-loader)")
    lib = ctypes.cdll.LoadLibrary(L.get_library_path())
    data = L.get_data_path().encode("utf-8")
    sr = lib.espeak_Initialize(2, 500, ctypes.c_char_p(os.path.dirname(data)), 0)   # 2 = synchronous, no sound card
    if sr <= 0:
        raise SystemExit("VOICE-ERROR eSpeak NG could not start")
    samples = []
    CB = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.POINTER(ctypes.c_short), ctypes.c_int, ctypes.c_void_p)

    def cb(wav, n, events):
        if n > 0 and wav:
            samples.append(ctypes.string_at(wav, n * 2))
        return 0
    keep = CB(cb)
    lib.espeak_SetSynthCallback(keep)
    code = ESPEAK_LANG.get(lang[:2], "bn")
    # a man's / woman's voice quality from eSpeak's own variants (rules, no recording)
    variants = ["+m3"] if voice != "f" else ["+f3"]
    for vname in [code + v for v in variants] + [code]:
        if lib.espeak_SetVoiceByName(ctypes.c_char_p(vname.encode())) == 0:
            break
    lib.espeak_SetParameter(2, max(0, min(200, volume)), 0)    # volume
    lib.espeak_SetParameter(7, 3, 0)                            # a short gap between words (30 ms): each word can be heard

    def silence(sec):
        samples.append(b"\0\0" * int(sr * sec))

    parts = clauses(text) or [(text, ".")]
    base_p, base_r = max(0, min(100, pitch)), max(80, min(400, rate))
    for i, (words, punct) in enumerate(parts):
        last_in_sentence = any(ch in punct for ch in ".!?।॥") or i == len(parts) - 1
        question = "?" in punct
        excl = "!" in punct
        # a gentle, deterministic up-and-down from clause to clause (people do not speak on one note)
        wobble = (-3, 2, -1, 3, 0, -2)[i % 6]
        p = base_p + wobble + (6 if question else 0) + (4 if excl else 0) - (3 if last_in_sentence and not question else 0)
        r = base_r * (0.93 if last_in_sentence else 1.0) * (1.04 if excl else 1.0)
        lib.espeak_SetParameter(1, int(max(80, min(400, r))), 0)               # speed
        lib.espeak_SetParameter(3, int(max(0, min(100, p))), 0)                # pitch
        lib.espeak_SetParameter(4, 75 if (question or excl) else 62, 0)        # pitch range: livelier on ? and !
        say = words + ("?" if question else "!" if excl else "." if last_in_sentence else ",")
        raw = say.encode("utf-8") + b"\0"
        lib.espeak_Synth(ctypes.c_char_p(raw), ctypes.c_size_t(len(raw)), 0, 0, 0, 1, None, None)   # 1 = UTF-8 text
        lib.espeak_Synchronize()
        if i < len(parts) - 1:
            silence(0.32 if last_in_sentence else 0.12)
    keep = None
    return b"".join(samples), sr


def write_wav(path, pcm, sr):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm)


def read_text(path):
    if path:
        with open(path, encoding="utf-8-sig") as fh:
            return fh.read().strip()
    return sys.stdin.buffer.read().decode("utf-8").strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--lang", default="bn")
    ap.add_argument("--voice", default="m")
    ap.add_argument("--pitch", type=int, default=50)       # 0..100
    ap.add_argument("--rate", type=int, default=160)       # words per minute
    ap.add_argument("--volume", type=int, default=100)     # 0..200
    ap.add_argument("--file", default="")                   # the text (UTF-8); else read from stdin
    a = ap.parse_args()
    text = read_text(a.file)
    if not text:
        raise SystemExit("VOICE-ERROR no text")
    pcm, sr = synth(text, a.lang, a.voice, a.pitch, a.rate, a.volume)
    write_wav(a.out, pcm, sr)
    print("VOICE ok %.2f" % (len(pcm) / 2 / sr), flush=True)


if __name__ == "__main__":
    main()