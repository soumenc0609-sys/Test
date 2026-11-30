namespace AnimatedVideoStudio.Services;

/// <summary>
/// 🎚 One-click sound presets (what a Fairlight mixer would set) and 📤 Deliver profiles (what Resolve's Deliver page
/// offers), for ✨ Improve (the 🎬 DaVinci Resolve tab and the dialog on the video cards) and the 🎞 Editing Studio.
/// A preset / profile is only a set of control values: the page puts them into its controls, so everything can be
/// changed afterwards, and the server builds the filters from the controls as always. No size ever enlarges a video.
/// </summary>
public static class DeliverCatalog
{
    /// <param name="V">the ✨ Improve form fields this preset sets (the other sound fields go back to "off")</param>
    public sealed record AudioPreset(string Id, string Icon, string Name, string Hint, IReadOnlyDictionary<string, object> V);

    /// <param name="V">the ✨ Improve form fields (size, fps, quality, codec, loudness)</param>
    /// <param name="Studio">the Editing Studio export: short side (0 = the project's), fps (0 = the project's), codec, quality,
    /// loudness (LUFS, null = the project's), frame (reframing for another shape: "", shorts, shorts-fill, square, square-fill)</param>
    public sealed record Profile(string Id, string Icon, string Name, string Hint, IReadOnlyDictionary<string, object> V, StudioExport Studio);

    public sealed record StudioExport(int Short, int Fps, string Codec, string Quality, double? Loudness, string Frame);

    private static Dictionary<string, object> D(params (string K, object V)[] kv) => kv.ToDictionary(x => x.K, x => x.V);

    public static readonly AudioPreset[] AudioPresets =
    {
        new("dialogue", "🎙", "Clear dialogue", "voices up front, noise and rumble gone",
            D(("voiceClarity", true), ("audioDenoise", true), ("rumble", true), ("deEss", true), ("compressor", "light"), ("loudness", "youtube"))),
        new("narration", "📖", "Story narration", "close, warm, even voice (podcast level)",
            D(("voiceClarity", true), ("rumble", true), ("deEss", true), ("compressor", "strong"), ("bass", 2), ("loudness", "podcast"))),
        new("musicbed", "🎵", "Music under voices", "the song stays behind the talking",
            D(("voiceClarity", true), ("musicGain", -6), ("compressor", "light"), ("loudness", "youtube"))),
        new("horror", "👻", "Horror atmosphere", "deep, roomy, a little echo",
            D(("echo", "room"), ("bass", 4), ("treble", -2), ("musicGain", 2), ("compressor", "light"), ("loudness", "youtube"))),
        new("kids", "🧒", "Kids cartoon", "bright and lively",
            D(("voiceClarity", true), ("treble", 3), ("bass", 1), ("compressor", "light"), ("loudness", "youtube"))),
        new("cinematic", "🎬", "Cinematic mix", "fuller music and bass, clear voices",
            D(("voiceClarity", true), ("bass", 3), ("musicGain", 2), ("voiceGain", 1), ("compressor", "light"), ("limiter", true), ("loudness", "youtube"))),
        new("phone", "📱", "Phone speakers", "understandable on small speakers",
            D(("rumble", true), ("bass", -3), ("treble", 2), ("voiceClarity", true), ("compressor", "strong"), ("limiter", true), ("loudness", "podcast"))),
        new("broadcast", "📺", "TV broadcast", "EBU R128 −23 LUFS, safe peaks",
            D(("compressor", "light"), ("limiter", true), ("loudness", "broadcast"))),
        new("rescue", "🛠", "Rescue a noisy recording", "hum, hiss, fan and wind removed",
            D(("audioDenoise", true), ("voiceClarity", true), ("rumble", true), ("deEss", true), ("compressor", "light"), ("loudness", "youtube"))),
        new("asis", "↺", "Leave the sound as it is", "no changes, no loudness change",
            D(("loudness", "off"))),
    };

    /// <summary>the ✨ Improve sound fields a preset may set (the page resets these before applying one)</summary>
    public static readonly string[] SoundFields =
        ["voiceClarity", "audioDenoise", "rumble", "deEss", "compressor", "limiter", "loudness", "voiceGain", "musicGain", "bass", "treble", "echo"];

    public static readonly Profile[] Profiles =
    {
        new("youtube1080", "▶", "YouTube 1080p", "Full HD H.264, YouTube loudness",
            D(("size", "1080p"), ("fps", 0), ("quality", "best"), ("codec", "h264"), ("loudness", "youtube")), new(1080, 0, "h264", "high", -14, "")),
        new("youtube1440", "▶", "YouTube 1440p", "sharper on big screens (never enlarged)",
            D(("size", "1440p"), ("fps", 0), ("quality", "best"), ("codec", "h264"), ("loudness", "youtube")), new(1440, 0, "h264", "high", -14, "")),
        new("youtube4k", "▶", "YouTube 4K", "2160p when the video is that big (never enlarged)",
            D(("size", "4k"), ("fps", 0), ("quality", "best"), ("codec", "h264"), ("loudness", "youtube")), new(2160, 0, "h264", "high", -14, "")),
        new("shorts", "📲", "Shorts / Reels / TikTok", "9:16, whole picture with blurred sides, 30 fps",
            D(("size", "shorts"), ("fps", 30), ("quality", "good"), ("codec", "h264"), ("loudness", "youtube")), new(1080, 30, "h264", "standard", -14, "shorts")),
        new("shortsfill", "📲", "Shorts / Reels – fill", "9:16 filling the screen (sides cut), 30 fps",
            D(("size", "shorts-fill"), ("fps", 30), ("quality", "good"), ("codec", "h264"), ("loudness", "youtube")), new(1080, 30, "h264", "standard", -14, "shorts-fill")),
        new("square", "⬛", "Instagram square", "1:1 whole picture, 30 fps",
            D(("size", "square"), ("fps", 30), ("quality", "good"), ("codec", "h264"), ("loudness", "youtube")), new(1080, 30, "h264", "standard", -14, "square")),
        new("facebook", "👍", "Facebook 1080p", "Full HD, quicker upload",
            D(("size", "1080p"), ("fps", 0), ("quality", "good"), ("codec", "h264"), ("loudness", "youtube")), new(1080, 0, "h264", "standard", -14, "")),
        new("whatsapp", "💬", "WhatsApp / small file", "720p, small, plays on every phone",
            D(("size", "720p"), ("fps", 0), ("quality", "small"), ("codec", "h264"), ("loudness", "podcast")), new(720, 0, "h264", "small", -16, "")),
        new("broadcast", "📺", "TV broadcast (25 fps)", "1080p 25 fps, EBU R128 −23 LUFS",
            D(("size", "1080p"), ("fps", 25), ("quality", "best"), ("codec", "h264"), ("loudness", "broadcast")), new(1080, 25, "h264", "high", -23, "")),
        new("archive", "🗄", "Archive (H.265)", "same size, about half the file size",
            D(("size", "same"), ("fps", 0), ("quality", "best"), ("codec", "h265"), ("loudness", "off")), new(0, 0, "h265", "high", null, "")),
        new("prores", "🎞", "Editing master – ProRes 422 HQ", "MOV for DaVinci Resolve / Premiere, PCM sound",
            D(("size", "same"), ("fps", 0), ("quality", "best"), ("codec", "prores"), ("loudness", "off")), new(0, 0, "prores", "high", null, "")),
        new("dnxhr", "🎞", "Editing master – DNxHR HQ", "MOV for Avid / DaVinci Resolve, PCM sound",
            D(("size", "same"), ("fps", 0), ("quality", "best"), ("codec", "dnxhr"), ("loudness", "off")), new(0, 0, "dnxhr", "high", null, "")),
    };

    /// <summary>🎚 one-click sound for a clip in the 🎞 Editing Studio (the clip's audio settings)</summary>
    public sealed record ClipAudioPreset(string Id, string Name, string Hint, IReadOnlyDictionary<string, object> Audio);

    public static readonly ClipAudioPreset[] ClipAudioPresets =
    {
        new("dialogue", "🎙 Clear dialogue", "noise out, voice forward, even",
            D(("voiceClear", true), ("denoise", 0.35), ("compressor", true), ("compAmount", 0.4))),
        new("narration", "📖 Narration", "close, warm, very even",
            D(("voiceClear", true), ("denoise", 0.25), ("compressor", true), ("compAmount", 0.75), ("eq", new Dictionary<string, object> { ["low"] = 2.0, ["mid"] = 0.0, ["high"] = 1.0 }))),
        new("rescue", "🛠 Noisy recording", "strong noise removal, voice only",
            D(("voiceClear", true), ("denoise", 0.8), ("isolate", true), ("compressor", true), ("compAmount", 0.5))),
        new("phone", "📱 Phone call", "thin telephone voice (an effect)",
            D(("isolate", true), ("eq", new Dictionary<string, object> { ["low"] = -12.0, ["mid"] = 6.0, ["high"] = -8.0 }), ("compressor", true), ("compAmount", 0.8))),
        new("music", "🎵 Music bed", "softer, ducked under the voices",
            D(("gain", -6.0), ("eq", new Dictionary<string, object> { ["low"] = 1.0, ["mid"] = -2.0, ["high"] = 0.0 }), ("fadeIn", 1.0), ("fadeOut", 2.0))),
        new("sfx", "💥 Punchy effect", "louder, tighter",
            D(("gain", 2.0), ("compressor", true), ("compAmount", 0.6), ("limiter", true))),
        new("hall", "🏛 Big hall", "voice in a large room",
            D(("reverb", 0.55), ("eq", new Dictionary<string, object> { ["low"] = -2.0, ["mid"] = 0.0, ["high"] = 1.0 }))),
        new("ghost", "👻 Ghost voice", "echoing, hollow",
            D(("echo", 0.6), ("reverb", 0.4), ("eq", new Dictionary<string, object> { ["low"] = -4.0, ["mid"] = 3.0, ["high"] = -3.0 }))),
        new("reset", "↺ No processing", "the sound as recorded", D()),
    };

    public static object View() => new
    {
        audioPresets = AudioPresets, soundFields = SoundFields, profiles = Profiles, clipAudioPresets = ClipAudioPresets,
    };
}
