using System.Net.Http.Json;
using System.Text;
using System.Text.Json;
using AnimatedVideoStudio.Models;
using Microsoft.Extensions.Options;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// Free Hindi / Bengali speech.
///  • "studio" – 🗣 the studio's own voice, made on this PC by eSpeak NG (open source, rule-based formant
///               synthesis - no recorded voice of any person or company is used, so nobody else owns the speech).
///               Offline, no account. Sounds clearly synthetic.
///  • "edge"   – Microsoft Edge "Read Aloud" neural voices (the same voices Clipchamp uses) through the free
///               edge-tts tool. No account or key needed, needs internet. ⚠ Microsoft does not clearly allow these
///               voices in monetised videos (it points to its paid Azure Speech for commercial use).
///  • "google" – Google Cloud Text-to-Speech (WaveNet voices). Needs an API key; commercial use is allowed under
///               Google Cloud's terms.
/// Child and elderly voices are made from the adult voices by changing pitch and speed.
/// </summary>
public sealed class TtsService
{
    private readonly StudioOptions _o;
    private readonly ToolRunner _run;
    private readonly IHttpClientFactory _http;
    private readonly ToolLocator _tools;
    private readonly StudioPaths? _paths;
    private readonly VoiceBankService? _bank;
    private static readonly SemaphoreSlim InstallGate = new(1, 1);
    private static bool _studioReady;

    public TtsService(IOptions<StudioOptions> o, ToolRunner run, IHttpClientFactory http, ToolLocator tools, StudioPaths? paths = null,
        VoiceBankService? bank = null)
    {
        _bank = bank;
        _o = o.Value;
        _run = run;
        _http = http;
        _tools = tools;
        _paths = paths;
    }

    /// <summary>what each voice engine's speech may be used for (shown on the page next to the choice)</summary>
    public static readonly (string Engine, string Label, string Licence, bool SafeForMonetised)[] Engines =
    {
        ("azure", "Microsoft Azure voices (natural, free key) – AI",
            "Microsoft's own service for these voices (the same natural voices as Edge and Clipchamp). Free F0 tier: 500 000 characters a month; reported as allowed for commercial use. ⚠ Made by Microsoft's AI (neural voices).", true),
        ("indicparler", "🤗 Hugging Face voices (Indic Parler) – natural Bengali / Hindi voices on this PC (free) – AI",
            "AI4Bharat's open model, Apache 2.0 licence: the speech may be used in monetised videos. Runs on this PC (no internet after the first download of about 4 GB; needs a free Hugging Face token once). Its own Bengali (Arjun, Aditi) and Hindi (Rohit, Divya) voices: man, woman, old man, old woman, boy and girl each sound different. Slow without a graphics card (about 5–20 seconds a line). ⚠ AI-made voice.", true),
        ("myvoice", "🎙 My voices – your samples, no AI",
            "Your own: the studio voice speaks at the pitch, speed and tone colour measured from your real voice samples (🎙 My voices tab). No AI. Recorded lines (⏺) stay your real voice.", true),
        ("studio", "🗣 Studio voice – made on this PC, no AI (eSpeak NG)",
            "Your own: speech built from pronunciation rules by open-source software on this PC – no AI, no recording of anyone's voice. Sounds synthetic.", true),
        ("edgechat", "Microsoft conversational voices (free, the most human-sounding) – AI",
            "Ava, Emma and Brian: Microsoft's newer voices made for conversation. Same free service and the same terms as the Edge voices: not clearly allowed in monetised videos. English voices speaking Hindi / Bengali - they may have a slight accent.", false),
        ("edge", "Microsoft Edge voices (free, natural)",
            "Not clearly allowed in monetised videos: Microsoft points commercial users to its paid Azure Speech service. Fine for trying things out.", false),
        ("google", "Google Cloud TTS (API key)",
            "Commercial use is allowed under Google Cloud's terms (your own API key; paid after the free monthly amount).", true),
    };

    /// <summary>the studio voice: (variant m / f, pitch 0..100, words per minute) for a character type</summary>
    public static (string Voice, int Pitch, int Rate) StudioVoice(string type, int pitchAdj = 0, int rateAdj = 0)
    {
        var (v, pitch, rate) = type switch
        {
            // (slower than before - 160 words a minute ran the Bengali / Hindi syllables together and was hard to follow)
            "male" => ("m", 42, 138),
            "boy" => ("m", 70, 148),
            "girl" => ("f", 82, 150),
            "oldman" => ("m", 30, 122),
            "oldwoman" => ("f", 52, 124),
            _ => ("f", 62, 140),
        };
        return (v, Math.Clamp(pitch + pitchAdj / 3, 0, 100), Math.Clamp((int)Math.Round(rate * (1 + rateAdj / 100.0)), 90, 320));
    }

    /// <param name="pitchAdj">extra pitch in Hz (each character can sound a little different)</param>
    /// <param name="rateAdj">extra speed in %</param>
    public static (string Voice, string Rate, string Pitch) EdgeVoice(string language, string type, int pitchAdj = 0, int rateAdj = 0, bool chat = false)
    {
        if (chat)
        {
            // Microsoft's conversational voices (made to talk, not to read out): one woman (Ava), one lighter woman
            // (Emma) and one man (Brian) who speak Hindi, Bengali and English. They talk faster than the reference's
            // actors (7.5 against 5.3 syllables a second), so they are slowed more than the reading voices.
            var (cv, cr, cp) = type switch
            {
                "male" => ("en-US-BrianMultilingualNeural", -12, 0),
                "boy" => ("en-US-EmmaMultilingualNeural", -6, 10),
                "girl" => ("en-US-EmmaMultilingualNeural", -6, 20),
                "oldman" => ("en-US-BrianMultilingualNeural", -20, -8),
                "oldwoman" => ("en-US-AvaMultilingualNeural", -20, -8),
                _ => ("en-US-AvaMultilingualNeural", -12, 0),
            };
            cr = Math.Clamp(cr + rateAdj, -50, 50);
            cp = Math.Clamp(cp + pitchAdj, -60, 70);
            return (cv, $"{(cr >= 0 ? "+" : "")}{cr}%", $"{(cp >= 0 ? "+" : "")}{cp}Hz");
        }
        var (male, female) = language switch
        {
            "bn-IN" => ("bn-IN-BashkarNeural", "bn-IN-TanishaaNeural"),
            "bn-BD" => ("bn-BD-PradeepNeural", "bn-BD-NabanitaNeural"),
            "en-IN" => ("en-IN-PrabhatNeural", "en-IN-NeerjaNeural"),
            "en-US" => ("en-US-GuyNeural", "en-US-JennyNeural"),
            _ => ("hi-IN-MadhurNeural", "hi-IN-SwaraNeural"),
        };
        var (voice, rate, pitch) = type switch
        {
            // A storyteller's delivery: a little slower and a touch brighter than the service's plain reading (an
            // unhurried voice is easier and nicer to listen to). Children and old people get most of their sound
            // from Prosody.SweetFilter (the size of the voice, not only its pitch), so the pitch change here is small.
            // (reference4's actors speak 5.3 syllables a second; these voices 6.4–6.7 at their own speed)
            "male" => (male, -9, 3),
            "boy" => (female, 0, 14),
            "girl" => (female, 0, 24),
            "oldman" => (male, -17, -10),
            "oldwoman" => (female, -17, -8),
            _ => (female, -9, 4),
        };
        rate = Math.Clamp(rate + rateAdj, -50, 50);
        pitch = Math.Clamp(pitch + pitchAdj, -60, 70);
        return (voice, $"{(rate >= 0 ? "+" : "")}{rate}%", $"{(pitch >= 0 ? "+" : "")}{pitch}Hz");
    }

    public static (string LanguageCode, string Name, double Pitch, double Rate) GoogleVoice(string language, string type,
        int pitchAdj = 0, int rateAdj = 0)
    {
        string lc = language switch                          // Google has no separate bn-BD voice
        {
            "hi-IN" => "hi-IN",
            "en-IN" => "en-IN",
            "en-US" => "en-US",
            _ => "bn-IN",
        };
        string female = $"{lc}-Wavenet-A", male = $"{lc}-Wavenet-B";
        var (lang, name, pitch, rate) = type switch
        {
            "male" => (lc, male, 0.0, 1.0),
            "boy" => (lc, female, 3.0, 1.05),
            "girl" => (lc, female, 5.0, 1.07),
            "oldman" => (lc, male, -2.0, 0.9),
            "oldwoman" => (lc, female, -2.0, 0.9),
            _ => (lc, female, 0.0, 1.0),
        };
        // ~10 Hz ≈ 1 semitone for these voices
        return (lang, name, Math.Clamp(pitch + pitchAdj / 10.0, -20, 20), Math.Clamp(rate * (1 + rateAdj / 100.0), 0.25, 4.0));
    }

    /// <summary>
    /// The voices only read their own alphabet (a Bengali voice gets no audio for Hindi text and the other way
    /// round), so the voice language follows the letters of the line: Devanagari → Hindi, Bengali letters →
    /// Bengali (keeps bn-BD when that was chosen). Lines in Latin letters keep the chosen language.
    /// </summary>
    public static string LanguageForText(string text, string chosen)
    {
        int deva = 0, beng = 0;
        foreach (var ch in text ?? "")
        {
            if (ch >= 'ऀ' && ch <= 'ॿ') deva++;
            else if (ch >= 'ঀ' && ch <= '৿') beng++;
        }
        if (deva == 0 && beng == 0) return chosen;
        if (deva >= beng) return "hi-IN";
        return chosen == "bn-BD" ? "bn-BD" : "bn-IN";
    }

    /// <summary>Where the word times of a made voice line are kept (beside its sound; only the Edge voices write it).</summary>
    public static string WordsFileOf(string outMp3) => Path.ChangeExtension(outMp3, ".words.json");

    /// <param name="volumeAdj">louder / softer in % (🎭 emotion: shouting, whispering)</param>
    public async Task SynthesizeAsync(string text, string language, string voiceType, string engine,
        string outMp3, Action<string> log, CancellationToken ct, int pitchAdj = 0, int rateAdj = 0, int volumeAdj = 0,
        bool alreadyPrepared = false)
    {
        volumeAdj = Math.Clamp(volumeAdj, -80, 50);
        var askedVoice = voiceType;     // (a part of a line is spoken again in the voice asked for, a named one included)
        // 📖 My words: a word with a "say it as" spelling is spoken that way (the subtitles keep your spelling)
        if (!alreadyPrepared) text = MyWords.Spoken(text);
        // 🧹 text the voice service can read: Bengali / Hindi letters in one standard form, no invisible characters
        // or emoji (text copied from the web often has them; the service then sent no sound and the line was lost)
        text = CleanForSpeech(text);
        // 🔊 a voice chosen by name (Ava, Emma, Brian, Andrew) speaks with the Microsoft engines; the other engines
        // have no such voice and use the same kind of voice (woman / man) instead
        string? namedEdge = Catalog.NamedVoices.TryGetValue(voiceType ?? "", out var named) && engine is "edge" or "edgechat" ? named.Edge : null;
        voiceType = Catalog.VoiceKind(voiceType);
        var fitted = LanguageForText(text, language);
        if (fitted != language)
        {
            log($"Line \"{Short(text)}\" is written in {(fitted == "hi-IN" ? "Hindi" : "Bengali")} letters – " +
                $"a {(fitted == "hi-IN" ? "Hindi" : "Bengali")} voice reads it (the chosen language was {language}).");
            language = fitted;
        }

        if (engine == "google")
        {
            await GoogleAsync(text, language, voiceType, outMp3, ct, pitchAdj, rateAdj, volumeAdj);
            return;
        }
        if (engine == "azure")
        {
            if (!text.Any(char.IsLetterOrDigit)) { await SilenceAsync(outMp3, 0.6, ct); return; }
            await AzureAsync(text, language, voiceType, outMp3, ct, pitchAdj, rateAdj, volumeAdj);
            return;
        }

        // nothing to say ("...", "—", "!!"): the voice service sends no audio for that -> a short pause instead
        if (!text.Any(char.IsLetterOrDigit))
        {
            log($"Line \"{Short(text)}\" has no words – a short pause is used.");
            await SilenceAsync(outMp3, 0.6, ct);
            return;
        }

        if (engine == "myvoice")
        {
            if (_bank is null) throw new InvalidOperationException("🎙 My voices is not available here.");
            await _bank.SpeakAsync(text, language, voiceType, outMp3, ct, pitchAdj, rateAdj, volumeAdj);
            return;
        }

        if (engine == "indicparler")
        {
            await IndicParlerAsync(text, language, voiceType, outMp3, ct, rateAdj, volumeAdj, log);
            return;
        }

        if (engine == "studio")
        {
            await StudioAsync(text, language, voiceType, outMp3, ct, pitchAdj, rateAdj, volumeAdj, log);
            return;
        }

        var edgeTts = _tools.EdgeTts ?? throw new ToolMissingException("edge-tts");
        bool chat = engine == "edgechat" || namedEdge is not null;
        var v = EdgeVoice(language, voiceType, pitchAdj, rateAdj, chat);
        if (namedEdge is not null)
        {
            int nr = Math.Clamp(-12 + rateAdj, -50, 50), np = Math.Clamp(pitchAdj, -60, 70);
            v = (namedEdge, $"{(nr >= 0 ? "+" : "")}{nr}%", $"{(np >= 0 ? "+" : "")}{np}Hz");
        }
        var textFile = Path.ChangeExtension(outMp3, ".txt");
        await File.WriteAllTextAsync(textFile, text, new UTF8Encoding(false), ct);

        var args = new List<string>
        {
            "--voice", v.Voice, $"--rate={v.Rate}", $"--pitch={v.Pitch}",
            "--file", textFile, "--write-media", outMp3,
        };
        if (volumeAdj != 0) args.Insert(4, $"--volume={(volumeAdj > 0 ? "+" : "")}{volumeAdj}%");

        string lastError = "";
        // (six tries over about a minute: one dropped connection on line 43 of 44 used to fail the whole video)
        for (int attempt = 1; attempt <= 6; attempt++)
        {
            if (File.Exists(outMp3)) File.Delete(outMp3);
            // 🗣 WORD BY WORD: the same voice, asked through Renderer2D/edge_words.py, also says WHEN it speaks each word
            // (<line>.words.json beside the sound). The picture is placed on those moments. The first two tries go
            // that way; if it cannot be used (no Python, an old edge-tts) the plain tool speaks the line as before
            // and the moments are estimated from the place of the word in the sentence.
            var wordsFile = WordsFileOf(outMp3);
            if (File.Exists(wordsFile)) File.Delete(wordsFile);
            var wordsScript = _paths is null ? null : Path.Combine(Path.GetDirectoryName(_paths.Renderer2DScript) ?? "", "edge_words.py");
            bool withWords = attempt <= 2 && _tools.Python is not null && wordsScript is not null && File.Exists(wordsScript);
            var r = withWords
                ? await _run.RunAsync(_tools.Python!, new[] { "-s", wordsScript! }.Concat(args).Concat(new[] { "--write-words", wordsFile }).ToList(),
                    Path.GetDirectoryName(outMp3), null, TimeSpan.FromMinutes(5), ct)
                : await _run.RunAsync(edgeTts, args, Path.GetDirectoryName(outMp3), null, TimeSpan.FromMinutes(5), ct);
            if (r.ExitCode == 0 && File.Exists(outMp3) && new FileInfo(outMp3).Length > 1000) return;

            lastError = ToolRunner.LastLines(r.OutputTail);
            log($"edge-tts attempt {attempt} failed: {lastError}");
            if (chat && lastError.Contains("NoAudioReceived", StringComparison.Ordinal))
            {
                // a conversational voice that will not speak this line: the language's own voice reads it instead
                chat = false;
                var nv = EdgeVoice(language, voiceType, pitchAdj, rateAdj);
                args[1] = nv.Voice; args[2] = $"--rate={nv.Rate}"; args[3] = $"--pitch={nv.Pitch}";
                log($"The conversational voice could not speak \"{Short(text)}\" – the {language} voice reads it.");
                continue;
            }
            // the service answered but would not speak this text (not a connection problem): don't fail the video
            if (lastError.Contains("NoAudioReceived", StringComparison.Ordinal) && attempt >= 2)
            {
                // 🗣 not the whole line lost: it is spoken sentence by sentence (then clause by clause), so only the
                // part the service really cannot read becomes a pause
                var parts = SpeechParts(text);
                if (parts.Count > 1)
                {
                    log($"The voice service would not read \"{Short(text)}\" in one go – it is spoken in {parts.Count} parts.");
                    await SpeakInPartsAsync(parts, language, askedVoice, engine, outMp3, log, ct, pitchAdj, rateAdj, volumeAdj);
                    return;
                }
                log($"⚠ The voice service could not speak \"{Short(text)}\" – a pause is used there. " +
                    "Check this part for unusual characters or a wrong language.");
                await SilenceAsync(outMp3, Math.Clamp(text.Length / 13.0, 0.6, 6.0), ct);
                return;
            }
            await Task.Delay(TimeSpan.FromSeconds(Math.Min(30, 1 << attempt)), ct);
        }
        throw new InvalidOperationException(
            "Voice generation failed (edge-tts). Check the internet connection (see the status bar at the top). " + lastError);
    }

    /// <summary>ffmpeg filters that soften the rule-based studio voice (all plain signal processing)</summary>
    public const string StudioVoiceFilter =
        "highpass=f=90,lowpass=f=5200,equalizer=f=2600:t=q:w=1.4:g=-5,equalizer=f=4200:t=q:w=1:g=-3," +
        "equalizer=f=200:t=q:w=1:g=3,deesser=i=0.4," +
        "acompressor=threshold=-20dB:ratio=2.5:attack=8:release=120,aecho=0.85:0.6:22|41:0.10|0.06,loudnorm=I=-18:TP=-2";

    /// <summary>🗣 the studio's own voice (eSpeak NG on this PC); installs espeakng-loader into App_Data/pylibs once</summary>
    private async Task StudioAsync(string text, string language, string voiceType, string outMp3, CancellationToken ct,
        int pitchAdj, int rateAdj, int volumeAdj, Action<string>? log = null)
    {
        if (_paths is null) throw new InvalidOperationException("The studio voice is not available here.");
        var py = _tools.Python ?? throw new ToolMissingException("Python");
        var ffmpeg = _tools.Ffmpeg ?? throw new ToolMissingException("ffmpeg");
        var script = Path.Combine(Path.GetDirectoryName(_paths.Renderer2DScript)!, "studio_voice.py");
        var env = new Dictionary<string, string> { ["PYTHONPATH"] = _paths.PyLibDir, ["PYTHONNOUSERSITE"] = "1" };
        if (!_studioReady)
        {
            await InstallGate.WaitAsync(ct);
            try
            {
                var ok = await _run.RunAsync(py, new[] { "-s", "-c", "import espeakng_loader" }, null, null, TimeSpan.FromMinutes(1), ct, env);
                if (ok.ExitCode != 0)
                {
                    // the open-source eSpeak NG library in a pip package (≈ 15 MB, once; no Administrator rights)
                    Directory.CreateDirectory(_paths.PyLibDir);
                    var pip = await _run.RunAsync(py, new[] { "-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location",
                        "--no-deps", "--target", _paths.PyLibDir, "espeakng-loader" }, null, null, TimeSpan.FromMinutes(10), ct,
                        new Dictionary<string, string> { ["PYTHONNOUSERSITE"] = "1" });
                    if (pip.ExitCode != 0)
                        throw new InvalidOperationException("The studio voice could not be installed (needs internet once): " +
                                                            ToolRunner.LastLines(pip.OutputTail, 2));
                }
                _studioReady = true;
            }
            finally
            {
                InstallGate.Release();
            }
        }
        var v = StudioVoice(voiceType, pitchAdj, rateAdj);
        var lang = language.StartsWith("hi", StringComparison.Ordinal) ? "hi" : language.StartsWith("en", StringComparison.Ordinal) ? "en" : "bn";
        var textFile = Path.ChangeExtension(outMp3, ".txt");
        var wav = Path.ChangeExtension(outMp3, ".studio.wav");
        await File.WriteAllTextAsync(textFile, text, new UTF8Encoding(false), ct);
        var r = await _run.RunAsync(py, new[] { "-s", script, wav, "--lang", lang, "--voice", v.Voice, "--pitch", v.Pitch.ToString(),
            "--rate", v.Rate.ToString(), "--volume", Math.Clamp(100 + volumeAdj, 20, 200).ToString(), "--file", textFile },
            Path.GetDirectoryName(outMp3), null, TimeSpan.FromMinutes(2), ct, env);
        if (r.ExitCode != 0 || !File.Exists(wav))
            throw new InvalidOperationException("The studio voice could not speak a line: " + ToolRunner.LastLines(r.OutputTail, 2));
        // plain audio filters (no AI) that take the edge off the formant voice: cut the harsh buzz band and the
        // hiss, add body, a hint of room, soft compression, then the same loudness as the other voices
        var c = await _run.RunAsync(ffmpeg, new[] { "-y", "-hide_banner", "-loglevel", "error", "-i", wav,
            "-af", StudioVoiceFilter, "-ar", "24000", "-ac", "1",
            "-c:a", "libmp3lame", "-b:a", "64k", outMp3 }, Path.GetDirectoryName(outMp3), null, TimeSpan.FromMinutes(1), ct);
        try { File.Delete(wav); } catch (IOException) { }
        if (c.ExitCode != 0 || !File.Exists(outMp3))
            throw new InvalidOperationException("The studio voice could not be saved: " + ToolRunner.LastLines(c.OutputTail, 2));
    }

    // ---------------------------------------------------------------- 🗣 Indic Parler-TTS (AI4Bharat, Apache 2.0)

    private static readonly SemaphoreSlim ParlerGate = new(1, 1);
    private static System.Diagnostics.Process? _parler;
    private static bool _parlerInstalled;

    /// <summary>the separate folder for this engine's Python packages (torch and transformers are large and must not
    /// change the versions the other tools in App_Data/pylibs depend on)</summary>
    private string ParlerLibDir => Path.Combine(Path.GetDirectoryName(_paths!.PyLibDir)!, "pylibs-parler");
    private string ParlerQueue => Path.Combine(Path.GetDirectoryName(_paths!.PyLibDir)!, "parler-queue");

    /// <summary>
    /// The voice for a character kind after the engine's own description: the model makes old, adult and young
    /// voices itself; a child also gets a small pitch / formant lift afterwards (the model's youngest voice still
    /// sounds like a young adult). Plain ffmpeg filters, no AI; the sound is first made 24 000 a second.
    /// </summary>
    public static string ParlerAfterFilter(string kind) => kind switch
    {
        "boy" => "asetrate=24000*1.10,aresample=24000,atempo=0.93,",
        "girl" => "asetrate=24000*1.16,aresample=24000,atempo=0.89,",
        "oldman" or "oldwoman" => "vibrato=f=5.5:d=0.05,",
        _ => "",
    };

    private async Task IndicParlerAsync(string text, string language, string voiceType, string outMp3, CancellationToken ct,
        int rateAdj, int volumeAdj, Action<string> log)
    {
        if (_paths is null) throw new InvalidOperationException("The Indic Parler voices are not available here.");
        var py = _tools.Python ?? throw new ToolMissingException("Python");
        var ffmpeg = _tools.Ffmpeg ?? throw new ToolMissingException("ffmpeg");
        var script = Path.Combine(Path.GetDirectoryName(_paths.Renderer2DScript)!, "parler_voice.py");
        var env = new Dictionary<string, string>
        {
            ["PYTHONPATH"] = ParlerLibDir, ["PYTHONNOUSERSITE"] = "1",
            ["HF_HOME"] = Path.Combine(Path.GetDirectoryName(_paths.PyLibDir)!, "hf-models"),
            ["HF_TOKEN"] = _o.HuggingFaceToken.Trim(),
        };
        await ParlerGate.WaitAsync(ct);
        try
        {
            if (!_parlerInstalled)
            {
                var ok = await _run.RunAsync(py, new[] { "-s", script, "--check" }, null, null, TimeSpan.FromMinutes(2), ct, env);
                if (ok.ExitCode != 0)
                {
                    log("🗣 Installing the Indic Parler voice engine once (torch + parler-tts, about 1–2 GB; needs internet)…");
                    Directory.CreateDirectory(ParlerLibDir);
                    var pipEnv = new Dictionary<string, string> { ["PYTHONNOUSERSITE"] = "1" };
                    // the CPU build of torch (a graphics-card build is used if one is already there)
                    var t = await _run.RunAsync(py, new[] { "-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location",
                        "--target", ParlerLibDir, "torch", "--index-url", "https://download.pytorch.org/whl/cpu" },
                        null, null, TimeSpan.FromMinutes(60), ct, pipEnv);
                    var p = await _run.RunAsync(py, new[] { "-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location",
                        // (protobuf: the tokenizer of the model is made with protobuf 7.36 - an older one stops it with "incompatible
                        // Protobuf Gencode/Runtime versions", found 2026-11-30; this folder is the voice engine's own, apart from pylibs)
                        "--target", ParlerLibDir, "git+https://github.com/huggingface/parler-tts.git", "soundfile", "sentencepiece" },
                        null, null, TimeSpan.FromMinutes(60), ct, pipEnv);
                    // (asked for together with parler-tts, pip refused both - "ResolutionImpossible", found on the IIS copy
                    // 2026-11-30: parler-tts names an older protobuf. So it is put in afterwards, on its own.)
                    if (p.ExitCode == 0)
                        p = await _run.RunAsync(py, new[] { "-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location",
                            "--target", ParlerLibDir, "--upgrade", "--no-deps", "protobuf>=7.36.1" },
                            null, null, TimeSpan.FromMinutes(20), ct, pipEnv);
                    if (t.ExitCode != 0 || p.ExitCode != 0)
                        throw new InvalidOperationException("The Indic Parler voices could not be installed (needs internet and Git once): " +
                            ToolRunner.LastLines(t.ExitCode != 0 ? t.OutputTail : p.OutputTail, 3));
                }
                _parlerInstalled = true;
            }
            if (_parler is null || _parler.HasExited)
            {
                if (string.IsNullOrWhiteSpace(_o.HuggingFaceToken))
                    throw new InvalidOperationException("The Indic Parler voices need a free Hugging Face token: ⚙ Settings → API keys " +
                        "(accept the model's terms at huggingface.co/ai4bharat/indic-parler-tts first).");
                Directory.CreateDirectory(ParlerQueue);
                foreach (var f in Directory.GetFiles(ParlerQueue)) try { File.Delete(f); } catch (IOException) { }
                var psi = new System.Diagnostics.ProcessStartInfo(py) { UseShellExecute = false, CreateNoWindow = true,
                    RedirectStandardOutput = true, RedirectStandardError = true };
                foreach (var a in new[] { "-s", script, "--serve", ParlerQueue }) psi.ArgumentList.Add(a);
                foreach (var (k, v) in env) psi.Environment[k] = v;
                var errors = new StringBuilder();
                _parler = System.Diagnostics.Process.Start(psi) ?? throw new InvalidOperationException("Python could not start.");
                ChildProcessGuard.Add(_parler);
                _parler.ErrorDataReceived += (_, e) => { if (e.Data is { } d) lock (errors) { errors.AppendLine(d); if (errors.Length > 4000) errors.Remove(0, 2000); } };
                _parler.OutputDataReceived += (_, _) => { };
                _parler.BeginErrorReadLine();
                _parler.BeginOutputReadLine();
                log("🗣 Loading the Indic Parler voice model (the first time it downloads about 4 GB)…");
                var ready = Path.Combine(ParlerQueue, "ready");
                var until = DateTime.UtcNow.AddMinutes(90);
                while (!File.Exists(ready))
                {
                    if (_parler.HasExited)
                    {
                        string e; lock (errors) e = errors.ToString();
                        throw new InvalidOperationException("The Indic Parler voice model could not be loaded" +
                            (e.Contains("401") || e.Contains("403") || e.Contains("gated", StringComparison.OrdinalIgnoreCase)
                                ? ": the Hugging Face token was refused - accept the model's terms at huggingface.co/ai4bharat/indic-parler-tts with the same account. "
                                : ": ") + ToolRunner.LastLines(e, 3));
                    }
                    if (DateTime.UtcNow > until) throw new TimeoutException("The Indic Parler voice model took too long to load.");
                    await Task.Delay(500, ct);
                }
            }
        }
        finally
        {
            ParlerGate.Release();
        }

        var lang = language.StartsWith("hi", StringComparison.Ordinal) ? "hi" : language.StartsWith("en", StringComparison.Ordinal) ? "en" : "bn";
        var name = "j" + Guid.NewGuid().ToString("N");
        var wav = Path.Combine(ParlerQueue, name + ".wav");
        var job = new { text, lang, kind = voiceType, pace = Math.Clamp(rateAdj / 30.0, -1, 1), loud = Math.Clamp(volumeAdj / 40.0, -1, 1), @out = wav };
        var tmp = Path.Combine(ParlerQueue, name + ".tmp");
        await File.WriteAllTextAsync(tmp, JsonSerializer.Serialize(job), new UTF8Encoding(false), ct);
        File.Move(tmp, Path.Combine(ParlerQueue, name + ".job.json"));     // (whole file at once: the worker never reads half a job)
        string done = Path.Combine(ParlerQueue, name + ".done"), err = Path.Combine(ParlerQueue, name + ".err");
        var deadline = DateTime.UtcNow.AddMinutes(10);
        while (!File.Exists(done) && !File.Exists(err))
        {
            if (_parler is null || _parler.HasExited) throw new InvalidOperationException("The Indic Parler voice engine stopped.");
            if (DateTime.UtcNow > deadline) throw new TimeoutException("The Indic Parler voice took too long for one line.");
            await Task.Delay(200, ct);
        }
        if (File.Exists(err))
        {
            var why = await File.ReadAllTextAsync(err, ct);
            try { File.Delete(err); } catch (IOException) { }
            throw new InvalidOperationException($"The Indic Parler voice could not speak \"{Short(text)}\": {why}");
        }
        try { File.Delete(done); } catch (IOException) { }
        // the same loudness as the other voices; a child's voice made a little smaller
        var c = await _run.RunAsync(ffmpeg, new[] { "-y", "-hide_banner", "-loglevel", "error", "-i", wav,
            "-af", "aresample=24000," + ParlerAfterFilter(voiceType) + "highpass=f=70,loudnorm=I=-18:TP=-2", "-ar", "24000", "-ac", "1",
            "-c:a", "libmp3lame", "-b:a", "96k", outMp3 }, Path.GetDirectoryName(outMp3), null, TimeSpan.FromMinutes(1), ct);
        try { File.Delete(wav); } catch (IOException) { }
        if (c.ExitCode != 0 || !File.Exists(outMp3))
            throw new InvalidOperationException("The Indic Parler voice could not be saved: " + ToolRunner.LastLines(c.OutputTail, 2));
    }

    /// <summary>
    /// The text as it is sent to the voice service: Unicode NFC (a Bengali "য়" typed as য + ় and as one letter is the
    /// same), invisible characters (zero-width space, BOM, soft hyphen, word joiner, direction marks) and emoji /
    /// pictographs removed, runs of spaces made one. The zero-width (non-)joiner stays: Bengali and Hindi use it to
    /// choose how letters join.
    /// </summary>
    public static string CleanForSpeech(string? text)
    {
        if (string.IsNullOrEmpty(text)) return text ?? "";
        var t = text.Normalize(NormalizationForm.FormC);
        var sb = new StringBuilder(t.Length);
        for (int i = 0; i < t.Length; i++)
        {
            char ch = t[i];
            if (ch is '\u200B' or '\uFEFF' or '\u00AD' or '\u2060' or '\u200E' or '\u200F' or '\u202A' or '\u202B'
                or '\u202C' or '\u202D' or '\u202E' or '\uFE0F' or '\uFE0E') continue;
            if (char.IsHighSurrogate(ch) && i + 1 < t.Length && char.IsLowSurrogate(t[i + 1]))
            {
                int cp = char.ConvertToUtf32(ch, t[i + 1]);
                i++;
                if (cp >= 0x1F000) continue;                 // emoji, pictographs, symbols
                sb.Append(ch).Append(t[i]);
                continue;
            }
            if (ch is >= '\u2600' and <= '\u27BF') continue;  // ☀ ✨ ✔ …
            if (char.IsControl(ch)) { sb.Append(' '); continue; }
            sb.Append(ch);
        }
        return System.Text.RegularExpressions.Regex.Replace(sb.ToString(), @"[ \t\r\n]+", " ").Trim();
    }

    /// <summary>A line cut into sentences; a single sentence into its clauses (at , ; :). One part = cannot be cut.</summary>
    public static List<string> SpeechParts(string text)
    {
        static List<string> Cut(string t, string pattern) =>
            System.Text.RegularExpressions.Regex.Split(t, pattern).Select(p => p.Trim()).Where(p => p.Any(char.IsLetterOrDigit)).ToList();
        var parts = Cut(text ?? "", @"(?<=[।॥.!?])\s+");
        if (parts.Count <= 1) parts = Cut(text ?? "", @"(?<=[,;:،])\s+");
        return parts;
    }

    /// <summary>Speaks each part on its own and joins the sounds into one MP3 (a part that still fails is a pause).</summary>
    private async Task SpeakInPartsAsync(List<string> parts, string language, string voiceType, string engine, string outMp3,
        Action<string> log, CancellationToken ct, int pitchAdj, int rateAdj, int volumeAdj)
    {
        var ffmpeg = _tools.Ffmpeg ?? throw new ToolMissingException("ffmpeg");
        var dir = Path.GetDirectoryName(outMp3) ?? ".";
        var stem = Path.GetFileNameWithoutExtension(outMp3);
        var files = new List<string>();
        for (int k = 0; k < parts.Count; k++)
        {
            var part = Path.Combine(dir, $"{stem}.part{k:00}.mp3");
            await SynthesizeAsync(parts[k], language, voiceType, engine, part, log, ct, pitchAdj, rateAdj, volumeAdj, alreadyPrepared: true);
            files.Add(part);
        }
        // (the word times of the parts do not belong to the joined sound: the studio estimates them for this line)
        var wordsFile = WordsFileOf(outMp3);
        if (File.Exists(wordsFile)) File.Delete(wordsFile);
        foreach (var f in files) { var w = WordsFileOf(f); if (File.Exists(w)) File.Delete(w); }
        if (File.Exists(outMp3)) File.Delete(outMp3);
        var args = new List<string> { "-y", "-hide_banner", "-loglevel", "error" };
        foreach (var f in files) args.AddRange(new[] { "-i", f });
        var graph = string.Concat(files.Select((_, k) => $"[{k}:a]aformat=sample_rates=24000:channel_layouts=mono[a{k}];")) +
                    string.Concat(files.Select((_, k) => $"[a{k}]")) + $"concat=n={files.Count}:v=0:a=1[out]";
        args.AddRange(new[] { "-filter_complex", graph, "-map", "[out]", "-c:a", "libmp3lame", "-b:a", "48k", outMp3 });
        var r = await _run.RunAsync(ffmpeg, args, dir, null, TimeSpan.FromMinutes(2), ct);
        foreach (var f in files) { try { File.Delete(f); } catch (IOException) { } }
        if (r.ExitCode != 0 || !File.Exists(outMp3))
            throw new InvalidOperationException("Could not join the parts of a voice line: " + ToolRunner.LastLines(r.OutputTail, 2));
    }

    private static string Short(string t)
    {
        t = (t ?? "").Trim();
        return t.Length > 40 ? t[..40] + "…" : t;
    }

    /// <summary>a silent MP3 of the given length (for lines that have nothing to say)</summary>
    private async Task SilenceAsync(string outMp3, double seconds, CancellationToken ct)
    {
        var ffmpeg = _tools.Ffmpeg ?? throw new ToolMissingException("ffmpeg");
        if (File.Exists(outMp3)) File.Delete(outMp3);
        var r = await _run.RunAsync(ffmpeg, new[]
        {
            "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
            "-t", seconds.ToString("0.###", System.Globalization.CultureInfo.InvariantCulture), "-c:a", "libmp3lame", "-b:a", "48k", outMp3,
        }, Path.GetDirectoryName(outMp3), null, TimeSpan.FromMinutes(1), ct);
        if (r.ExitCode != 0 || !File.Exists(outMp3))
            throw new InvalidOperationException("Could not make a pause: " + ToolRunner.LastLines(r.OutputTail, 2));
    }

    /// <summary>The SSML Azure AI Speech reads: the same voice, speed and pitch the Edge engine uses.</summary>
    public static string AzureSsml(string text, string language, string voiceType, int pitchAdj, int rateAdj, int volumeAdj)
    {
        var v = EdgeVoice(language, voiceType, pitchAdj, rateAdj);
        var lang = v.Voice[..5];
        var vol = $"{(volumeAdj >= 0 ? "+" : "")}{volumeAdj}%";
        return "<speak version=\"1.0\" xmlns=\"http://www.w3.org/2001/10/synthesis\" xml:lang=\"" + lang + "\">" +
               "<voice name=\"" + v.Voice + "\"><prosody rate=\"" + v.Rate + "\" pitch=\"" + v.Pitch + "\" volume=\"" + vol + "\">" +
               System.Security.SecurityElement.Escape(text) + "</prosody></voice></speak>";
    }

    /// <summary>
    /// Microsoft Azure AI Speech: the natural Microsoft neural voices (the ones Edge Read Aloud and Clipchamp use)
    /// through Microsoft's own service with your key - free F0 tier 500 000 characters a month.
    /// </summary>
    private async Task AzureAsync(string text, string language, string voiceType, string outMp3, CancellationToken ct,
        int pitchAdj, int rateAdj, int volumeAdj)
    {
        if (string.IsNullOrWhiteSpace(_o.AzureSpeechKey))
            throw new InvalidOperationException("Microsoft Azure voices were selected but there is no Azure Speech key – add it under ⚙ Settings (API keys).");
        var region = string.IsNullOrWhiteSpace(_o.AzureSpeechRegion) ? "centralindia" : _o.AzureSpeechRegion.Trim();
        var ssml = AzureSsml(text, language, voiceType, pitchAdj, rateAdj, volumeAdj);
        var client = _http.CreateClient();
        string last = "";
        for (int attempt = 1; attempt <= 3; attempt++)
        {
            using var msg = new HttpRequestMessage(HttpMethod.Post, $"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1");
            msg.Headers.Add("Ocp-Apim-Subscription-Key", _o.AzureSpeechKey.Trim());
            msg.Headers.Add("X-Microsoft-OutputFormat", "audio-24khz-48kbitrate-mono-mp3");
            msg.Headers.UserAgent.ParseAdd("AnimatedVideoStudio");
            msg.Content = new StringContent(ssml, Encoding.UTF8, "application/ssml+xml");
            using var resp = await client.SendAsync(msg, ct);
            if (resp.IsSuccessStatusCode)
            {
                var bytes = await resp.Content.ReadAsByteArrayAsync(ct);
                if (bytes.Length > 500)
                {
                    await File.WriteAllBytesAsync(outMp3, bytes, ct);
                    return;
                }
                last = "no audio came back";
            }
            else
            {
                last = $"{(int)resp.StatusCode} {resp.ReasonPhrase}";
                // a wrong key / region will not get better by trying again
                if ((int)resp.StatusCode is 401 or 403 or 404)
                    throw new InvalidOperationException($"Microsoft Azure voices: {last}. Check the Azure Speech key and region under ⚙ Settings (API keys).");
            }
            await Task.Delay(TimeSpan.FromSeconds(2 * attempt), ct);
        }
        throw new InvalidOperationException("Microsoft Azure voices failed: " + last);
    }

    private async Task GoogleAsync(string text, string language, string voiceType, string outMp3, CancellationToken ct,
        int pitchAdj, int rateAdj, int volumeAdj = 0)
    {
        if (string.IsNullOrWhiteSpace(_o.GoogleTtsApiKey))
            throw new InvalidOperationException("Google TTS was selected but there is no Google key – add it under ⚙ Settings (API keys).");
        if (Encoding.UTF8.GetByteCount(text) > 4800)
            throw new InvalidOperationException("A line is too long for Google TTS (5000 byte limit). Split it into shorter lines.");

        var v = GoogleVoice(language, voiceType, pitchAdj, rateAdj);
        var body = new
        {
            input = new { text },
            voice = new { languageCode = v.LanguageCode, name = v.Name },
            // volume in % → dB (Google takes -96 … +16 dB)
            audioConfig = new { audioEncoding = "MP3", pitch = v.Pitch, speakingRate = v.Rate,
                volumeGainDb = Math.Clamp(20 * Math.Log10(Math.Max(0.05, 1 + volumeAdj / 100.0)), -96, 16) },
        };

        var client = _http.CreateClient();
        var url = "https://texttospeech.googleapis.com/v1/text:synthesize?key=" + Uri.EscapeDataString(_o.GoogleTtsApiKey);
        using var resp = await client.PostAsJsonAsync(url, body, ct);
        var json = await resp.Content.ReadAsStringAsync(ct);
        if (!resp.IsSuccessStatusCode)
            throw new InvalidOperationException($"Google TTS error {(int)resp.StatusCode}: {json}");

        using var doc = JsonDocument.Parse(json);
        var b64 = doc.RootElement.GetProperty("audioContent").GetString()
                  ?? throw new InvalidOperationException("Google TTS returned no audio.");
        await File.WriteAllBytesAsync(outMp3, Convert.FromBase64String(b64), ct);
    }
}
