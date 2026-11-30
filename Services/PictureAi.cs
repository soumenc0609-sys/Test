using System.Collections.Concurrent;
using System.Net.Http.Headers;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using Anthropic;
using Anthropic.Models.Messages;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// 🤖 OPTIONAL AI. The studio's standard is NO AI: its own word lists and picture arithmetic. An AI model is used only
/// while ALL of this is true (⚙ Settings → "🤖 AI"):
///   1. a provider is chosen there - Google AI Studio (Gemini) or Claude (Anthropic),
///   2. that provider's API key is saved there,
///   3. the job is ticked: "read my attached pictures", "read my story text", "design the assets I create".
/// Saving an AI key for the first time does 1 and 3 by itself (KeyAdded) - a key in ⚙ Settings means "use the AI".
/// Take the key away (or choose "No AI") and everything works by the studio's own rules again, at once.
///
/// What the AI does: it only READS and answers with words from the studio's own lists - which people, animals and
/// things, where, doing what, which place, what time of day. The studio then draws and animates the scene itself with
/// its own characters and scenery (so every part of the video is still the studio's own drawing).
///   pictures: one attached picture → what is in it (kept as App_Data/linepics/&lt;id&gt;.ai.json; each picture is sent once)
///   story:    the lines of the script, scene by scene → what each scene must show (kept as App_Data/cache/ai-story/&lt;hash&gt;.json)
///   assets:   the words typed into 🎨 Create an asset → a character put together from the studio's own parts, or an
///             object as a list of flat shapes that the studio's own code paints (Renderer2D/ai_shapes.py) - never a picture
/// What is sent: the picture, or the story text (the lines and picture boxes) - never the user's name, the title,
/// the keys or anything else.
/// </summary>
public static class PictureAi
{
    public sealed record Person(string Label, string Base, string Action, string Pos, string Look);
    public sealed record Reading(string Time, string? Place, IReadOnlyList<(string Name, string Pos)> Props,
        IReadOnlyList<Person> People, string Summary);

    public const string DefaultGoogleModel = "gemini-3.8-flash";
    public const string DefaultClaudeModel = "claude-opus-5-5";
    private static string? _file, _root;
    private static string _provider = "off";            // off | google | claude
    private static bool _pictures, _story, _assets = true;
    // 🚫 NON-AI PRODUCTION MODE (on unless switched off in ⚙ Settings): no AI model is asked anything - not for the story,
    // not for pictures, not for characters or assets. It is enforced HERE, at the one gate every AI call of the studio
    // goes through (Ready, and once more in Ask), not by hiding buttons: with the mode on, a saved key changes nothing.
    private static bool _nonAi = true;
    public static bool NonAi => _nonAi;
    private static string _googleModel = DefaultGoogleModel, _claudeModel = DefaultClaudeModel;
    private static Func<string>? _googleKey, _claudeKey;
    private static readonly ConcurrentDictionary<string, Reading?> Cache = new();
    private static readonly ConcurrentDictionary<string, Dictionary<int, Reading>?> Stories = new();
    private static readonly HttpClient Http = new() { Timeout = TimeSpan.FromSeconds(240) };
    public static string? LastError { get; private set; }

    public static void Init(string contentRoot, Func<string> googleKey, Func<string> claudeKey)
    {
        _googleKey = googleKey;
        _claudeKey = claudeKey;
        _root = contentRoot;
        _file = Path.Combine(contentRoot, "App_Data", "ai.json");
        _nonAi = true;                                     // (until the saved settings say otherwise: no AI)
        try
        {
            if (!File.Exists(_file)) return;
            using var doc = JsonDocument.Parse(File.ReadAllText(_file));
            var r = doc.RootElement;
            bool B(string n) => r.TryGetProperty(n, out var v) && v.ValueKind == JsonValueKind.True;
            string? S(string n) => r.TryGetProperty(n, out var v) && v.ValueKind == JsonValueKind.String ? v.GetString() : null;
            _pictures = B("pictures");
            _story = B("story");
            _assets = !r.TryGetProperty("assets", out var av) || av.ValueKind != JsonValueKind.False;   // (a file from before this tick existed: on)
            _nonAi = !r.TryGetProperty("nonAi", out var na) || na.ValueKind != JsonValueKind.False;      // (not said: no AI)
            // (the first version of this file had only "pictures" + "model": that was Google)
            _provider = S("provider") is "google" or "claude" ? S("provider")! : _pictures && S("provider") is null ? "google" : "off";
            _googleModel = Clean(S("googleModel") ?? S("model"), DefaultGoogleModel);
            _claudeModel = Clean(S("claudeModel"), DefaultClaudeModel);
        }
        catch (Exception) { /* no AI */ }
    }

    private static string Clean(string? model, string fallback) =>
        model is not null && System.Text.RegularExpressions.Regex.IsMatch(model.Trim(), @"^[A-Za-z0-9.\-_]{3,60}$") ? model.Trim() : fallback;

    public static string Provider => _provider;
    public static bool PicturesOn => _pictures;
    public static bool StoryOn => _story;
    public static bool AssetsOn => _assets;
    public static string GoogleModel => _googleModel;
    public static string ClaudeModel => _claudeModel;
    public static string Model => _provider == "claude" ? _claudeModel : _googleModel;
    public static bool HasGoogleKey => !string.IsNullOrWhiteSpace(_googleKey?.Invoke());
    public static bool HasClaudeKey => !string.IsNullOrWhiteSpace(_claudeKey?.Invoke());
    /// <summary>A provider is chosen and its key is saved.</summary>
    public static bool Ready => !_nonAi && (_provider == "google" ? HasGoogleKey : _provider == "claude" && HasClaudeKey);
    /// <summary>AI reads attached pictures (provider + key + the tick).</summary>
    public static bool Enabled => Ready && _pictures;
    /// <summary>AI reads the story text (provider + key + the tick).</summary>
    public static bool StoryEnabled => Ready && _story;
    /// <summary>AI designs what 🎨 Create an asset makes from words (provider + key + the tick).</summary>
    public static bool AssetsEnabled => Ready && _assets;

    public static void Set(string? provider, bool? pictures, bool? story, string? googleModel, string? claudeModel, bool? assets = null, bool? nonAi = null)
    {
        if (nonAi is not null) _nonAi = nonAi.Value;
        if (provider is "off" or "google" or "claude") _provider = provider;
        if (pictures is not null) _pictures = pictures.Value;
        if (story is not null) _story = story.Value;
        if (assets is not null) _assets = assets.Value;
        if (googleModel is not null) _googleModel = Clean(googleModel, DefaultGoogleModel);
        if (claudeModel is not null) _claudeModel = Clean(claudeModel, DefaultClaudeModel);
        Cache.Clear();
        Stories.Clear();
        try
        {
            if (_file is not null)
                File.WriteAllText(_file, JsonSerializer.Serialize(new { nonAi = _nonAi, provider = _provider, pictures = _pictures, story = _story, assets = _assets, googleModel = _googleModel, claudeModel = _claudeModel }));
        }
        catch (IOException) { /* kept for this run */ }
    }

    /// <summary>
    /// 🔑 An AI key was just saved in ⚙ Settings (it was not there before): the AI is used from now on, for everything
    /// it can do - nothing else to switch on. A provider that is already working keeps its place; the switches stay
    /// in ⚙ Settings to turn any of it off again. Without a key nothing here runs: the studio's own code does it all.
    /// </summary>
    public static void KeyAdded(string provider)
    {
        if (provider is not ("google" or "claude")) return;
        if (Ready && _provider != provider) return;      // the other AI is chosen and has its key: it stays
        Set(provider, true, true, null, null, true);
    }

    // ------------------------------------------------------------------ 3. a new asset from words (🎨 Create an asset)
    /// <summary>What the AI designed for "🎨 Create an asset": a character built from the studio's own parts, or an
    /// object as one or two lists of shapes (JSON for Renderer2D/ai_shapes.py - the studio's code draws them).</summary>
    public sealed record AssetDesign(string Kind, string Name, string Summary, IReadOnlyList<string> Tags, string? Thing, string? Motion,
        IReadOnlyList<(string Label, string DrawingJson)> Drawings, AnimatedVideoStudio.Models.CharacterProfile? Character);

    private static string AssetQuestion(string text, string does)
    {
        string List(IEnumerable<AnimatedVideoStudio.Models.Opt> o) => string.Join(", ", o.Select(x => x.Id));
        return
            "You are the designer of a 2D cartoon studio that makes Indian village stories set around 1960 (no modern things unless asked for). " +
            "The user wants a new asset for the studio's library and describes it below (English, Hindi or Bengali, sometimes in English letters). " +
            "First decide what it is:\n" +
            "• \"character\" - a person or an animal that takes part in a story (it speaks, walks, moves its lips). The studio builds characters " +
            "from its own parts, so you only choose the parts from the lists below.\n" +
            "• \"object\" - a thing: a tool, a vehicle, a plant, a building, furniture, food, anything that is not a living character. You design " +
            "its drawing as flat shapes; the studio's own code paints them and adds the ink outline round every part itself.\n\n" +
            "Answer with JSON only, in exactly this shape:\n" +
            "{\"kind\":\"object|character\",\"name\":\"<1-3 English words>\",\"summary\":\"<one sentence, max 30 words: what you designed>\"," +
            "\"tags\":[\"<up to 12 words a story would use for it: English, Hindi in Devanagari, Bengali, and the same in English letters>\"]," +
            "\"thing\":\"<an id from the things list if it is one of them, else empty>\",\"motion\":\"<one motion id>\"," +
            "\"drawings\":[{\"label\":\"<3-6 words: what is special about this design>\",\"shapes\":[ ... ]}]," +
            "\"character\":{\"base\":\"<id>\",\"outfit\":\"<id>\",\"hair\":\"<id>\",\"extras\":[\"<id>\"],\"skin\":\"#rrggbb\",\"top\":\"#rrggbb\"," +
            "\"bottom\":\"#rrggbb\",\"accent\":\"#rrggbb\",\"hairColor\":\"#rrggbb\",\"voice\":\"female|male|girl|boy|oldwoman|oldman\"," +
            "\"mood\":\"|happy|sad|angry|serious|scared\",\"size\":<0.6 to 1.5, 1 = usual height>}}\n\n" +
            "FOR AN OBJECT: \"character\" is null and \"drawings\" holds 2 different designs of the same thing (another shape, view or colour idea). " +
            "Rules for the shapes of one design:\n" +
            "- The sheet is 1000 x 1000; x goes right, y goes DOWN. The thing fills most of the sheet, is centred on x = 500 and stands on y = 950. " +
            "Side view or three-quarter view, as in a flat 2D cartoon.\n" +
            "- Shapes are painted in the order given: what lies behind first, details last. Use 25 to 70 shapes: the big parts first, then " +
            "the details the description names (planks, wheels, handles, windows, cloth folds, patterns, leaves …).\n" +
            "- A shape is one of:\n" +
            "  {\"t\":\"poly\",\"pts\":[[x,y],[x,y],...],\"fill\":\"#rrggbb\",\"smooth\":true|false}   a filled outline; smooth = a rounded curve through the points\n" +
            "  {\"t\":\"ellipse\",\"c\":[x,y],\"r\":[rx,ry],\"rot\":<degrees>,\"fill\":\"#rrggbb\"}\n" +
            "  {\"t\":\"line\",\"pts\":[[x,y],...],\"w\":<width 2-40>,\"color\":\"#rrggbb\",\"smooth\":true|false}   a rope, a stick, a crack, a pattern line\n" +
            "  Optional on a filled shape: \"line\":false (no ink outline - for a shadow patch or a highlight lying on another part), " +
            "\"a\":<0.1-1> (see-through, for glass, smoke, glow).\n" +
            "- Flat cartoon colours, the warm earthy colours of an Indian village. Give form with a darker patch of the same colour on the shadow " +
            "side and a lighter patch where the light falls (both with \"line\":false). Whole numbers only.\n" +
            "- No letters or writing, no background, no ground, no shadow on the ground, no people unless they are part of the thing.\n\n" +
            "- The look is a professional, realistic 2D cartoon: true-to-life proportions and natural colours, clear clean shapes, the real details of " +
            "the thing (how it is built, what it is made of, wear and age) - never a childish toy, a caricature or an emoji.\n\n" +
            "FOR A CHARACTER: \"drawings\" is [] and \"character\" is filled in; a realistic person of that time and place (natural skin and hair " +
            "colours, the everyday clothes such a person really wore), not a caricature; choose clothes, hair, colours and what they carry so that it " +
            "matches the description as closely as the lists allow, and say in \"summary\" what could not be matched.\n" +
            "base: " + List(Catalog.PeopleBases) + ", " + List(Catalog.AnimalBases) + ", " + List(Catalog.BirdBases) + ". " +
            "outfit: " + List(Catalog.Outfits) + ". hair: " + List(Catalog.Hairs) + ". extras: " + List(Catalog.Extras) + ".\n\n" +
            "things list (for \"thing\"): " + List(Catalog.Props) + ".\n" +
            "motion ids (what the object does by itself): " + string.Join(", ", AssetMaker.Motions.Select(m => m.Id + " = " + m.Label)) + ".\n\n" +
            "THE DESCRIPTION:\n" + text + (does.Length > 0 ? "\n\nWHAT IT SHOULD DO:\n" + does : "");
    }

    /// <summary>The AI's design for the described asset, or null (AI off, no key, no internet, an answer that cannot be
    /// used - LastError says which). Sent to the AI: only the description the user typed.</summary>
    public static async Task<AssetDesign?> DesignAssetAsync(string text, string does)
    {
        if (!AssetsEnabled || string.IsNullOrWhiteSpace(text)) return null;
        if (text.Length + does.Length > 20000) { LastError = "The description is too long to send to the AI – the studio's own drawing is used."; return null; }
        try
        {
            var json = await Ask(AssetQuestion(text, does), null, hard: true, temperature: 0.7);
            if (json is null) return null;
            using var doc = JsonDocument.Parse(json);
            var design = ParseAsset(doc.RootElement);
            if (design is null) LastError = "The AI's design could not be used (no drawing and no character in its answer).";
            return design;
        }
        catch (Exception ex) when (ex is not OperationCanceledException)
        {
            LastError = ex is TaskCanceledException ? "The AI took too long to answer." : ex.Message;
            return null;
        }
    }

    /// <summary>Reads the AI's answer; everything is checked against the studio's own lists (public for the tests).</summary>
    public static AssetDesign? ParseAsset(JsonElement r)
    {
        if (r.ValueKind != JsonValueKind.Object) return null;
        string S(JsonElement e, string name) => e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.String ? (v.GetString() ?? "").Trim() : "";
        var name = System.Text.RegularExpressions.Regex.Replace(S(r, "name"), @"[^\p{L}\p{M}\p{Nd} '-]", "").Trim();
        if (name.Length > 40) name = name[..40];
        var summary = S(r, "summary");
        if (summary.Length > 300) summary = summary[..300];
        var tags = new List<string>();
        if (r.TryGetProperty("tags", out var tg) && tg.ValueKind == JsonValueKind.Array)
            foreach (var t in tg.EnumerateArray())
                if (t.ValueKind == JsonValueKind.String && t.GetString() is { } w && w.Trim().Length is >= 2 and <= 30
                    && !w.Any(c => char.IsControl(c) || c is ',' or ';' or '[' or ']') && tags.Count < 12)
                    tags.Add(w.Trim());
        var thing = S(r, "thing").ToLowerInvariant();
        var motion = S(r, "motion").ToLowerInvariant();

        // a character: every part must be one the studio has (CharacterStore.Sanitize drops the rest)
        if (S(r, "kind").Equals("character", StringComparison.OrdinalIgnoreCase)
            && r.TryGetProperty("character", out var ch) && ch.ValueKind == JsonValueKind.Object)
        {
            var b = S(ch, "base").ToLowerInvariant();
            if (!Catalog.IsBase(b)) return null;
            var c = new AnimatedVideoStudio.Models.CharacterProfile
            {
                Name = name.Length >= 2 ? name : "Character", Base = b, Outfit = S(ch, "outfit").ToLowerInvariant(), Hair = S(ch, "hair").ToLowerInvariant(),
                Skin = S(ch, "skin"), Top = S(ch, "top"), Bottom = S(ch, "bottom"), Accent = S(ch, "accent"), HairColor = S(ch, "hairColor"),
                Voice = S(ch, "voice").ToLowerInvariant(), Mood = S(ch, "mood").ToLowerInvariant(),
                Size = ch.TryGetProperty("size", out var sz) && sz.ValueKind == JsonValueKind.Number && sz.TryGetDouble(out var d) ? d : 1.0,
            };
            if (ch.TryGetProperty("extras", out var ex) && ex.ValueKind == JsonValueKind.Array)
                c.Extras = ex.EnumerateArray().Where(e => e.ValueKind == JsonValueKind.String).Select(e => (e.GetString() ?? "").ToLowerInvariant()).ToList();
            if (Catalog.IsAnimal(b)) { c.Outfit = ""; c.Hair = ""; }
            return new AssetDesign("character", name, summary, tags, null, null, Array.Empty<(string, string)>(), CharacterStore.Sanitize(c));
        }

        var drawings = new List<(string, string)>();
        if (r.TryGetProperty("drawings", out var dr) && dr.ValueKind == JsonValueKind.Array)
            foreach (var e in dr.EnumerateArray())
            {
                if (e.ValueKind != JsonValueKind.Object || !e.TryGetProperty("shapes", out var sh) || sh.ValueKind != JsonValueKind.Array || sh.GetArrayLength() < 2) continue;
                var raw = "{\"shapes\":" + sh.GetRawText() + "}";
                if (raw.Length > 300_000) continue;
                var label = System.Text.RegularExpressions.Regex.Replace(S(e, "label"), @"[\p{C}]", "");
                drawings.Add((label.Length > 60 ? label[..60] : label, raw));
                if (drawings.Count >= 3) break;
            }
        if (drawings.Count == 0) return null;
        return new AssetDesign("object", name, summary, tags, Catalog.Has(Catalog.Props, thing) ? thing : null,
            AssetMaker.IsMotion(motion) ? motion : null, drawings, null);
    }

    // ------------------------------------------------------------------ asking the chosen provider
    private static string Lists()
    {
        string List(IEnumerable<AnimatedVideoStudio.Models.Opt> o) => string.Join(", ", o.Select(x => x.Id));
        return "place must be one of: " + List(Catalog.Backgrounds) + ". " +
               "base must be one of: " + List(Catalog.PeopleBases) + ", " + List(Catalog.AnimalBases) + ", ghost. " +
               "action must be one of: " + List(Catalog.Actions) + ". " +
               "props name must be one of: " + List(Catalog.Props) + " - choose the nearest one for each thing; leave out what has no near match but mention it in the summary.";
    }

    private const string Shape =
        "{\"time\":\"day|evening|night\",\"place\":\"<one id>\",\"summary\":\"<one sentence, max 40 words>\"," +
        "\"people\":[{\"label\":\"<1-2 English words, e.g. Old man, Bearer, Woman>\",\"base\":\"<one id>\",\"action\":\"<one id>\"," +
        "\"pos\":\"left|center|right\",\"look\":\"<clothes colours, hair, beard, what they hold - max 15 words>\"}]," +
        "\"props\":[{\"name\":\"<one id>\",\"pos\":\"left|center|right|auto\"}]}";

    private static string PictureQuestion() =>
        "Look at this picture carefully and list EVERYTHING in it for a 2D cartoon studio that will redraw the scene itself. " +
        "Answer with JSON only, in exactly this shape:\n" + Shape + "\n" +
        "Rules: people = every person AND every animal you can see, most important first, at most 6. " + Lists() +
        " Do not invent anything that is not in the picture.";

    private static string StoryQuestion(string scenes) =>
        "You are the scene planner of a 2D cartoon studio for Indian village stories set around 1960 (Hindi, Bengali or English, " +
        "sometimes typed in English letters). Below are the scenes of a story: the spoken lines and, where given, the author's own " +
        "description of the picture. For EACH scene work out what must be on screen so that the picture matches the words exactly: " +
        "the place, the time of day, every person and animal the words put into the scene (not somebody who is only talked about), " +
        "what each of them does, and every thing the words name. Do not miss anything the words name; do not invent what they do not say.\n" +
        "Answer with JSON only: {\"scenes\":[{\"n\":<scene number>, ...the fields below... }]} where each scene has exactly this shape:\n" + Shape + "\n" +
        "Rules: people = at most 6 per scene; for a named person use the name as it is written in the story as \"label\". " + Lists() +
        "\n\nTHE SCENES:\n" + scenes;

    /// <summary>🔍 One question about one picture, answered as JSON text - for the AI look-over of a video's scenes
    /// (Services/AiReview.cs). Null with <see cref="LastError"/> set when there is no usable answer.</summary>
    public static Task<string?> AskAboutPicture(string question, string picture) => Ask(question, picture, false);

    /// <summary>The name of the AI that is asked, for the log.</summary>
    public static string ProviderName => _provider == "claude" ? "Claude" : "Google AI Studio";

    /// <summary>The model's answer (JSON text), or null with LastError set.</summary>
    private static async Task<string?> Ask(string question, string? picture, bool hard, double temperature = 0.1)
    {
        // 🚫 the second lock: whatever called this, nothing leaves the PC in non-AI production mode
        if (_nonAi) { LastError = "Non-AI production mode is on (⚙ Settings): no AI was asked."; return null; }
        var answer = _provider == "claude" ? await AskClaude(question, picture, hard) : await AskGoogle(question, picture, temperature);
        if (string.IsNullOrWhiteSpace(answer)) { LastError ??= "The AI gave an empty answer."; return null; }
        answer = answer.Trim();
        // (a model that wraps its JSON in ```json … ```, or adds a sentence before it)
        int a = answer.IndexOf('{'), b = answer.LastIndexOf('}');
        if (a < 0 || b <= a) { LastError = "The AI did not answer with JSON."; return null; }
        LastError = null;
        return answer[a..(b + 1)];
    }

    // (Google's address; AVS_GOOGLE_AI_URL exists only so a test can put a stand-in server on this PC in its place -
    // nothing but an address on this PC itself is accepted, so a key can never be sent to another machine by it)
    private static readonly string GoogleBase =
        Environment.GetEnvironmentVariable("AVS_GOOGLE_AI_URL") is { } u && Uri.TryCreate(u, UriKind.Absolute, out var uri) && uri.IsLoopback
            ? u.TrimEnd('/') : "https://generativelanguage.googleapis.com";

    private static async Task<string?> AskGoogle(string question, string? picture, double temperature)
    {
        var parts = new List<object>();
        if (picture is not null)
            parts.Add(new { inline_data = new { mime_type = picture.EndsWith(".png", StringComparison.OrdinalIgnoreCase) ? "image/png" : "image/jpeg", data = Convert.ToBase64String(await File.ReadAllBytesAsync(picture)) } });
        parts.Add(new { text = question });
        var body = JsonSerializer.Serialize(new { contents = new[] { new { parts } }, generationConfig = new { responseMimeType = "application/json", temperature } });
        // Google is busy now and then ("503 high demand", "429 slow down"), and takes older models away ("404 no longer
        // available"): a busy model is asked again after a short wait, a model that is gone or stays busy hands over to
        // the next one of the same family. (Seen 2026-11-19: 404 for gemini-2.5-flash on a new key, 503 on the others.)
        string? last = null;
        foreach (var model in new[] { _googleModel }.Concat(GoogleFallbacks).Distinct())
        {
            for (int attempt = 0; attempt < 3; attempt++)
            {
                if (attempt > 0) await Task.Delay(TimeSpan.FromSeconds(attempt == 1 ? 3 : 9));
                using var req = new HttpRequestMessage(HttpMethod.Post, $"{GoogleBase}/v1beta/models/{Uri.EscapeDataString(model)}:generateContent");
                req.Headers.Add("x-goog-api-key", _googleKey!.Invoke().Trim());
                req.Headers.UserAgent.Add(new ProductInfoHeaderValue("cartoon-studio", "1.0"));
                req.Content = new StringContent(body, Encoding.UTF8, "application/json");
                using var res = await Http.SendAsync(req);
                var text = await res.Content.ReadAsStringAsync();
                if (res.IsSuccessStatusCode)
                {
                    using var doc = JsonDocument.Parse(text);
                    // (the model the key can really use is remembered, so the next question goes there first)
                    if (model != _googleModel && !doc.RootElement.TryGetProperty("error", out _)) Set(null, null, null, model, null);
                    // (the answer is the text part - newer models may put a "thinking" part beside it)
                    foreach (var part in doc.RootElement.GetProperty("candidates")[0].GetProperty("content").GetProperty("parts").EnumerateArray())
                        if (part.TryGetProperty("text", out var t) && !(part.TryGetProperty("thought", out var th) && th.ValueKind == JsonValueKind.True)
                            && !string.IsNullOrWhiteSpace(t.GetString()))
                            return t.GetString();
                    last = "Google AI Studio gave an empty answer.";
                    break;
                }
                string? why = null;
                try { using var e = JsonDocument.Parse(text); why = e.RootElement.GetProperty("error").GetProperty("message").GetString(); }
                catch (Exception) { /* not JSON */ }
                int code = (int)res.StatusCode;
                last = $"Google AI Studio answered {code}: {why ?? "no details"}";
                if (code is 401 or 403) { LastError = last; return null; }     // the key itself is refused: no other model helps
                if (code is not (429 or 500 or 502 or 503 or 504)) break;      // (404 / 400: this model cannot do it - the next one)
            }
        }
        LastError = last ?? "Google AI Studio gave no answer.";
        return null;
    }

    /// <summary>Asked in this order when the chosen Google model is gone or stays busy.</summary>
    private static readonly string[] GoogleFallbacks =
        { "gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.5-flash", "gemini-3-flash-preview", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-2.5-flash" };

    /// <summary>Claude through the official Anthropic SDK (Messages API). The picture goes in as an image block
    /// before the question. A request the model declines (stop reason "refusal") counts as "no answer".</summary>
    private static async Task<string?> AskClaude(string question, string? picture, bool hard)
    {
        try
        {
            var client = new AnthropicClient { ApiKey = _claudeKey!.Invoke().Trim() };
            var content = new List<ContentBlockParam>();
            if (picture is not null)
                content.Add(new ImageBlockParam
                {
                    Source = new Base64ImageSource
                    {
                        Data = Convert.ToBase64String(await File.ReadAllBytesAsync(picture)),
                        MediaType = picture.EndsWith(".png", StringComparison.OrdinalIgnoreCase) ? MediaType.ImagePng : MediaType.ImageJpeg,
                    },
                });
            content.Add(new TextBlockParam { Text = question });
            var message = await client.Messages.Create(new MessageCreateParams
            {
                Model = _claudeModel,
                MaxTokens = hard ? 20000 : 16000,
                // (reading a picture is a small job; planning a whole story deserves more thought)
                OutputConfig = new OutputConfig { Effort = hard ? Effort.Medium : Effort.Low },
                Messages = [new UserMessageParam { Content = content }],
            });
            if (message.StopReason == "refusal")
            {
                LastError = "Claude declined to answer this request.";
                return null;
            }
            return string.Concat(message.Content.Select(b => b.Value).OfType<TextBlock>().Select(t => t.Text));
        }
        catch (Anthropic.Exceptions.AnthropicApiException ex)
        {
            LastError = "Claude answered with an error: " + ex.Message;
            return null;
        }
    }

    // ------------------------------------------------------------------ 1. an attached picture
    /// <summary>What the AI found in an attached picture, or null (AI off, no key, no internet, an answer that cannot be used).</summary>
    public static Reading? Read(string id)
    {
        if (!Enabled) return null;
        return Cache.GetOrAdd(id + "|" + _provider + "|" + Model, _ =>
        {
            try
            {
                var pic = LinePictures.PathOf(id);
                if (pic is null) return null;
                var kept = Path.Combine(Path.GetDirectoryName(pic)!, id + ".ai.json");
                string? json = File.Exists(kept) ? File.ReadAllText(kept) : null;
                if (json is null)
                {
                    json = Ask(PictureQuestion(), pic, hard: false).GetAwaiter().GetResult();
                    if (json is null) return null;
                    try { File.WriteAllText(kept, json); } catch (IOException) { /* asked again next time */ }
                }
                using var doc = JsonDocument.Parse(json);
                return Parse(doc.RootElement);
            }
            catch (Exception ex)
            {
                LastError = ex.Message;
                return null;
            }
        });
    }

    // ------------------------------------------------------------------ 2. the story text
    /// <summary>
    /// What each scene of a story must show, by the AI: scene number (0-based, in the order given) → reading. Null when
    /// AI is off / unreachable. <paramref name="mayAsk"/> false = only an answer kept from before is used (the page
    /// checks the plan while you type - that must not send the story to the AI over and over).
    /// </summary>
    public static Dictionary<int, Reading>? ReadStory(IReadOnlyList<string> scenes, bool mayAsk)
    {
        if (!StoryEnabled || scenes.Count == 0 || _root is null) return null;
        var text = string.Join("\n\n", scenes.Select((s, i) => $"SCENE {i + 1}:\n{s}"));
        if (text.Length > 60000) { LastError = "The story is too long to send to the AI in one piece – the studio's own rules are used."; return null; }
        var hash = Convert.ToHexString(SHA1.HashData(Encoding.UTF8.GetBytes(_provider + "|" + Model + "|" + text)))[..20].ToLowerInvariant();
        if (Stories.TryGetValue(hash, out var had)) return had;
        try
        {
            var dir = Path.Combine(_root, "App_Data", "cache", "ai-story");
            var kept = Path.Combine(dir, hash + ".json");
            string? json = File.Exists(kept) ? File.ReadAllText(kept) : null;
            if (json is null)
            {
                if (!mayAsk) return null;
                json = Ask(StoryQuestion(text), null, hard: true).GetAwaiter().GetResult();
                if (json is null) return null;
                try { Directory.CreateDirectory(dir); File.WriteAllText(kept, json); } catch (IOException) { /* asked again next time */ }
            }
            var result = new Dictionary<int, Reading>();
            using var doc = JsonDocument.Parse(json);
            if (doc.RootElement.TryGetProperty("scenes", out var arr) && arr.ValueKind == JsonValueKind.Array)
                foreach (var e in arr.EnumerateArray())
                    if (e.TryGetProperty("n", out var n) && n.TryGetInt32(out var num) && num >= 1 && num <= scenes.Count && Parse(e) is { } r)
                        result[num - 1] = r;
            Stories[hash] = result;
            return result;
        }
        catch (Exception ex)
        {
            LastError = ex.Message;
            return null;
        }
    }

    private static Reading? Parse(JsonElement r)
    {
        string S(JsonElement e, string name, string fallback = "") =>
            e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.String ? v.GetString() ?? fallback : fallback;
        var time = S(r, "time", "day").ToLowerInvariant();
        if (time is not ("day" or "evening" or "night")) time = "day";
        var place = S(r, "place").ToLowerInvariant();
        var props = new List<(string, string)>();
        if (r.TryGetProperty("props", out var pr) && pr.ValueKind == JsonValueKind.Array)
            foreach (var e in pr.EnumerateArray())
            {
                var name = S(e, "name").ToLowerInvariant();
                var pos = S(e, "pos", "auto").ToLowerInvariant();
                if (Catalog.Has(Catalog.Props, name) && !props.Any(x => x.Item1 == name))
                    props.Add((name, pos is "left" or "right" or "center" ? pos : "auto"));
            }
        var people = new List<Person>();
        if (r.TryGetProperty("people", out var pe) && pe.ValueKind == JsonValueKind.Array)
            foreach (var e in pe.EnumerateArray())
            {
                var b = S(e, "base").ToLowerInvariant();
                if (!Catalog.IsBase(b)) continue;
                var label = System.Text.RegularExpressions.Regex.Replace(S(e, "label", b), @"[^\p{L}\p{M} ]", "").Trim();
                if (label.Length is < 2 or > 24) label = b;
                var act = S(e, "action", "idle").ToLowerInvariant();
                var pos = S(e, "pos", "center").ToLowerInvariant();
                people.Add(new Person(char.ToUpperInvariant(label[0]) + label[1..], b, Catalog.Has(Catalog.Actions, act) ? act : "idle",
                    pos is "left" or "right" ? pos : "center", S(e, "look")));
                if (people.Count >= 6) break;
            }
        return new Reading(time, Catalog.Has(Catalog.Backgrounds, place) ? place : null, props, people, S(r, "summary"));
    }
}
