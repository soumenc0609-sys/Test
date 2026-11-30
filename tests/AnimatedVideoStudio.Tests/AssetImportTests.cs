using System.Diagnostics;
using System.Text.Json;
using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Microsoft.AspNetCore.Hosting;
using Microsoft.Extensions.FileProviders;
using Microsoft.Extensions.Logging.Abstractions;
using Microsoft.Extensions.Options;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>Library population + import (docs/ARCHITECTURE.md, Phase 2): your pictures / songs become versioned
/// library assets (checked + converted by ffmpeg), videos use them by name ([bg=…], [props=…], music), the 2D renderer
/// draws them, and the built-in assets get pictures drawn by the renderer. Uses a SQLite library in a temp folder.</summary>
public sealed class AssetImportTests : IDisposable
{
    private readonly string _dir = Path.Combine(Path.GetTempPath(), "avs_imp_" + Guid.NewGuid().ToString("N")[..8]);
    private readonly AssetLibrary _lib;
    private readonly AssetImportService _imp;
    private static readonly string? FfmpegExe = File.Exists(@"C:\Tools\ffmpeg\bin\ffmpeg.exe") ? @"C:\Tools\ffmpeg\bin\ffmpeg.exe" : null;

    public AssetImportTests()
    {
        Directory.CreateDirectory(_dir);
        _lib = new AssetLibrary(Path.Combine(_dir, "data"));
        _imp = new AssetImportService(_lib, new ToolLocator(new Monitor(), new TestEnv(_dir)));
    }

    public void Dispose()
    {
        Microsoft.Data.Sqlite.SqliteConnection.ClearAllPools();
        try { Directory.Delete(_dir, true); } catch (IOException) { } catch (UnauthorizedAccessException) { }
    }

    private static void Ff(params string[] args)
    {
        var psi = new ProcessStartInfo(FfmpegExe!) { RedirectStandardError = true, RedirectStandardOutput = true, UseShellExecute = false };
        foreach (var a in new[] { "-y", "-loglevel", "error" }.Concat(args)) psi.ArgumentList.Add(a);
        using var p = Process.Start(psi)!;
        var e = p.StandardError.ReadToEndAsync();
        p.StandardOutput.ReadToEnd();
        p.WaitForExit(60_000);
        Assert.True(p.ExitCode == 0, e.Result);
    }

    private string Picture(string name, string color = "0x3080c0", string size = "640x360", bool transparent = false)
    {
        var f = Path.Combine(_dir, name);
        if (transparent)
            // a solid red square on a see-through border (drawbox on a transparent canvas would stay see-through)
            Ff("-f", "lavfi", "-i", "color=c=0xc03030:s=200x200,format=rgba,pad=300:300:50:50:color=black@0", "-frames:v", "1", f);
        else
            Ff("-f", "lavfi", "-i", $"color=c={color}:s={size}", "-frames:v", "1", f);
        return f;
    }

    private Task<AssetImportService.ImportResult> Import(string file, string type, string name) =>
        _imp.ImportAsync(file, Path.GetFileName(file), type, name, "", new[] { "test" }, CancellationToken.None);

    [Theory]
    [InlineData("My Farm 2", "my-farm-2")]
    [InlineData("  Rajbari   ghat! ", "rajbari-ghat")]
    [InlineData("নদীর ঘাট", "নদীর-ঘাট")]
    [InlineData("राजा का महल", "राजा-का-महल")]
    public void Names_become_ids(string name, string slug) => Assert.Equal(slug, AssetImportService.Slug(name));

    [Fact]
    public async Task A_place_picture_is_imported_versioned_and_offered_to_videos()
    {
        if (FfmpegExe is null) return;
        var r1 = await Import(Picture("farm.png"), "environment", "My Farm");
        Assert.Equal(("env:my-farm", 1, true), (r1.Id, r1.Version, r1.NewAsset));
        // the same picture again (other file name): nothing changes
        var again = await Import(Picture("farm-copy.png"), "environment", "my farm");
        Assert.Equal(1, again.Version);
        Assert.False(again.NewVersion);
        // a changed picture: version 2, the first one stays
        var r2 = await Import(Picture("farm2.jpg", "0x40a040"), "environment", "My Farm");
        Assert.Equal((2, true), (r2.Version, r2.NewVersion));
        var d = _lib.Get("env:my-farm")!;
        Assert.Equal("import", d.Asset.Source);
        Assert.Equal(2, d.Versions.Count);
        Assert.StartsWith("assetfiles/environment/my-farm/", d.Asset.Thumb);
        var files = _lib.Files("env:my-farm");
        Assert.Equal(2, files.Count(f => f.Role == "main"));
        Assert.All(files, f => Assert.True(File.Exists(Path.Combine(_lib.AssetsDir, f.Path))));
        using (var spec = JsonDocument.Parse(d.Versions[0].SpecJson))
            Assert.Equal(640, spec.RootElement.GetProperty("width").GetInt32());      // never blown up
        var big = await Import(Picture("big.png", "0x808080", "4800x2700"), "environment", "Big field");
        using (var spec = JsonDocument.Parse(_lib.Get(big.Id)!.Versions[0].SpecJson))
            Assert.Equal((3840, 2160), (spec.RootElement.GetProperty("width").GetInt32(), spec.RootElement.GetProperty("height").GetInt32()));

        var forVideo = _imp.ForVideo();
        var a = forVideo["my farm"];
        Assert.Equal(("environment", 2), (a.Type, a.Version));
        Assert.EndsWith("image.png", a.Path);
        // taken out of the library: new videos don't get it
        _lib.SetArchived("env:my-farm", true);
        Assert.False(_imp.ForVideo().ContainsKey("my farm"));
        Assert.True(_imp.ForVideo().ContainsKey("big field"));
    }

    [Fact]
    public async Task Objects_keep_their_see_through_parts_and_songs_are_measured()
    {
        if (FfmpegExe is null) return;
        var cart = await Import(Picture("cart.png", transparent: true), "prop", "Red cart");
        using (var spec = JsonDocument.Parse(_lib.Get(cart.Id)!.Versions[0].SpecJson))
            Assert.True(spec.RootElement.GetProperty("transparent").GetBoolean());
        var song = Path.Combine(_dir, "song.mp3");
        Ff("-f", "lavfi", "-i", "sine=frequency=330:duration=4", "-c:a", "libmp3lame", song);
        var m = await Import(song, "music", "Village song");
        Assert.Equal("music:village-song", m.Id);
        using (var spec = JsonDocument.Parse(_lib.Get(m.Id)!.Versions[0].SpecJson))
            Assert.InRange(spec.RootElement.GetProperty("seconds").GetDouble(), 3.5, 4.5);
        Assert.EndsWith("music.m4a", _imp.ForVideo()["village song"].Path);
    }

    [Fact]
    public async Task Bad_files_and_names_are_refused_with_a_reason()
    {
        if (FfmpegExe is null) return;
        var notPicture = Path.Combine(_dir, "fake.png");
        await File.WriteAllTextAsync(notPicture, "this is not a picture at all, just text pretending to be one");
        var e1 = await Assert.ThrowsAsync<ArgumentException>(() => Import(notPicture, "environment", "Fake"));
        Assert.Contains("picture", e1.Message);
        var e2 = await Assert.ThrowsAsync<ArgumentException>(() => Import(Picture("p.png"), "music", "Song"));
        Assert.Contains(".mp3", e2.Message);                       // a picture is not music
        var e3 = await Assert.ThrowsAsync<ArgumentException>(() => Import(Picture("q.png"), "environment", "Forest"));
        Assert.Contains("built-in", e3.Message);                   // the built-in forest keeps its name
        var e4 = await Assert.ThrowsAsync<ArgumentException>(() => Import(Picture("r.png"), "sound", "X"));
        Assert.Contains("place", e4.Message);

        await Import(Picture("s.png"), "environment", "Locked place");
        _lib.SetLocked("env:locked-place", true);
        var e5 = await Assert.ThrowsAsync<ArgumentException>(() => Import(Picture("t.png", "0x101010"), "environment", "Locked place"));
        Assert.Contains("locked", e5.Message);
        Assert.Equal(1, _lib.Get("env:locked-place")!.Asset.Version);
    }

    // ---- videos use them by name

    private StoryPlan Plan(string script, Dictionary<string, ImportedAsset> imports)
    {
        var opts = Options.Create(new StudioOptions { WorkFolder = Path.Combine(_dir, "work"), OutputFolder = Path.Combine(_dir, "videos") });
        var store = new CharacterStore(new StudioPaths(opts, new TestEnv(_dir)), NullLogger<CharacterStore>.Instance);
        return ScenePlanner.Plan(new VideoRequest { Script = script, Imports = imports }, store);
    }

    private static Dictionary<string, ImportedAsset> Imports() => new(StringComparer.OrdinalIgnoreCase)
    {
        ["Rajbari ghat"] = new("env:rajbari-ghat", "environment", "Rajbari ghat", 3, @"C:\lib\ghat.png"),
        ["Red cart"] = new("prop:red-cart", "prop", "Red cart", 1, @"C:\lib\cart.png"),
    };

    [Fact]
    public void Scripts_use_imported_places_and_objects_by_name()
    {
        var plan = Plan("[bg=rajbari ghat] [props=Red cart*2:left, tree]\nNarrator: Evening at the river steps.\n\n" +
                        "Narrator: Still there.\n\n[bg=village]\nNarrator: Back home.", Imports());
        var s1 = plan.Scenes[0];
        Assert.Equal(("image", @"C:\lib\ghat.png", "env:rajbari-ghat"), (s1.Background, s1.BackgroundImage, s1.BackgroundAsset));
        var cart = s1.Props.Single(p => p.Image is not null);
        Assert.Equal(("image", "prop:red-cart", "Red cart", "left", 2), (cart.Name, cart.AssetId, cart.Label, cart.Pos, cart.Count));
        Assert.Contains(s1.Props, p => p.Name == "tree");
        Assert.Equal(@"C:\lib\ghat.png", plan.Scenes[1].BackgroundImage);       // the next scene stays there
        Assert.Equal(("village", (string?)null), (plan.Scenes[2].Background, plan.Scenes[2].BackgroundImage));
    }

    [Fact]
    public void An_imported_place_written_in_the_scene_is_used_and_unknown_places_are_reported()
    {
        var plan = Plan("Narrator: They sat down at the Rajbari ghat and watched the boats.", Imports());
        Assert.Equal("env:rajbari-ghat", plan.Scenes[0].BackgroundAsset);
        var other = Plan("[bg=Zorbland]\nNarrator: Hello.", Imports());
        Assert.Null(other.Scenes[0].BackgroundImage);
        Assert.Contains(other.Notes, n => n.Contains("Zorbland"));
        // without imports nothing changes
        Assert.Equal("forest", Plan("[bg=forest]\nNarrator: Hi.", new()).Scenes[0].Background);
    }

    [Fact]
    public void The_video_plan_carries_the_pictures()
    {
        var opts = Options.Create(new StudioOptions { WorkFolder = Path.Combine(_dir, "work"), OutputFolder = Path.Combine(_dir, "videos") });
        var store = new CharacterStore(new StudioPaths(opts, new TestEnv(_dir)), NullLogger<CharacterStore>.Instance);
        var req = new VideoRequest { Script = "[bg=Rajbari ghat] [props=Red cart]\nNarrator: Hi.", Imports = Imports() };
        var story = ScenePlanner.Plan(req, store);
        var json = JsonSerializer.Serialize(VideoPipeline.BlenderPlan(store, story, req, 24, 640, 360, 48, 16, 12, null, null, _dir, null));
        using var doc = JsonDocument.Parse(json);
        var sc = doc.RootElement.GetProperty("scenes")[0];
        Assert.Equal(@"C:\lib\ghat.png", sc.GetProperty("bgImage").GetString());
        Assert.Equal(@"C:\lib\cart.png", sc.GetProperty("props")[0].GetProperty("image").GetString());
        Assert.Equal(@"C:\lib\ghat.png", doc.RootElement.GetProperty("bgImage").GetString());   // (the 3D types: one picture)
    }

    // ---- the 2D renderer draws them; built-in thumbnails

    private static string? Python() =>
        File.Exists(@"C:\Program Files\Python312\python.exe") ? @"C:\Program Files\Python312\python.exe" : Environment.GetEnvironmentVariable("STUDIO_PYTHON");

    private static string RendererDir([System.Runtime.CompilerServices.CallerFilePath] string src = "")
    {
        foreach (var start in new[] { AppContext.BaseDirectory, Path.GetDirectoryName(src) ?? "" })
        {
            var dir = start.Length > 0 ? new DirectoryInfo(start) : null;
            while (dir is not null && !File.Exists(Path.Combine(dir.FullName, "Renderer2D", "render2d.py"))) dir = dir.Parent;
            if (dir is not null) return Path.Combine(dir.FullName, "Renderer2D");
        }
        return "";
    }

    private static string RunPy(string py, string script, params string[] args)
    {
        var psi = new ProcessStartInfo(py) { RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false };
        psi.ArgumentList.Add("-X");
        psi.ArgumentList.Add("utf8");
        psi.ArgumentList.Add(script);
        foreach (var a in args) psi.ArgumentList.Add(a);
        psi.Environment["PYTHONHASHSEED"] = "0";
        using var p = Process.Start(psi)!;
        var e = p.StandardError.ReadToEndAsync();
        var o = p.StandardOutput.ReadToEnd();
        p.WaitForExit(180_000);
        Assert.True(p.ExitCode == 0, o + e.Result);
        return o;
    }

    [Fact]
    public void The_2d_renderer_draws_an_imported_place_and_object()
    {
        var py = Python();
        var rd = RendererDir();
        if (py is null || rd.Length == 0 || FfmpegExe is null) return;
        var place = Picture("place.png", "0x20c020", "800x450");                 // all green
        var obj = Picture("obj.png", "0x000000", "300x300", transparent: true);   // a red square on see-through
        var check = Path.Combine(_dir, "check.py");
        File.WriteAllText(check, $$$"""
            import json, os, sys
            sys.path.insert(0, r"{{{rd}}}")
            import render2d as r2
            d = r"{{{_dir}}}"
            def frame(props):
                plan = {"fps": 24, "totalFrames": 48, "width": 320, "height": 180, "mode": "preview", "style": "bangla2d",
                        "framesDir": d, "scenes": [{"start": 0, "end": 2, "background": "image", "bgImage": r"{{{place}}}",
                        "time": "day", "props": props, "cast": [], "lines": []}], "characters": {}}
                p = os.path.join(d, "plan.json")
                json.dump(plan, open(p, "w"))
                return r2.Renderer(r2.Plan(p)).frame(0.5).convert("RGB")
            a = frame([])
            b = frame([{"name": "image", "image": r"{{{obj}}}", "pos": "center", "count": 1}])
            g = a.getpixel((160, 40))
            red = sum(1 for x in range(0, 320, 4) for y in range(0, 180, 4) if b.getpixel((x, y))[0] > 150 and b.getpixel((x, y))[1] < 90)
            print("PLACE_GREEN", g[1] > 120 and g[0] < 90)
            print("RED_PIXELS", red)
            """);
        var outText = RunPy(py, check);
        Assert.Contains("PLACE_GREEN True", outText);
        var red = int.Parse(outText.Split("RED_PIXELS")[1].Trim());
        Assert.True(red > 20, outText);                                 // the red square stands in the scene
    }

    [Fact]
    public void Built_in_assets_get_pictures_drawn_by_the_renderer()
    {
        var py = Python();
        var rd = RendererDir();
        if (py is null || rd.Length == 0) return;
        var jobs = Path.Combine(_dir, "jobs.json");
        var items = new[] { ("animal:cow", "animal", "cow"), ("env:river", "environment", "river"), ("prop:well", "prop", "well"),
            ("anim:wave", "animation", "wave"), ("fx:fireflies", "effect", "fireflies"), ("fx:dissolve", "effect", "dissolve") };
        File.WriteAllText(jobs, JsonSerializer.Serialize(items.Select(i => new
            { id = i.Item1, kind = i.Item2, key = i.Item3, @out = Path.Combine(_dir, "t", ThumbnailService.FileName(i.Item1)) })));
        var o = RunPy(py, Path.Combine(rd, "thumbs.py"), jobs);
        foreach (var (id, _, _) in items.Take(5))
        {
            Assert.Contains("THUMB " + id, o);
            Assert.True(new FileInfo(Path.Combine(_dir, "t", ThumbnailService.FileName(id))).Length > 2000, id);
        }
        Assert.Contains("FAIL fx:dissolve", o);      // a transition has no picture - said, not faked
    }

    [Fact]
    public void The_thumbnail_stamp_follows_the_renderer_code()
    {
        var rd = Path.Combine(_dir, "R");
        Directory.CreateDirectory(rd);
        File.WriteAllText(Path.Combine(rd, "render2d.py"), "a = 1");
        var s1 = ThumbnailService.Stamp(Path.Combine(rd, "render2d.py"));
        Assert.Equal(s1, ThumbnailService.Stamp(Path.Combine(rd, "render2d.py")));
        File.WriteAllText(Path.Combine(rd, "scenery.py"), "b = 2");
        Assert.NotEqual(s1, ThumbnailService.Stamp(Path.Combine(rd, "render2d.py")));
    }

    // ---- ✏ "draw our own version" and 🛡 nothing of a copied video's people in a video

    /// <summary>App_Data/pylibs of the project (the test output has a copy of Renderer2D but not the libraries)</summary>
    private static string PyLibs([System.Runtime.CompilerServices.CallerFilePath] string src = "")
    {
        foreach (var start in new[] { AppContext.BaseDirectory, Path.GetDirectoryName(src) ?? "" })
        {
            var dir = start.Length > 0 ? new DirectoryInfo(start) : null;
            while (dir is not null && !Directory.Exists(Path.Combine(dir.FullName, "App_Data", "pylibs", "cv2"))) dir = dir.Parent;
            if (dir is not null) return Path.Combine(dir.FullName, "App_Data", "pylibs");
        }
        return "";
    }

    [Fact]
    public void A_photo_is_redrawn_as_the_studios_own_cartoon()
    {
        var py = Python();
        var rd = RendererDir();
        var libs = PyLibs();
        if (py is null || rd.Length == 0 || FfmpegExe is null || !Directory.Exists(Path.Combine(libs, "cv2"))) return;
        // a "photo": an orange-red box with a soft light on a grey wall
        var photo = Path.Combine(_dir, "box.png");
        Ff("-f", "lavfi", "-i", "color=c=0x8a8a96:s=640x480,drawbox=x=200:y=130:w=240:h=220:color=0xc04a22:t=fill," +
                                "drawbox=x=220:y=150:w=90:h=80:color=0xd8683a:t=fill", "-frames:v", "1", photo);
        var drawn = Path.Combine(_dir, "box_drawn.png");
        var psi = new ProcessStartInfo(py) { RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false };
        foreach (var a in new[] { "-s", Path.Combine(rd, "redraw_asset.py"), photo, drawn, "--kind", "object" }) psi.ArgumentList.Add(a);
        psi.Environment["PYTHONPATH"] = libs;
        psi.Environment["PYTHONNOUSERSITE"] = "1";
        using (var p = Process.Start(psi)!)
        {
            var err = p.StandardError.ReadToEndAsync();
            var o = p.StandardOutput.ReadToEnd();
            p.WaitForExit(120_000);
            Assert.True(p.ExitCode == 0, o + err.Result);
            Assert.Contains("\"ok\": true", o);
        }
        var check = Path.Combine(_dir, "check_drawn.py");
        File.WriteAllText(check, $$$"""
            from PIL import Image
            im = Image.open(r"{{{drawn}}}").convert("RGBA")
            w, h = im.size
            px = im.load()
            corners = [px[2, 2][3], px[w - 3, 2][3], px[2, h - 3][3], px[w - 3, h - 3][3]]
            inside = [px[x, y] for x in range(int(w * 0.3), int(w * 0.7), 3) for y in range(int(h * 0.3), int(h * 0.7), 3)]
            from collections import Counter
            top = Counter(c[:3] for c in inside).most_common(6)
            colours = 100 - int(100 * sum(n for _, n in top) / len(inside))     # % NOT covered by the 6 main flat colours
            ink = sum(1 for x in range(w) for y in (h // 2,) if px[x, y][3] > 200 and sum(px[x, y][:3]) < 140)
            exact = sum(1 for c in inside if c[:3] == (0xc0, 0x4a, 0x22))
            print("CORNERS", max(corners), "CENTRE", min(c[3] for c in inside), "COLOURS", colours, "INK", ink, "EXACT", exact)
            """);
        var r = RunPy(py, check);
        var f = r.Split(' ', StringSplitOptions.RemoveEmptyEntries);
        int Val(string k) => int.Parse(f[Array.IndexOf(f, k) + 1]);
        Assert.True(Val("CORNERS") < 20, r);         // cut out: the wall is gone
        Assert.True(Val("CENTRE") > 240, r);         // the thing itself is solid
        Assert.True(Val("COLOURS") <= 15, r);        // painted in flat colours: 6 of them cover 85 %+ (the rest: soft edges)
        Assert.True(Val("INK") >= 2, r);             // an ink outline round it
        Assert.Equal(0, Val("EXACT"));               // the photo's own colour is not copied (the studio's palette)
    }

    [Fact]
    public void A_character_copied_from_a_video_never_brings_a_picture_of_the_person()
    {
        var opts = Options.Create(new StudioOptions { WorkFolder = Path.Combine(_dir, "work"), OutputFolder = Path.Combine(_dir, "videos") });
        var store = new CharacterStore(new StudioPaths(opts, new TestEnv(_dir)), NullLogger<CharacterStore>.Instance);
        Directory.CreateDirectory(store.PhotoDir);
        const string id = "0123456789abcdef";
        foreach (var s in new[] { ".png", ".face.png", ".body.png", ".bp.json" }) File.WriteAllText(Path.Combine(store.PhotoDir, id + s), "x");
        object? Get(object spec, string k) => spec.GetType().GetProperty(k)!.GetValue(spec);
        var mine = new CharacterProfile { Name = "Mine", Base = "man", Photo = id, BodyPhoto = true, Description = "my photo" };
        var copied = new CharacterProfile { Name = "Copied", Base = "man", Photo = id, BodyPhoto = true,
            Description = "From the uploaded video (12 s on screen), whole body" };
        var a = store.ToSpec(mine);
        Assert.NotNull(Get(a, "photo"));                  // your own photo character keeps its photo
        Assert.NotNull(Get(a, "bodyImage"));
        var b = store.ToSpec(copied);
        foreach (var k in new[] { "photo", "photoFace", "bodyImage", "bodyParts" })
            Assert.Null(Get(b, k));                       // a person from an uploaded video: drawn by the studio only
    }

    private sealed class Monitor : IOptionsMonitor<StudioOptions>
    {
        public StudioOptions CurrentValue { get; } = new();
        public StudioOptions Get(string? name) => CurrentValue;
        public IDisposable? OnChange(Action<StudioOptions, string?> listener) => null;
    }

    private sealed class TestEnv : IWebHostEnvironment
    {
        public TestEnv(string root)
        {
            ContentRootPath = WebRootPath = root;
            ContentRootFileProvider = WebRootFileProvider = new NullFileProvider();
        }

        public string ApplicationName { get; set; } = "tests";
        public IFileProvider ContentRootFileProvider { get; set; }
        public string ContentRootPath { get; set; }
        public string EnvironmentName { get; set; } = "Development";
        public string WebRootPath { get; set; }
        public IFileProvider WebRootFileProvider { get; set; }
    }
}
