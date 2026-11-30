"""
🎙 My voices - real voice samples, measured and used without any AI.

A sample recording (a man, a woman, a child, your own voice …) is measured with plain signal maths:
  • pitch       - how high the voice is (median and range, from the autocorrelation of the sound)
  • speed       - syllables a second (peaks of the loudness)
  • tone colour - the long-term spectrum in 1/3-octave bands (how bright / warm / nasal the voice sounds)

Then:
  analyse in.wav                                 -> prints PROFILE {json}
  speak   --profile p.json --as TYPE --lang L --file text.txt out.wav
          the studio voice (eSpeak NG, rules) speaks the text at the sample's speed; prints FILTER <ffmpeg filter>
          that moves it to the sample's pitch and tone colour (and to TYPE: man / woman / boy / girl / old …)
  fit     in.wav --as TYPE                       -> prints FILTER <ffmpeg filter>
          a real recording (your own voice) turned into another kind of voice: pitch and the voice's size
          (formants) are shifted, the speed stays - the words and the way they are said stay yours.

The filters are ffmpeg's rubberband (pitch/tempo, keeping or moving the formants), asetrate and firequalizer.
"""
import argparse
import json
import os
import sys
import wave

import numpy as np

# typical speaking pitch (Hz) and vocal-tract size (formant factor, man = 1) of each kind of voice
KINDS = {
    "male": (118.0, 1.00), "female": (205.0, 1.15), "boy": (255.0, 1.25), "girl": (275.0, 1.28),
    "oldman": (108.0, 0.98), "oldwoman": (188.0, 1.12),
}
BANDS = [125, 160, 200, 250, 315, 400, 500, 630, 800, 1000, 1250, 1600, 2000, 2500, 3150, 4000, 5000, 6300]


def load(path):
    with wave.open(path, "rb") as w:
        sr, n, ch, sw = w.getframerate(), w.getnframes(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(n)
    if sw != 2:
        raise SystemExit("VOICE-ERROR expected 16-bit audio")
    x = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    return x, sr


def to16k(x, sr):
    if sr == 16000:
        return x
    n = int(len(x) * 16000 / sr)
    return np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)


def analyse(x, sr):
    """pitch, speed and tone colour of a voice recording"""
    x = to16k(x, sr)
    sr = 16000
    if len(x) < sr * 0.5:
        raise SystemExit("VOICE-ERROR the sample is too short (say at least 3 seconds)")
    hop, win = 160, 640                                    # 10 ms steps, 40 ms windows
    nfr = 1 + (len(x) - win) // hop
    idx = np.arange(win)[None, :] + hop * np.arange(nfr)[:, None]
    fr = x[idx] * np.hanning(win)[None, :].astype(np.float32)
    energy = 10 * np.log10((fr ** 2).mean(axis=1) + 1e-10)
    active = energy > energy.max() - 35
    # pitch from the autocorrelation (FFT), 70 … 450 Hz
    spec = np.fft.rfft(fr, 2 * win, axis=1)
    ac = np.fft.irfft(np.abs(spec) ** 2, axis=1)[:, :win]
    ac /= ac[:, :1] + 1e-9
    lo, hi = int(sr / 450), int(sr / 70)
    lag = lo + np.argmax(ac[:, lo:hi], axis=1)
    peak = ac[np.arange(nfr), lag]
    voiced = active & (peak > 0.45)
    if voiced.sum() < 20:
        raise SystemExit("VOICE-ERROR no clear voice found in the sample (record closer to the microphone, no music)")
    f0 = sr / lag[voiced]
    med = float(np.median(f0))
    f0 = f0[(f0 > med / 1.8) & (f0 < med * 1.8)]           # octave mistakes out
    med = float(np.median(f0))
    p10, p90 = np.percentile(f0, [10, 90])
    # speed: loudness peaks (syllables) per second of speaking
    env = np.convolve(energy, np.ones(5) / 5, mode="same")
    peaks = 0
    last = -100
    for i in range(1, nfr - 1):
        if active[i] and env[i] > env[i - 1] and env[i] >= env[i + 1] and env[i] - env[max(0, i - 8):i + 8].min() > 4 and i - last >= 10:
            peaks += 1
            last = i
    talk_s = max(0.5, active.sum() * hop / sr)
    syl = peaks / talk_s
    # tone colour: long-term spectrum of the voiced parts in 1/3-octave bands (dB, mean 0)
    ps = (np.abs(np.fft.rfft(fr[voiced], 1024, axis=1)) ** 2).mean(axis=0)
    freqs = np.fft.rfftfreq(1024, 1 / sr)
    bands = []
    for c in BANDS:
        m = (freqs >= c / 1.122) & (freqs < c * 1.122)
        bands.append(10 * np.log10(ps[m].mean() + 1e-12))
    bands = np.array(bands)
    bands -= bands.mean()
    kind = "male" if med < 160 else ("female" if med < 245 else "girl")
    return {
        "pitch": round(med, 1), "pitchLow": round(float(p10), 1), "pitchHigh": round(float(p90), 1),
        "rangeSemitones": round(float(12 * np.log2(p90 / p10)), 1), "syllablesPerSecond": round(float(syl), 2),
        "seconds": round(len(x) / sr, 1), "voicedShare": round(float(voiced.mean()), 2),
        "bands": [round(float(b), 2) for b in bands], "guessKind": kind,
    }


def eq_filter(diff):
    """firequalizer from a list of dB changes per band (smoothed, at most ±9 dB)"""
    d = np.clip(np.convolve(np.pad(diff, 1, mode="edge"), [0.25, 0.5, 0.25], mode="valid"), -9, 9)
    d -= d.mean()
    entries = ";".join("entry(%d,%.1f)" % (c, g) for c, g in zip(BANDS, d))
    return "firequalizer=gain_entry='entry(0,%.1f);%s;entry(8000,%.1f)'" % (d[0], entries, d[-1])


def shift_filter(sr, pitch, formant, tempo=1.0):
    """pitch × pitch, formants × formant, speed × tempo (rubberband keeps the formants while shifting pitch)"""
    parts = []
    if abs(formant - 1) > 0.015:
        parts.append("asetrate=%d,aresample=%d" % (round(sr * formant), sr))
        pitch /= formant
        tempo /= formant
    if abs(pitch - 1) > 0.01 or abs(tempo - 1) > 0.01:
        parts.append("rubberband=pitch=%.4f:tempo=%.4f:formant=preserved:transients=smooth" % (pitch, tempo))
    return parts


def target_for(profile, kind_of_sample, as_type):
    """the pitch (Hz) and formant factor wanted for as_type, starting from the sample's own voice"""
    src_pitch, src_form = KINDS.get(kind_of_sample, KINDS["male"])
    dst_pitch, dst_form = KINDS.get(as_type, (src_pitch, src_form))
    if as_type in ("", "self", None):
        return profile["pitch"], 1.0
    return profile["pitch"] * dst_pitch / src_pitch, dst_form / src_form


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["analyse", "speak", "fit"])
    ap.add_argument("path")
    ap.add_argument("--profile", default="")
    ap.add_argument("--kind", default="")          # what the sample is: male / female / boy / girl / oldman / oldwoman
    ap.add_argument("--as", dest="as_type", default="self")
    ap.add_argument("--lang", default="bn")
    ap.add_argument("--file", default="")
    ap.add_argument("--rate-adj", type=int, default=0)     # % faster / slower (🎭 feeling)
    ap.add_argument("--pitch-adj", type=int, default=0)    # Hz (each character a little different)
    ap.add_argument("--volume", type=int, default=100)
    a = ap.parse_args()

    if a.cmd == "analyse":
        x, sr = load(a.path)
        print("PROFILE " + json.dumps(analyse(x, sr)), flush=True)
        return

    if a.cmd == "fit":
        # a real recording -> another kind of voice; its own pitch is measured, the speed is kept
        x, sr = load(a.path)
        prof = analyse(x, sr)
        src = a.kind or prof["guessKind"]
        want_pitch, form = target_for(prof, src, a.as_type)
        want_pitch += a.pitch_adj
        parts = shift_filter(sr, want_pitch / prof["pitch"], form, 1.0)
        print("FILTER " + (",".join(parts) if parts else "anull"), flush=True)
        return

    # speak: the studio voice moved to the sample's speed, pitch and tone colour
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import studio_voice as sv
    with open(a.profile, encoding="utf-8") as fh:
        prof = json.load(fh)
    src = a.kind or prof.get("guessKind", "male")
    want_pitch, form = target_for(prof, src, a.as_type)
    want_pitch += a.pitch_adj
    text = sv.read_text(a.file)
    if not text:
        raise SystemExit("VOICE-ERROR no text")
    female = KINDS.get(a.as_type if a.as_type not in ("", "self") else src, KINDS["male"])[1] > 1.05
    # speaking speed from the sample (syllables a second → eSpeak's words a minute; Indian languages ≈ 2 syllables a word)
    syl = float(prof.get("syllablesPerSecond", 4.0)) or 4.0
    wpm = syl * 60 / (1.5 if a.lang.startswith("en") else 2.0)
    if a.as_type.startswith("old"):
        wpm *= 0.88
    wpm = max(110, min(230, wpm * (1 + a.rate_adj / 100.0)))
    pcm, sr = sv.synth(text, a.lang, "f" if female else "m", 50, int(wpm), a.volume)
    sv.write_wav(a.path, pcm, sr)
    x = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    gen = analyse(x, sr)
    # eSpeak's woman variant already has a woman's formants: only the extra size difference is moved
    base_form = KINDS["female"][1] if female else 1.0
    t_form = form * KINDS.get(src, KINDS["male"])[1] / base_form
    parts = shift_filter(sr, want_pitch / gen["pitch"], t_form, 1.0)
    # tone colour: the sample's spectrum (moved with the voice size) minus the studio voice's own
    sample_bands = np.array(prof["bands"])
    if abs(form - 1) > 0.015:
        logc = np.log(BANDS)
        sample_bands = np.interp(logc - np.log(form), logc, sample_bands)
    gen_bands = np.array(gen["bands"])
    parts.append(eq_filter(sample_bands - gen_bands))
    print("FILTER " + ",".join(parts), flush=True)


if __name__ == "__main__":
    main()
