using System.Text;
using System.Text.Json;
using AnimatedVideoStudio.Models;
using Microsoft.Extensions.Options;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// 🔑 API keys typed into the website (⚙ Settings in the status bar) instead of appsettings.json.
/// Kept in App_Data/apikeys.json (App_Data is never served to a browser and never packed into a deployment), put into
/// the running StudioOptions at once - no restart. A key left empty here falls back to what appsettings.json says.
/// The page never gets a key back: only "set" and its last 4 letters.
/// </summary>
public sealed class ApiKeyStore
{
    public sealed record KeyInfo(string Id, string Label, string Used, string Help);

    public static readonly KeyInfo[] Keys =
    {
        new("GoogleTtsApiKey", "Google Cloud Text-to-Speech API key", "Voice engine “Google” (WaveNet voices)",
            "Google Cloud console → APIs & Services → enable “Cloud Text-to-Speech API” → Credentials → Create API key."),
        new("AzureSpeechKey", "Microsoft Azure Speech key", "Voice engine “Microsoft Azure”",
            "Azure portal → create a “Speech” resource (free F0 tier) → Keys and Endpoint → KEY 1."),
        new("AzureSpeechRegion", "Microsoft Azure Speech region", "Goes with the Azure key (for example centralindia, eastus)",
            "The “Location / Region” shown next to the Azure key. Not a secret."),
        new("HuggingFaceToken", "Hugging Face token (free)", "Voice engine “🤗 Hugging Face voices (Indic Parler)” – in the “Voice engine” list of Make a video, 📚 Stories and Text video",
            "huggingface.co → sign up free → open huggingface.co/ai4bharat/indic-parler-tts and accept its terms → Settings → Access Tokens → New token (Read). Only used to download the voice model once."),
        new("GoogleAiStudioKey", "Google AI Studio (Gemini) API key", "Optional: “🤖 AI” below, when you choose Google there",
            "aistudio.google.com → Get API key. The studio works without any AI service; saving this key switches the AI on by itself (story text, attached pictures, the assets you create); it is used only while Google is chosen under 🤖 AI below."),
        new("AnthropicApiKey", "Claude (Anthropic) API key", "Optional: “🤖 AI” below, when you choose Claude there",
            "console.anthropic.com → API keys → Create key (starts with sk-ant-). Saving this key switches the AI on by itself (story text, attached pictures, the assets you create). Used only while Claude is chosen under 🤖 AI below; remove it here and the studio works without AI again."),
    };

    private readonly string _file;
    private readonly StudioOptions _o;
    private readonly IOptionsMonitor<StudioOptions> _monitor;   // some services read the settings through this one
    private readonly Dictionary<string, string> _fromSettings = new();   // what appsettings.json gave at start
    private readonly object _lock = new();
    private Dictionary<string, string> _saved = new();

    public ApiKeyStore(IWebHostEnvironment env, IOptions<StudioOptions> o, IOptionsMonitor<StudioOptions> monitor)
    {
        _file = Path.Combine(env.ContentRootPath, "App_Data", "apikeys.json");
        _o = o.Value;
        _monitor = monitor;
        monitor.OnChange(_ => { lock (_lock) Apply(); });   // appsettings.json edited while running: the saved keys stay
        foreach (var k in Keys) _fromSettings[k.Id] = Get(k.Id);
        try
        {
            if (File.Exists(_file))
                _saved = JsonSerializer.Deserialize<Dictionary<string, string>>(File.ReadAllText(_file)) ?? new();
        }
        catch (Exception) { _saved = new(); }   // a broken file: start without saved keys
        Apply();
    }

    private string Get(string id) => (string?)typeof(StudioOptions).GetProperty(id)?.GetValue(_o) ?? "";
    private void Set(string id, string v)
    {
        var prop = typeof(StudioOptions).GetProperty(id);
        prop?.SetValue(_o, v);
        prop?.SetValue(_monitor.CurrentValue, v);
    }

    private void Apply()
    {
        foreach (var k in Keys)
            Set(k.Id, _saved.TryGetValue(k.Id, out var v) && !string.IsNullOrWhiteSpace(v) ? v.Trim() : _fromSettings[k.Id]);
    }

    public object View()
    {
        lock (_lock)
            return Keys.Select(k =>
            {
                var v = Get(k.Id);
                bool secret = k.Id != "AzureSpeechRegion";
                bool here = _saved.TryGetValue(k.Id, out var s) && !string.IsNullOrWhiteSpace(s);
                return new
                {
                    id = k.Id, label = k.Label, used = k.Used, help = k.Help, secret,
                    set = v.Length > 0,
                    shown = v.Length == 0 ? "" : secret ? "••••" + (v.Length > 8 ? v[^4..] : "") : v,
                    from = v.Length == 0 ? "" : here ? "saved on this page" : "appsettings.json",
                };
            }).ToList();
    }

    /// <summary>values: id → new value ("" = forget the one saved here); ids that are missing stay as they are.</summary>
    public string? Save(Dictionary<string, string?> values)
    {
        lock (_lock)
        {
            foreach (var (id, raw) in values)
            {
                if (Keys.All(k => k.Id != id) || raw is null) continue;
                var v = raw.Trim();
                if (v.Length > 400 || v.Any(char.IsControl) || v.Contains(' ')) return "A key has no spaces and is shorter than 400 letters.";
                if (v.Length == 0) _saved.Remove(id);
                else _saved[id] = v;
            }
            try
            {
                Directory.CreateDirectory(Path.GetDirectoryName(_file)!);
                File.WriteAllText(_file, JsonSerializer.Serialize(_saved, new JsonSerializerOptions { WriteIndented = true }));
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
            {
                return "The keys could not be saved: " + ex.Message;
            }
            Apply();
            return null;
        }
    }
}

/// <summary>
/// 📄 One text file per video that says what happened from the script to the finished video:
/// App_Data/logs/generation/&lt;video id&gt;.log – the settings and the script exactly as sent, what the computer
/// understood of every scene (place, time, who, what they do, objects, every line with its speaker and voice; what
/// it chose itself is marked ✨ auto), where the script and the result differ, and every step with its time (voices,
/// lip-sync, drawing, sound, quality check, errors). The file stays when the video is deleted (the newest 300 are
/// kept), so "it did not make what I wrote" can be looked up afterwards.
/// </summary>
public static class GenerationLog
{
    private static string? _dir;
    private static readonly object Lock = new();

    public static void Init(string contentRoot)
    {
        _dir = Path.Combine(contentRoot, "App_Data", "logs", "generation");
        try
        {
            Directory.CreateDirectory(_dir);
            foreach (var old in new DirectoryInfo(_dir).GetFiles("*.log").OrderByDescending(f => f.LastWriteTimeUtc).Skip(300))
                old.Delete();
        }
        catch (Exception) { /* logging must never stop the website */ }
    }

    public static string? PathOf(string id) =>
        _dir is null || id.Length is 0 or > 60 || id.Any(c => !(char.IsLetterOrDigit(c) || c == '-')) ? null : Path.Combine(_dir, id + ".log");

    public static string? Folder => _dir;

    private static void Append(string id, string text)
    {
        var path = PathOf(id);
        if (path is null) return;
        try
        {
            lock (Lock)
            {
                bool isNew = !File.Exists(path);
                using var w = new StreamWriter(path, true, new UTF8Encoding(isNew));   // BOM once: Notepad shows Bengali / Hindi
                w.Write(text);
            }
        }
        catch (Exception) { /* a full disk / locked file must not fail the video */ }
    }

    /// <summary>One step line (every line of the job's own log comes here too).</summary>
    public static void Line(string id, string line) => Append(id, $"{DateTime.Now:yyyy-MM-dd HH:mm:ss}  {line}{Environment.NewLine}");

    public static void Section(string id, string title, string body) =>
        Append(id, $"{Environment.NewLine}===== {title} ====={Environment.NewLine}{body.TrimEnd()}{Environment.NewLine}{Environment.NewLine}");

    /// <summary>The request and what the planner made of it, written when a video starts.</summary>
    public static void Describe(VideoJob job, VideoRequest req, StoryPlan story)
    {
        var sb = new StringBuilder();
        sb.AppendLine($"Video id: {job.Id}");
        sb.AppendLine($"Title: {req.Title}");
        sb.AppendLine($"Cartoon type: {req.Style}   Quality: {req.Quality}   Shape: {req.Aspect}   Frames a second: {req.Fps}");
        sb.AppendLine($"Language: {req.Language}   Voice engine: {req.TtsEngine}   Narrator voice: {req.NarratorVoice}   Character voice setting: {req.Voice}");
        sb.AppendLine($"Whole-video choices: character={req.Character}, place={req.Background}, movement={req.Action}");
        sb.AppendLine($"Finishing touch: {req.Polish}   Moving water: {req.MovingWater}   Sound effects: {req.SoundEffects}   Feeling in voices: {req.VoiceEmotion}   Studio music: {req.Score} ({req.ScoreMood}, {req.ScoreVolume} %)");
        if (req.Looks.Count > 0) sb.AppendLine("Looks changed for this video: " + string.Join(", ", req.Looks.Keys));
        if (req.StandIns.Count > 0) sb.AppendLine("Stand-in bodies: " + string.Join(", ", req.StandIns.Select(kv => kv.Key + "=" + kv.Value)));
        Section(job.Id, "WHAT WAS ASKED (settings)", sb.ToString());
        if (!string.IsNullOrWhiteSpace(req.StorySource)) Section(job.Id, "WHERE THE STORY WAS COLLECTED FROM", req.StorySource);
        if (!string.IsNullOrWhiteSpace(req.Explanation)) Section(job.Id, "EXPLANATION BOX (as sent)", req.Explanation);
        Section(job.Id, "SCRIPT (exactly as sent)", req.Script ?? "");

        sb.Clear();
        foreach (var s in story.Scenes)
        {
            sb.AppendLine($"Scene {s.Index + 1}");
            if (s.Picture.Length > 0) sb.AppendLine($"  🖼 picture asked for: “{s.Picture}”");
            sb.AppendLine($"  place: {s.Background}{(s.AutoBg ? "   (✨ auto: chosen by the computer from the words)" : "   (chosen by you)")}");
            sb.AppendLine($"  time:  {s.Time}{(s.AutoTime ? "   (✨ auto)" : "   (chosen by you)")}");
            foreach (var c in s.Cast)
            {
                var ch = story.Characters[c.Id];
                bool auto = s.AutoCast.Contains(ch.Name);
                sb.AppendLine($"  on screen: {ch.Name} – body {ch.Base}, clothes {ch.Outfit}, does: {c.Action}" +
                              $"{(ch.Builtin ? "" : ch.Id.StartsWith('x') ? "   (not in the library: designed by the computer)" : "   (your character)")}" +
                              $"{(auto ? "   (✨ auto: added because the scene's words name them)" : "")}");
            }
            if (s.Cast.Count == 0) sb.AppendLine("  on screen: nobody (narrator only)");
            foreach (var (id, at) in s.Stand)
                if (story.Characters.TryGetValue(id, out var who))
                    sb.AppendLine($"  🎬 stands (your choice): {who.Name} at {at:0} (-100 = far left, 0 = middle, 100 = far right)");
            foreach (var pr in s.Props)
                sb.AppendLine($"  object: {pr.Name}{(pr.Count > 1 ? " ×" + pr.Count : "")}{(s.AutoProps.Contains(pr.Name) ? "   (✨ auto)" : "")}");
            int n = 0;
            foreach (var l in s.Lines)
                sb.AppendLine($"  line {++n}: {l.SpeakerName}{(l.SpeakerId is null ? " (voice only, nobody's lips move)" : "")} | movement: {(l.Action.Length > 0 ? l.Action : "-")} | feeling: {(l.Tone.Length > 0 ? l.Tone : "-")} | voice: {l.Voice} | “{l.Text}”{(l.Images.Count > 0 ? $" | 📎 {l.Images.Count} attached picture(s) shown during this line (camera: {l.ImageCamera}): {string.Join(", ", l.Images)}" : "")}" +
                    (l.Shot.Length > 0 ? $" | 🎬 camera (your choice): {Storyboard.Describe(l.Shot)}{(l.ShotTarget is not null && story.Characters.TryGetValue(l.ShotTarget, out var on) ? " on " + on.Name : "")}" : "") +
                    (l.PauseAfter > 0 ? $" | 🎬 pause after: {l.PauseAfter:0.##} s" : "") +
                    (l.Say.Length > 0 ? $" | 🔊 the voice reads (your spelling): “{l.Say}”" : "") +
                    (Math.Abs(l.LipShift) >= 0.005 ? $" | 👄 mouth {Math.Abs(l.LipShift):0.00} s {(l.LipShift < 0 ? "earlier" : "later")} (your choice)" : "") +
                    (l.Acts.Count > 0 ? " | 🎬 meanwhile: " + string.Join(", ", l.Acts.Select(a => (story.Characters.TryGetValue(a.Id, out var w) ? w.Name : a.Id) + " " + a.Action)) : ""));
            sb.AppendLine();
        }
        Section(job.Id, "WHAT THE COMPUTER UNDERSTOOD (this is what gets drawn)", sb.ToString());

        // where the script and the plan differ - the usual reasons a video is "not what I wrote"
        sb.Clear();
        foreach (var note in story.Notes) sb.AppendLine("• " + note);
        var paragraphs = (req.Script ?? "").Replace("\r\n", "\n").Split("\n\n", StringSplitOptions.RemoveEmptyEntries)
            .Count(p => p.Trim().Length > 0);
        if (paragraphs != story.Scenes.Count)
            sb.AppendLine($"• The script has {paragraphs} paragraph(s) but {story.Scenes.Count} scene(s) were made (a paragraph with only [tags] joins the next one; a paragraph without spoken text is dropped).");
        foreach (var s in story.Scenes)
        {
            foreach (var l in s.Lines.Where(l => l.SpeakerId is null && !l.SpeakerName.Equals("Narrator", StringComparison.OrdinalIgnoreCase)))
                sb.AppendLine($"• Scene {s.Index + 1}: “{l.SpeakerName}” speaks but is not on screen (too many characters in the scene, or the name was not understood) – the line is a voice only.");
            if (s.Lines.Count(l => l.SpeakerId is not null) > 0 && s.Cast.Count == 0)
                sb.AppendLine($"• Scene {s.Index + 1}: there are character lines but nobody is on screen.");
            if (s.AutoCast.Count > 0)
                sb.AppendLine($"• Scene {s.Index + 1}: the computer added {string.Join(", ", s.AutoCast)} (named in the scene's words). Switch ✨ Auto off on that scene card to keep them out.");
            if (s.AutoProps.Count > 0)
                sb.AppendLine($"• Scene {s.Index + 1}: the computer added the object(s) {string.Join(", ", s.AutoProps)}.");
        }
        Section(job.Id, "DIFFERENCES BETWEEN THE SCRIPT AND WHAT WILL BE DRAWN", sb.Length > 0 ? sb.ToString() : "None found by the rules.");
        Append(job.Id, $"===== STEPS (time, what happened) ====={Environment.NewLine}");
    }
}

public static class StudioSettingsEndpoints
{
    private static bool Local(HttpContext http)
    {
        var ip = http.Connection.RemoteIpAddress;
        return ip is null || System.Net.IPAddress.IsLoopback(ip) || ip.Equals(http.Connection.LocalIpAddress);
    }

    public static void MapStudioSettings(this WebApplication app)
    {
        // 🔑 API keys: only from this PC (a phone on the Wi-Fi may not read or change them)
        app.MapGet("/api/settings/keys", (HttpContext http, ApiKeyStore keys) =>
            Local(http) ? Results.Ok(keys.View()) : Results.StatusCode(403));

        app.MapPost("/api/settings/keys", (Dictionary<string, string?> body, HttpContext http, ApiKeyStore keys, HealthService health) =>
        {
            if (!Local(http)) return Results.StatusCode(403);
            bool hadGoogle = PictureAi.HasGoogleKey, hadClaude = PictureAi.HasClaudeKey;
            var error = keys.Save(body ?? new());
            if (error is not null) return Results.BadRequest(new { error });
            // an AI key that was not there before: the AI is used from now on (PictureAi.KeyAdded), no other switch needed
            if (!hadClaude && PictureAi.HasClaudeKey) PictureAi.KeyAdded("claude");
            if (!hadGoogle && PictureAi.HasGoogleKey) PictureAi.KeyAdded("google");
            health.Invalidate();
            return Results.Ok(keys.View());
        });

        // 🌐 unknown story words looked up on the internet (Services/WordLookup.cs): the switch and what was found
        app.MapGet("/api/settings/lookup", () => Results.Ok(new
        {
            on = WordLookup.Enabled,
            words = WordLookup.All().Select(f => new { word = f.Word, description = f.Description, role = f.Role, place = f.Place, source = f.Source }),
        }));
        app.MapPost("/api/settings/lookup", (Dictionary<string, bool> body, HttpContext http) =>
        {
            if (!Local(http)) return Results.StatusCode(403);
            if (body is not null && body.TryGetValue("on", out var on)) WordLookup.SetEnabled(on);
            return Results.Ok(new { on = WordLookup.Enabled });
        });

        // 🌐 reference pictures searched on the internet for every sentence (Services/ReferenceFinder.cs): the switch
        // mode: "draw" = the studio's own 2D drawing, in time with the words (the usual way) · "photo" = a reference
        // picture from the internet redrawn behind the characters · "off" = each scene one unchanged drawing
        // followSample: a type that carries your own sample video is drawn by the 2D engine in that sample's look
        app.MapGet("/api/settings/references", () => Results.Ok(new { mode = ReferenceFinder.Mode, kept = ReferenceFinder.Kept(), followSample = StyleSampleStore.FollowSample }));
        app.MapPost("/api/settings/references", (Dictionary<string, string> body, HttpContext http) =>
        {
            if (!Local(http)) return Results.StatusCode(403);
            if (body is not null && body.TryGetValue("mode", out var mode)) ReferenceFinder.SetMode(mode);
            if (body is not null && body.TryGetValue("followSample", out var fs)) StyleSampleStore.FollowSample = fs != "false";
            return Results.Ok(new { mode = ReferenceFinder.Mode, kept = ReferenceFinder.Kept(), followSample = StyleSampleStore.FollowSample });
        });

        // 🤖 optional AI for attached pictures (Services/PictureAi.cs): the switch, the model name, whether a key is there
        static object AiState() => new
        {
            nonAi = PictureAi.NonAi, provider = PictureAi.Provider, pictures = PictureAi.PicturesOn, story = PictureAi.StoryOn, assets = PictureAi.AssetsOn,
            googleModel = PictureAi.GoogleModel, claudeModel = PictureAi.ClaudeModel,
            hasGoogleKey = PictureAi.HasGoogleKey, hasClaudeKey = PictureAi.HasClaudeKey,
            ready = PictureAi.Ready, active = PictureAi.Enabled, storyActive = PictureAi.StoryEnabled, assetsActive = PictureAi.AssetsEnabled, lastError = PictureAi.LastError,
        };
        app.MapGet("/api/settings/ai", () => Results.Ok(AiState()));
        app.MapPost("/api/settings/ai", (System.Text.Json.JsonElement body, HttpContext http) =>
        {
            if (!Local(http)) return Results.StatusCode(403);
            bool? B(string n) => body.TryGetProperty(n, out var o) && o.ValueKind is System.Text.Json.JsonValueKind.True or System.Text.Json.JsonValueKind.False ? o.GetBoolean() : null;
            string? S(string n) => body.TryGetProperty(n, out var m) && m.ValueKind == System.Text.Json.JsonValueKind.String ? m.GetString() : null;
            PictureAi.Set(S("provider"), B("pictures"), B("story"), S("googleModel"), S("claudeModel"), B("assets"), B("nonAi"));
            return Results.Ok(AiState());
        });

        // 🧹 Clean up: what the studio keeps on the disk, how much it is, and deleting it by kind (this PC only)
        app.MapGet("/api/cleanup", (IWebHostEnvironment env, JobStore jobs, StudioPaths paths, CharacterStore chars) =>
            Results.Ok(new { items = Cleanup.Kinds(env.ContentRootPath, jobs, paths), removedBuiltins = chars.HiddenBuiltins() }));
        app.MapPost("/api/cleanup", (CleanupRequest body, HttpContext http, IWebHostEnvironment env, JobStore jobs, StudioPaths paths,
            AssetLibrary lib, CharacterStore chars) =>
        {
            if (!Local(http)) return Results.StatusCode(403);
            var done = new List<string>();
            foreach (var what in (body.What ?? new()).Distinct())
                if (Cleanup.Run(what, env.ContentRootPath, jobs, paths, lib, chars) is { } said) done.Add(said);
            return Results.Ok(new { done, items = Cleanup.Kinds(env.ContentRootPath, jobs, paths), removedBuiltins = chars.HiddenBuiltins() });
        });

        // 📄 the generation log of one video (stays after the video is deleted)
        app.MapGet("/api/genlog/{id}", (string id) =>
        {
            var path = GenerationLog.PathOf(id);
            return path is not null && File.Exists(path)
                ? Results.File(path, "text/plain; charset=utf-8", id + ".log")
                : Results.NotFound(new { error = "There is no log file for this video (it was made before log files were kept)." });
        });

        app.MapGet("/api/genlog", () =>
        {
            var dir = GenerationLog.Folder;
            if (dir is null || !Directory.Exists(dir)) return Results.Ok(new { folder = dir, logs = Array.Empty<object>() });
            return Results.Ok(new
            {
                folder = dir,
                logs = new DirectoryInfo(dir).GetFiles("*.log").OrderByDescending(f => f.LastWriteTimeUtc).Take(100)
                    .Select(f => new { id = Path.GetFileNameWithoutExtension(f.Name), kb = f.Length / 1024, changed = f.LastWriteTime }),
            });
        });
    }
}
