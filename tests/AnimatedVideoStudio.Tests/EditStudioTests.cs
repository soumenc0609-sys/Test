using System.Diagnostics;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>🎞 Editing Studio: the catalogue matches the engine, the assistant turns words into real edits, subtitles,
/// export sizes, and (when Python with numpy / OpenCV / PyAV is on this PC) the engine itself renders a still and a video.</summary>
public sealed class EditStudioTests
{
    private static string Root([System.Runtime.CompilerServices.CallerFilePath] string src = "")
    {
        foreach (var start in new[] { AppContext.BaseDirectory, Path.GetDirectoryName(src) ?? "" })
        {
            var dir = start.Length > 0 ? new DirectoryInfo(start) : null;
            while (dir is not null && !File.Exists(Path.Combine(dir.FullName, "Renderer2D", "studio_engine.py"))) dir = dir.Parent;
            if (dir is not null) return dir.FullName;
        }
        throw new InvalidOperationException("Renderer2D/studio_engine.py not found");
    }

    private static string Py(string name) => File.ReadAllText(Path.Combine(Root(), "Renderer2D", name));

    [Fact]
    public void Every_effect_transition_and_text_animation_is_drawn_by_the_engine()
    {
        var fx = Py("studio_fx.py");
        var catalogue = Regex.Match(fx, @"EFFECTS = \{(.*?)\n\}", RegexOptions.Singleline).Groups[1].Value;
        foreach (var e in EditCatalog.Effects)
            Assert.Matches($"\"{e.Id}\":\\s*fx_{e.Id}\\b", catalogue);
        Assert.Equal(EditCatalog.Effects.Length, EditCatalog.Effects.Select(e => e.Id).Distinct().Count());
        // the spec's effects are all there
        foreach (var id in new[] { "sunlight", "moonlight", "lightrays", "lensflare", "glow", "flash", "shadow", "reflection", "candlelight", "firelight",
                     "rain", "snow", "fog", "mist", "smoke", "dust", "wind", "leaves", "insects", "fireflies", "lightning", "thunderstorm",
                     "motionblur", "dof", "shake", "grain", "vignette", "lensdistort", "chromatic", "glitch", "slowzoom", "fade",
                     "magicglow", "sparkles", "magicdust", "energywaves", "lightparticles", "portal", "fire", "sun", "moon", "clouds", "birds" })
            Assert.Contains(EditCatalog.Effects, e => e.Id == id);

        var engine = Py("studio_engine.py");
        var trans = Regex.Match(engine, @"TRANSITIONS = \((.*?)\)", RegexOptions.Singleline).Groups[1].Value;
        foreach (var t in EditCatalog.Transitions) Assert.Contains($"\"{t.Id}\"", trans);
        foreach (var a in EditCatalog.TextAnimations.Where(a => a.Id != "none"))
            Assert.Matches($"kind == \"{a.Id}\"", engine);
    }

    [Fact]
    public void Every_node_of_the_compositor_is_built_by_the_engine()
    {
        var nodes = Py("studio_nodes.py");
        Assert.Equal(EditCatalog.NodeTypes.Length, EditCatalog.NodeTypes.Select(n => n.Id).Distinct().Count());
        foreach (var n in EditCatalog.NodeTypes.Where(n => n.Id != "out"))
            Assert.Matches($@"def n_{n.Id}\(self, n, inp\)", nodes);
        foreach (var n in EditCatalog.NodeTypes)
        {
            Assert.Contains($"\"{n.Id}\"", Regex.Match(nodes, @"TYPES = \((.*?)\)", RegexOptions.Singleline).Groups[1].Value);
            Assert.All(n.Inputs, i => Assert.Contains(i, new[] { "img", "bg", "fg", "mask" }));
            foreach (var p in n.Params)
            {
                Assert.Contains(p.Kind, new[] { "num", "color", "choice", "bool", "media", "effect" });
                if (p.Kind == "num") Assert.InRange(Convert.ToDouble(p.Def), p.Min, p.Max);
                if (p.Kind == "choice") Assert.Contains(p.Choices!, c => c.StartsWith(p.Def + ":"));
                // the engine reads every parameter by its name
                Assert.Contains($"\"{p.Key}\"", nodes);
            }
        }
        Assert.Contains("comp", Py("studio_engine.py"));
    }

    [Fact]
    public void The_colour_presets_are_the_fourteen_looks_of_the_spec()
    {
        var p = JsonNode.Parse(File.ReadAllText(Path.Combine(Root(), "Renderer2D", "studio_presets.json")))!.AsObject();
        var names = p.Select(kv => (string)kv.Value!["name"]!).ToList();
        foreach (var n in new[] { "Natural", "Cinematic", "Warm", "Cool", "Bright", "Dark", "Golden Hour", "Moonlight", "Horror", "Fantasy", "Vintage",
                     "Dramatic", "Children's Animation", "Indian Village Cinematic" })
            Assert.Contains(n, names);
    }

    /// <summary>a project like one opened from a generated video with layers</summary>
    private static JsonObject Layered()
    {
        var p = EditStudioService.NewProject("t", 1280, 720, 24);
        var tracks = (JsonArray)p["tracks"]!;
        tracks.Insert(0, EditStudioService.Track("ch", "video", "characters", "Characters"));
        tracks.Insert(0, EditStudioService.Track("bg", "video", "background", "Background"));
        var clips = (JsonArray)p["clips"]!;
        clips.Add(new JsonObject { ["id"] = "cbg", ["track"] = "bg", ["type"] = "video", ["media"] = "m1", ["start"] = 0, ["dur"] = 10, ["color"] = new JsonObject(), ["fx"] = new JsonArray() });
        clips.Add(new JsonObject { ["id"] = "cch", ["track"] = "ch", ["type"] = "video", ["media"] = "m2", ["start"] = 0, ["dur"] = 10, ["fx"] = new JsonArray() });
        clips.Add(new JsonObject { ["id"] = "cv", ["track"] = "a1", ["type"] = "audio", ["media"] = "m3", ["start"] = 0, ["dur"] = 10, ["audio"] = new JsonObject() });
        clips.Add(new JsonObject { ["id"] = "cm", ["track"] = "a2", ["type"] = "audio", ["media"] = "m4", ["start"] = 0, ["dur"] = 10, ["audio"] = new JsonObject() });
        return p;
    }

    private static int TrackIndex(JsonObject p, Func<JsonObject, bool> f) =>
        ((JsonArray)p["tracks"]!).OfType<JsonObject>().ToList().FindIndex(t => f(t));

    [Fact]
    public void Assistant_puts_fog_between_the_place_and_the_characters()
    {
        var r = EditAssistant.Interpret("Add fog behind the character", Layered(), null, 2);
        Assert.True(r.Understood);
        var fog = ((JsonArray)r.Project["clips"]!).OfType<JsonObject>().Single(c => (string?)c["effect"]?["name"] == "fog");
        int fx = TrackIndex(r.Project, t => (string?)t["id"] == (string?)fog["track"]);
        int bg = TrackIndex(r.Project, t => (string?)t["role"] == "background");
        int ch = TrackIndex(r.Project, t => (string?)t["role"] == "characters");
        Assert.True(bg < fx && fx < ch, $"fog track {fx} should be between background {bg} and characters {ch}");
    }

    [Fact]
    public void Assistant_changes_light_sound_and_camera()
    {
        var p = Layered();
        var r = EditAssistant.Interpret("Increase brightness slightly", p, null, 0);
        Assert.Equal(0.125, EditStudioService.Num(r.Project["color"], "exposure"), 3);

        r = EditAssistant.Interpret("Reduce background music", p, null, 0);
        var music = ((JsonArray)r.Project["tracks"]!).OfType<JsonObject>().Single(t => (string?)t["role"] == "music");
        Assert.Equal(-6, EditStudioService.Num(music, "volume"));

        r = EditAssistant.Interpret("Make the voice clearer", p, null, 0);
        var voice = ((JsonArray)r.Project["clips"]!).OfType<JsonObject>().Single(c => (string?)c["id"] == "cv");
        Assert.True((bool?)voice["audio"]!["voiceClear"]);
        Assert.True(EditStudioService.Num(voice["audio"], "denoise") > 0);

        r = EditAssistant.Interpret("Add a slow cinematic camera zoom", p, null, 0);
        var zoom = (JsonArray)r.Project["camera"]!["keyframes"]!["zoom"]!;
        Assert.Equal(2, zoom.Count);
        Assert.True(EditStudioService.Num(zoom[1], "v") > 1.05);

        r = EditAssistant.Interpret("Make this scene more cinematic", p, null, 0);
        Assert.Equal("cinematic", (string?)r.Project["color"]!["preset"]);

        r = EditAssistant.Interpret("Add realistic shadows", p, null, 0);
        Assert.Contains(((JsonArray)r.Project["clips"]!).OfType<JsonObject>().Single(c => (string?)c["id"] == "cch")["fx"]!.AsArray(), f => (string?)f!["type"] == "shadow");

        r = EditAssistant.Interpret("Make the background look deeper", p, null, 0);
        Assert.Contains(((JsonArray)r.Project["clips"]!).OfType<JsonObject>().Single(c => (string?)c["id"] == "cbg")["fx"]!.AsArray(), f => (string?)f!["type"] == "haze");

        r = EditAssistant.Interpret("Add birds flying in the background", p, null, 0);
        Assert.Contains(((JsonArray)r.Project["clips"]!).OfType<JsonObject>(), c => (string?)c["effect"]?["name"] == "birds");

        // the original project is never changed by the assistant (the browser applies the result only after "Apply")
        Assert.Empty(((JsonObject)p["color"]!).AsEnumerable());
        Assert.False(EditAssistant.Interpret("purple elephant quantum", p, null, 0).Understood);
    }

    [Fact]
    public void Subtitles_and_export_sizes()
    {
        var s = EditStudioService.ParseSrt("1\r\n00:00:00,500 --> 00:00:04,268\r\nLook, the sun.\r\n\r\n2\n00:00:05,000 --> 00:00:07,25\nআমার সোনার বাংলা\nline two\n");
        Assert.Equal(2, s.Count);
        Assert.Equal(0.5, s[0].Start, 3);
        Assert.Equal(4.268, s[0].End, 3);
        Assert.Equal(7.25, s[1].End, 3);
        Assert.Equal("আমার সোনার বাংলা\nline two", s[1].Text);

        Assert.Equal((1280, 720), EditStudioService.OutputSize(1920, 1080, 720));
        Assert.Equal((3840, 2160), EditStudioService.OutputSize(1920, 1080, 2160));
        Assert.Equal((1080, 1920), EditStudioService.OutputSize(1080, 1920, 1080));
        Assert.Equal((1280, 720), EditStudioService.OutputSize(854, 480, 720));

        var p = Layered();
        Assert.Equal(10, EditStudioService.Duration(p));
        ((JsonArray)p["clips"]!).Add(new JsonObject { ["start"] = 5, ["dur"] = 20, ["disabled"] = true });
        Assert.Equal(10, EditStudioService.Duration(p));
        Assert.True(EditStudioService.IsProjectId("ed-0123456789"));
        Assert.False(EditStudioService.IsProjectId("../ed-0123456789"));
    }

    // ---------------------------------------------------------------- the engine (Python)
    private static string? Python()
    {
        foreach (var p in new[] { @"C:\Program Files\Python312\python.exe", @"C:\Python312\python.exe" })
            if (File.Exists(p)) return p;
        return Environment.GetEnvironmentVariable("STUDIO_PYTHON");
    }

    /// <summary>the website's own Python libraries (App_Data/pylibs of the source folder; the test build has none)</summary>
    private static string PyLibs([System.Runtime.CompilerServices.CallerFilePath] string src = "")
    {
        foreach (var start in new[] { Path.GetDirectoryName(src) ?? "", AppContext.BaseDirectory })
        {
            var dir = start.Length > 0 ? new DirectoryInfo(start) : null;
            while (dir is not null && !Directory.Exists(Path.Combine(dir.FullName, "App_Data", "pylibs"))) dir = dir.Parent;
            if (dir is not null) return Path.Combine(dir.FullName, "App_Data", "pylibs");
        }
        return "";
    }

    private static string? Ffmpeg() => new[] { @"C:\Tools\ffmpeg\bin\ffmpeg.exe" }.FirstOrDefault(File.Exists);

    private static (int Code, string Out) Run(string py, string args, string dir)
    {
        var psi = new ProcessStartInfo(py, args) { RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false, WorkingDirectory = dir };
        psi.Environment["PYTHONPATH"] = PyLibs();
        psi.Environment["PYTHONNOUSERSITE"] = "1";
        psi.Environment["PYTHONIOENCODING"] = "utf-8";
        using var p = Process.Start(psi)!;
        var o = p.StandardOutput.ReadToEndAsync();
        var e = p.StandardError.ReadToEndAsync();
        p.WaitForExit(300_000);
        return (p.ExitCode, o.Result + e.Result);
    }

    [Fact]
    public void Engine_renders_a_still_and_a_video_with_effects_text_camera_and_sound()
    {
        var py = Python();
        var ff = Ffmpeg();
        if (py is null || ff is null) return;
        var engine = Path.Combine(Root(), "Renderer2D", "studio_engine.py");
        var dir = Path.Combine(Path.GetTempPath(), "avs-edit-" + Guid.NewGuid().ToString("N")[..8]);
        Directory.CreateDirectory(dir);
        try
        {
            if (Run(py, "-c \"import numpy, cv2, av\"", dir).Code != 0) return;   // the libraries are not installed here
            // a 2 s tone as music
            var wav = Path.Combine(dir, "tone.wav");
            var pr = Process.Start(new ProcessStartInfo(ff, $"-hide_banner -loglevel error -y -f lavfi -i sine=f=440:d=2 \"{wav}\"") { UseShellExecute = false })!;
            pr.WaitForExit(60_000);
            var spec = new JsonObject
            {
                ["ffmpeg"] = ff, ["cache"] = Path.Combine(dir, "cache"),
                ["fonts"] = new JsonObject { ["Nirmala UI"] = @"C:\Windows\Fonts\Nirmala.ttc" },
                ["media"] = new JsonObject { ["m1"] = new JsonObject { ["file"] = wav, ["kind"] = "audio", ["duration"] = 2, ["hasAudio"] = true } },
                ["project"] = new JsonObject
                {
                    ["settings"] = new JsonObject { ["width"] = 320, ["height"] = 180, ["fps"] = 12 },
                    ["tracks"] = new JsonArray(EditStudioService.Track("v", "video", "video", "V"), EditStudioService.Track("f", "video", "effects", "FX"),
                        EditStudioService.Track("t", "video", "text", "T"), EditStudioService.Track("a", "audio", "music", "A")),
                    ["clips"] = new JsonArray(
                        new JsonObject { ["id"] = "c1", ["track"] = "v", ["type"] = "color", ["fill"] = "#2050a0", ["fill2"] = "#80c0ff", ["color"] = new JsonObject { ["saturation"] = 0.2 }, ["start"] = 0, ["dur"] = 2 },
                        new JsonObject { ["id"] = "c2", ["track"] = "f", ["type"] = "effect", ["start"] = 0, ["dur"] = 2, ["effect"] = new JsonObject { ["name"] = "fire", ["x"] = 0.5, ["y"] = 0.95 } },
                        new JsonObject { ["id"] = "c3", ["track"] = "t", ["type"] = "text", ["start"] = 0, ["dur"] = 2, ["text"] = new JsonObject { ["text"] = "নমস্কার Hello", ["size"] = 40, ["animIn"] = "fade" } },
                        new JsonObject { ["id"] = "c4", ["track"] = "a", ["type"] = "audio", ["media"] = "m1", ["start"] = 0, ["dur"] = 2, ["audio"] = new JsonObject { ["fadeOut"] = 0.5 } }),
                    ["camera"] = new JsonObject { ["keyframes"] = new JsonObject { ["zoom"] = new JsonArray(new JsonObject { ["t"] = 0, ["v"] = 1 }, new JsonObject { ["t"] = 2, ["v"] = 1.3 }) } },
                    ["master"] = new JsonObject { ["normalize"] = true },
                },
            };
            var specPath = Path.Combine(dir, "spec.json");
            File.WriteAllText(specPath, spec.ToJsonString());
            var still = Path.Combine(dir, "s.jpg");
            var r = Run(py, $"\"{engine}\" still \"{specPath}\" 1.0 \"{still}\" --w 320", dir);
            Assert.True(r.Code == 0, r.Out);
            Assert.True(new FileInfo(still).Length > 2000);
            // the original view leaves out the effects, text and camera: a different picture
            var orig = Path.Combine(dir, "o.jpg");
            Assert.Equal(0, Run(py, $"\"{engine}\" still \"{specPath}\" 1.0 \"{orig}\" --w 320 --mode original", dir).Code);
            Assert.NotEqual(File.ReadAllBytes(still), File.ReadAllBytes(orig));

            var mp4 = Path.Combine(dir, "out.mp4");
            r = Run(py, $"\"{engine}\" render \"{specPath}\" \"{mp4}\" --workers 1", dir);
            Assert.True(r.Code == 0, r.Out);
            var probe = Process.Start(new ProcessStartInfo(ff, $"-hide_banner -i \"{mp4}\"") { RedirectStandardError = true, UseShellExecute = false })!;
            var info = probe.StandardError.ReadToEnd();
            probe.WaitForExit();
            Assert.Contains("Duration: 00:00:02.0", info);
            Assert.Contains("320x180", info);
            Assert.Matches(@"Audio: aac", info);
        }
        finally
        {
            try { Directory.Delete(dir, true); } catch (IOException) { }
        }
    }

    private static JsonObject Node(string id, string type, JsonObject? p = null, JsonObject? ins = null) =>
        new() { ["id"] = id, ["type"] = type, ["x"] = 0, ["y"] = 0, ["p"] = p ?? new JsonObject(), ["in"] = ins ?? new JsonObject() };

    /// <summary>🔗 a green-screen clip built with nodes: key out the green, a new background behind, a darker spotlight
    /// outside an oval that moves with keyframes – checked on the pixels of the still and of the exported video</summary>
    [Fact]
    public void Node_compositor_keys_merges_masks_and_animates_in_preview_and_export()
    {
        var py = Python();
        var ff = Ffmpeg();
        if (py is null || ff is null) return;
        var engine = Path.Combine(Root(), "Renderer2D", "studio_engine.py");
        var dir = Path.Combine(Path.GetTempPath(), "avs-nodes-" + Guid.NewGuid().ToString("N")[..8]);
        Directory.CreateDirectory(dir);
        try
        {
            if (Run(py, "-c \"import numpy, cv2, av\"", dir).Code != 0) return;
            // green screen with a red square in the middle; an orange "new background"
            var gs = Path.Combine(dir, "gs.png");
            var bg = Path.Combine(dir, "bg.png");
            Assert.Equal(0, Run(py, $"-c \"from PIL import Image, ImageDraw; im=Image.new('RGB',(320,180),(0,255,0)); ImageDraw.Draw(im).rectangle((130,60,190,120),fill=(220,30,30)); im.save(r'{gs}'); Image.new('RGB',(320,180),(255,140,0)).save(r'{bg}')\"", dir).Code);
            JsonObject Ins(params (string Port, string Src)[] x) => new(x.Select(v => KeyValuePair.Create(v.Port, (JsonNode?)JsonValue.Create(v.Src))));
            var clip = new JsonObject
            {
                ["id"] = "c1", ["track"] = "v", ["type"] = "image", ["media"] = "g", ["start"] = 0, ["dur"] = 2, ["fit"] = "fit",
                ["comp"] = new JsonObject
                {
                    ["on"] = true,
                    ["nodes"] = new JsonArray(
                        Node("in", "in"),
                        Node("k", "key", new JsonObject { ["type"] = "chroma" }, Ins(("img", "in"))),
                        Node("bg", "media", new JsonObject { ["media"] = "b", ["fit"] = "fill" }),
                        Node("m", "merge", null, Ins(("bg", "bg"), ("fg", "k"))),
                        Node("mk", "mask", new JsonObject { ["shape"] = "ellipse", ["w"] = 0.3, ["h"] = 0.5, ["soft"] = 0.05, ["invert"] = true }),
                        Node("g", "grade", new JsonObject { ["exposure"] = -2 }, Ins(("img", "m"), ("mask", "mk"))),
                        Node("out", "out", null, Ins(("img", "g")))),
                },
                // the oval of light moves from the left to the middle
                ["keyframes"] = new JsonObject { ["n.mk.x"] = new JsonArray(new JsonObject { ["t"] = 0, ["v"] = 0.15 }, new JsonObject { ["t"] = 1, ["v"] = 0.5, ["ease"] = "linear" }) },
            };
            var spec = new JsonObject
            {
                ["ffmpeg"] = ff, ["cache"] = Path.Combine(dir, "cache"), ["fonts"] = new JsonObject(),
                ["media"] = new JsonObject
                {
                    ["g"] = new JsonObject { ["file"] = gs, ["kind"] = "image", ["width"] = 320, ["height"] = 180 },
                    ["b"] = new JsonObject { ["file"] = bg, ["kind"] = "image", ["width"] = 320, ["height"] = 180 },
                },
                ["project"] = new JsonObject
                {
                    ["settings"] = new JsonObject { ["width"] = 320, ["height"] = 180, ["fps"] = 10 },
                    ["tracks"] = new JsonArray(EditStudioService.Track("v", "video", "video", "V")),
                    ["clips"] = new JsonArray(clip),
                },
            };
            var specPath = Path.Combine(dir, "spec.json");
            File.WriteAllText(specPath, spec.ToJsonString());
            string Px(string img, int x, int y) => Run(py, $"-c \"from PIL import Image; print(*Image.open(r'{img}').convert('RGB').getpixel(({x},{y})))\"", dir).Out.Trim();
            int[] Rgb(string s) => s.Split(' ', StringSplitOptions.RemoveEmptyEntries).Select(int.Parse).ToArray();

            // at 1 s the light is in the middle: red square lit, orange background (no green) dark at the edge
            var s1 = Path.Combine(dir, "s1.png");
            var r = Run(py, $"\"{engine}\" still \"{specPath}\" 1.0 \"{s1}\" --w 320", dir);
            Assert.True(r.Code == 0, r.Out);
            var centre = Rgb(Px(s1, 160, 90));
            Assert.True(centre[0] > 180 && centre[1] < 80, "lit red square: " + string.Join(",", centre));
            var edge = Rgb(Px(s1, 300, 20));
            Assert.True(edge[1] < 60 && edge[0] < 90 && edge[0] > edge[2], "darkened orange, no green: " + string.Join(",", edge));
            var lit = Rgb(Px(s1, 160, 52));
            Assert.True(lit[0] > 200 && lit[1] > 100 && lit[1] < 180, "orange inside the light: " + string.Join(",", lit));
            // at 0 s the light is on the left (keyframes): the middle is dark
            var s0 = Path.Combine(dir, "s0.png");
            Assert.Equal(0, Run(py, $"\"{engine}\" still \"{specPath}\" 0.0 \"{s0}\" --w 320", dir).Code);
            Assert.True(Rgb(Px(s0, 160, 90))[0] < 90);
            Assert.True(Rgb(Px(s0, 48, 90))[0] > 200);
            // the original view does not use the nodes (the green is still there)
            var o = Path.Combine(dir, "o.png");
            Assert.Equal(0, Run(py, $"\"{engine}\" still \"{specPath}\" 1.0 \"{o}\" --w 320 --mode original", dir).Code);
            Assert.True(Rgb(Px(o, 300, 20))[1] > 200);

            // the export has the same picture
            var mp4 = Path.Combine(dir, "out.mp4");
            r = Run(py, $"\"{engine}\" render \"{specPath}\" \"{mp4}\" --workers 1", dir);
            Assert.True(r.Code == 0, r.Out);
            var f1 = Path.Combine(dir, "f1.png");
            Process.Start(new ProcessStartInfo(ff, $"-hide_banner -loglevel error -y -ss 1.05 -i \"{mp4}\" -frames:v 1 \"{f1}\"") { UseShellExecute = false })!.WaitForExit(60_000);
            var vc = Rgb(Px(f1, 160, 90));
            Assert.True(vc[0] > 170 && vc[1] < 90, "export centre: " + string.Join(",", vc));
            Assert.True(Rgb(Px(f1, 300, 20))[1] < 70);
        }
        finally
        {
            try { Directory.Delete(dir, true); } catch (IOException) { }
        }
    }

    /// <summary>⚡ the export picks the graphics card's encoder when one works here (else the processor), and an encoder that
    /// fails makes the export again on the processor – a good video either way</summary>
    [Fact]
    public void Export_encodes_on_the_graphics_card_or_falls_back_to_the_processor()
    {
        var py = Python();
        var ff = Ffmpeg();
        if (py is null || ff is null) return;
        var engine = Path.Combine(Root(), "Renderer2D", "studio_engine.py");
        var dir = Path.Combine(Path.GetTempPath(), "avs-gpu-" + Guid.NewGuid().ToString("N")[..8]);
        Directory.CreateDirectory(dir);
        try
        {
            if (Run(py, "-c \"import numpy, cv2, av\"", dir).Code != 0) return;
            var gcache = Path.Combine(dir, "gpu");
            var spec = new JsonObject
            {
                ["ffmpeg"] = ff, ["cache"] = Path.Combine(dir, "cache"), ["gpuCache"] = gcache, ["fonts"] = new JsonObject(), ["media"] = new JsonObject(),
                ["project"] = new JsonObject
                {
                    ["settings"] = new JsonObject { ["width"] = 640, ["height"] = 360, ["fps"] = 30 },
                    ["tracks"] = new JsonArray(EditStudioService.Track("v", "video", "video", "V")),
                    ["clips"] = new JsonArray(new JsonObject { ["id"] = "c1", ["track"] = "v", ["type"] = "color", ["fill"] = "#2050a0", ["fill2"] = "#e0a040", ["start"] = 0, ["dur"] = 4 }),
                },
            };
            var specPath = Path.Combine(dir, "spec.json");
            File.WriteAllText(specPath, spec.ToJsonString());
            string Probe(string f)
            {
                var p = Process.Start(new ProcessStartInfo(ff, $"-hide_banner -i \"{f}\"") { RedirectStandardError = true, UseShellExecute = false })!;
                var s = p.StandardError.ReadToEnd();
                p.WaitForExit();
                return s;
            }
            // automatic: whatever this PC has
            var a = Path.Combine(dir, "auto.mp4");
            var r = Run(py, $"\"{engine}\" render \"{specPath}\" \"{a}\" --encoder auto --workers 2", dir);
            Assert.True(r.Code == 0, r.Out);
            Assert.Matches(@"ENCODER (gpu \w+|cpu )", r.Out);
            var info = Probe(a);
            Assert.Contains("Duration: 00:00:04.0", info);
            Assert.Contains("640x360", info);
            Assert.True(File.Exists(Path.Combine(gcache, "gpu_encoders.json")), "the detection is remembered");
            // an encoder that cannot work: the export is made on the processor and is still right
            File.WriteAllText(Path.Combine(gcache, "gpu_encoders.json"), File.ReadAllText(Path.Combine(gcache, "gpu_encoders.json"))
                .Replace("\"h264\": null", "\"h264\": [\"h264_nothere_amf\", \"Test\"]")
                .Replace("\"h264\": [\"h264_amf\", \"AMD AMF\"]", "\"h264\": [\"h264_nothere_amf\", \"Test\"]")
                .Replace("\"h264\": [\"h264_nvenc\", \"NVIDIA NVENC\"]", "\"h264\": [\"h264_nothere_amf\", \"Test\"]")
                .Replace("\"h264\": [\"h264_qsv\", \"Intel Quick Sync\"]", "\"h264\": [\"h264_nothere_amf\", \"Test\"]"));
            var b = Path.Combine(dir, "fallback.mp4");
            r = Run(py, $"\"{engine}\" render \"{specPath}\" \"{b}\" --encoder auto --workers 2", dir);
            Assert.True(r.Code == 0, r.Out);
            Assert.Contains("ENCODER cpu-fallback h264_nothere_amf", r.Out);
            Assert.Contains("GPU encoding failed", r.Out);
            info = Probe(b);
            Assert.Contains("Duration: 00:00:04.0", info);
            Assert.Contains("h264 (High)", info);          // x264's profile: made on the processor
            Assert.Empty(Directory.GetFiles(dir, "fallback.part*"));
            // the processor when asked
            r = Run(py, $"\"{engine}\" render \"{specPath}\" \"{Path.Combine(dir, "cpu.mp4")}\" --encoder cpu", dir);
            Assert.True(r.Code == 0, r.Out);
            Assert.Contains("ENCODER cpu the processor was chosen", r.Out);
        }
        finally
        {
            try { Directory.Delete(dir, true); } catch (IOException) { }
        }
    }

    /// <summary>the quick way of placing an opaque picture (no see-through map) gives the same pixels as warping the
    /// premultiplied picture + alpha: whole-pixel shifts (inside, partly outside), fractions, scale, rotation, mirror</summary>
    [Fact]
    public void Opaque_pictures_are_placed_the_same_as_before_but_faster()
    {
        var py = Python();
        if (py is null) return;
        var dir = Path.Combine(Path.GetTempPath(), "avs-place-" + Guid.NewGuid().ToString("N")[..8]);
        Directory.CreateDirectory(dir);
        try
        {
            if (Run(py, "-c \"import numpy, cv2\"", dir).Code != 0) return;
            var script = Path.Combine(dir, "t.py");
            File.WriteAllText(script, string.Join("\n",
                "import sys, numpy as np, cv2",
                $"sys.path.insert(0, r'{Path.Combine(Root(), "Renderer2D")}')",
                "import studio_engine as E",
                "rng = np.random.default_rng(1)",
                "src = rng.random((90, 160, 3)).astype(np.float32)",
                "worst = 0.0",
                "for M in ([[1,0,0],[0,1,0]], [[1,0,13],[0,1,-7]], [[1,0,-30],[0,1,40]], [[1,0,2.4],[0,1,0.5]], [[0.6,0,5],[0,0.6,9]],",
                "          [[0.9,-0.3,20],[0.3,0.9,-4]], [[-1,0,159],[0,1,0]], [[1.7,0,-12],[0,1.7,-8]]):",
                "    M = np.float32(M)",
                "    for w, h in ((160, 90), (120, 70), (200, 120)):",
                "        af = np.ones(src.shape[:2], np.float32)",
                "        four = np.dstack([src * af[..., None], af])",
                "        p = cv2.warpAffine(four, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))",
                "        pa0 = p[..., 3]; rgb0 = p[..., :3] / np.maximum(pa0, 1e-4)[..., None]",
                "        rgb1, pa1 = E.place_opaque(src, M, w, h)",
                "        assert rgb1.shape == rgb0.shape and pa1.shape == pa0.shape, (M, w, h)",
                "        cover = pa0 > 0.01",
                "        worst = max(worst, float(np.abs(pa1 - pa0).max()), float(np.abs(rgb1 - rgb0)[cover].max()) if cover.any() else 0.0)",
                "print('WORST', worst)"));
            var r = Run(py, $"\"{script}\"", dir);
            Assert.True(r.Code == 0, r.Out);
            var worst = double.Parse(System.Text.RegularExpressions.Regex.Match(r.Out, @"WORST ([\d.eE+-]+)").Groups[1].Value, System.Globalization.CultureInfo.InvariantCulture);
            Assert.True(worst < 2e-3, "largest difference " + worst);
        }
        finally
        {
            try { Directory.Delete(dir, true); } catch (IOException) { }
        }
    }

    /// <summary>🪄 a clip's AI cut-out (here a hand-made one: the left half kept) makes the rest see-through in the still and
    /// the export; "keep the background instead" swaps it; outside the part that was cut out the picture shows whole; and the
    /// real "matte" command (people model, when MediaPipe is installed) writes one grey frame per video frame</summary>
    [Fact]
    public void Ai_cutout_makes_the_background_see_through()
    {
        var py = Python();
        var ff = Ffmpeg();
        if (py is null || ff is null) return;
        var engine = Path.Combine(Root(), "Renderer2D", "studio_engine.py");
        var dir = Path.Combine(Path.GetTempPath(), "avs-matte-" + Guid.NewGuid().ToString("N")[..8]);
        Directory.CreateDirectory(dir);
        try
        {
            if (Run(py, "-c \"import numpy, cv2, av\"", dir).Code != 0) return;
            void Ff(string a) { var p = Process.Start(new ProcessStartInfo(ff, "-hide_banner -loglevel error -y " + a) { UseShellExecute = false })!; p.WaitForExit(120_000); }
            var src = Path.Combine(dir, "src.mp4");
            Ff($"-f lavfi -i \"color=c=0x30a050:s=320x180:r=30:d=4\" -pix_fmt yuv420p \"{src}\"");
            var mattes = Path.Combine(dir, "mattes");
            Directory.CreateDirectory(mattes);
            const string key = "mt_m00000001_people_00000001";
            Assert.True(EditStudioService.IsMatteKey(key));
            Assert.False(EditStudioService.IsMatteKey("../evil"));
            // the cut-out covers 0 … 2 s of the file: the left half kept
            Ff($"-f lavfi -i \"color=c=black:s=320x180:r=30:d=2,format=gray,geq=lum='if(lt(X,160),255,0)'\" -c:v ffv1 -pix_fmt gray \"{Path.Combine(mattes, key + ".mkv")}\"");
            File.WriteAllText(Path.Combine(mattes, key + ".mkv.json"), "{\"t0\": 0, \"fps\": 30, \"frames\": 60, \"w\": 320, \"h\": 180, \"model\": \"people\"}");
            var matte = new JsonObject { ["key"] = key, ["model"] = "people", ["on"] = true };
            var spec = new JsonObject
            {
                ["ffmpeg"] = ff, ["cache"] = Path.Combine(dir, "cache"), ["matteDir"] = mattes, ["fonts"] = new JsonObject(),
                ["media"] = new JsonObject { ["v"] = new JsonObject { ["file"] = src, ["kind"] = "video", ["width"] = 320, ["height"] = 180, ["duration"] = 4 } },
                ["project"] = new JsonObject
                {
                    ["settings"] = new JsonObject { ["width"] = 320, ["height"] = 180, ["fps"] = 30, ["background"] = "#c03090" },
                    ["tracks"] = new JsonArray(EditStudioService.Track("v", "video", "video", "V")),
                    ["clips"] = new JsonArray(new JsonObject
                    {
                        ["id"] = "c1", ["track"] = "v", ["type"] = "video", ["media"] = "v", ["start"] = 0, ["dur"] = 4, ["in"] = 0, ["speed"] = 1, ["fit"] = "fill", ["matte"] = matte,
                    }),
                },
            };
            var specPath = Path.Combine(dir, "spec.json");
            string Px(string img, int x, int y) => Run(py, $"-c \"from PIL import Image; print(*Image.open(r'{img}').convert('RGB').getpixel(({x},{y})))\"", dir).Out.Trim();
            bool Magenta(string rgb) { var v = rgb.Split(' ').Select(int.Parse).ToArray(); return v[0] > 160 && v[1] < 90 && v[2] > 110; }
            bool Green(string rgb) { var v = rgb.Split(' ').Select(int.Parse).ToArray(); return v[1] > 130 && v[0] < 90; }
            string Still(double t, string name)
            {
                File.WriteAllText(specPath, spec.ToJsonString());
                var f = Path.Combine(dir, name);
                var r = Run(py, $"\"{engine}\" still \"{specPath}\" {t.ToString(System.Globalization.CultureInfo.InvariantCulture)} \"{f}\" --w 320", dir);
                Assert.True(r.Code == 0, r.Out);
                return f;
            }
            var s = Still(1.0, "s.png");
            Assert.True(Green(Px(s, 60, 90)), "the kept half: " + Px(s, 60, 90));
            Assert.True(Magenta(Px(s, 260, 90)), "the removed half: " + Px(s, 260, 90));
            // outside the part that was cut out (3 s): the whole picture
            var o = Still(3.0, "o.png");
            Assert.True(Green(Px(o, 260, 90)), "not cut out there: " + Px(o, 260, 90));
            // keep the background instead
            matte["invert"] = true;
            var iv = Still(1.0, "i.png");
            Assert.True(Magenta(Px(iv, 60, 90)) && Green(Px(iv, 260, 90)), "inverted: " + Px(iv, 60, 90) + " / " + Px(iv, 260, 90));
            matte["invert"] = false;
            // switched off → whole picture
            matte["on"] = false;
            Assert.True(Green(Px(Still(1.0, "off.png"), 260, 90)));
            matte["on"] = true;
            // the export too
            File.WriteAllText(specPath, spec.ToJsonString());
            var mp4 = Path.Combine(dir, "out.mp4");
            var rr = Run(py, $"\"{engine}\" render \"{specPath}\" \"{mp4}\" --workers 1", dir);
            Assert.True(rr.Code == 0, rr.Out);
            var f1 = Path.Combine(dir, "f1.png");
            Ff($"-ss 1.0 -i \"{mp4}\" -frames:v 1 \"{f1}\"");
            Assert.True(Green(Px(f1, 60, 90)) && Magenta(Px(f1, 260, 90)), "export: " + Px(f1, 60, 90) + " / " + Px(f1, 260, 90));

            // the real command with the people model (MediaPipe) – one grey frame per video frame, a sidecar with where it starts
            if (Run(py, "-c \"import mediapipe\"", dir).Code == 0)
            {
                var outMk = Path.Combine(mattes, "mt_m00000002_people_00000002.mkv");
                var r = Run(py, $"\"{engine}\" matte \"{specPath}\" v 0.5 1.5 people \"{outMk}\" \"{Path.Combine(dir, "models")}\"", dir);
                Assert.True(r.Code == 0, r.Out);
                var info = JsonNode.Parse(File.ReadAllText(outMk + ".json"))!;
                Assert.InRange((int)info["frames"]!, 30, 31);
                Assert.Equal(0.5, (double)info["t0"]!, 2);
                Assert.Contains("MATTE {", r.Out);
                Assert.False(File.Exists(outMk + ".part.mkv"));
            }
        }
        finally
        {
            try { Directory.Delete(dir, true); } catch (IOException) { }
        }
    }

    /// <summary>⏱ a speed curve (1× → 3× → ½×) changes which moment of the video is shown, and the sound follows the same
    /// curve: a source whose brightness and pitch tell the time is checked in the stills and in the exported video</summary>
    [Fact]
    public void Speed_curve_remaps_the_picture_and_the_sound()
    {
        var py = Python();
        var ff = Ffmpeg();
        if (py is null || ff is null) return;
        var engine = Path.Combine(Root(), "Renderer2D", "studio_engine.py");
        var dir = Path.Combine(Path.GetTempPath(), "avs-speed-" + Guid.NewGuid().ToString("N")[..8]);
        Directory.CreateDirectory(dir);
        try
        {
            if (Run(py, "-c \"import numpy, cv2, av\"", dir).Code != 0) return;
            // 10 s: brightness = 25 × the second, pitch = 300 Hz + 100 Hz × the second
            var src = Path.Combine(dir, "clock.mp4");
            var mk = Process.Start(new ProcessStartInfo(ff, "-hide_banner -loglevel error -y " +
                "-f lavfi -i \"color=c=black:s=64x36:r=30:d=10,format=gray,geq=lum='min(250,T*25)'\" " +
                "-f lavfi -i \"aevalsrc='0.5*sin(2*PI*(300*t+50*t*t))':s=48000:d=10\" " +
                $"-c:v libx264 -qp 0 -pix_fmt yuv444p -c:a pcm_s16le -shortest \"{Path.ChangeExtension(src, ".mov")}\"") { UseShellExecute = false })!;
            mk.WaitForExit(120_000);
            src = Path.ChangeExtension(src, ".mov");
            Assert.True(File.Exists(src));
            var speed = new JsonArray(new JsonObject { ["t"] = 0, ["v"] = 1, ["ease"] = "linear" }, new JsonObject { ["t"] = 2, ["v"] = 3, ["ease"] = "linear" },
                new JsonObject { ["t"] = 4, ["v"] = 0.5 });
            var spec = new JsonObject
            {
                ["ffmpeg"] = ff, ["cache"] = Path.Combine(dir, "cache"), ["fonts"] = new JsonObject(),
                ["media"] = new JsonObject { ["m"] = new JsonObject { ["file"] = src, ["kind"] = "video", ["width"] = 64, ["height"] = 36, ["duration"] = 10, ["hasAudio"] = true } },
                ["project"] = new JsonObject
                {
                    ["settings"] = new JsonObject { ["width"] = 64, ["height"] = 36, ["fps"] = 30 },
                    ["tracks"] = new JsonArray(EditStudioService.Track("v", "video", "video", "V")),
                    ["clips"] = new JsonArray(new JsonObject
                    {
                        ["id"] = "c1", ["track"] = "v", ["type"] = "video", ["media"] = "m", ["start"] = 0, ["dur"] = 4, ["in"] = 1, ["speed"] = 1, ["fit"] = "fill",
                        ["keyframes"] = new JsonObject { ["speed"] = speed },
                    }),
                    ["master"] = new JsonObject { ["normalize"] = false },
                },
            };
            var specPath = Path.Combine(dir, "spec.json");
            File.WriteAllText(specPath, spec.ToJsonString());
            int Grey(string img) => int.Parse(Run(py, $"-c \"from PIL import Image; print(Image.open(r'{img}').convert('L').getpixel((32,18)))\"", dir).Out.Trim());
            // source moment at clip time 1 / 2 / 3 s: 2.5 / 5.0 / 7.375 s (one speed would give 2 / 3 / 4 s)
            foreach (var (t, want) in new[] { (1.0, 2.5), (2.0, 5.0), (3.0, 7.375) })
            {
                var s = Path.Combine(dir, $"s{t}.png");
                var r = Run(py, $"\"{engine}\" still \"{specPath}\" {t:0.0} \"{s}\" --w 64", dir);
                Assert.True(r.Code == 0, r.Out);
                var g = Grey(s);
                Assert.True(Math.Abs(g - want * 25) < 10, $"at {t} s: grey {g}, want {want * 25}");
            }
            // the export: the sound's pitch tells which moment it plays
            var mp4 = Path.Combine(dir, "out.mp4");
            var rr = Run(py, $"\"{engine}\" render \"{specPath}\" \"{mp4}\" --workers 1", dir);
            Assert.True(rr.Code == 0, rr.Out);
            var wav = Path.Combine(dir, "out.wav");
            Process.Start(new ProcessStartInfo(ff, $"-hide_banner -loglevel error -y -i \"{mp4}\" -ac 1 -ar 48000 \"{wav}\"") { UseShellExecute = false })!.WaitForExit(60_000);
            var pitch = Run(py, "-c \"import wave,numpy as np; w=wave.open(r'" + wav + "'); y=np.frombuffer(w.readframes(w.getnframes()),np.int16).astype(float); " +
                "f=lambda a: np.argmax(np.abs(np.fft.rfft(y[int(a*48000):int(a*48000)+4096]*np.hanning(4096),65536)))*48000/65536; print(*[round(f(a)) for a in (0.95,1.95,2.95)])\"", dir).Out.Trim();
            var hz = pitch.Split(' ', StringSplitOptions.RemoveEmptyEntries).Select(int.Parse).ToArray();
            // (the middle of each 4096-sample window) 0.99 s → 2.49 s of source (548 Hz), 1.99 s → 4.98 s (798 Hz), 2.99 s → 7.36 s (1036 Hz)
            var expect = new[] { 548.0, 798.0, 1036.0 };
            for (var i = 0; i < 3; i++) Assert.True(Math.Abs(hz[i] - expect[i]) < expect[i] * 0.04, $"pitch {i}: {pitch}");        }
        finally
        {
            try { Directory.Delete(dir, true); } catch (IOException) { }
        }
    }
}
