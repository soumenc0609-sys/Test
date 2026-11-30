using System.Text.Json.Nodes;
using System.Text.Json.Serialization;
using System.Text.RegularExpressions;
using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Microsoft.AspNetCore.Http.Features;
using Microsoft.AspNetCore.StaticFiles;
using Microsoft.Extensions.FileProviders;
using Microsoft.Extensions.Options;

var builder = WebApplication.CreateBuilder(args);

const long MaxUpload = 50L * 1024 * 1024;

builder.Services.Configure<StudioOptions>(builder.Configuration.GetSection("Studio"));
builder.Services.Configure<FormOptions>(o => o.MultipartBodyLengthLimit = MaxUpload);
builder.Services.Configure<IISServerOptions>(o => o.MaxRequestBodySize = MaxUpload);
// Kestrel (dotnet run) defaults to 30 MB, smaller than the 50 MB the form allows
// the page is never reloaded behind your back: Visual Studio / dotnet watch inject a "refresh the browser" script
// (Browser Link, browser refresh) that reloaded the whole page whenever a file changed - and with it every open
// panel lost what it was showing. Blocking those hosting start-ups keeps them out; the page updates its own fields
// (status, progress, lists) by itself and is only reloaded when you press F5.
builder.WebHost.UseSetting(WebHostDefaults.PreventHostingStartupKey, "true");
builder.WebHost.ConfigureKestrel(o => o.Limits.MaxRequestBodySize = MaxUpload);
builder.Services.ConfigureHttpJsonOptions(o => o.SerializerOptions.Converters.Add(new JsonStringEnumConverter()));
builder.Services.AddHttpClient();

builder.Services.AddSingleton<StudioPaths>();
builder.Services.AddSingleton<ToolRunner>();
builder.Services.AddSingleton<ToolLocator>();
builder.Services.AddSingleton<HealthService>();
builder.Services.AddSingleton<ApiKeyStore>();
builder.Services.AddSingleton<InstallerService>();
builder.Services.AddHostedService<AutoInstallOnStartup>();
builder.Services.AddSingleton<JobStore>();
builder.Services.AddSingleton<JobQueue>();
builder.Services.AddSingleton<VoiceBankService>();
builder.Services.AddSingleton<TtsService>();
builder.Services.AddSingleton<LipSyncService>();
builder.Services.AddSingleton<Renderer2DService>();
builder.Services.AddSingleton<RealisticService>();
builder.Services.AddSingleton<BlenderService>();
builder.Services.AddSingleton<VideoPipeline>();
builder.Services.AddSingleton<CharacterStore>();
builder.Services.AddSingleton<AssetLibrary>();
builder.Services.AddSingleton<QualityService>();
builder.Services.AddSingleton<CompareService>();
builder.Services.AddSingleton<AssetRedrawService>();
builder.Services.AddSingleton<ClipsService>();
builder.Services.AddSingleton<AssetImportService>();
builder.Services.AddSingleton<ResolveOpenService>();
builder.Services.AddSingleton<EnhanceAssistant>();
builder.Services.AddSingleton<ThumbnailService>();
builder.Services.AddHostedService(sp => sp.GetRequiredService<ThumbnailService>());
builder.Services.AddSingleton<PreviewService>();
builder.Services.AddSingleton<PhotoAnalysisService>();
builder.Services.AddSingleton<StoryStore>();
builder.Services.AddSingleton<VideoImportService>();
builder.Services.AddSingleton<VideoScriptService>();
builder.Services.AddSingleton<StyleSampleStore>();
builder.Services.AddSingleton<ResolveExportService>();
builder.Services.AddSingleton<EnhanceService>();
builder.Services.AddSingleton<ResolveStudioService>();
builder.Services.AddSingleton<ResolveSetupService>();
builder.Services.AddSingleton<StudioUploadService>();
builder.Services.AddSingleton<DictationService>();
builder.Services.AddHostedService<VideoWorker>();
builder.Services.AddSingleton<EditStudioService>();
builder.Services.AddSingleton<DepthLightService>();

var app = builder.Build();

var paths = app.Services.GetRequiredService<StudioPaths>();

// the permanent asset library (App_Data/studio.db): register everything the renderers can draw + every saved
// character. In the background, so a slow disk never delays the start of the website.
_ = Task.Run(() =>
{
    try
    {
        app.Services.GetRequiredService<AssetLibrary>().SyncBuiltins(app.Services.GetRequiredService<CharacterStore>());
    }
    catch (Exception ex)
    {
        app.Logger.LogError(ex, "Asset library sync failed");
    }
});
var types = new FileExtensionContentTypeProvider();
types.Mappings[".srt"] = "application/x-subrip";

app.UseDefaultFiles();
// "no-cache": the browser must ask the website each time, so an updated page is never replaced by an old copy
app.UseStaticFiles(new StaticFileOptions
{
    OnPrepareResponse = ctx => ctx.Context.Response.Headers.CacheControl = "no-cache",
});
app.UseStaticFiles(new StaticFileOptions
{
    FileProvider = new PhysicalFileProvider(paths.OutputDir),
    RequestPath = "/videos",
    ContentTypeProvider = types,
});
// asset library files: your imported pictures / songs and the thumbnails of the built-in assets
var assetLibrary = app.Services.GetRequiredService<AssetLibrary>();
app.UseStaticFiles(new StaticFileOptions
{
    FileProvider = new PhysicalFileProvider(assetLibrary.AssetsDir),
    RequestPath = "/assetfiles",
    ContentTypeProvider = types,
});
// 🎬 copies of a video that were cut off by the last stop start again by themselves
app.Services.GetRequiredService<VideoImportService>().ResumeLeftovers();
// ⏺ your own voice recordings (played back on the scene cards)
Directory.CreateDirectory(paths.RecordingsDir);
app.UseStaticFiles(new StaticFileOptions
{
    FileProvider = new PhysicalFileProvider(paths.RecordingsDir),
    RequestPath = "/recordings",
});
// 🎙 My voices: the voice samples (played on the 🎙 My voices tab)
var voiceBank = app.Services.GetRequiredService<VoiceBankService>();
Directory.CreateDirectory(voiceBank.Dir);
app.UseStaticFiles(new StaticFileOptions
{
    FileProvider = new PhysicalFileProvider(voiceBank.Dir),
    RequestPath = "/voices",
    ServeUnknownFileTypes = false,
});
// rendered character / scene pictures
var characterStore = app.Services.GetRequiredService<CharacterStore>();
app.UseStaticFiles(new StaticFileOptions
{
    FileProvider = new PhysicalFileProvider(characterStore.PreviewDir),
    RequestPath = "/previews",
});
app.UseStaticFiles(new StaticFileOptions
{
    FileProvider = new PhysicalFileProvider(characterStore.PhotoDir),
    RequestPath = "/charphotos",
});

// your sample videos of the cartoon types
var styleSamples = app.Services.GetRequiredService<StyleSampleStore>();
_ = Task.Run(styleSamples.MeasureMissingAsync);      // 🎞 sample videos uploaded before they were measured
app.UseStaticFiles(new StaticFileOptions
{
    FileProvider = new PhysicalFileProvider(styleSamples.Dir),
    RequestPath = "/stylesamples",
});

// 🎞 Editing Studio: project media, proxies and renders (read-only)
var editStudio = app.Services.GetRequiredService<EditStudioService>();
app.UseStaticFiles(new StaticFileOptions
{
    FileProvider = new PhysicalFileProvider(editStudio.Root),
    RequestPath = "/editfiles",
    ContentTypeProvider = types,
    OnPrepareResponse = ctx => ctx.Context.Response.Headers.CacheControl = "no-cache",
});

// ---------------------------------------------------------------------------------- API
app.MapEditStudio();
app.MapLivePreview();   // 👁 look at a video while it is being made (Services/LivePreview.cs)
// 🔑 API keys typed into the page (App_Data/apikeys.json) + 📄 a log file per video (Services/StudioSettings.cs)
GenerationLog.Init(app.Environment.ContentRootPath);
LinePictures.Init(app.Environment.ContentRootPath);   // 📎 pictures attached to dialogue lines (Services/LinePictures.cs)
app.MapLinePictures();
{
    // 📐 the picture reader (Renderer2D/picread.py) runs with the same Python as the 2D renderer
    var toolsForPics = app.Services.GetRequiredService<ToolLocator>();
    LinePictures.Python = () => toolsForPics.Python;
    LinePictures.ReaderScript = Path.Combine(Path.GetDirectoryName(app.Services.GetRequiredService<StudioPaths>().Renderer2DScript)!, "picread.py");
}
WordLookup.Init(app.Environment.ContentRootPath);   // 🌐 unknown story words looked up on Wikidata / Wikipedia
ReferenceFinder.Init(app.Environment.ContentRootPath);   // 🌐 reference pictures for every sentence (Services/ReferenceFinder.cs)
MyWords.Init(app.Environment.ContentRootPath);     // 📖 the user's own Bengali / Hindi words (Services/MyWords.cs)
MyWords.Map(app);
ChannelBrand.Init(app.Environment.ContentRootPath);   // 🏷 your channel logo + name (Services/ChannelBrand.cs)
ChannelBrand.Map(app);
ReferenceFrames.Map(app, app.Environment.ContentRootPath);
AssetMaker.Map(app);
MouthEdit.Map(app);
PackImporter.Map(app);
StoryLibrary.Init(app.Environment.ContentRootPath);   // 📚 stories from a story site, copyright-checked (Services/StoryLibrary.cs)
StoryLibrary.Map(app);
StockDictionary.Init(app.Environment.ContentRootPath);   // 📚 the built-in Bangla stock (Data/bangla-dictionary.json, MIT)
_ = Task.Run(() => StockDictionary.Words);               // (read once in the background, so the first story does not wait)
app.Services.GetRequiredService<ApiKeyStore>();   // reads the saved keys into the settings before the first video
{
    // 🤖 optional: AI reads attached pictures - only with a Google AI Studio key AND the switch in ⚙ Settings (off by default)
    var aiOptions = app.Services.GetRequiredService<Microsoft.Extensions.Options.IOptions<StudioOptions>>().Value;
    PictureAi.Init(app.Environment.ContentRootPath, () => aiOptions.GoogleAiStudioKey ?? "", () => aiOptions.AnthropicApiKey ?? "");
}
{
    // 🏞 the live places of the gallery (Asset library → Places), for the story reader: a scene whose words name one
    // is set there again - the same place, time of day and objects (ScenePlanner.LivePlaceFor). Read from the library
    // at most every few seconds; a place taken out of the gallery is no longer used.
    var placeLib = app.Services.GetRequiredService<AssetLibrary>();
    IReadOnlyList<ScenePlanner.LivePlace> known = Array.Empty<ScenePlanner.LivePlace>();
    var readAt = DateTime.MinValue;
    var gate = new object();
    ScenePlanner.LivePlaces = () =>
    {
        lock (gate)
        {
            if ((DateTime.UtcNow - readAt).TotalSeconds < 5) return known;
            var list = new List<ScenePlanner.LivePlace>();
            foreach (var (_, type, name, _, specJson) in placeLib.ActiveOfSource("scene"))
            {
                if (type != "environment") continue;
                try
                {
                    using var doc = System.Text.Json.JsonDocument.Parse(specJson);
                    var r = doc.RootElement;
                    string S(string n) => r.TryGetProperty(n, out var v) && v.ValueKind == System.Text.Json.JsonValueKind.String ? v.GetString() ?? "" : "";
                    List<string> L(string n) => r.TryGetProperty(n, out var v) && v.ValueKind == System.Text.Json.JsonValueKind.Array
                        ? v.EnumerateArray().Where(x => x.ValueKind == System.Text.Json.JsonValueKind.String).Select(x => x.GetString() ?? "").Where(x => x.Length > 0).ToList()
                        : new List<string>();
                    if (Catalog.Has(Catalog.Backgrounds, S("background")) && Catalog.Has(Catalog.Times, S("time")))
                        list.Add(new ScenePlanner.LivePlace(name, S("background"), S("time"), L("props"), L("words")));
                }
                catch (System.Text.Json.JsonException) { /* an entry that cannot be read is not a place */ }
            }
            known = list;
            readAt = DateTime.UtcNow;
            return known;
        }
    };
}
app.MapStudioSettings();

// 🎚 one-click sound presets + 📤 Deliver profiles (✨ Improve and the 🎞 Editing Studio)
app.MapGet("/api/deliver", () => Results.Ok(DeliverCatalog.View()));

// 🎥 depth & light with Blender (2D types): a copy with camera parallax, time-of-day light, lamps, haze, depth of field
app.MapGet("/api/jobs/{id}/depth", (string id, DepthLightService d) => Results.Ok(new { possible = d.CannotBecause(id) is null, why = d.CannotBecause(id) }));
app.MapPost("/api/jobs/{id}/depth", (string id, DepthOptions? body, DepthLightService d) =>
{
    try { return Results.Ok(new { id = d.Start(id, body) }); }
    catch (ArgumentException ex) { return Results.BadRequest(new { error = ex.Message }); }
});
app.MapGet("/api/depth/{tid}", (string tid, DepthLightService d) => d.Get(tid) is { } s ? Results.Ok(s) : Results.NotFound(new { error = "No such task." }));
app.MapPost("/api/depth/{tid}/cancel", (string tid, DepthLightService d) => Results.Ok(new { cancelled = d.Cancel(tid) }));
app.MapGet("/api/style-samples", (StyleSampleStore s) => Results.Ok(s.All()));
// 🗑 the types of cartoon the user removed from the list (only hidden: "↺ Show all types" brings them back)
app.MapGet("/api/style-hidden", (IWebHostEnvironment env) =>
{
    try
    {
        var ids = System.Text.Json.JsonSerializer.Deserialize<string[]>(File.ReadAllText(Path.Combine(env.ContentRootPath, "App_Data", "hidden-styles.json"))) ?? [];
        return Results.Ok(ids.Where(i => Catalog.Has(Catalog.Styles, i)));
    }
    catch (Exception ex) when (ex is IOException or System.Text.Json.JsonException) { return Results.Ok(Array.Empty<string>()); }
});
app.MapPost("/api/style-hidden", (string[] ids, IWebHostEnvironment env) =>
{
    var keep = ids.Where(i => Catalog.Has(Catalog.Styles, i)).Distinct().ToArray();
    if (keep.Length >= Catalog.Styles.Length) return Results.BadRequest(new { error = "One type of cartoon has to stay." });
    Directory.CreateDirectory(Path.Combine(env.ContentRootPath, "App_Data"));
    File.WriteAllText(Path.Combine(env.ContentRootPath, "App_Data", "hidden-styles.json"), System.Text.Json.JsonSerializer.Serialize(keep));
    return Results.Ok(keep);
});
app.MapPost("/api/style-samples/{style}", async (string style, HttpContext http, StyleSampleStore s, StudioPaths paths,
    CancellationToken ct) =>
{
    var size = http.Features.Get<Microsoft.AspNetCore.Http.Features.IHttpMaxRequestBodySizeFeature>();
    if (size is { IsReadOnly: false }) size.MaxRequestBodySize = StyleSampleStore.MaxBytes;
    if (!http.Request.HasFormContentType) return Results.BadRequest(new { error = "Expected form data." });
    IFormCollection form;
    try
    {
        form = await http.Request.ReadFormAsync(new FormOptions { MultipartBodyLengthLimit = StyleSampleStore.MaxBytes }, ct);
    }
    catch (Exception) when (ct.IsCancellationRequested)
    {
        return Results.Empty;   // "✕ Cancel" during the upload: nothing is kept
    }
    catch (Exception ex) when (ex is InvalidDataException or BadHttpRequestException)
    {
        return Results.BadRequest(new { error = "The video is too big (max 500 MB)." });
    }
    var file = form.Files["video"];
    if (file is null || file.Length == 0) return Results.BadRequest(new { error = "No video received." });
    var tmp = Path.Combine(paths.WorkDir, "stylesample-" + Guid.NewGuid().ToString("N")[..8] + Path.GetExtension(file.FileName));
    try
    {
        await using (var fs = File.Create(tmp)) await file.CopyToAsync(fs, ct);
        await s.SaveVideoAsync(style, tmp, ct);   // cancelled: ffmpeg is ended, the old sample stays
        return Results.Ok(s.All());
    }
    catch (Exception) when (ct.IsCancellationRequested)
    {
        return Results.Empty;
    }
    catch (Exception ex) when (ex is ArgumentException or ToolMissingException)
    {
        return Results.BadRequest(new { error = ex.Message });
    }
    finally
    {
        try { File.Delete(tmp); } catch (IOException) { }
    }
});
app.MapDelete("/api/style-samples/{style}", (string style, StyleSampleStore s) =>
{
    try { s.Delete(style); return Results.Ok(s.All()); }
    catch (ArgumentException ex) { return Results.BadRequest(new { error = ex.Message }); }
});
app.MapPost("/api/style-samples/{style}/restore", (string style, StyleSampleStore s) =>
{
    try { s.Restore(style); return Results.Ok(s.All()); }
    catch (ArgumentException ex) { return Results.BadRequest(new { error = ex.Message }); }
});

app.MapGet("/api/options", (IOptions<StudioOptions> o, AssetImportService imports) => Results.Ok(new
{
    // your imported places / objects / songs (Phase 2): offered on the scene cards and under Music
    imports = imports.ForVideo().Values.Select(a => new { a.Id, a.Name, a.Type, a.Version }),
    languages = Catalog.Languages,
    voices = Catalog.Voices,
    characters = Catalog.Characters,
    backgrounds = Catalog.Backgrounds,
    times = Catalog.Times,
    styles = Catalog.Styles,
    actions = Catalog.Actions,
    props = Catalog.Props,
    propPositions = Catalog.PropPositions,
    peopleBases = Catalog.PeopleBases,
    animalBases = Catalog.AnimalBases,
    birdBases = Catalog.BirdBases,
    outfits = Catalog.Outfits,
    hairs = Catalog.Hairs,
    extras = Catalog.Extras,
    proportions = Catalog.Proportions,
    moods = Catalog.Moods,
    googleEnabled = !string.IsNullOrWhiteSpace(o.Value.GoogleTtsApiKey),
    azureEnabled = !string.IsNullOrWhiteSpace(o.Value.AzureSpeechKey),
    huggingFaceEnabled = !string.IsNullOrWhiteSpace(o.Value.HuggingFaceToken),
    animalWords = StoryToScenes.AnimalRoleWords().Select(a => new { @base = a.Base, words = a.Words }),
    maxScriptCharacters = o.Value.MaxScriptCharacters,
}));

// ---------------------------------------------------------------------------------- example stories
app.MapGet("/api/samples", (StoryStore stories) => Results.Ok(stories.Get()));
app.MapPost("/api/samples", (SavedStory body, StoryStore stories) =>
{
    try
    {
        return Results.Ok(stories.Save(body));
    }
    catch (ArgumentException ex)
    {
        return Results.BadRequest(new { error = ex.Message });
    }
});
app.MapDelete("/api/samples/{id}", (string id, StoryStore stories) =>
    stories.Delete(id) ? Results.Ok() : Results.NotFound(new { error = "Not found." }));
app.MapPost("/api/samples/restore", (StoryStore stories) =>
{
    stories.RestoreBuiltins();
    return Results.Ok();
});
// "↺ Undo" of an example delete: a built-in one is shown again, one of yours is put back as it was
app.MapPost("/api/samples/{id}/unhide", (string id, StoryStore stories) =>
    stories.Unhide(id) ? Results.Ok() : Results.NotFound(new { error = "Not hidden." }));
app.MapPost("/api/samples/putback", (SavedStory body, StoryStore stories) =>
{
    if (string.IsNullOrWhiteSpace(body.Id) || string.IsNullOrWhiteSpace(body.Title)) return Results.BadRequest(new { error = "Nothing to put back." });
    try { stories.Save(new SavedStory { Title = body.Title, Script = body.Script, Language = body.Language, Narrator = body.Narrator, Looks = body.Looks }); }
    catch (ArgumentException ex) { return Results.BadRequest(new { error = ex.Message }); }
    stories.PutBack(body);   // (Save checked the content; PutBack keeps the old id and date)
    return Results.Ok();
});

// ---------------------------------------------------------------------------------- copy a video
// 🎁 Clips: a "Subscribe · Like · Share" animation and text-to-video, made by the studio's own code
app.MapPost("/api/clips/subscribe", async (HttpRequest http, ClipsService clips, CancellationToken ct) =>
{
    if (!http.HasFormContentType) return Results.BadRequest(new { error = "Expected form data." });
    IFormCollection form;
    try { form = await http.ReadFormAsync(new FormOptions { MultipartBodyLengthLimit = 60L << 20 }, ct); }
    catch (Exception ex) when (ex is InvalidDataException or BadHttpRequestException) { return Results.BadRequest(new { error = "The files are too big (60 MB together)." }); }
    JsonObject o;
    try { o = JsonNode.Parse(form["options"].ToString()) as JsonObject ?? new JsonObject(); }
    catch (System.Text.Json.JsonException) { return Results.BadRequest(new { error = "The settings could not be read." }); }
    var id = ClipsService.NewId();
    var dir = clips.NewFolder(id);
    string? logo = null;
    if (form.Files["logo"] is { Length: > 0 } lf)
    {
        var ext = Path.GetExtension(lf.FileName).ToLowerInvariant();
        if (ext is not (".png" or ".jpg" or ".jpeg" or ".webp")) return Results.BadRequest(new { error = "The logo must be a PNG, JPG or WEBP picture." });
        logo = Path.Combine(dir, "logo" + ext);
        await using (var fs = File.Create(logo)) await lf.CopyToAsync(fs, ct);
    }
    // your own extra sounds: sound0, sound1 … with start0 / volume0 …
    var sounds = new List<(string, double, int)>();
    for (int i = 0; i < 6; i++)
    {
        if (form.Files[$"sound{i}"] is not { Length: > 0 } sf) continue;
        var ext = Path.GetExtension(sf.FileName).ToLowerInvariant();
        if (ext is not (".mp3" or ".wav" or ".m4a" or ".aac" or ".ogg" or ".flac")) return Results.BadRequest(new { error = $"“{sf.FileName}” is not a sound file." });
        var f = Path.Combine(dir, $"extra{i}{ext}");
        await using (var fs = File.Create(f)) await sf.CopyToAsync(fs, ct);
        double.TryParse(form[$"start{i}"].ToString(), System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var st);
        int.TryParse(form[$"volume{i}"].ToString(), out var vol);
        sounds.Add((f, Math.Clamp(st, 0, 12), vol <= 0 ? 100 : Math.Clamp(vol, 1, 200)));
    }
    clips.StartSubscribe(o, id, logo, sounds);
    return Results.Ok(new { id });
});
app.MapPost("/api/clips/text", (JsonObject body, ClipsService clips) =>
{
    try { return Results.Ok(new { id = clips.StartText(body) }); }
    catch (ArgumentException ex) { return Results.BadRequest(new { error = ex.Message }); }
});
app.MapGet("/api/clips/{id}", (string id, ClipsService clips) =>
    clips.Get(id) is { } t ? Results.Ok(t) : Results.NotFound(new { error = "No such clip." }));
// the clips made so far (the list on the Clips tab) and 🗑 deleting one
app.MapGet("/api/clips", (ClipsService clips) => Results.Ok(clips.List()));
app.MapDelete("/api/clips/{id}", (string id, ClipsService clips) =>
    clips.Delete(id) ? Results.Ok() : Results.BadRequest(new { error = "This clip can't be deleted now (it is still being made, or it is already gone)." }));

// ▶ Listen: a short sample of the studio's background music in one mood (composed on the spot the first time, then kept)
app.MapGet("/api/score/preview", async (string? mood, StudioPaths p, ToolLocator tools, ToolRunner run, CancellationToken ct) =>
{
    mood = (mood ?? "").ToLowerInvariant();
    if (mood is "auto" or "") mood = "playful";
    if (mood == "off" || !VideoPipeline.ScoreMoods.Contains(mood)) return Results.BadRequest(new { error = "There is no music to play for this choice." });
    if (tools.Python is null) return Results.BadRequest(new { error = "Python is not installed yet (see the status bar)." });
    var dir = Path.Combine(p.WorkDir, "listen");
    Directory.CreateDirectory(dir);
    var wav = Path.Combine(dir, $"music-{mood}-v2.wav");
    if (!File.Exists(wav))
    {
        var job = Path.Combine(dir, $"music-{mood}.json");
        await File.WriteAllTextAsync(job, System.Text.Json.JsonSerializer.Serialize(new
        {
            total = 16, rate = 24000, seed = 5, preview = true,
            scenes = new[] { new { start = 0, end = 16, mood } }, speech = Array.Empty<double[]>(),
        }), new System.Text.UTF8Encoding(false), ct);
        var tmp = wav + ".tmp.wav";
        var r = await run.RunAsync(tools.Python, new[] { "-s", Path.Combine(Path.GetDirectoryName(p.Renderer2DScript)!, "score.py"), job, tmp },
            dir, null, TimeSpan.FromMinutes(2), ct, new Dictionary<string, string> { ["PYTHONPATH"] = p.PyLibDir, ["PYTHONNOUSERSITE"] = "1" });
        if (r.ExitCode != 0 || !File.Exists(tmp)) return Results.BadRequest(new { error = "The music could not be made: " + ToolRunner.LastLines(r.OutputTail, 2) });
        File.Move(tmp, wav, true);
    }
    return Results.File(wav, "audio/wav");
});

// ▶ Listen: one sentence in a voice, exactly as a video would get it (the voice engine, the kind of voice, the finish)
app.MapGet("/api/voices/sample", async (string? engine, string? voice, string? language, StudioPaths p, ToolLocator tools, ToolRunner run, IWebHostEnvironment webEnv,
    TtsService tts, CancellationToken ct) =>
{
    engine = (engine ?? "edge").ToLowerInvariant();
    voice = (voice ?? "female").ToLowerInvariant();
    language ??= "hi-IN";
    if (engine is not ("edge" or "edgechat" or "studio" or "azure" or "google" or "myvoice" or "indicparler")) return Results.BadRequest(new { error = "Unknown voice engine." });
    if (!Catalog.VoiceIds.Contains(voice)) voice = "female";
    if (!Catalog.Has(Catalog.Languages, language)) language = "hi-IN";
    if (tools.Ffmpeg is null) return Results.BadRequest(new { error = "ffmpeg is not installed yet (see the status bar)." });
    var dir = Path.Combine(p.WorkDir, "listen");
    Directory.CreateDirectory(dir);
    var mp3 = Path.Combine(dir, $"voice-{engine}-{voice}-{language}-{Prosody.SweetVersion}.mp3");
    // 🔊 the samples kept with the website (wwwroot/voice-samples - the ones the user listened to and chose from)
    if (engine is "edge" or "edgechat" && (language.StartsWith("bn", StringComparison.Ordinal) || language.StartsWith("hi", StringComparison.Ordinal)))
    {
        bool bn = language.StartsWith("bn", StringComparison.Ordinal);
        string? who = Catalog.NamedVoices.TryGetValue(voice, out var nv) ? nv.File
            : engine == "edge" && language is "bn-IN" or "hi-IN" && voice is "female" or "male"
                ? (bn ? (voice == "male" ? "Bashkar" : "Tanishaa") : voice == "male" ? "Madhur" : "Swara") : null;
        var kept = who is null ? null : Path.Combine(webEnv.WebRootPath, "voice-samples", $"{(bn ? "bengali" : "hindi")}-{who}.mp3");
        if (kept is not null && File.Exists(kept) && new FileInfo(kept).Length > 1000) return Results.File(kept, "audio/mpeg");
    }
    if (!File.Exists(mp3))
    {
        string text = language.StartsWith("bn", StringComparison.Ordinal) ? "নমস্কার! আমি এই গল্পের কণ্ঠ। চলো, একটা মজার গল্প শুনি।"
            : language.StartsWith("hi", StringComparison.Ordinal) ? "नमस्ते! मैं इस कहानी की आवाज़ हूँ। चलिए, एक मज़ेदार कहानी सुनते हैं।"
            : "Hello! I am a voice of this story. Come, let us hear a wonderful tale.";
        var raw = Path.Combine(dir, $"raw-{Guid.NewGuid():N}.mp3");
        try
        {
            await tts.SynthesizeAsync(text, language, voice, engine, raw, _ => { }, ct);
            var args = new List<string> { "-y", "-hide_banner", "-loglevel", "error", "-i", raw };
            if (Prosody.SweetFilter(engine, voice) is { } sweet) args.AddRange(new[] { "-af", sweet });
            args.AddRange(new[] { "-ar", "24000", "-ac", "1", "-b:a", "96k", mp3 + ".tmp.mp3" });
            var r = await run.RunAsync(tools.Ffmpeg, args, dir, null, TimeSpan.FromMinutes(1), ct);
            if (r.ExitCode != 0 || !File.Exists(mp3 + ".tmp.mp3")) return Results.BadRequest(new { error = "The sample could not be made." });
            File.Move(mp3 + ".tmp.mp3", mp3, true);
        }
        catch (Exception ex) when (ex is InvalidOperationException or ToolMissingException or HttpRequestException or TimeoutException)
        {
            return Results.BadRequest(new { error = ex.Message });
        }
        finally
        {
            try { File.Delete(raw); } catch (IOException) { }
            try { File.Delete(Path.ChangeExtension(raw, ".txt")); } catch (IOException) { }
        }
    }
    return Results.File(mp3, "audio/mpeg");
});

// 🔊 Hear ONE line as the video will say it: its words (or the "say it as" spelling written for it), the 📖 My words
// spellings, the voice engine and the kind of voice - to correct a pronunciation by ear before a video is made
app.MapPost("/api/voices/line", async (Dictionary<string, string> body, StudioPaths p, ToolLocator tools, ToolRunner run,
    TtsService tts, CancellationToken ct) =>
{
    string Get(string k, string d) => body is not null && body.TryGetValue(k, out var v) && !string.IsNullOrWhiteSpace(v) ? v.Trim() : d;
    var engine = Get("engine", "edge").ToLowerInvariant();
    var voice = Get("voice", "female").ToLowerInvariant();
    var language = Get("language", "bn-IN");
    // (the line's own tags are never read aloud)
    var written = System.Text.RegularExpressions.Regex.Replace(Get("text", ""), Storyboard.LineTags, " ").Trim();
    var say = Get("say", "");
    var text = say.Length > 0 ? say : written;
    if (text.Length == 0) return Results.BadRequest(new { error = "Write the line first." });
    if (text.Length > 4000) return Results.BadRequest(new { error = "The line is too long to listen to here (4000 letters at most)." });
    if (engine is not ("edge" or "edgechat" or "studio" or "azure" or "google" or "myvoice" or "indicparler")) return Results.BadRequest(new { error = "Unknown voice engine." });
    if (!Catalog.VoiceIds.Contains(voice)) voice = "female";
    if (!Catalog.Has(Catalog.Languages, language)) language = "bn-IN";
    if (tools.Ffmpeg is null) return Results.BadRequest(new { error = "ffmpeg is not installed yet (see the status bar)." });
    var dir = Path.Combine(p.WorkDir, "listen");
    Directory.CreateDirectory(dir);
    var raw = Path.Combine(dir, $"line-{Guid.NewGuid():N}.mp3");
    var mp3 = Path.Combine(dir, $"line-{Guid.NewGuid():N}.out.mp3");
    try
    {
        await tts.SynthesizeAsync(text, language, voice, engine, raw, _ => { }, ct);
        var args = new List<string> { "-y", "-hide_banner", "-loglevel", "error", "-i", raw };
        if (Prosody.SweetFilter(engine, voice) is { } sweet) args.AddRange(new[] { "-af", sweet });
        args.AddRange(new[] { "-ar", "24000", "-ac", "1", "-b:a", "96k", mp3 });
        var r = await run.RunAsync(tools.Ffmpeg, args, dir, null, TimeSpan.FromMinutes(1), ct);
        if (r.ExitCode != 0 || !File.Exists(mp3)) return Results.BadRequest(new { error = "The line could not be spoken." });
        var bytes = await File.ReadAllBytesAsync(mp3, ct);
        return Results.File(bytes, "audio/mpeg");
    }
    catch (Exception ex) when (ex is InvalidOperationException or ToolMissingException or HttpRequestException or TimeoutException)
    {
        return Results.BadRequest(new { error = ex.Message });
    }
    finally
    {
        foreach (var f in new[] { raw, Path.ChangeExtension(raw, ".txt"), mp3 })
            try { File.Delete(f); } catch (IOException) { }
    }
});

// ✍ retell the lines of a script in our own words (rule-based, offline; tags and names stay)
app.MapPost("/api/story/retell", (RetellRequest body) =>
{
    if (string.IsNullOrWhiteSpace(body.Script)) return Results.BadRequest(new { error = "There are no lines to retell." });
    if (body.Script.Length > 200_000) return Results.BadRequest(new { error = "The story is too long." });
    var lang = (body.Language ?? "").ToLowerInvariant() switch { var l when l.StartsWith("hi") => "hi", var l when l.StartsWith("en") => "en", _ => "bn" };
    var r = StoryRetell.RetellScript(body.Script, lang);
    return Results.Ok(new { script = r.Script, changed = r.Changed, lines = r.Lines, share = Math.Round(r.Share * 100) });
});

app.MapPost("/api/import-video", async (HttpContext http, VideoImportService import, StudioPaths paths) =>
{
    // videos are big: allow up to 1 GB for this request only (other uploads stay at 50 MB)
    var size = http.Features.Get<Microsoft.AspNetCore.Http.Features.IHttpMaxRequestBodySizeFeature>();
    if (size is { IsReadOnly: false }) size.MaxRequestBodySize = VideoImportService.MaxBytes;
    if (!http.Request.HasFormContentType) return Results.BadRequest(new { error = "Expected form data." });
    IFormCollection form;
    try
    {
        form = await http.Request.ReadFormAsync(new FormOptions { MultipartBodyLengthLimit = VideoImportService.MaxBytes },
            http.RequestAborted);
    }
    catch (Exception) when (http.RequestAborted.IsCancellationRequested)
    {
        return Results.Empty;   // "Cancel" during the upload: the page stopped sending, nothing is kept
    }
    catch (Exception ex) when (ex is InvalidDataException or BadHttpRequestException)
    {
        return Results.BadRequest(new { error = "The video is too big (max 1 GB)." });
    }
    var file = form.Files["video"];
    if (file is null || file.Length == 0) return Results.BadRequest(new { error = "No video received." });
    var ext = Path.GetExtension(file.FileName).ToLowerInvariant();
    if (ext is not (".mp4" or ".mov" or ".mkv" or ".avi" or ".webm" or ".m4v" or ".3gp" or ".wmv" or ".flv" or ".mpg" or ".mpeg"))
        return Results.BadRequest(new { error = "This is not a video file (use MP4, MOV, MKV, AVI, WEBM…)." });
    var dir = Path.Combine(paths.WorkDir, "import", Guid.NewGuid().ToString("N")[..12]);
    Directory.CreateDirectory(dir);
    var path = Path.Combine(dir, "video" + ext);
    try
    {
        await using var fs = File.Create(path);
        await file.CopyToAsync(fs, http.RequestAborted);
    }
    catch (Exception) when (http.RequestAborted.IsCancellationRequested)
    {
        try { Directory.Delete(dir, true); } catch (IOException) { }
        return Results.Empty;
    }
    try
    {
        var title = Path.GetFileNameWithoutExtension(file.FileName);
        static bool On(IFormCollection f, string key) => !string.Equals(f[key].ToString(), "off", StringComparison.OrdinalIgnoreCase);
        return Results.Ok(new { id = import.Start(path, title.Length > 60 ? title[..60] : title,
            // (🗣 "language" = the language of the story chosen on the page: the speech is written down in that language)
            new VideoImportService.CopyOptions(On(form, "newNames"), On(form, "newLooks"), On(form, "newScenes"), form["language"].ToString(),
                On(form, "keepSound"))) });
    }
    catch (Exception ex) when (ex is ArgumentException or ToolMissingException)
    {
        return Results.BadRequest(new { error = ex.Message });
    }
});

// ---- 📝 Video → script: an uploaded video's speech as text, by speaker and by scene (30 s at most)
app.MapPost("/api/video-script", async (HttpContext http, VideoScriptService scripts) =>
{
    var size = http.Features.Get<Microsoft.AspNetCore.Http.Features.IHttpMaxRequestBodySizeFeature>();
    if (size is { IsReadOnly: false }) size.MaxRequestBodySize = VideoImportService.MaxBytes;
    if (!http.Request.HasFormContentType) return Results.BadRequest(new { error = "Expected form data." });
    IFormCollection form;
    try
    {
        form = await http.Request.ReadFormAsync(new FormOptions { MultipartBodyLengthLimit = VideoImportService.MaxBytes }, http.RequestAborted);
    }
    catch (Exception) when (http.RequestAborted.IsCancellationRequested) { return Results.Empty; }
    catch (Exception ex) when (ex is InvalidDataException or BadHttpRequestException)
    {
        return Results.BadRequest(new { error = "The video is too big (max 1 GB)." });
    }
    var file = form.Files["video"];
    if (file is null || file.Length == 0) return Results.BadRequest(new { error = "No video received." });
    var ext = Path.GetExtension(file.FileName).ToLowerInvariant();
    if (ext is not (".mp4" or ".mov" or ".mkv" or ".avi" or ".webm" or ".m4v" or ".3gp" or ".wmv" or ".flv" or ".mpg" or ".mpeg" or ".mp3" or ".wav" or ".m4a"))
        return Results.BadRequest(new { error = "This is not a video file (use MP4, MOV, MKV, AVI, WEBM…)." });
    var dir = scripts.NewUploadFolder();
    var path = Path.Combine(dir, "video" + ext);
    try
    {
        await using var fs = File.Create(path);
        await file.CopyToAsync(fs, http.RequestAborted);
    }
    catch (Exception) when (http.RequestAborted.IsCancellationRequested)
    {
        try { Directory.Delete(dir, true); } catch (IOException) { }
        return Results.Empty;
    }
    try
    {
        var title = Path.GetFileNameWithoutExtension(file.FileName);
        return Results.Ok(new { id = scripts.Start(path, title.Length > 60 ? title[..60] : title, form["language"].ToString()) });
    }
    catch (Exception ex) when (ex is ArgumentException or ToolMissingException)
    {
        try { Directory.Delete(dir, true); } catch (IOException) { }
        return Results.BadRequest(new { error = ex.Message });
    }
});
app.MapGet("/api/video-script/{id}", (string id, VideoScriptService scripts) =>
    scripts.Get(id) is { } s ? Results.Ok(s) : Results.NotFound(new { error = "Unknown or expired." }));
app.MapPost("/api/video-script/{id}/cancel", (string id, VideoScriptService scripts) =>
    scripts.Cancel(id) ? Results.Ok() : Results.BadRequest(new { error = "It is already finished." }));

app.MapGet("/api/import-video/{id}", (string id, VideoImportService import) =>
    import.Get(id) is { } s ? Results.Ok(s) : Results.NotFound(new { error = "Unknown or expired import." }));

app.MapPost("/api/import-video/{id}/cancel", (string id, VideoImportService import) =>
    import.Cancel(id) ? Results.Ok() : Results.BadRequest(new { error = "This copy is already finished." }));

// ---------------------------------------------------------------------------------- character library
app.MapGet("/api/characters", (CharacterStore store) => Results.Ok(store.All()));

// keeps the asset library in step with the character store (a changed look becomes a new version)
void SyncCharactersQuietly(AssetLibrary lib, CharacterStore store)
{
    try { lib.SyncCharacters(store); }
    catch (Exception ex) { app.Logger.LogError(ex, "Asset library: character sync failed"); }
    app.Services.GetRequiredService<ThumbnailService>().Kick();   // a changed look gets a new library picture
}

app.MapPost("/api/characters", (CharacterProfile body, CharacterStore store, AssetLibrary lib) =>
{
    // an approved (locked) character keeps its identity: no changes until it is unlocked in the Asset Library
    if (!string.IsNullOrEmpty(body.Id) && lib.IsLocked("char:" + body.Id))
        return Results.Conflict(new { error = $"\"{body.Name}\" is locked (approved) in the Asset Library. Unlock it there to change the character." });
    try
    {
        var saved = store.Save(body);
        SyncCharactersQuietly(lib, store);
        return Results.Ok(saved);
    }
    catch (ArgumentException ex)
    {
        return Results.BadRequest(new { error = ex.Message });
    }
});

app.MapPost("/api/characters/restore", (CharacterProfile body, CharacterStore store, AssetLibrary lib) =>
{
    try
    {
        var restored = store.Restore(body);
        SyncCharactersQuietly(lib, store);
        return Results.Ok(restored);
    }
    catch (ArgumentException ex) { return Results.BadRequest(new { error = ex.Message }); }
});

app.MapDelete("/api/characters/{id}", (string id, CharacterStore store, AssetLibrary lib) =>
{
    if (lib.IsLocked("char:" + id))
        return Results.Conflict(new { error = "This character is locked (approved) in the Asset Library. Unlock it there first." });
    if (!store.Delete(id)) return Results.NotFound(new { error = "Nothing to delete." });
    SyncCharactersQuietly(lib, store);
    return Results.Ok();
});

// ---- the asset library (docs/ARCHITECTURE.md): search, details with version history, identity lock
app.MapGet("/api/assets", (string? q, string? type, string? tag, int? limit, int? offset, bool? archived, AssetLibrary lib) =>
{
    if (!string.IsNullOrEmpty(type) && !AssetLibrary.Types.Contains(type))
        return Results.BadRequest(new { error = "Unknown asset type." });
    var (items, total) = lib.Search(q, type, tag, limit ?? 60, offset ?? 0, archived ?? false);
    return Results.Ok(new { total, items, counts = lib.Counts() });
});

app.MapGet("/api/assets/item", (string id, AssetLibrary lib) =>
    lib.Get(id) is { } d ? Results.Ok(d) : Results.NotFound(new { error = "No such asset." }));

app.MapPost("/api/assets/lock", (AssetLockRequest body, AssetLibrary lib) =>
    lib.SetLocked(body.Id ?? "", body.Locked) ? Results.Ok(lib.Get(body.Id!)!.Asset) : Results.NotFound(new { error = "No such asset." }));

// ---- ⏳ everything the website is working on right now (the header tray; survives a refresh of the page)
app.MapGet("/api/running", (JobStore jobs, VideoImportService imports, ClipsService clips, EnhanceService enh, EditStudioService edit,
    VideoScriptService scripts) =>
{
    var list = jobs.All().Where(j => j.Status is JobStatus.Queued or JobStatus.Running)
        .Select(j => new RunningTask("video", j.Id, "🎥 " + j.Title, j.Progress, j.Step, "studio"))
        .Concat(imports.Running()).Concat(clips.Running()).Concat(enh.Running()).Concat(edit.Running()).Concat(scripts.Running())
        .ToList();
    return Results.Ok(list);
});

// ✕ on one task of the tray: stop / cancel it whatever kind it is (a video, a copied video, a clip, an improved copy,
// an Editing Studio export) - also when its own page with the Cancel button is not open any more
app.MapPost("/api/running/{kind}/{id}/stop", (string kind, string id, JobStore jobs, VideoImportService imports, ClipsService clips,
    EnhanceService enh, EditStudioService edit, VideoScriptService scripts) =>
{
    bool ok = kind switch
    {
        "video" => jobs.TryGet(id, out var job) && StopJob(job, jobs),
        "import" => imports.Cancel(id),
        "clip" => clips.Stop(id) > 0,
        "enhance" => enh.Cancel(id),
        "edit" => edit.Cancel(id),
        "script" => scripts.Cancel(id),
        _ => false,
    };
    return ok ? Results.Ok() : Results.BadRequest(new { error = "This is not running any more." });
});

// ⏹ Stop everything: every video being made (also paused ones), copied video, clip, improved copy and export is
// stopped and every tool the website started (Blender, ffmpeg, Python) is ended - the processor and the graphics
// card are free again. Finished videos are not touched.
app.MapPost("/api/running/stop-all", async (JobStore jobs, VideoImportService imports, ClipsService clips, EnhanceService enh,
    EditStudioService edit, VideoScriptService scripts) =>
{
    int stopped = 0;
    foreach (var j in jobs.All().Where(j => j.Status is JobStatus.Queued or JobStatus.Running).ToList())
        if (StopJob(j, jobs)) stopped++;
    foreach (var t in imports.Running().ToList()) if (imports.Cancel(t.Id)) stopped++;
    foreach (var t in enh.Running().ToList()) if (enh.Cancel(t.Id)) stopped++;
    foreach (var t in edit.Running().ToList()) if (edit.Cancel(t.Id)) stopped++;
    foreach (var t in scripts.Running().ToList()) if (scripts.Cancel(t.Id)) stopped++;
    stopped += clips.Stop();
    await Task.Delay(400);                       // let them end their tools properly first …
    int killed = ToolRunner.KillAll();           // … then end whatever is still running
    try { edit.StopEngine(); } catch (Exception) { /* not running */ }
    return Results.Ok(new { stopped, killed, message = stopped + killed == 0
        ? "Nothing was running – the processor and the graphics card are free."
        : $"Stopped {stopped} task(s) and ended {killed} tool(s) – the processor and the graphics card are free." });
});

static bool StopJob(VideoJob job, JobStore store)
{
    bool ok = job.Stop();
    if (ok && job.Status == JobStatus.Queued)
    {
        job.MarkStopped();   // not started yet: stopped at once
        store.Persist(job);
    }
    return ok;
}

// ---- 🎙 My voices: real voice samples, measured (no AI) and used for new lines / to change recordings
static object VoiceInfo(VoiceBankService.Voice v) => new
{
    id = v.Id, name = v.Name, kind = v.Kind, seconds = v.Seconds, url = v.SampleUrl,
    pitch = (double?)v.Profile["pitch"], range = (double?)v.Profile["rangeSemitones"],
    speed = (double?)v.Profile["syllablesPerSecond"], guess = (string?)v.Profile["guessKind"],
};
app.MapGet("/api/voices", (VoiceBankService bank) => Results.Ok(bank.List().Select(VoiceInfo)));
app.MapPost("/api/voices", async (HttpRequest http, VoiceBankService bank, CancellationToken ct) =>
{
    if (!http.HasFormContentType) return Results.BadRequest(new { error = "Expected form data." });
    var form = await http.ReadFormAsync(ct);
    var file = form.Files["audio"];
    if (file is not { Length: > 0 }) return Results.BadRequest(new { error = "Choose or record a voice sample first." });
    if (file.Length > 60L << 20) return Results.BadRequest(new { error = "The sample is too big (max 60 MB, 2 minutes are plenty)." });
    try
    {
        await using var s = file.OpenReadStream();
        var v = await bank.AddAsync(s, file.FileName, form["name"], form["kind"], ct);
        return Results.Ok(VoiceInfo(v));
    }
    catch (InvalidOperationException ex) { return Results.BadRequest(new { error = ex.Message }); }
});
app.MapPost("/api/voices/{id}", (string id, VoiceUpdate body, VoiceBankService bank) =>
    bank.Rename(id, body.Name, body.Kind) ? Results.Ok(VoiceInfo(bank.Load(id)!)) : Results.NotFound(new { error = "No such voice." }));
app.MapDelete("/api/voices/{id}", (string id, VoiceBankService bank) =>
    bank.Delete(id) ? Results.Ok() : Results.NotFound(new { error = "No such voice." }));
// try a voice: new text in the sample's voice, as any kind of character
app.MapPost("/api/voices/{id}/try", async (string id, VoiceTry body, VoiceBankService bank, CancellationToken ct) =>
{
    var v = bank.Load(id);
    if (v is null) return Results.NotFound(new { error = "No such voice." });
    var text = (body.Text ?? "").Trim();
    if (text.Length == 0) return Results.BadRequest(new { error = "Write a sentence to try." });
    if (text.Length > 400) text = text[..400];
    var asType = VoiceBankService.Kinds.Contains(body.As) ? body.As! : v.Kind;
    var lang = TtsService.LanguageForText(text, body.Language is "hi-IN" or "bn-IN" or "en-IN" ? body.Language : "bn-IN");
    var dir = Path.Combine(bank.Dir, id, "tries");
    Directory.CreateDirectory(dir);
    foreach (var old in new DirectoryInfo(dir).GetFiles().OrderByDescending(f => f.CreationTimeUtc).Skip(6)) try { old.Delete(); } catch (IOException) { }
    var name = Guid.NewGuid().ToString("N")[..10] + ".mp3";
    try
    {
        await bank.SpeakAsync(text, lang, asType, Path.Combine(dir, name), ct, sampleId: id, asType: asType == v.Kind ? "self" : asType);
        return Results.Ok(new { url = $"voices/{id}/tries/{name}", @as = asType });
    }
    catch (InvalidOperationException ex) { return Results.BadRequest(new { error = ex.Message }); }
});
// change a real recording (a voice sample or a ⏺ line) into another kind of voice - to listen to
app.MapPost("/api/voices/{id}/fit", async (string id, VoiceTry body, VoiceBankService bank, CancellationToken ct) =>
{
    var v = bank.Load(id);
    if (v is null) return Results.NotFound(new { error = "No such voice." });
    if (!VoiceBankService.Kinds.Contains(body.As)) return Results.BadRequest(new { error = "Choose man, woman, boy, girl, old man or old woman." });
    var dir = Path.Combine(bank.Dir, id, "tries");
    Directory.CreateDirectory(dir);
    var name = "real_" + body.As + ".wav";
    try
    {
        var changed = await bank.FitAsync(Path.Combine(bank.Dir, id, "sample.wav"), body.As!, Path.Combine(dir, name), ct);
        return Results.Ok(new { url = changed ? $"voices/{id}/tries/{name}" : v.SampleUrl, changed });
    }
    catch (InvalidOperationException ex) { return Results.BadRequest(new { error = ex.Message }); }
});

// ---- ⏺ your own voice for a line (Phase 5): recorded in the browser, cleaned a little, used instead of the made voice
app.MapPost("/api/recordings", async (HttpRequest http, StudioPaths p, ToolLocator tools, ToolRunner run, CancellationToken ct) =>
{
    if (!http.HasFormContentType) return Results.BadRequest(new { error = "Expected form data." });
    var form = await http.ReadFormAsync(ct);
    var file = form.Files["audio"];
    if (file is not { Length: > 0 }) return Results.BadRequest(new { error = "Nothing was recorded." });
    if (file.Length > 15L << 20) return Results.BadRequest(new { error = "The recording is too long." });
    var ffmpeg = tools.Ffmpeg;
    if (ffmpeg is null) return Results.BadRequest(new { error = "ffmpeg is not installed yet (see the status bar)." });
    Directory.CreateDirectory(p.RecordingsDir);
    var id = Guid.NewGuid().ToString("N")[..16];
    var tmp = Path.Combine(p.RecordingsDir, id + ".upload");
    var wav = Path.Combine(p.RecordingsDir, id + ".wav");
    try
    {
        await using (var fs = File.Create(tmp)) await file.CopyToAsync(fs, ct);
        // silence cut off at both ends, rumble below 80 Hz out, an even speaking level (not "processed" sounding),
        // at most 90 s
        var r = await run.RunAsync(ffmpeg, new[]
        {
            "-y", "-hide_banner", "-loglevel", "error", "-i", tmp, "-vn", "-t", "90",
            "-af", "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.08," +
                   "areverse,silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.15,areverse," +
                   "highpass=f=80,loudnorm=I=-18:TP=-2:LRA=11",
            "-ac", "1", "-ar", "44100", "-c:a", "pcm_s16le", wav,
        }, p.RecordingsDir, null, TimeSpan.FromMinutes(2), ct);
        if (r.ExitCode != 0 || !File.Exists(wav) || new FileInfo(wav).Length < 4000)
        {
            try { File.Delete(wav); } catch (IOException) { }
            return Results.BadRequest(new { error = "The recording could not be read (or it was silent). Try again, closer to the microphone." });
        }
        var seconds = (new FileInfo(wav).Length - 44) / (44100.0 * 2);
        return Results.Ok(new { id, url = $"recordings/{id}.wav", seconds = Math.Round(seconds, 1) });
    }
    finally { try { File.Delete(tmp); } catch (IOException) { } }
});

// ---- import your own files (Phase 2): a picture as a place or an object, a song as music
app.MapGet("/api/assets/import/kinds", () => Results.Ok(AssetImportService.Kinds.Select(k => new
{
    type = k.Type, label = k.Label, extensions = k.Extensions, maxMb = k.MaxBytes >> 20,
})));

app.MapPost("/api/assets/import", async (HttpRequest http, AssetImportService imports, CancellationToken ct) =>
{
    if (!http.HasFormContentType) return Results.BadRequest(new { error = "Expected form data." });
    const long importMax = 61L << 20;     // a song up to 60 MB (+ the form)
    var size = http.HttpContext.Features.Get<Microsoft.AspNetCore.Http.Features.IHttpMaxRequestBodySizeFeature>();
    if (size is { IsReadOnly: false }) size.MaxRequestBodySize = importMax;
    IFormCollection form;
    try { form = await http.ReadFormAsync(new FormOptions { MultipartBodyLengthLimit = importMax }, ct); }
    catch (InvalidDataException) { return Results.BadRequest(new { error = "The file is too big (max 60 MB)." }); }
    catch (BadHttpRequestException) { return Results.BadRequest(new { error = "The file is too big (max 60 MB)." }); }
    var file = form.Files["file"];
    if (file is not { Length: > 0 }) return Results.BadRequest(new { error = "Choose a file." });
    if (file.Length > 60L << 20) return Results.BadRequest(new { error = "The file is too big (max 60 MB)." });
    var tmp = Path.Combine(Path.GetTempPath(), "avs-upload-" + Guid.NewGuid().ToString("N")[..10] + Path.GetExtension(file.FileName));
    try
    {
        await using (var fs = File.Create(tmp)) await file.CopyToAsync(fs, ct);
        var tags = form["tags"].ToString().Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
        // ✏ redraw=1: the studio draws its own version of the photo / 3D model, only that drawing is kept
        bool redraw = form["redraw"].ToString() is "1" or "true" or "on";
        var r = await imports.ImportAsync(tmp, file.FileName, form["type"].ToString(), form["name"].ToString(),
            form["description"].ToString(), tags, ct, redraw);
        return Results.Ok(r);
    }
    catch (ArgumentException ex) { return Results.BadRequest(new { error = ex.Message }); }
    catch (ToolMissingException ex) { return Results.BadRequest(new { error = ex.Message }); }
    finally { try { File.Delete(tmp); } catch (IOException) { } }
});

// take one of your imports out of the library (videos made with it keep their record) / bring it back
app.MapPost("/api/assets/archive", (AssetArchiveRequest body, AssetLibrary lib) =>
{
    var d = lib.Get(body.Id ?? "");
    if (d is null) return Results.NotFound(new { error = "No such asset." });
    if (d.Asset.Source != AssetImportService.Source) return Results.BadRequest(new { error = "Only your imported files can be taken out." });
    if (d.Asset.Locked) return Results.Conflict(new { error = "It is locked (approved) – unlock it first." });
    lib.SetArchived(d.Asset.Id, body.Archived);
    return Results.Ok(lib.Get(d.Asset.Id)!.Asset);
});

// ✏ another name for a character or one of your imported files (the built-in places and objects are drawn by the
// studio's code under fixed names)
app.MapPost("/api/assets/rename", (AssetRenameRequest body, AssetLibrary lib, CharacterStore store) =>
{
    var name = Regex.Replace(body.Name ?? "", @"\s+", " ").Trim();
    if (name.Length is < 1 or > 40) return Results.BadRequest(new { error = "Type a name of 1 to 40 letters." });
    var d = lib.Get(body.Id ?? "");
    if (d is null) return Results.NotFound(new { error = "No such asset." });
    if (d.Asset.Locked) return Results.Conflict(new { error = "It is locked (approved) – unlock it first." });
    if (d.Asset.Id.StartsWith("char:", StringComparison.Ordinal))
    {
        var c = store.Get(d.Asset.Id["char:".Length..]);
        if (c is null) return Results.NotFound(new { error = "This character is not in the character list any more." });
        var other = store.All().FirstOrDefault(x => x.Id != c.Id && CharacterStore.Normalize(x.Name) == CharacterStore.Normalize(name));
        if (other is not null) return Results.Conflict(new { error = $"Another character is already called “{other.Name}”." });
        var changed = c.Clone();
        changed.Name = name;
        try { store.Save(changed); }
        catch (ArgumentException ex) { return Results.BadRequest(new { error = ex.Message }); }
        SyncCharactersQuietly(lib, store);
        return Results.Ok(lib.Get(d.Asset.Id)?.Asset);
    }
    if (d.Asset.Source != AssetImportService.Source)
        return Results.BadRequest(new { error = "Built-in places and objects are drawn by the studio under fixed names – they can't be renamed. Characters and your imported files can." });
    lib.Rename(d.Asset.Id, name);
    return Results.Ok(lib.Get(d.Asset.Id)!.Asset);
});

// 🏷 the words (English, Hindi, Bengali) that bring an asset into a story - for EVERY asset: one of yours, a built-in
// object or place, a character. "mine" = the words the user typed; "all" = with the studio's own words for it.
app.MapGet("/api/assets/tags", (string id, AssetLibrary lib) =>
{
    var d = lib.Get(id ?? "");
    if (d is null) return Results.NotFound(new { error = "No such asset." });
    bool own = d.Asset.Source == AssetImportService.Source;
    var all = d.Asset.Tags.Where(t => !AssetImportService.FilingTags.Contains(t)).ToList();
    // (for one of your own assets every word is yours to change; for the others only the ones you added)
    return Results.Ok(new { id = d.Asset.Id, code = d.Asset.Code, own, all, mine = own ? all : lib.UserTagsOf(d.Asset.Id) });
});

app.MapPost("/api/assets/tags", (Dictionary<string, string> body, AssetLibrary lib) =>
{
    var id = body is not null && body.TryGetValue("id", out var i) ? i : "";
    var d = lib.Get(id);
    if (d is null) return Results.NotFound(new { error = "No such asset." });
    if (d.Asset.Locked) return Results.Conflict(new { error = "It is locked (approved) – unlock it first." });
    var typed = (body!.TryGetValue("tags", out var t) ? t : "").Split(new[] { ',', ';', '،', '\n' }, StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
    if (typed.Sum(x => x.Length) > 600) return Results.BadRequest(new { error = "Too many words – keep it under 600 letters." });
    if (d.Asset.Source == AssetImportService.Source)
    {
        // one of your own: the typed list IS its list (the library's filing words and its name stay)
        lib.SetTags(id, typed.Concat(d.Asset.Tags.Where(AssetImportService.FilingTags.Contains)).Append(d.Asset.Name));
        lib.SetUserTags(id, typed);
    }
    else lib.SetUserTags(id, typed);      // a built-in one or a character: your words are added to the studio's own
    var a = lib.Get(id)!.Asset;
    return Results.Ok(new { id = a.Id, code = a.Code, all = a.Tags.Where(x => !AssetImportService.FilingTags.Contains(x)), mine = lib.UserTagsOf(id) });
});
// 🗑 delete from the library: a character (built-in ones go back to their original look) or one of your imported files
app.MapPost("/api/assets/delete", (AssetArchiveRequest body, AssetLibrary lib, CharacterStore store) =>
{
    var d = lib.Get(body.Id ?? "");
    if (d is null) return Results.NotFound(new { error = "No such asset." });
    if (d.Asset.Locked) return Results.Conflict(new { error = "It is locked (approved) – unlock it first." });
    if (d.Asset.Id.StartsWith("char:", StringComparison.Ordinal))
    {
        // (a built-in character that was never changed is removed from the gallery: CharacterStore.Delete hides it)
        if (!store.Delete(d.Asset.Id["char:".Length..]))
            return Results.BadRequest(new { error = "This character is not in the gallery any more." });
        SyncCharactersQuietly(lib, store);
        lib.SetArchived(d.Asset.Id, true);
        return Results.Ok(new { deleted = true });
    }
    // (your imported files, the scenes the studio kept, and built-in entries alike: out of the gallery list. The
    // built-in ones are drawn by code - a story that names them still shows them; ⚙ Settings → Clean up brings them back)
    lib.SetArchived(d.Asset.Id, true);
    return Results.Ok(new { deleted = true });
});

app.MapGet("/api/assets/files", (string id, AssetLibrary lib) =>
    Results.Ok(lib.Files(id).Select(f => new { f.Version, f.Role, url = "assetfiles/" + f.Path, f.Bytes })));

app.MapPost("/api/characters/preview", async (CharacterProfile body, string? style, PreviewService previews, ToolLocator tools,
    CancellationToken ct) =>
{
    style ??= Renderer2DService.StyleId;
    if (!Renderer2DService.Is2D(style) && tools.Blender is null)
        return Results.BadRequest(new { error = "Blender is not installed yet (see the status bar)." });
    if (Renderer2DService.Is2D(style) && tools.Python is null)
        return Results.BadRequest(new { error = "Python is not installed yet (see the status bar)." });
    try
    {
        if (string.IsNullOrWhiteSpace(body.Name)) body.Name = "Preview";
        return Results.Ok(new { url = await previews.CharacterAsync(body, style, ct) });
    }
    catch (Exception ex) when (ex is not OperationCanceledException)
    {
        return Results.BadRequest(new { error = ex.Message });
    }
});

// The installer may only be started by someone sitting at this PC. The custom header forces a CORS
// pre-flight, so another website open in the browser can't trigger it.
static bool LocalRequest(HttpContext c) =>
    c.Connection.RemoteIpAddress is { } ip && System.Net.IPAddress.IsLoopback(ip);

app.MapGet("/api/health", async (HttpContext http, HealthService health, InstallerService installer) =>
{
    var refresh = http.Request.Query.ContainsKey("refresh");
    var report = await health.GetAsync(refresh);
    return Results.Ok(report with
    {
        CanAutoInstall = installer.Supported && LocalRequest(http),
        CanInstallRealistic = report.RealisticMissing && installer.RealisticSupported && LocalRequest(http),
    });
});

// Deployment check (docs/DEPLOYMENT.md): which build runs, where its data is, whether the database is the configured SQL
// Server (or the SQLite fallback because the app pool may not log in) and whether App_Data is writable. Only from
// this PC - it shows folders.
app.MapGet("/api/about", (HttpContext http, AssetLibrary lib, StudioPaths p, IOptions<StudioOptions> o, JobStore store,
    CompareService cmp, IWebHostEnvironment env) =>
{
    if (!LocalRequest(http)) return Results.StatusCode(403);
    var asm = typeof(VideoJob).Assembly;
    var version = asm.GetCustomAttributes(typeof(System.Reflection.AssemblyInformationalVersionAttribute), false)
        .OfType<System.Reflection.AssemblyInformationalVersionAttribute>().FirstOrDefault()?.InformationalVersion ?? "?";
    bool writable;
    try
    {
        var probe = Path.Combine(p.OutputDir, ".write-test-" + Guid.NewGuid().ToString("N")[..6]);
        File.WriteAllText(probe, "ok");
        File.Delete(probe);
        writable = true;
    }
    catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { writable = false; }
    var jobs = store.All().ToList();
    return Results.Ok(new
    {
        version = version.Split('+')[0],
        built = File.GetLastWriteTimeUtc(asm.Location),
        environment = env.EnvironmentName,
        contentRoot = env.ContentRootPath,
        identity = Environment.UserName,
        database = lib.DbPath,
        usesSqlServer = lib.UsesSqlServer,
        sqlServerConfigured = !string.IsNullOrWhiteSpace(o.Value.DatabaseConnection),
        dataFolder = Path.GetDirectoryName(p.OutputDir),
        dataWritable = writable,
        references = cmp.References().Count,
        videos = new
        {
            finished = jobs.Count(j => j.Status == JobStatus.Completed),
            waiting = jobs.Count(j => j.Status == JobStatus.Queued),
            running = jobs.Count(j => j.Status == JobStatus.Running),
        },
    });
});

// "Realistic people": MPFB + human asset packs, no Administrator rights needed (also works under IIS)
app.MapPost("/api/install/realistic", (HttpContext http, InstallerService installer, HealthService health, ToolLocator tools) =>
{
    if (!LocalRequest(http) || http.Request.Headers["X-Studio-Action"] != "install")
        return Results.StatusCode(403);
    // installs into C:\Tools\BlenderExtensions, or into the website's App_Data when that is not writable (IIS)
    var (ok, message) = installer.StartRealistic("from the website", tools.ToolsFolder, tools.ExtensionsInstallDir);
    health.Invalidate();
    return ok ? Results.Ok(new { message }) : Results.BadRequest(new { error = message });
});

app.MapPost("/api/install/cancel", (HttpContext http, InstallerService installer, HealthService health) =>
{
    if (!LocalRequest(http) || http.Request.Headers["X-Studio-Action"] != "install")
        return Results.StatusCode(403);
    var (ok, message) = installer.Cancel();
    health.Invalidate();
    return ok ? Results.Ok(new { message }) : Results.BadRequest(new { error = message });
});

app.MapGet("/api/install", (HttpContext http, InstallerService installer) =>
    LocalRequest(http) ? Results.Ok(installer.Status()) : Results.StatusCode(403));

app.MapPost("/api/install", (HttpContext http, InstallerService installer, HealthService health) =>
{
    if (!LocalRequest(http) || http.Request.Headers["X-Studio-Action"] != "install")
        return Results.StatusCode(403);
    var (ok, message) = installer.Start("from the website");
    health.Invalidate();
    return ok ? Results.Ok(new { message }) : Results.BadRequest(new { error = message });
});

app.MapGet("/api/jobs", (JobStore store) =>
    Results.Ok(store.All().OrderByDescending(j => j.CreatedUtc).Take(60).Select(j => store.View(j, false))));

app.MapGet("/api/jobs/{id}", (string id, JobStore store) =>
    store.TryGet(id, out var job) ? Results.Ok(store.View(job, true)) : Results.NotFound());

// ---------------------------------------------------------------------------------- ✨ improve a finished video
app.MapGet("/api/jobs/{id}/versions", (string id, EnhanceService enh) => Results.Ok(enh.Versions(id)));
app.MapDelete("/api/jobs/{id}/versions/{n:int}", (string id, int n, EnhanceService enh) =>
    enh.DeleteVersion(id, n) ? Results.Ok() : Results.NotFound(new { error = "No such copy." }));
app.MapPost("/api/jobs/{id}/versions/{n:int}/restore", (string id, int n, EnhanceService enh) =>
    enh.RestoreVersion(id, n) ? Results.Ok() : Results.NotFound(new { error = "This copy is not in the trash any more." }));
app.MapPost("/api/jobs/{id}/enhance", (string id, EnhanceOptions body, JobStore store, EnhanceService enh) =>
{
    if (!store.TryGet(id, out var job) || job.Status != JobStatus.Completed)
        return Results.BadRequest(new { error = "Only finished videos can be improved." });
    try { return Results.Ok(new { id = enh.Start(id, job.DurationSeconds, body) }); }
    catch (Exception ex) when (ex is ArgumentException or ToolMissingException) { return Results.BadRequest(new { error = ex.Message }); }
});
// ---------------------------------------------------------------------------------- 🎬 DaVinci Resolve tab
// every video that can be improved there: your uploads + the finished videos this website made (+ their copies)
app.MapGet("/api/studio/videos", (StudioUploadService up, JobStore store, EnhanceService enh) => Results.Ok(new
{
    uploads = up.All().Select(u => new { key = u.Key, name = u.Name, url = u.Url, duration = u.Duration, hasAudio = u.HasAudio,
        size = u.Size, created = u.Created, versions = enh.Versions(u.Key) }),
    generated = store.All().Where(j => j.Status == JobStatus.Completed).OrderByDescending(j => j.CreatedUtc).Take(40)
        .Select(j => new { key = j.Id, name = j.Title, url = $"videos/{j.Id}.mp4", duration = j.DurationSeconds, hasAudio = true,
            created = j.CreatedUtc, thumb = j.ThumbnailUrl, versions = enh.Versions(j.Id) }),
}));
app.MapPost("/api/studio/upload", async (HttpContext http, StudioUploadService up) =>
{
    var size = http.Features.Get<Microsoft.AspNetCore.Http.Features.IHttpMaxRequestBodySizeFeature>();
    if (size is { IsReadOnly: false }) size.MaxRequestBodySize = StudioUploadService.MaxBytes;
    if (!http.Request.HasFormContentType) return Results.BadRequest(new { error = "Expected form data." });
    try
    {
        var form = await http.Request.ReadFormAsync(new FormOptions { MultipartBodyLengthLimit = StudioUploadService.MaxBytes }, http.RequestAborted);
        var file = form.Files["video"];
        if (file is null || file.Length == 0) return Results.BadRequest(new { error = "No video received." });
        await using var s = file.OpenReadStream();
        var u = await up.SaveAsync(file.FileName, s, http.RequestAborted);
        return Results.Ok(new { key = u.Key, name = u.Name, url = u.Url, duration = u.Duration, hasAudio = u.HasAudio });
    }
    catch (Exception) when (http.RequestAborted.IsCancellationRequested) { return Results.Empty; }   // ✕ Cancel: nothing kept
    catch (Exception ex) when (ex is InvalidDataException or BadHttpRequestException)
    { return Results.BadRequest(new { error = "The video is too big (max 1 GB)." }); }
    catch (Exception ex) when (ex is ArgumentException or ToolMissingException) { return Results.BadRequest(new { error = ex.Message }); }
});
app.MapDelete("/api/studio/uploads/{key}", (string key, StudioUploadService up) =>
    up.Delete(key) ? Results.Ok() : Results.NotFound(new { error = "No such video." }));
app.MapPost("/api/studio/{key}/enhance", (string key, EnhanceOptions body, StudioUploadService up, JobStore store, EnhanceService enh) =>
{
    try
    {
        if (StudioUploadService.IsKey(key))
        {
            var u = up.Get(key);
            if (u is null) return Results.NotFound(new { error = "This upload is gone – upload it again." });
            body.NoAudio = !u.HasAudio;
            return Results.Ok(new { id = enh.StartFile(key, u.File, u.Duration, body) });
        }
        if (!store.TryGet(key, out var job) || job.Status != JobStatus.Completed)
            return Results.BadRequest(new { error = "Only finished videos can be improved." });
        return Results.Ok(new { id = enh.Start(key, job.DurationSeconds, body) });
    }
    catch (Exception ex) when (ex is ArgumentException or ToolMissingException) { return Results.BadRequest(new { error = ex.Message }); }
});
app.MapGet("/api/enhance/{tid}",(string tid, EnhanceService enh) =>
    enh.Get(tid) is { } s ? Results.Ok(s) : Results.NotFound(new { error = "Unknown task." }));
app.MapPost("/api/enhance/{tid}/cancel", (string tid, EnhanceService enh) =>
    enh.Cancel(tid) ? Results.Ok() : Results.BadRequest(new { error = "Already finished." }));
app.MapGet("/api/luts", (EnhanceService enh) => Results.Ok(enh.Luts()));
app.MapPost("/api/luts", async (HttpRequest http, EnhanceService enh) =>
{
    var ct = http.HttpContext.RequestAborted;
    if (!http.HasFormContentType) return Results.BadRequest(new { error = "Expected form data." });
    try
    {
        var form = await http.ReadFormAsync(ct);
        var f = form.Files["lut"];
        if (f is null || f.Length == 0 || !f.FileName.EndsWith(".cube", StringComparison.OrdinalIgnoreCase))
            return Results.BadRequest(new { error = "Choose a .cube LUT file." });
        if (f.Length > 50_000_000) return Results.BadRequest(new { error = "The LUT file is too big." });
        await using var s = f.OpenReadStream();
        return Results.Ok(new { name = await enh.SaveLutAsync(f.FileName, s, ct), luts = enh.Luts() });
    }
    catch (Exception) when (ct.IsCancellationRequested)
    {
        return Results.Empty;   // "✕ Cancel": nothing was kept
    }
});

// ---------------------------------------------------------------------------------- 🎤 tell the story (speech -> text)
app.MapPost("/api/dictate", async (HttpContext http, DictationService dict, StudioPaths paths) =>
{
    var size = http.Features.Get<Microsoft.AspNetCore.Http.Features.IHttpMaxRequestBodySizeFeature>();
    if (size is { IsReadOnly: false }) size.MaxRequestBodySize = DictationService.MaxBytes;
    if (!http.Request.HasFormContentType) return Results.BadRequest(new { error = "Expected form data." });
    IFormCollection form;
    try { form = await http.Request.ReadFormAsync(new FormOptions { MultipartBodyLengthLimit = DictationService.MaxBytes }, http.RequestAborted); }
    catch (Exception) when (http.RequestAborted.IsCancellationRequested) { return Results.Empty; }
    catch (Exception ex) when (ex is InvalidDataException or BadHttpRequestException)
    { return Results.BadRequest(new { error = "The recording is too big (max 200 MB)." }); }
    var file = form.Files["audio"];
    if (file is null || file.Length < 200) return Results.BadRequest(new { error = "No recording received." });
    var dir = Path.Combine(paths.WorkDir, "dictate", Guid.NewGuid().ToString("N")[..12]);
    Directory.CreateDirectory(dir);
    var ext = Path.GetExtension(file.FileName);
    if (string.IsNullOrEmpty(ext) || ext.Length > 6) ext = ".webm";
    var path = Path.Combine(dir, "recording" + ext);
    await using (var fs = File.Create(path)) await file.CopyToAsync(fs);
    try { return Results.Ok(new { id = dict.Start(path, form["language"].ToString()) }); }
    catch (Exception ex) when (ex is ArgumentException or ToolMissingException)
    {
        try { Directory.Delete(dir, true); } catch (IOException) { }
        return Results.BadRequest(new { error = ex.Message });
    }
});
// the https port written by enable-phone-mic.ps1 (the 🎤 panel on http://<PC address> links to https://<PC address>:port)
app.MapGet("/api/https", (IWebHostEnvironment env) =>
{
    var f = Path.Combine(env.ContentRootPath, "App_Data", "https.json");
    try
    {
        if (File.Exists(f))
        {
            using var doc = System.Text.Json.JsonDocument.Parse(File.ReadAllText(f));
            if (doc.RootElement.TryGetProperty("port", out var p) && p.TryGetInt32(out var port))
                return Results.Ok(new { port, cert = File.Exists(Path.Combine(env.WebRootPath, "phone-certificate.cer")) });
        }
    }
    catch (Exception ex) when (ex is IOException or System.Text.Json.JsonException or UnauthorizedAccessException) { }
    return Results.Ok(new { port = 0, cert = false });
});
app.MapGet("/api/dictate/{id}",(string id, DictationService dict) =>
    dict.Get(id) is { } s ? Results.Ok(s) : Results.NotFound(new { error = "Unknown or expired recording." }));
app.MapPost("/api/dictate/{id}/cancel", (string id, DictationService dict) =>
    dict.Cancel(id) ? Results.Ok() : Results.BadRequest(new { error = "Already finished." }));

// ---------------------------------------------------------------------------------- DaVinci Resolve
app.MapGet("/api/resolve/status", (ResolveStudioService rs) => Results.Ok(rs.Status()));
// top bar "🎬 DaVinci Resolve": system check + semi-automatic install (installer from the Downloads folder)
app.MapGet("/api/resolve/setup", (HttpContext http, ResolveSetupService setup) =>
    LocalRequest(http) ? Results.Ok(setup.Status()) : Results.StatusCode(403));
app.MapPost("/api/resolve/setup/install", (HttpContext http, ResolveSetupService setup) =>
{
    if (!LocalRequest(http) || http.Request.Headers["X-Studio-Action"] != "install") return Results.StatusCode(403);
    try { setup.Start(); return Results.Ok(); }
    catch (InvalidOperationException ex) { return Results.BadRequest(new { error = ex.Message }); }
});
app.MapPost("/api/resolve/setup/cancel", (HttpContext http, ResolveSetupService setup) =>
{
    if (!LocalRequest(http) || http.Request.Headers["X-Studio-Action"] != "install") return Results.StatusCode(403);
    return setup.Cancel() ? Results.Ok() : Results.BadRequest(new { error = "Nothing to cancel – close the setup window itself." });
});
app.MapPost("/api/resolve/setup/open-downloads", (HttpContext http) =>
{
    if (!LocalRequest(http) || InstallerService.UnderIis) return Results.StatusCode(403);
    System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo("explorer.exe", $"\"{ResolveSetupService.DownloadsDir()}\"") { UseShellExecute = true });
    return Results.Ok();
});
app.MapPost("/api/resolve/probe", async (HttpContext http, ResolveStudioService rs, CancellationToken ct) =>
{
    if (!LocalRequest(http)) return Results.StatusCode(403);
    try { return Results.Ok(await rs.ProbeAsync(ct)); }
    catch (OperationCanceledException) when (ct.IsCancellationRequested) { return Results.Empty; }   // "✕ Cancel check"
});
app.MapGet("/api/resolve/script", (ResolveExportService rx) =>
    Results.File(System.Text.Encoding.UTF8.GetBytes(rx.LuaScript()), "text/plain", ResolveExportService.ScriptFileName));
app.MapPost("/api/resolve/install-script", (HttpContext http, ResolveExportService rx) =>
{
    if (!LocalRequest(http) || http.Request.Headers["X-Studio-Action"] != "install") return Results.StatusCode(403);
    try { return Results.Ok(new { path = rx.InstallScript() }); }
    catch (Exception ex) when (ex is InvalidOperationException or IOException or UnauthorizedAccessException)
    { return Results.BadRequest(new { error = ex.Message }); }
});
app.MapPost("/api/resolve/uninstall-script", (HttpContext http, ResolveExportService rx) =>
{
    if (!LocalRequest(http) || http.Request.Headers["X-Studio-Action"] != "install") return Results.StatusCode(403);
    try { return Results.Ok(new { removed = rx.UninstallScript() }); }
    catch (Exception ex) when (ex is InvalidOperationException or IOException or UnauthorizedAccessException)
    { return Results.BadRequest(new { error = ex.Message }); }
});
app.MapGet("/api/jobs/{id}/resolve", (string id, ResolveExportService rx) =>
{
    var dir = rx.PackageDir(id);
    return Results.Ok(new
    {
        ready = rx.HasPackage(id), folder = dir,
        timeline = rx.HasPackage(id) ? rx.MainTimeline(id) : null,
        sceneTimeline = rx.HasPackage(id) ? rx.SceneTimeline(id) : null,
        tracks = Directory.Exists(Path.Combine(dir, "voices"))
            ? Directory.EnumerateFiles(Path.Combine(dir, "voices"), "*.wav").Select(Path.GetFileNameWithoutExtension).ToList() : new List<string?>(),
        music = File.Exists(Path.Combine(dir, "music.wav")),
    });
});
// the package zip: made in the background (progress, ✕ Cancel), then saved by the browser
app.MapPost("/api/jobs/{id}/resolve/zip", (string id, ResolveExportService rx) =>
    rx.StartZip(id) is { } zid ? Results.Ok(new { id = zid })
        : Results.NotFound(new { error = "This video has no DaVinci Resolve package (videos made before this feature don't)." }));
app.MapGet("/api/resolve/zips/{zid}", (string zid, ResolveExportService rx) =>
    rx.ZipStatus(zid) is { } s ? Results.Ok(s) : Results.NotFound(new { error = "Unknown package." }));
app.MapPost("/api/resolve/zips/{zid}/cancel", (string zid, ResolveExportService rx) =>
    rx.CancelZip(zid) ? Results.Ok() : Results.BadRequest(new { error = "Already finished." }));
app.MapGet("/api/resolve/zips/{zid}/file", (string zid, JobStore store, ResolveExportService rx) =>
{
    if (rx.ZipFileOf(zid) is not { } z) return Results.NotFound(new { error = "The package is not ready (or was removed) – make it again." });
    var name = store.TryGet(z.JobId, out var job) ? job.Title : z.JobId;
    var safe = string.Concat(name.Select(ch => Path.GetInvalidFileNameChars().Contains(ch) ? '_' : ch));
    return Results.File(File.OpenRead(z.File), "application/zip", safe + " - DaVinci Resolve.zip", enableRangeProcessing: true);
});
app.MapPost("/api/jobs/{id}/resolve/send", (string id, ResolveExportService rx) =>
    rx.MarkLatest(id) is { } fcp ? Results.Ok(new { timeline = fcp }) : Results.NotFound(new { error = "No DaVinci Resolve package for this video." }));
app.MapPost("/api/jobs/{id}/resolve/studio", (string id, ResolveStudioRequest body, HttpContext http, JobStore store,
    ResolveExportService rx, ResolveStudioService rs, EnhanceService enh) =>
{
    if (!LocalRequest(http)) return Results.StatusCode(403);
    if (!rx.HasPackage(id)) return Results.BadRequest(new { error = "No DaVinci Resolve package for this video." });
    var fcp = rx.MainTimeline(id)!;
    var lut = string.IsNullOrEmpty(body.Lut) ? null : Path.Combine(enh.LutDir, body.Lut + ".cube");
    if (lut != null && !File.Exists(lut)) return Results.BadRequest(new { error = "LUT not found." });
    try
    {
        var title = store.TryGet(id, out var job) ? job.Title : id;
        return Results.Ok(new { id = rs.Start(id, fcp, title, body.Action ?? "open", lut, body.Drx, body.Preset) });
    }
    catch (Exception ex) when (ex is ArgumentException or ToolMissingException) { return Results.BadRequest(new { error = ex.Message }); }
});
app.MapGet("/api/resolve/tasks/{tid}", (string tid, ResolveStudioService rs) =>
    rs.Get(tid) is { } s ? Results.Ok(s) : Results.NotFound(new { error = "Unknown task." }));
app.MapPost("/api/resolve/tasks/{tid}/cancel", (string tid, ResolveStudioService rs) =>
    rs.Cancel(tid) ? Results.Ok() : Results.BadRequest(new { error = "Already finished." }));

// pause / continue / stop a video that is being made (or waiting in the queue)
// ---- character identity (Phase 3): what a video used, re-render with the same characters, where an asset is used
app.MapGet("/api/jobs/{id}/characters", (string id, AssetLibrary lib) =>
    lib.GetProject(id) is { } p
        ? Results.Ok(p)
        : Results.NotFound(new { error = "This video was made before the studio recorded which character versions a video uses." }));

app.MapGet("/api/assets/usage", (string id, AssetLibrary lib) => Results.Ok(lib.UsageOf(id)));

// ---- 🩺 video enhancement assistant: inspect → findings → before / after preview → a new improved copy
app.MapPost("/api/jobs/{id}/assist", (string id, JobStore store, EnhanceAssistant assist) =>
{
    if (!store.TryGet(id, out var job) || job.Status != JobStatus.Completed)
        return Results.BadRequest(new { error = "Only a finished video can be checked." });
    var run = assist.Start(job);
    return Results.Ok(new { run.Status, run.Message });
});

app.MapGet("/api/jobs/{id}/assist", (string id, JobStore store, EnhanceAssistant assist) =>
{
    if (!store.TryGet(id, out _)) return Results.NotFound(new { error = "No such video." });
    var run = assist.Get(id);
    var report = assist.Saved(id);
    if (run is not null && run.Status != "done") return Results.Ok(new { status = run.Status, message = run.Message, error = run.Error, report = (AssistReport?)null });
    return Results.Ok(new { status = report is null ? "none" : "done", message = "", error = (string?)null, report });
});

app.MapGet("/api/jobs/{id}/assist/preview/{fid}", async (string id, string fid, EnhanceAssistant assist, CancellationToken ct) =>
{
    var f = assist.Saved(id)?.Findings.FirstOrDefault(x => x.Id == fid);
    if (f is null) return Results.NotFound(new { error = "Check the video again – this finding is not there any more." });
    try
    {
        var file = await assist.PreviewAsync(id, f, ct);
        return Results.Ok(new { url = $"videos/{id}.assist/{Path.GetFileName(file)}?v={File.GetLastWriteTimeUtc(file).Ticks}" });
    }
    catch (Exception ex) when (ex is ArgumentException or InvalidOperationException or ToolMissingException)
    {
        return Results.BadRequest(new { error = ex.Message });
    }
});

app.MapPost("/api/jobs/{id}/assist/apply", (string id, AssistApplyRequest body, JobStore store, EnhanceAssistant assist) =>
{
    if (!store.TryGet(id, out var job) || job.Status != JobStatus.Completed) return Results.BadRequest(new { error = "Only a finished video." });
    var report = assist.Saved(id);
    if (report is null) return Results.BadRequest(new { error = "Check the video first." });
    var chosen = report.Findings.Where(f => body.Ids?.Contains(f.Id) == true).ToList();
    if (chosen.Count == 0) return Results.BadRequest(new { error = "Tick at least one fix." });
    try { return Results.Ok(new { taskId = assist.Apply(job, chosen) }); }
    catch (ArgumentException ex) { return Results.BadRequest(new { error = ex.Message }); }
    catch (ToolMissingException ex) { return Results.BadRequest(new { error = ex.Message }); }
});

// ---- DaVinci Resolve module: colour presets (real .cube LUTs), "OPEN PROJECT IN DAVINCI RESOLVE"
app.MapGet("/api/resolve/presets", (string? job, JobStore store, StudioPaths p) =>
{
    object? suggestion = null;
    if (job is not null && store.TryGet(job, out var j) && SceneRerender.HasKit(p.OutputDir, job))
    {
        try
        {
            var (story, _, _, _) = SceneRerender.LoadKit(SceneRerender.KitDir(p.OutputDir, job));
            var (preset, why) = ColorPresets.Suggest(story.Scenes.Select(s => (s.Background, s.Time)), j.Request.Style);
            suggestion = new { id = preset.Id, preset.Name, why };
        }
        catch (Exception ex) when (ex is IOException or System.Text.Json.JsonException or InvalidOperationException) { }
    }
    return Results.Ok(new
    {
        presets = ColorPresets.All.Select(x => new { id = x.Id, name = x.Name, use = x.Use, file = ColorPresets.FileName(x) }),
        suggestion,
    });
});

app.MapPost("/api/resolve/luts", (ResolveOpenService open) =>
{
    var (n, resolveDir, error) = open.InstallLuts();
    return Results.Ok(new { count = n, resolveDir, error });
});

app.MapPost("/api/jobs/{id}/resolve-open", (string id, ResolveOpenRequest body, JobStore store, ResolveOpenService open) =>
{
    if (!store.TryGet(id, out var job) || job.Status != JobStatus.Completed)
        return Results.BadRequest(new { error = "Only a finished video can be opened in DaVinci Resolve." });
    return Results.Ok(open.Prepare(id, body.Preset));
});

// ---- comparison with the reference videos (Phase 9): measured, offline, rule-based
app.MapGet("/api/compare/references", (CompareService cmp) => Results.Ok(cmp.ListReferences()));

app.MapPost("/api/jobs/{id}/compare", (string id, CompareStart body, JobStore store, CompareService cmp, StudioPaths p) =>
{
    if (!store.TryGet(id, out var job) || job.Status != JobStatus.Completed)
        return Results.BadRequest(new { error = "Only a finished video can be compared." });
    var mp4 = Path.Combine(p.OutputDir, id + ".mp4");
    if (!File.Exists(mp4)) return Results.BadRequest(new { error = "The video file is gone." });
    var reference = string.IsNullOrWhiteSpace(body.Reference) ? "style:" + job.Request.Style : body.Reference.Trim();
    try
    {
        cmp.ResolveReferences(reference);
        var run = cmp.Start(id, mp4, reference);
        return Results.Ok(new { reference, run.Status, run.Message });
    }
    catch (ArgumentException ex)
    {
        return Results.BadRequest(new { error = ex.Message });
    }
});

app.MapGet("/api/jobs/{id}/compare", (string id, string? reference, JobStore store, CompareService cmp) =>
{
    if (!store.TryGet(id, out var job)) return Results.NotFound(new { error = "No such video." });
    var r = string.IsNullOrWhiteSpace(reference) ? "style:" + job.Request.Style : reference.Trim();
    var run = cmp.Get(id, r);
    if (run is not null)
        return Results.Ok(new { reference = r, run.Status, run.Message, run.Error, report = run.Report });
    var saved = cmp.Saved(id, r);
    return saved is null
        ? Results.Ok(new { reference = r, status = "none", message = "", error = (string?)null, report = (CompareReport?)null })
        : Results.Ok(new { reference = r, status = "done", message = "", error = (string?)null, report = saved });
});

// ---- quality report of a video (Phase 8)
app.MapGet("/api/jobs/{id}/qc", (string id, AssetLibrary lib, StudioPaths p) =>
{
    var json = lib.GetQc(id);
    if (json is null)
    {
        var file = Path.Combine(p.OutputDir, id + ".qc.json");      // (saved next to the video too)
        if (Regex.IsMatch(id, "^[0-9a-z-]+$") && File.Exists(file)) json = File.ReadAllText(file);
    }
    return json is null
        ? Results.NotFound(new { error = "This video has no quality report (videos are checked from now on)." })
        : Results.Content(json, "application/json");
});

app.MapPost("/api/jobs/{id}/rerender", async (string id, RerenderRequest body, JobStore store, JobQueue queue, AssetLibrary lib) =>
{
    if (!store.TryGet(id, out var old)) return Results.NotFound(new { error = "No such video." });
    if (old.Status is JobStatus.Queued or JobStatus.Running)
        return Results.BadRequest(new { error = "This video is still being made." });
    // a copy of the original request (same script, style, language, voices, music, looks ...)
    var req = System.Text.Json.JsonSerializer.Deserialize<VideoRequest>(System.Text.Json.JsonSerializer.Serialize(old.Request))!;
    bool same = !string.Equals(body.Characters, "latest", StringComparison.OrdinalIgnoreCase);
    req.PinnedCharacters = new(StringComparer.OrdinalIgnoreCase);
    if (same)
    {
        var project = lib.GetProject(id);
        if (project is null)
            return Results.BadRequest(new { error = "This video was made before character versions were recorded – re-render it with today's characters instead." });
        req.PinnedCharacters = lib.PinsFor(id);
    }
    if (req.MusicPath is not null && !File.Exists(req.MusicPath)) req.MusicPath = null;
    if (req.BackgroundImagePath is not null && !File.Exists(req.BackgroundImagePath)) req.BackgroundImagePath = null;
    req.RerenderOf = id;
    var baseTitle = Regex.Replace(req.Title ?? "My cartoon", @"\s*\(re-render[^)]*\)$", "");
    req.Title = (baseTitle + (same ? " (re-render, same characters)" : " (re-render, latest characters)"));
    if (req.Title.Length > 120) req.Title = req.Title[..120];
    var newId = DateTime.Now.ToString("yyyyMMdd-HHmmss") + "-" + Guid.NewGuid().ToString("N")[..6];
    var job = store.Create(newId, req);
    job.AddLog(same
        ? $"Re-render of {id} with the same character versions ({req.PinnedCharacters.Count} character(s) pinned)."
        : $"Re-render of {id} with today's characters.");
    await queue.EnqueueAsync(newId);
    return Results.Ok(job.ToView(true));
});

// ---- re-render one scene (Phase 8): the scenes of a finished video, and drawing one of them again with changes
app.MapGet("/api/jobs/{id}/scenes", (string id, JobStore store, StudioPaths p) =>
{
    if (!store.TryGet(id, out var job)) return Results.NotFound(new { error = "No such video." });
    bool kit = SceneRerender.HasKit(p.OutputDir, id) && File.Exists(Path.Combine(p.OutputDir, id + ".mp4"));
    if (!kit)
        return Results.Ok(new { canChange = false, reason = "This video was made before single scenes could be re-rendered – re-render the whole video instead.",
            scenes = Array.Empty<object>() });
    var (story, meta, _, _) = SceneRerender.LoadKit(SceneRerender.KitDir(p.OutputDir, id));
    return Results.Ok(new
    {
        canChange = job.Status == JobStatus.Completed,
        reason = job.Status == JobStatus.Completed ? null : "The video is not finished.",
        fps = meta.Fps,
        scenes = story.Scenes.Select(s => new
        {
            index = s.Index, start = Math.Round(s.Start, 2), end = Math.Round(s.End, 2), background = s.Background, time = s.Time,
            props = SceneRerender.PropsText(s.Props),
            cast = s.Cast.Select(c => new { id = c.Id, name = story.Characters.TryGetValue(c.Id, out var cp) ? cp.Name : c.Id, action = c.Action }),
            lines = s.Lines.Select(l => new { speaker = l.SpeakerName, text = l.Text }),
        }),
        backgrounds = Catalog.Backgrounds, times = Catalog.Times, actions = Catalog.Actions,
    });
});

app.MapPost("/api/jobs/{id}/scenes/{n:int}/rerender", async (string id, int n, SceneChange body, JobStore store, JobQueue queue,
    AssetLibrary lib, StudioPaths p) =>
{
    if (!store.TryGet(id, out var old)) return Results.NotFound(new { error = "No such video." });
    if (old.Status != JobStatus.Completed) return Results.BadRequest(new { error = "Only finished videos can be changed." });
    if (!SceneRerender.HasKit(p.OutputDir, id) || !File.Exists(Path.Combine(p.OutputDir, id + ".mp4")))
        return Results.BadRequest(new { error = "This video was made before single scenes could be re-rendered – re-render the whole video instead." });
    body.Scene = n - 1;   // the page counts scenes from 1
    try
    {
        // check the changes now (a wrong place / movement is reported at once, not after the video is queued)
        var (story, _, _, kitCues) = SceneRerender.LoadKit(SceneRerender.KitDir(p.OutputDir, id));
        SceneRerender.Apply(story, body);
        if (body.Mouth is not null)
        {
            // 👄 mouth shapes set by hand: checked now, kept only inside this scene
            if (kitCues is null) return Results.BadRequest(new { error = "This video has no mouth-shape file – its mouth timing cannot be set by hand." });
            body.Mouth = MouthEdit.Clean(body.Mouth, story.Scenes[body.Scene].Start, story.Scenes[body.Scene].End);
        }
    }
    catch (ArgumentException ex) { return Results.BadRequest(new { error = ex.Message }); }

    var req = System.Text.Json.JsonSerializer.Deserialize<VideoRequest>(System.Text.Json.JsonSerializer.Serialize(old.Request))!;
    req.RerenderOf = id;
    req.SceneChange = body;
    // the same character versions as the video (the kit has their looks; the project record notes the versions)
    try { req.PinnedCharacters = lib.PinsFor(id); } catch (Exception) { req.PinnedCharacters = new(StringComparer.OrdinalIgnoreCase); }
    var baseTitle = Regex.Replace(req.Title ?? "My cartoon", @"(\s*\((re-render|scene \d+ changed)[^)]*\))+$", "");
    req.Title = $"{baseTitle} (scene {n} changed)";
    if (req.Title.Length > 120) req.Title = req.Title[..120];
    var newId = DateTime.Now.ToString("yyyyMMdd-HHmmss") + "-" + Guid.NewGuid().ToString("N")[..6];
    var job = store.Create(newId, req);
    job.AddLog($"Scene {n} of {id} is drawn again; the rest of the video is kept.");
    await queue.EnqueueAsync(newId);
    return Results.Ok(job.ToView(true));
});

app.MapPost("/api/jobs/{id}/{action}", (string id, string action, JobStore store) =>
{
    if (!store.TryGet(id, out var job)) return Results.NotFound();
    bool ok = action switch
    {
        "pause" => job.Pause(),
        "resume" => job.Resume(),
        "stop" => job.Stop(),
        _ => false,
    };
    if (ok && action == "stop" && job.Status == JobStatus.Queued)
    {
        job.MarkStopped();   // not started yet: stopped at once
        store.Persist(job);
    }
    return ok ? Results.Ok(store.View(job, false))
        : Results.BadRequest(new { error = action == "stop" ? "This video cannot be stopped now." : $"This video cannot {action} now." });
});

app.MapDelete("/api/jobs/{id}", (string id, JobStore store) =>
    store.Delete(id) ? Results.Ok() : Results.BadRequest(new { error = "Only finished videos can be deleted." }));
// "↺ Undo" of a video delete (the files wait an hour in the trash)
app.MapPost("/api/trash/{id}/restore", (string id, JobStore store) =>
    store.Undelete(id) ? Results.Ok() : Results.NotFound(new { error = "This video is not in the trash any more (it is emptied after an hour)." }));

// Upload a face photo for a character (the page crops it into a round PNG first)
app.MapPost("/api/characters/photo", async (HttpRequest http, CharacterStore store) =>
{
    if (!http.HasFormContentType) return Results.BadRequest(new { error = "Expected form data." });
    var form = await http.ReadFormAsync();
    var file = form.Files["photo"];
    if (file is null || file.Length == 0) return Results.BadRequest(new { error = "No photo received." });
    using var ms = new MemoryStream();
    await file.CopyToAsync(ms);
    try
    {
        var id = store.SavePhoto(ms.ToArray());
        return Results.Ok(new { photo = id, url = $"charphotos/{id}.png" });
    }
    catch (ArgumentException ex)
    {
        return Results.BadRequest(new { error = ex.Message });
    }
});

// Upload your own 3D model for a character (.glb / .gltf / .fbx, e.g. rigged in Mixamo)
app.MapPost("/api/characters/model", async (HttpContext http, CharacterStore store) =>
{
    var size = http.Features.Get<Microsoft.AspNetCore.Http.Features.IHttpMaxRequestBodySizeFeature>();
    if (size is { IsReadOnly: false }) size.MaxRequestBodySize = CharacterStore.MaxModelBytes + 1024 * 1024;
    if (!http.Request.HasFormContentType) return Results.BadRequest(new { error = "Expected form data." });
    IFormCollection form;
    try
    {
        form = await http.Request.ReadFormAsync(new FormOptions { MultipartBodyLengthLimit = CharacterStore.MaxModelBytes + 1024 * 1024 },
            http.RequestAborted);
    }
    catch (Exception ex) when (ex is InvalidDataException or BadHttpRequestException)
    {
        return Results.BadRequest(new { error = "The 3D model is too big (max 150 MB)." });
    }
    var file = form.Files["model"];
    if (file is null || file.Length == 0) return Results.BadRequest(new { error = "No 3D model received." });
    using var ms = new MemoryStream();
    await file.CopyToAsync(ms);
    try
    {
        var name = store.SaveModel(ms.ToArray(), file.FileName);
        return Results.Ok(new { model = name });
    }
    catch (ArgumentException ex)
    {
        return Results.BadRequest(new { error = ex.Message });
    }
});

// "Make the character from a photo": any photo (face or whole body). Runs in the background, the page polls
// (the first time MediaPipe is installed, which takes longer than an IIS request may last).
app.MapPost("/api/characters/analyze", async (HttpRequest http, PhotoAnalysisService analysis) =>
{
    if (!http.HasFormContentType) return Results.BadRequest(new { error = "Expected form data." });
    var form = await http.ReadFormAsync();
    var file = form.Files["photo"];
    if (file is null || file.Length == 0) return Results.BadRequest(new { error = "No photo received." });
    if (file.Length > PhotoAnalysisService.MaxBytes)
        return Results.BadRequest(new { error = "The photo is too big (max 20 MB)." });
    using var ms = new MemoryStream();
    await file.CopyToAsync(ms);
    try
    {
        return Results.Ok(new { id = analysis.Start(ms.ToArray()) });
    }
    catch (Exception ex) when (ex is ArgumentException or ToolMissingException)
    {
        return Results.BadRequest(new { error = ex.Message });
    }
});

app.MapGet("/api/characters/analyze/{id}", (string id, PhotoAnalysisService analysis) =>
    analysis.Get(id) is { } a ? Results.Ok(a) : Results.NotFound(new { error = "Unknown or expired analysis." }));

app.MapPost("/api/characters/analyze/{id}/cancel", (string id, PhotoAnalysisService analysis) =>
    analysis.Cancel(id) ? Results.Ok() : Results.BadRequest(new { error = "This photo is already done." }));

static Dictionary<string, LookOverride> ReadLooks(string json)
{
    var empty = new Dictionary<string, LookOverride>(StringComparer.OrdinalIgnoreCase);
    if (string.IsNullOrWhiteSpace(json) || json.Length > 50_000) return empty;
    try
    {
        var d = System.Text.Json.JsonSerializer.Deserialize<Dictionary<string, LookOverride>>(json,
            new System.Text.Json.JsonSerializerOptions { PropertyNameCaseInsensitive = true });
        return d is null ? empty : new Dictionary<string, LookOverride>(d.Where(kv => kv.Value is not null), StringComparer.OrdinalIgnoreCase);
    }
    catch (System.Text.Json.JsonException)
    {
        return empty;
    }
}

// The form → a VideoRequest (shared by "create video" and "preview scene")
static VideoRequest ReadRequest(IFormCollection form)
{
    string F(string key, string fallback)
    {
        var v = form[key].ToString().Trim();
        return string.IsNullOrEmpty(v) ? fallback : v;
    }
    string Pick(string key, string fallback, IEnumerable<string> allowed)
    {
        var v = F(key, fallback).ToLowerInvariant();
        return allowed.Contains(v) ? v : fallback;
    }

    var language = F("language", "hi-IN");
    if (!Catalog.Has(Catalog.Languages, language)) language = "hi-IN";
    var bgColor = F("bgColor", "#8ecae6");
    if (!Regex.IsMatch(bgColor, "^#[0-9a-fA-F]{6}$")) bgColor = "#8ecae6";

    var req = new VideoRequest
    {
        Title = F("title", "My cartoon"),
        Language = language,
        TtsEngine = Pick("ttsEngine", "edge", new[] { "edge", "edgechat", "google", "studio", "azure", "myvoice", "indicparler" }),
        Voice = Pick("voice", "auto", Catalog.Voices.Select(x => x.Id)),
        NarratorVoice = Pick("narratorVoice", "female", Catalog.VoiceIds),
        Character = Pick("character", "auto", Catalog.Characters.Select(x => x.Id).Append("auto")),
        Background = Pick("background", "auto", Catalog.Backgrounds.Select(x => x.Id).Append("auto")),
        Action = Pick("action", "auto", Catalog.Actions.Select(x => x.Id).Append("auto")),
        BgColor = bgColor,
        Aspect = Pick("aspect", "landscape", Catalog.Aspects),
        Quality = Pick("quality", "fullhd", Catalog.Qualities),
        Fps = int.TryParse(form["fps"], out var fpsAsked) && Catalog.FrameRates.Contains(fpsAsked) ? fpsAsked : 24,
        Codec = Pick("codec", "h264", Catalog.Codecs),
        Style = Pick("style", Renderer2DService.StyleId, Catalog.Styles.Select(x => x.Id)),
        MusicMode = Pick("musicMode", "dance", new[] { "dance", "background" }),
        MusicStart = double.TryParse(form["musicStart"], System.Globalization.NumberStyles.Float,
            System.Globalization.CultureInfo.InvariantCulture, out var ms) ? Math.Max(0, ms) : 0,
        MusicVolume = int.TryParse(form["musicVolume"], out var mv) ? Math.Clamp(mv, 5, 100) : 80,
        // ✨ finishing touch: on unless the form says "off" (a hidden field carries "off" when the box is unticked)
        Polish = !string.Equals(form["polish"].ToString(), "off", StringComparison.OrdinalIgnoreCase),
        MovingWater = !string.Equals(form["water"].ToString(), "off", StringComparison.OrdinalIgnoreCase),
        // 🔊 cartoon sound effects: on unless the form says "off" (same hidden-field trick)
        SoundEffects = !string.Equals(form["sfx"].ToString(), "off", StringComparison.OrdinalIgnoreCase),
        // 🔊 each kind of sound has its own tick ("sfx_steps" … "sfx_sleep"); 🎶 the rhyme tune: auto / on / off
        SfxOff = SfxService.Groups.Where(g => string.Equals(form["sfx_" + g].ToString(), "off", StringComparison.OrdinalIgnoreCase)).ToList(),
        RhymeMusic = form["rhymeMusic"].ToString() is "on" or "off" ? form["rhymeMusic"].ToString() : "auto",
        // 🎭 emotion in the voices: on unless the form says "off" (same hidden-field trick)
        VoiceEmotion = !string.Equals(form["emotion"].ToString(), "off", StringComparison.OrdinalIgnoreCase),
        // 🎙 your recorded lines take each character's kind of voice (man / woman / child / old): on unless "off"
        FitRecordings = !string.Equals(form["fitRecordings"].ToString(), "off", StringComparison.OrdinalIgnoreCase),
        // 🎼 background score: on unless "off"
        Score = !string.Equals(form["score"].ToString(), "off", StringComparison.OrdinalIgnoreCase),
        // 🎵 the mood of the studio's music: auto (by scene) or your own choice for the whole video
        ScoreMood = Pick("scoreMood", "auto", VideoPipeline.ScoreMoods),
        ScoreVolume = int.TryParse(form["scoreVolume"], out var sv) ? Math.Clamp(sv, 0, 250) : 100,
        // 🎬 separate layers for DaVinci Resolve: off unless ticked
        Layers = form["layers"].ToString().Split(',').Contains("on"),
        // 🎥 depth & light with Blender afterwards (a copy; off unless ticked)
        BlenderDepth = form["blenderDepth"].ToString().Split(',').Contains("on"),
        // per-video looks {name: {hair, hairColor, outfit, top, bottom, accent, extras, size}}
        Looks = ReadLooks(form["looks"].ToString()),
        // characters of a pasted story that are not in the library yet: {name: body} ("Ramu": "man", "Ox": "cow")
        StandIns = ReadStandIns(form["standins"].ToString()),
        // whole-video length in minutes (0 / empty = as long as the script needs), max 3 hours
        TargetSeconds = double.TryParse(form["targetMinutes"].ToString().Replace(',', '.'), System.Globalization.NumberStyles.Float,
            System.Globalization.CultureInfo.InvariantCulture, out var tm) ? Math.Clamp(tm, 0, 180) * 60 : 0,
        Explanation = F("explanation", ""),
        Script = form["script"].ToString(),
    };
    // 📌 a story from the story library: where it was collected from (one line of text, kept with the video)
    var storySource = Regex.Replace(F("storySource", ""), @"\s+", " ");
    req.StorySource = storySource.Length > 1500 ? storySource[..1500] : storySource;
    req.TightPauses = form["tightPauses"].ToString().Split(',').Contains("on");   // ⏱ "no gaps" between lines and scenes
    if (req.Title.Length > 120) req.Title = req.Title[..120];
    // 🎞 the chosen card carries your own sample video and is not a 2D type: the video is drawn by the 2D engine in
    // the look of that sample (only the 2D engine can follow a sample video) - Services/StyleSampleStore.DrawnAs
    if (StyleSampleStore.DrawnAs(req.Style) is { } drawnAs)
    {
        req.SampleOf = req.Style;
        req.Style = drawnAs;
    }
    // 🎞 "auto" frame rate = the frame rate of the reference videos of this type (30 night story, 25 folk tale / comic)
    // (also when the request carries no "fps" at all, or one the studio does not have - Catalog.ResolveFps)
    req.Fps = Catalog.ResolveFps(form["fps"].ToString(), req.Style);
    // 🎞 how often the characters get a new drawing; ⚠ warning card; 🌅 ending; 🏷 channel logo corner and name
    req.AnimationStep = Pick("animationStep", "auto", Catalog.AnimationSteps);
    req.Disclaimer = Pick("disclaimer", "auto", Catalog.OnOffAuto);
    req.Outro = Pick("outro", "auto", Catalog.OnOffAuto);
    req.LogoCorner = Pick("logoCorner", "auto", Catalog.LogoCorners);
    var disc = F("disclaimerText", "");
    req.DisclaimerText = disc.Length > 600 ? disc[..600] : disc;
    var chan = Regex.Replace(F("channelName", ""), @"\s+", " ");
    req.ChannelName = chan.Length > 60 ? chan[..60] : chan;
    return req;
}

static Dictionary<string, string> ReadStandIns(string json)
{
    var map = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
    if (string.IsNullOrWhiteSpace(json)) return map;
    try
    {
        var raw = System.Text.Json.JsonSerializer.Deserialize<Dictionary<string, string>>(json) ?? new();
        foreach (var (name, b) in raw.Take(40))
            if (name.Trim().Length is > 0 and <= 40 && Catalog.IsBase(b)) map[name.Trim()] = b;
    }
    catch (System.Text.Json.JsonException) { /* ignore a broken field */ }
    return map;
}

// ---- Phase 4: a story written as prose → a storyboard to check and edit (rules + word lists, no AI service)
app.MapPost("/api/story/draft", (StoryDraftRequest body, CharacterStore characters, IOptions<StudioOptions> opt) =>
{
    var text = body.Text ?? "";
    if (text.Trim().Length == 0) return Results.BadRequest(new { error = "Write or paste a story first." });
    if (text.Length > opt.Value.MaxScriptCharacters * 2)
        return Results.BadRequest(new { error = $"The story is too long (at most {opt.Value.MaxScriptCharacters * 2} letters) – split it into parts." });
    if (Regex.IsMatch(text, @"\[\s*(bg|cast|time|props)\s*[:=]", RegexOptions.IgnoreCase))
        return Results.BadRequest(new { error = "This is already a script with [tags] – paste it into ✍ Script text instead." });
    try { return Results.Ok(StoryToScenes.Draft(text, characters.All(), body.Narrator)); }
    catch (ArgumentException ex) { return Results.BadRequest(new { error = ex.Message }); }
});

app.MapPost("/api/preview-scene", async (HttpRequest http, PreviewService previews, ToolLocator tools,
    IOptions<StudioOptions> opt, AssetImportService imports, CancellationToken ct) =>
{
    if (!http.HasFormContentType) return Results.BadRequest(new { error = "Expected form data." });
    var form = await http.ReadFormAsync(ct);
    var req = ReadRequest(form);
    req.Imports = imports.ForVideo();
    if (!Renderer2DService.Is2D(req.Style) && tools.Blender is null)
        return Results.BadRequest(new { error = "Blender is not installed yet (see the status bar)." });
    if (string.IsNullOrWhiteSpace(req.Script) || ScenePlanner.SpokenLength(req.Script) > opt.Value.MaxScriptCharacters)
        return Results.BadRequest(new { error = "The script is empty or too long." });
    // (an uploaded background picture is only used in the real video; the preview shows a plain colour)
    int.TryParse(form["sceneIndex"], out var index);
    try
    {
        return Results.Ok(new { url = await previews.SceneAsync(req, index, ct) });
    }
    catch (Exception ex) when (ex is not OperationCanceledException)
    {
        return Results.BadRequest(new { error = ex.Message });
    }
});

// Check a script without making a video: which scenes, characters, objects and lines were understood
app.MapPost("/api/plan", async (HttpRequest http, CharacterStore characters) =>
{
    if (!http.HasFormContentType) return Results.BadRequest(new { error = "Expected form data." });
    var req = ReadRequest(await http.ReadFormAsync());
    await ScenePlanner.LookUpUnknownWordsAsync(req, characters);   // 🌐 words the lists do not know (WordLookup)
    var plan = ScenePlanner.Plan(req, characters);
    return Results.Ok(new
    {
        notes = plan.Notes,
        scenes = plan.Scenes.Select(s => new
        {
            s.Background, s.Time,
            auto = new { bg = s.AutoBg, time = s.AutoTime, cast = s.AutoCast, props = s.AutoProps, group = s.AutoFormation },
            group = s.Formation == "circle",
            props = s.Props.Select(p => p.Name + (p.Count > 1 ? "×" + p.Count : "")),
            cast = s.Cast.Select(c => new { name = plan.Characters[c.Id].Name, c.Action, @base = plan.Characters[c.Id].Base }),
            lines = s.Lines.Select(l => new { speaker = l.SpeakerName, l.Action, l.Voice, text = l.Text }),
        }),
    });
});

app.MapPost("/api/jobs", async (HttpRequest http, JobStore store, JobQueue queue, StudioPaths p,
    IOptions<StudioOptions> opt, ToolLocator tools, CharacterStore characters, AssetImportService imports) =>
{
    if (!http.HasFormContentType) return Results.BadRequest(new { error = "Expected form data." });
    var form = await http.ReadFormAsync();
    var req = ReadRequest(form);
    // your imported places / objects / songs at their current version - saved with the video (a re-render uses the same)
    req.Imports = imports.ForVideo();

    if (string.IsNullOrWhiteSpace(req.Script))
        return Results.BadRequest(new { error = "Please write the story / dialogue in the Script box." });
    if (ScenePlanner.SpokenLength(req.Script) > opt.Value.MaxScriptCharacters)
        return Results.BadRequest(new { error = $"The story is too long for one video: its words are {ScenePlanner.SpokenLength(req.Script)} characters, " +
            $"{opt.Value.MaxScriptCharacters} at most (the settings of the scene cards are not counted). Make it in two parts, or shorten some lines." });
    if (req.TtsEngine == "google" && string.IsNullOrWhiteSpace(opt.Value.GoogleTtsApiKey))
        return Results.BadRequest(new { error = "Google TTS needs its API key: add it under ⚙ Settings (API keys) at the top of the page. Or choose Microsoft Edge voices." });
    if (req.TtsEngine == "azure" && string.IsNullOrWhiteSpace(opt.Value.AzureSpeechKey))
        return Results.BadRequest(new { error = "Microsoft Azure voices need their key and region: add them under ⚙ Settings (API keys) at the top of the page. Or choose Microsoft Edge voices." });
    if (req.TtsEngine == "indicparler" && string.IsNullOrWhiteSpace(opt.Value.HuggingFaceToken))
        return Results.BadRequest(new { error = "The Indic Parler voices need a free Hugging Face token (only to download the voice model once): " +
            "accept the model's terms at huggingface.co/ai4bharat/indic-parler-tts, then add a Read token under ⚙ Settings (API keys)." });
    if (req.TtsEngine == "myvoice" && http.HttpContext.RequestServices.GetRequiredService<VoiceBankService>().List().Count == 0)
        return Results.BadRequest(new { error = "🎙 My voices has no sample yet – add a man's, woman's or your own voice in the 🎙 My voices tab first." });

    var missing = tools.MissingRequired(req.TtsEngine, req.Style);
    if (missing.Count > 0)
        return Results.BadRequest(new
        {
            error = "These programs are not installed yet: " + string.Join(", ", missing) +
                    ". Use \"Install missing tools\" in the status bar at the top of the page.",
        });

    await ScenePlanner.LookUpUnknownWordsAsync(req, characters);   // 🌐 words the lists do not know (WordLookup)
    req.AiDirector = true;        // 🤖 (only does anything when AI is switched on in ⚙ Settings)
    var scenes = ScenePlanner.Plan(req, characters).Scenes;
    if (scenes.Count == 0) return Results.BadRequest(new { error = "The script has no spoken text." });
    if (scenes.Count > 40) return Results.BadRequest(new { error = "Too many scenes (max 40). Join some paragraphs." });

    var id = DateTime.Now.ToString("yyyyMMdd-HHmmss") + "-" + Guid.NewGuid().ToString("N")[..6];

    var song = form.Files["music"];
    if (song is { Length: > 0 })
    {
        var ext = Path.GetExtension(song.FileName).ToLowerInvariant();
        if (ext is not (".mp3" or ".wav" or ".m4a" or ".aac" or ".ogg" or ".flac" or ".wma"))
            return Results.BadRequest(new { error = "Music must be an audio file (MP3, WAV, M4A, OGG, FLAC)." });
        var dir = Path.Combine(p.WorkDir, id);
        Directory.CreateDirectory(dir);
        var path = Path.Combine(dir, "music" + ext);
        await using (var fs = File.Create(path)) await song.CopyToAsync(fs);
        req.MusicPath = path;
    }
    else if (form["musicAsset"].ToString() is { Length: > 0 } musicId)
    {
        // a song from your asset library (its file stays in the library - a re-render finds it there)
        var lib = req.Imports.Values.FirstOrDefault(a => a.Id == musicId && a.Type == "music");
        if (lib is null) return Results.BadRequest(new { error = "That song is not in the asset library any more." });
        req.MusicPath = lib.Path;
        req.MusicAsset = lib.Id;
    }
    else if (scenes.Any(s => s.Music))
    {
        return Results.BadRequest(new { error = "A scene is set to “Dance to the music” – please choose a music file (section 2, Music)." });
    }

    var file = form.Files["backgroundImage"];
    // (a scene at one of your imported places has its picture already)
    bool needsImage = scenes.Any(s => s.Background == "image" && s.BackgroundImage is null);
    if (file is { Length: > 0 })
    {
        var ext = Path.GetExtension(file.FileName).ToLowerInvariant();
        if (ext is not (".png" or ".jpg" or ".jpeg"))
            return Results.BadRequest(new { error = "Background image must be PNG or JPG." });
        var dir = Path.Combine(p.WorkDir, id);
        Directory.CreateDirectory(dir);
        var path = Path.Combine(dir, "background" + ext);
        await using (var fs = File.Create(path)) await file.CopyToAsync(fs);
        req.BackgroundImagePath = path;
    }
    else if (needsImage)
    {
        return Results.BadRequest(new { error = "You chose 'My uploaded image' as a background – please upload a picture." });
    }

    // 🏷 your channel's logo: a new upload replaces the saved one; with none uploaded the saved one is used
    if (form.Files["channelLogo"] is { Length: > 0 } logo && await ChannelBrand.SaveLogoAsync(logo) is { } logoErr)
        return Results.BadRequest(new { error = logoErr });
    if (req.ChannelName.Length > 0) ChannelBrand.SaveName(req.ChannelName);
    else req.ChannelName = ChannelBrand.Name;
    req.ChannelLogoPath = ChannelBrand.LogoPath;

    var job = store.Create(id, req);
    job.SceneCount = scenes.Count;
    await queue.EnqueueAsync(id);
    return Results.Ok(job.ToView(true));
});

app.Run();
