"""Speech -> text for "tell the story with the microphone" (offline, faster-whisper on this PC).

usage: python transcribe_audio.py <16 kHz mono wav> <out.json> [--language hi|bn|auto] [--model small]
progress lines: DICTATE: <percent> <message>
out.json: {"text": "...", "language": "hi", "segments": [{"start": 0.0, "end": 2.1, "text": "..."}]}
"""
import json
import os
import sys
import wave


def say(pct, msg):
    print("DICTATE: %d %s" % (pct, msg), flush=True)


def load_wav_16k(path):
    """16-bit WAV -> float32 samples (-1..1) at 16 kHz mono (faster-whisper then does not open the file itself)"""
    import numpy as np
    with wave.open(path, "rb") as w:
        rate, ch, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    if width != 2:
        raise ValueError("expected 16-bit sound")
    if ch > 1:
        data = data.reshape(-1, ch).mean(axis=1)
    audio = data.astype(np.float32) / 32768.0
    if rate != 16000 and len(audio) > 1:
        n = int(round(len(audio) * 16000 / rate))
        audio = np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio).astype(np.float32)
    return audio


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    wav, out = sys.argv[1], sys.argv[2]
    lang, model_size = "auto", "small"
    args = sys.argv[3:]
    for i, a in enumerate(args):
        if a == "--language" and i + 1 < len(args):
            lang = args[i + 1]
        if a == "--model" and i + 1 < len(args):
            model_size = args[i + 1]
    try:
        from faster_whisper import WhisperModel
    except Exception as e:
        json.dump({"error": "speech-to-text is not installed (%s)" % e}, open(out, "w", encoding="utf-8"))
        return 1
    cache = os.environ.get("STUDIO_WHISPER_DIR") or os.path.join(os.path.dirname(os.path.abspath(out)), "whisper-models")
    os.makedirs(cache, exist_ok=True)
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    say(10, "loading the speech model (%s, downloaded the first time)" % model_size)
    model = WhisperModel(model_size, device="cpu", compute_type="int8", download_root=cache,
                         cpu_threads=max(1, (os.cpu_count() or 4) - 1))
    audio = load_wav_16k(wav)
    total = len(audio) / 16000.0
    say(30, "listening")
    # (gentle voice-activity filter + no carried-over text: fewer skipped words at the start / end and after pauses)
    segments, info = model.transcribe(audio, language=None if lang in ("", "auto") else lang, vad_filter=True,
                                      vad_parameters={"threshold": 0.25, "min_silence_duration_ms": 700, "speech_pad_ms": 400},
                                      beam_size=5, condition_on_previous_text=False)
    segs = []
    for s in segments:
        t = (s.text or "").strip()
        if t:
            segs.append({"start": round(s.start, 2), "end": round(s.end, 2), "text": t})
        if total > 0:
            say(30 + int(68 * min(1.0, s.end / total)), "writing down what you said")
    text = " ".join(s["text"] for s in segs).strip()
    json.dump({"text": text, "language": getattr(info, "language", "") or "", "segments": segs},
              open(out, "w", encoding="utf-8"), ensure_ascii=False)
    say(100, "done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
