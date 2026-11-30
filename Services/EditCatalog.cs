using System.Globalization;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// Everything the 🎞 Editing Studio offers, with an easy name and the professional name: the effects library
/// (each one is drawn by Renderer2D/studio_fx.py), transitions, text animations, blend modes, colour looks.
/// </summary>
public static class EditCatalog
{
    /// <param name="Positioned">the effect happens at a place (x, y) in the picture</param>
    public sealed record Effect(string Id, string Easy, string Pro, string Category, bool Positioned, double Intensity = 0.6,
        double X = 0.5, double Y = 0.5, double Size = 0.4, string? Color = null, string Tip = "");

    public static readonly Effect[] Effects =
    {
        // lighting
        new("sunlight", "Add Sunlight", "Sun key light + rays", "Lighting", true, 0.6, 0.12, 0.02, 0.5, "#ffd28a", "Warm light from a corner of the sky."),
        new("moonlight", "Add Moonlight", "Night grade + moon key", "Lighting", true, 0.6, 0.8, 0.1, 0.5, "#b8ccff", "Darker, bluer, with soft light from the moon."),
        new("lightrays", "Add Light Rays", "Volumetric / god rays", "Lighting", true, 0.6, 0.2, 0.0, 0.5, "#fff1c9", "Beams of light through the air."),
        new("lensflare", "Add Lens Flare", "Lens flare", "Lighting", true, 0.6, 0.78, 0.18, 0.4, "#ffe6b0"),
        new("glow", "Add Glow", "Bloom / glow", "Lighting", false, 0.5, Size: 0.5, Color: "#ffffff", Tip: "Bright parts shine softly."),
        new("flash", "Add Flash", "White flash (exposure spike)", "Lighting", false, 0.8, Color: "#ffffff"),
        new("shadow", "Add Shadow Patch", "Soft shadow / matte", "Lighting", true, 0.6, 0.5, 0.9, 0.3, "#000000", "A soft dark area (under a character, a corner)."),
        new("reflection", "Water Reflection", "Reflection (mirror + ripple)", "Lighting", true, 0.6, 0.5, 0.72, 0.4, "#2a4a6a", "Mirrors the picture above the line in water below it."),
        new("candlelight", "Candle Light", "Practical light, flicker", "Lighting", true, 0.6, 0.5, 0.65, 0.5, "#ffb35c"),
        new("firelight", "Firelight", "Fire light, flicker", "Lighting", true, 0.6, 0.5, 1.0, 0.5, "#ff8a3c"),
        // environment
        new("rain", "Add Rain", "Rain particles", "Weather", false, 0.6, Color: "#c8d6e6"),
        new("snow", "Add Snow", "Snow particles", "Weather", false, 0.6, Color: "#ffffff"),
        new("fog", "Add Fog", "Volumetric fog", "Weather", true, 0.5, 0.5, 0.6, 0.5, "#d7dde3"),
        new("mist", "Add Mist", "Ground mist", "Weather", true, 0.5, 0.5, 0.75, 0.5, "#d7dde3"),
        new("smoke", "Add Smoke", "Smoke plume (particles)", "Weather", true, 0.7, 0.5, 0.85, 0.4, "#8a8a8a"),
        new("fire", "Add Fire", "Fire (procedural flames)", "Weather", true, 0.7, 0.5, 0.92, 0.35, null, "Flames that flicker and light the place around them."),
        new("dust", "Add Dust", "Floating dust + haze", "Weather", false, 0.5, Color: "#f2d9a6"),
        new("wind", "Add Wind", "Wind streaks + blown leaves", "Weather", false, 0.5, Color: "#ffffff"),
        new("leaves", "Falling Leaves", "Falling leaves (particles)", "Weather", false, 0.5),
        new("insects", "Flying Insects", "Insect swarm", "Weather", true, 0.5, 0.5, 0.4, 0.3, "#141414"),
        new("fireflies", "Fireflies", "Fireflies (glow particles)", "Weather", false, 0.6, Color: "#d8ff6a"),
        new("lightning", "Lightning", "Lightning strike + flash", "Weather", false, 0.7),
        new("thunderstorm", "Thunderstorm", "Storm: rain + lightning + grade", "Weather", false, 0.7),
        // cinematic
        new("motionblur", "Motion Blur", "Motion blur (temporal)", "Cinematic", false, 0.6),
        new("dof", "Blur Background (focus)", "Depth of field", "Cinematic", true, 0.6, 0.5, 0.55, 0.4, null, "Sharp around the point, blurred away from it."),
        new("blur", "Blur Everything", "Gaussian blur", "Cinematic", false, 0.4),
        new("shake", "Camera Shake", "Camera shake", "Cinematic", false, 0.5),
        new("grain", "Add Film Texture", "Film grain", "Cinematic", false, 0.4),
        new("vignette", "Dark Edges", "Vignette", "Cinematic", false, 0.5),
        new("lensdistort", "Lens Bend", "Lens distortion (barrel)", "Cinematic", false, 0.5),
        new("chromatic", "Colour Fringe", "Chromatic aberration", "Cinematic", false, 0.5),
        new("glitch", "Glitch", "Digital glitch", "Cinematic", false, 0.6),
        new("slowzoom", "Slow Zoom", "Push-in (scale ramp)", "Cinematic", true, 0.5, 0.5, 0.45, 0.4),
        new("fade", "Cinematic Fade", "Fade from / to black", "Cinematic", false, 0.5, Color: "#000000"),
        new("letterbox", "Cinema Bars", "Letterbox 2.39:1", "Cinematic", false, 1.0),
        new("oldfilm", "Old Film Look", "Film damage: sepia, flicker, scratches", "Cinematic", false, 0.6),
        new("lightleak", "Light Leaks", "Film light leak (screen)", "Cinematic", false, 0.5, Color: "#ff8a3c", Tip: "Warm soft glows drifting in from the edges, like old film."),
        // fantasy
        new("magicglow", "Magical Glow", "Aura glow", "Fantasy", true, 0.6, 0.5, 0.55, 0.5, "#b58cff"),
        new("sparkles", "Sparkles", "Twinkle particles", "Fantasy", true, 0.6, 0.5, 0.5, 0.35, "#fff6c8"),
        new("magicdust", "Magic Dust", "Particle trail", "Fantasy", true, 0.6, 0.5, 0.5, 0.4, "#ffd76a"),
        new("energywaves", "Energy Waves", "Shockwave rings", "Fantasy", true, 0.6, 0.5, 0.5, 0.5, "#7fe0ff"),
        new("lightparticles", "Light Particles", "Bokeh particles", "Fantasy", false, 0.5, Color: "#fff0d0"),
        new("portal", "Magic Portal", "Portal (swirl)", "Fantasy", true, 0.7, 0.5, 0.5, 0.5, "#8a5cff"),
        // sky & scene objects
        new("sun", "Add the Sun", "Sun disc + glow", "Sky & objects", true, 0.8, 0.8, 0.15, 0.4, "#ffe08a"),
        new("moon", "Add the Moon", "Moon disc + glow", "Sky & objects", true, 0.9, 0.8, 0.16, 0.4, "#f3f0dc"),
        new("clouds", "Add Clouds", "Drifting clouds", "Sky & objects", true, 0.8, 0.5, 0.15, 0.5, "#ffffff"),
        new("birds", "Birds Flying", "Bird flock", "Sky & objects", true, 0.6, 0.5, 0.22, 0.5, "#1a1a1a"),
        new("stars", "Twinkling Stars", "Star field", "Sky & objects", true, 0.6, 0.5, 0.45, 0.5),
    };

    public sealed record Named(string Id, string Easy, string Pro);

    public static readonly Named[] Transitions =
    {
        new("dissolve", "Smooth Mix", "Cross dissolve"), new("fadeblack", "Fade Through Black", "Dip to black"),
        new("fadewhite", "Fade Through White", "Dip to white"), new("wipeleft", "Wipe Left", "Linear wipe ←"),
        new("wiperight", "Wipe Right", "Linear wipe →"), new("wipeup", "Wipe Up", "Linear wipe ↑"), new("wipedown", "Wipe Down", "Linear wipe ↓"),
        new("slideleft", "Slide In From Right", "Slide"), new("slideright", "Slide In From Left", "Slide"),
        new("push", "Push", "Push"), new("zoom", "Zoom In", "Zoom transition"), new("circle", "Circle Open", "Iris"),
        new("blur", "Blur Mix", "Blur dissolve"),
    };

    public static readonly Named[] TextAnimations =
    {
        new("none", "None", "Cut"), new("fade", "Fade", "Opacity"), new("slideup", "Slide Up", "Position Y"),
        new("slidedown", "Slide Down", "Position Y"), new("slideleft", "Slide In From Right", "Position X"),
        new("slideright", "Slide In From Left", "Position X"), new("pop", "Pop", "Scale + overshoot"), new("zoom", "Zoom", "Scale"),
        new("typewriter", "Typewriter", "Reveal (linear wipe)"), new("wipe", "Wipe In", "Reveal (eased)"), new("bounce", "Bounce", "Position spring"),
    };

    public static readonly Named[] BlendModes =
    {
        new("normal", "Normal", "Normal"), new("screen", "Lighten (screen)", "Screen"), new("add", "Add Light", "Add"),
        new("multiply", "Darken (multiply)", "Multiply"), new("overlay", "Overlay", "Overlay"), new("lighten", "Lighter Only", "Lighten"),
        new("darken", "Darker Only", "Darken"),
    };

    // ---------------------------------------------------------------- 🔗 node compositor (Renderer2D/studio_nodes.py)
    /// <param name="Kind">num · color · choice · bool · media · effect</param>
    public sealed record NodeParam(string Key, string Easy, string Pro, string Kind, double Min = 0, double Max = 1, double Step = 0.01,
        object? Def = null, string[]? Choices = null, string Unit = "", bool Animate = true);

    /// <param name="Inputs">the picture inputs: img / bg / fg / mask (mask is always optional)</param>
    public sealed record NodeType(string Id, string Easy, string Pro, string Category, string Icon, string[] Inputs, NodeParam[] Params, string Tip = "");

    private static NodeParam N(string k, string e, string p, double min, double max, double step, double def, string unit = "") => new(k, e, p, "num", min, max, step, def, null, unit);
    private static NodeParam C(string k, string e, string p, string def) => new(k, e, p, "color", Def: def, Animate: false);
    private static NodeParam Ch(string k, string e, string p, string def, params string[] choices) => new(k, e, p, "choice", Def: def, Choices: choices, Animate: false);
    private static NodeParam B(string k, string e, string p) => new(k, e, p, "bool", Def: false, Animate: false);

    public static readonly NodeType[] NodeTypes =
    {
        new("in", "This clip", "MediaIn", "Sources", "🎬", Array.Empty<string>(), Array.Empty<NodeParam>(), "The clip's own picture (after its background removal)."),
        new("media", "Another picture / video", "MediaIn (loader)", "Sources", "🖼", Array.Empty<string>(), new[]
        {
            new NodeParam("media", "Which file", "Media", "media", Animate: false),
            Ch("fit", "Fill the picture", "Resize mode", "fill", "fill:Fill (crop the edges)", "fit:Fit (whole picture)", "stretch:Stretch"),
            N("offset", "Start later / earlier", "Time offset", -30, 30, 0.05, 0, "s"), B("loop", "Repeat", "Loop"),
        }, "A file from 📁 Media, at the clip's time – for a new sky, a picture-in-picture, a texture."),
        new("solid", "Colour / gradient", "Background (solid)", "Sources", "🟦", Array.Empty<string>(), new[]
        {
            C("color", "Colour (top)", "Colour 1", "#1e3c72"), C("color2", "Colour (bottom)", "Colour 2", ""),
            N("opacity", "See-through", "Alpha", 0, 1, 0.01, 1, "%"),
        }),
        new("mask", "Shape mask", "Polygon / ellipse / rectangle mask", "Masks", "⬭", new[] { "mask" }, new[]
        {
            Ch("shape", "Shape", "Mask type", "ellipse", "ellipse:Circle / oval", "rect:Rectangle", "linear:Straight gradient"),
            N("x", "Left ↔ right", "Centre X", -0.5, 1.5, 0.001, 0.5), N("y", "Up ↕ down", "Centre Y", -0.5, 1.5, 0.001, 0.5),
            N("w", "Width", "Width", 0.01, 2, 0.01, 0.5), N("h", "Height", "Height", 0.01, 2, 0.01, 0.5),
            N("angle", "Turn", "Angle", -180, 180, 0.5, 0, "°"), N("soft", "Soft edge", "Feather", 0, 1, 0.01, 0.2, "%"),
            B("invert", "Outside instead of inside", "Invert"),
            Ch("combine", "With the mask input", "Mask combine", "multiply", "multiply:Only where both (intersect)", "add:Either (union)", "subtract:Cut it out (subtract)"),
        }, "A shape that limits where another node works (plug it into a 🟣 mask input)."),
        new("merge", "Put on top (merge)", "Merge", "Combine", "⧉", new[] { "bg", "fg", "mask" }, new[]
        {
            Ch("blend", "How it mixes", "Apply mode", "normal", "normal:Normal", "screen:Lighten (screen)", "add:Add light", "multiply:Darken (multiply)", "overlay:Overlay", "lighten:Lighter only", "darken:Darker only"),
            N("opacity", "See-through", "Blend", 0, 1, 0.01, 1, "%"),
            N("x", "Left ↔ right", "Centre X", -0.5, 1.5, 0.001, 0.5), N("y", "Up ↕ down", "Centre Y", -0.5, 1.5, 0.001, 0.5),
            N("scale", "Size", "Size", 0.02, 4, 0.01, 1, "×"), N("rotation", "Rotate", "Angle", -180, 180, 0.5, 0, "°"),
        }, "Puts the 🟢 front picture over the 🟡 back picture."),
        new("transform", "Move / size", "Transform", "Shape", "✥", new[] { "img" }, new[]
        {
            N("x", "Left ↔ right", "Centre X", -0.5, 1.5, 0.001, 0.5), N("y", "Up ↕ down", "Centre Y", -0.5, 1.5, 0.001, 0.5),
            N("scale", "Size", "Size", 0.02, 4, 0.01, 1, "×"), N("rotation", "Rotate", "Angle", -180, 180, 0.5, 0, "°"),
            B("flipH", "Mirror", "Flip horizontal"),
        }),
        new("crop", "Cut the edges", "Crop", "Shape", "✂", new[] { "img" }, new[]
        {
            N("l", "Left", "Crop left", 0, 0.95, 0.005, 0, "%"), N("r", "Right", "Crop right", 0, 0.95, 0.005, 0, "%"),
            N("t", "Top", "Crop top", 0, 0.95, 0.005, 0, "%"), N("b", "Bottom", "Crop bottom", 0, 0.95, 0.005, 0, "%"),
        }),
        new("key", "Remove a colour", "Keyer (chroma / luma)", "Matte", "🟩", new[] { "img" }, new[]
        {
            Ch("type", "Remove", "Key type", "chroma", "chroma:Green / blue screen", "color:One colour (a sky)", "luma:Dark parts"),
            C("color", "Colour to remove", "Key colour", "#00ff00"),
            N("similarity", "How much", "Tolerance", 0, 1, 0.01, 0.25, "%"), N("smooth", "Soft edges", "Softness", 0.01, 0.6, 0.01, 0.1, "%"),
            N("spill", "Remove fringes", "Spill suppression", 0, 1, 0.01, 0.5, "%"), N("low", "Darker than", "Luma low", 0, 1, 0.01, 0.1, "%"),
        }),
        new("matte", "Use a mask as see-through", "Matte control", "Matte", "◐", new[] { "img", "mask" }, new[]
        {
            Ch("source", "Take it from the mask's", "Matte channel", "alpha", "alpha:Shape (alpha)", "luma:Brightness (luma)"),
            B("invert", "Keep the outside instead", "Invert"), N("grow", "Grow / shrink the edge", "Erode / dilate", -1, 1, 0.01, 0, "±"),
            N("soft", "Soften the edge", "Matte blur", 0, 1, 0.01, 0, "%"),
        }, "The picture stays only where the 🟣 mask is."),
        new("grade", "Colour", "Colour corrector", "Colour", "🎨", new[] { "img", "mask" }, new[]
        {
            N("exposure", "Brightness", "Exposure", -2, 2, 0.01, 0, "±"), N("contrast", "Contrast", "Contrast", -1, 1, 0.01, 0, "±"),
            N("saturation", "Colour richness", "Saturation", -1, 1, 0.01, 0, "±"), N("temperature", "Warm ↔ cool", "Temperature", -1, 1, 0.01, 0, "±"),
            N("tint", "Green ↔ pink", "Tint", -1, 1, 0.01, 0, "±"), N("highlights", "Bright parts", "Highlights", -1, 1, 0.01, 0, "±"),
            N("shadows", "Dark parts", "Shadows", -1, 1, 0.01, 0, "±"), N("hue", "Change colour", "Hue", -180, 180, 1, 0, "°"),
        }, "Colour only where the 🟣 mask is (or everywhere without one)."),
        new("blur", "Blur", "Blur", "Filter", "🌫", new[] { "img", "mask" }, new[] { N("size", "How much", "Blur size", 0, 1, 0.01, 0.3, "%") }),
        new("glow", "Glow", "Soft glow (bloom)", "Filter", "✨", new[] { "img", "mask" }, new[]
        {
            N("threshold", "From how bright", "Threshold", 0, 1, 0.01, 0.6, "%"), N("size", "Size", "Glow size", 0, 1, 0.01, 0.4, "%"),
            N("strength", "Strength", "Gain", 0, 2, 0.01, 0.8, "×"), C("color", "Colour", "Glow tint", "#ffffff"),
        }),
        new("invert", "Negative", "Invert colours", "Filter", "◑", new[] { "img", "mask" }, Array.Empty<NodeParam>()),
        new("fx", "Library effect", "Effect (from the ✨ library)", "Filter", "🔥", new[] { "img", "mask" }, new[]
        {
            new NodeParam("name", "Effect", "Effect", "effect", Def: "fog", Animate: false), N("intensity", "Strength", "Amount", 0, 1, 0.01, 0.6, "%"),
            N("x", "Left ↔ right", "Position X", 0, 1, 0.001, 0.5), N("y", "Up ↕ down", "Position Y", 0, 1, 0.001, 0.5),
            N("size", "Size", "Size", 0, 1, 0.01, 0.4, "%"), C("color", "Colour", "Colour", "#ffffff"),
        }, "Any of the effects (fog, fire, rain, light rays …) – only where the 🟣 mask is."),
        new("out", "Result", "MediaOut", "Result", "🏁", new[] { "img" }, Array.Empty<NodeParam>(), "What this clip shows on the timeline."),
    };

    public static object NodesView() => NodeTypes.Select(n => new
    {
        id = n.Id, easy = n.Easy, pro = n.Pro, category = n.Category, icon = n.Icon, inputs = n.Inputs, tip = n.Tip,
        @params = n.Params.Select(p => new
        {
            key = p.Key, easy = p.Easy, pro = p.Pro, kind = p.Kind, min = p.Min, max = p.Max, step = p.Step, def = p.Def,
            choices = p.Choices?.Select(c => { var i = c.IndexOf(':'); return new { id = c[..i], easy = c[(i + 1)..] }; }), unit = p.Unit, animate = p.Animate && p.Kind == "num",
        }),
    });

    public static object View(EditStudioService s) => new
    {
        nodes = NodesView(),
        effects = Effects.Select(e => new
        {
            id = e.Id, easy = e.Easy, pro = e.Pro, category = e.Category, positioned = e.Positioned, tip = e.Tip,
            defaults = new { intensity = e.Intensity, x = e.X, y = e.Y, size = e.Size, color = e.Color },
        }),
        transitions = Transitions, textAnimations = TextAnimations, blendModes = BlendModes,
        presets = File.Exists(s.PresetsFile) ? JsonNode.Parse(File.ReadAllText(s.PresetsFile)) : null,
        fonts = s.Fonts().Keys,
        actions = Catalog.Actions,
        bodies = new { people = Catalog.PeopleBases, animals = Catalog.AnimalBases, birds = Catalog.BirdBases },
    };
}

/// <summary>
/// 🤖 The editing assistant: understands plain instructions ("make this scene more cinematic", "add fog behind the
/// character", "reduce the background music") with rules – no AI service – and turns them into real edits of the
/// project. The browser shows a before / after picture and applies them only when you say so (one undo step).
/// </summary>
public static class EditAssistant
{
    public sealed record Result(JsonObject Project, List<string> Done, List<string> Notes, bool Understood);

    private static readonly CultureInfo Inv = CultureInfo.InvariantCulture;

    public static Result Interpret(string text, JsonObject project, string? clipId, double playhead)
    {
        var p = (JsonObject)project.DeepClone();
        var done = new List<string>();
        var notes = new List<string>();
        var s = " " + Regex.Replace((text ?? "").ToLowerInvariant(), @"[^\p{L}\p{N}%.\- ""]", " ") + " ";
        double amount = Has(s, "slightly", "a little", "a bit", "little", "subtle", "light ", "gently", "soft") ? 0.5
            : Has(s, "a lot", "much ", "very", "strong", "heavy", "heavily", "dramatic", "really") ? 1.6 : 1.0;
        var clips = Arr(p, "clips");
        var tracks = Arr(p, "tracks");
        var sel = clips.OfType<JsonObject>().FirstOrDefault(c => (string?)c["id"] == clipId);
        // the span the instruction is about: the selected clip, else the scene under the playhead, else everything
        double total = Math.Max(EditStudioService.Duration(p), 1);
        bool sceneWords = Has(s, "this scene", "this clip", "this shot", "here", "this part");
        var (spanStart, spanDur, spanName) = Span(p, sel, playhead, sceneWords, total);

        // ---------------------------------------------------------------- colour & light
        var col = sel is not null && sel["color"] is JsonObject && (string?)sel["type"] is "video" or "image" && sceneWords
            ? (JsonObject)sel["color"]! : Obj(p, "color");
        string where = ReferenceEquals(col, p["color"]) ? "the whole video" : "the selected clip";
        void Adj(string key, double by, string what)
        {
            var v = Math.Round(Math.Clamp(EditStudioService.Num(col, key) + by * amount, -2, 2), 3);
            col[key] = v;
            done.Add($"{what} ({key} {(by >= 0 ? "+" : "")}{(by * amount).ToString("0.##", Inv)}) on {where}");
        }
        if (Has(s, "brighter", "increase brightness", "more brightness", "brighten", "more light", "too dark", "lighter")) Adj("exposure", 0.25, "Brighter");
        else if (Has(s, "darker", "decrease brightness", "reduce brightness", "less brightness", "too bright", "darken")) Adj("exposure", -0.25, "Darker");
        if (Has(s, "more contrast", "increase contrast", "punchy", "punchier")) Adj("contrast", 0.15, "More contrast");
        if (Has(s, "less contrast", "reduce contrast", "softer look")) Adj("contrast", -0.15, "Less contrast");
        if (Has(s, "more colorful", "more colourful", "richer", "vibrant", "more saturat", "increase saturation", "colors pop", "colours pop"))
            Adj("saturation", 0.2, "Richer colours");
        if (Has(s, "less color", "less colour", "desaturat", "muted", "reduce saturation", "dull")) Adj("saturation", -0.2, "Calmer colours");
        if (Has(s, "warmer", "warm ")) Adj("temperature", 0.25, "Warmer");
        if (Has(s, "cooler", "colder", "cold ", "cool ", "bluer")) Adj("temperature", -0.25, "Cooler");
        if (Has(s, "sharper", "sharpen", "more detail", "crisp")) Adj("sharpness", 0.3, "Sharper");

        string? preset = Has(s, "horror", "scary", "spooky", "creepy") ? "horror"
            : Has(s, "golden hour", "golden", "sunset look") ? "golden"
            : Has(s, "vintage", "retro", "old look") ? "vintage"
            : Has(s, "dramatic") && !Has(s, "dramatic light") ? "dramatic"
            : Has(s, "fantasy", "magical look", "dreamy") ? "fantasy"
            : Has(s, "children", "kids", "cartoon look", "colourful cartoon", "colorful cartoon") ? "children"
            : Has(s, "village") && Has(s, "natural", "look", "cinematic", "real") ? "village"
            : Has(s, "cinematic", "film look", "movie look", "professional animated film", "professional film", "like a film", "like a movie") ? "cinematic"
            : Has(s, "improve the colo", "fix the colo", "better colo", "colour correct", "color correct", "natural", "realistic colo") ? "natural"
            : Has(s, "moonlit", "night look", "make it night", "look like night") ? "moonlight" : null;
        if (preset is not null)
        {
            ApplyPreset(col, preset, amount);
            done.Add($"Colour look \"{PresetName(preset)}\" on {where} (the sliders show it – change anything after)");
        }

        // ---------------------------------------------------------------- effects
        bool behind = Has(s, "behind the character", "behind the people", "behind them", "behind him", "behind her", "in the background", "background only");
        var fxWords = new (string Id, string[] Words)[]
        {
            ("thunderstorm", ["thunderstorm", "storm"]), ("rain", ["rain"]), ("snow", ["snow"]), ("mist", ["mist"]), ("fog", ["fog", "haze", "foggy"]),
            ("smoke", ["smoke"]), ("fire", ["fire", "flame", "bonfire", "campfire"]), ("fireflies", ["firefl"]), ("lightning", ["lightning"]),
            ("sparkles", ["sparkle", "twinkle"]), ("magicdust", ["magic dust", "fairy dust"]), ("magicglow", ["magical glow", "magic glow", "aura"]),
            ("portal", ["portal"]), ("energywaves", ["energy wave", "shockwave"]), ("lightparticles", ["light particle", "bokeh", "floating light"]),
            ("lightrays", ["light ray", "god ray", "sun ray", "rays of light", "sunbeam"]), ("lensflare", ["lens flare", "flare"]),
            ("sunlight", ["sunlight", "sunshine", "sunny"]), ("moonlight", ["moonlight", "moon light"]), ("moon", [" moon "]), ("sun", [" sun "]),
            ("clouds", ["cloud"]), ("birds", ["bird"]), ("stars", ["star"]), ("dust", ["dust"]), ("leaves", ["leaves", "falling leaf"]),
            ("wind", ["wind", "windy", "breeze"]), ("insects", ["insect", "flies", "mosquito"]), ("candlelight", ["candle"]),
            ("firelight", ["firelight", "fire light"]), ("reflection", ["reflection", "water reflect"]), ("grain", ["grain", "film texture", "film noise"]),
            ("vignette", ["vignette", "dark edges", "dark corners"]), ("letterbox", ["letterbox", "cinema bars", "black bars", "widescreen bars"]),
            ("oldfilm", ["old film", "film damage", "sepia"]), ("glitch", ["glitch"]), ("shake", ["shake", "earthquake", "tremble"]),
            ("glow", [" glow ", "bloom"]), ("flash", ["flash"]), ("chromatic", ["chromatic", "colour fringe", "color fringe"]),
            ("motionblur", ["motion blur"]),
        };
        var added = new HashSet<string>();
        foreach (var (id, words) in fxWords)
        {
            if (!words.Any(w => s.Contains(w, StringComparison.Ordinal)) || added.Contains(id)) continue;
            if (id == "fog" && added.Contains("mist")) continue;
            if (id == "moon" && (added.Contains("moonlight") || Has(s, "moonlight"))) continue;
            if (id == "sun" && (added.Contains("sunlight") || Has(s, "sunlight", "sunset"))) continue;
            if (id == "glow" && added.Contains("magicglow")) continue;
            if (id == "fire" && (added.Contains("firelight") || s.Contains("firefl", StringComparison.Ordinal))) continue;
            if (id == "rain" && added.Contains("thunderstorm")) continue;
            if (id == "lightning" && added.Contains("thunderstorm")) continue;
            if (id == "shake")
            {
                Obj(p, "camera")["shake"] = Math.Round(0.4 * amount, 2);
                done.Add("Camera shake on the whole video");
                added.Add(id);
                continue;
            }
            var e = EditCatalog.Effects.First(x => x.Id == id);
            var fx = new JsonObject { ["name"] = id, ["intensity"] = Math.Round(Math.Clamp(e.Intensity * amount, 0.1, 1), 2) };
            if (e.Positioned) { fx["x"] = e.X; fx["y"] = e.Y; fx["size"] = e.Size; }
            if (e.Color is not null) fx["color"] = e.Color;
            var pos = Position(s);
            if (pos is not null && e.Positioned) { fx["x"] = pos.Value.X; fx["y"] = pos.Value.Y; }
            string trackId;
            if (behind)
            {
                // between the place and the characters (only possible when they are on separate tracks)
                var bg = tracks.OfType<JsonObject>().FirstOrDefault(t => (string?)t["role"] == "background" && !((bool?)t["hidden"] ?? false));
                if (bg is not null)
                {
                    trackId = EnsureTrackAfter(p, (string)bg["id"]!, "effects", "Effects (behind characters)");
                }
                else
                {
                    trackId = EnsureTrack(p, "effects", "Effects");
                    if (!notes.Contains(BehindNote)) notes.Add(BehindNote);
                }
            }
            else trackId = EnsureTrack(p, "effects", "Effects");
            clips.Add(new JsonObject
            {
                ["id"] = EditStudioService.NewId("c"), ["track"] = trackId, ["type"] = "effect", ["name"] = e.Easy,
                ["start"] = Math.Round(spanStart, 3), ["dur"] = Math.Round(spanDur, 3), ["effect"] = fx, ["keyframes"] = new JsonObject(),
            });
            done.Add($"{e.Easy} ({e.Pro}) – {spanName}{(behind && trackId.Contains("behind", StringComparison.Ordinal) ? ", behind the characters" : "")}");
            added.Add(id);
        }

        // ---------------------------------------------------------------- depth, shadows, background
        if (Has(s, "deeper", "more depth", "depth"))
        {
            var bgClips = ClipsOnRole(p, "background").ToList();
            if (bgClips.Count > 0)
            {
                foreach (var c in bgClips)
                {
                    var fxs = Arr(c, "fx");
                    fxs.Add(new JsonObject { ["type"] = "haze", ["intensity"] = Math.Round(0.25 * amount, 2), ["color"] = "#c9d6e6" });
                    fxs.Add(new JsonObject { ["type"] = "blur", ["intensity"] = Math.Round(0.08 * amount, 2) });
                }
                done.Add("Background further away: a little haze and softness on the background track (the characters stay sharp)");
            }
            else
            {
                clips.Add(EffectClip(p, "dof", spanStart, spanDur, amount));
                done.Add("Depth of field – sharp in the middle, softer away from it – " + spanName);
                notes.Add("For true depth (only the place blurred) open a generated video that was made with separate layers.");
            }
        }
        if (Has(s, "shadow"))
        {
            var targets = ClipsOnRole(p, "characters").Concat(ClipsOnRole(p, "overlay")).Where(c => (string?)c["type"] is "video" or "image").ToList();
            if (targets.Count > 0)
            {
                foreach (var c in targets)
                {
                    var fxs = Arr(c, "fx");
                    if (fxs.OfType<JsonObject>().Any(f => (string?)f["type"] == "shadow")) continue;
                    fxs.Add(new JsonObject { ["type"] = "shadow", ["intensity"] = Math.Round(Math.Clamp(0.55 * amount, 0.2, 0.9), 2), ["dx"] = 0.01, ["dy"] = 0.018, ["blur"] = 0.5 });
                }
                done.Add($"Soft drop shadows on {targets.Count} character / object clip(s)");
            }
            else
            {
                clips.Add(EffectClip(p, "shadow", spanStart, spanDur, amount));
                done.Add("A soft shadow patch at the bottom – " + spanName);
            }
        }
        if (Has(s, "sky") && Has(s, "realistic", "natural", "better", "beautiful", "real"))
        {
            clips.Add(EffectClip(p, "clouds", spanStart, spanDur, amount * 0.8));
            var c2 = Obj(p, "color");
            var bal = c2["balance"] as JsonObject ?? new JsonObject();
            bal["highs"] = new JsonArray(-0.02, 0.01, 0.06);
            c2["balance"] = bal;
            done.Add("Drifting clouds and a slightly bluer sky tone – " + spanName);
            notes.Add("To replace the sky completely: put a sky picture on a track below, then on the picture use Background › Remove a colour (sky).");
        }

        // ---------------------------------------------------------------- camera & speed
        var cam = Obj(p, "camera");
        var ck = Obj(cam, "keyframes");
        double z1 = 1 + 0.12 * amount;
        if (Has(s, "zoom in", "push in", "slow zoom", "cinematic zoom", "camera zoom", "zoom into"))
        {
            ck["zoom"] = new JsonArray(Kf(spanStart, 1.0, "inout"), Kf(spanStart + spanDur, Math.Round(z1, 3), "inout"));
            var pos = Position(s);
            if (pos is not null) { cam["x"] = pos.Value.X; cam["y"] = pos.Value.Y; }
            done.Add($"Slow camera zoom 100% → {z1 * 100:0}% – {spanName}");
        }
        else if (Has(s, "zoom out", "pull out", "pull back"))
        {
            ck["zoom"] = new JsonArray(Kf(spanStart, Math.Round(z1, 3), "inout"), Kf(spanStart + spanDur, 1.0, "inout"));
            done.Add($"Camera zoom out {z1 * 100:0}% → 100% – {spanName}");
        }
        if (Has(s, "pan left", "pan right", "camera left", "camera right"))
        {
            bool right = Has(s, "pan right", "camera right");
            ck["zoom"] ??= new JsonArray(Kf(spanStart, 1.12, "linear"), Kf(spanStart + spanDur, 1.12, "linear"));
            ck["x"] = new JsonArray(Kf(spanStart, right ? 0.44 : 0.56, "inout"), Kf(spanStart + spanDur, right ? 0.56 : 0.44, "inout"));
            done.Add($"Camera pans {(right ? "right" : "left")} (zoomed in a little so the edges stay covered) – {spanName}");
        }
        if (sel is not null && (string?)sel["type"] == "video")
        {
            if (Has(s, "slow motion", "slow-mo", "slowmo", "slower"))
            {
                double sp = amount > 1 ? 0.33 : amount < 1 ? 0.75 : 0.5;
                double oldSp = EditStudioService.Num(sel, "speed", 1);
                sel["speed"] = sp;
                sel["smooth"] = true;
                sel["dur"] = Math.Round(EditStudioService.Num(sel, "dur") * oldSp / sp, 3);
                done.Add($"Smooth slow motion {sp:0.##}× on the selected clip (in-between pictures from the movement)");
            }
            else if (Has(s, "speed up", "faster", "fast motion"))
            {
                double sp = amount > 1 ? 2.5 : 1.5;
                double oldSp = EditStudioService.Num(sel, "speed", 1);
                sel["speed"] = sp;
                sel["dur"] = Math.Round(EditStudioService.Num(sel, "dur") * oldSp / sp, 3);
                done.Add($"Speed {sp:0.##}× on the selected clip");
            }
        }

        // ---------------------------------------------------------------- sound
        var musicTracks = tracks.OfType<JsonObject>().Where(t => (string?)t["kind"] == "audio" && (string?)t["role"] == "music").ToList();
        var dialogueTracks = tracks.OfType<JsonObject>().Where(t => (string?)t["kind"] == "audio" && (string?)t["role"] is "dialogue" or "narration" or "voice").ToList();
        bool musicWord = Has(s, "music", "song", "background score", "bgm");
        if (musicWord && Has(s, "reduce", "lower", "quieter", "softer", "too loud", "decrease", "down", "less"))
        {
            foreach (var t in musicTracks) t["volume"] = Math.Round(EditStudioService.Num(t, "volume") - 6 * amount, 1);
            done.Add(musicTracks.Count > 0 ? $"Music {6 * amount:0} dB quieter ({musicTracks.Count} track(s))" : "No music track to change");
        }
        else if (musicWord && Has(s, "louder", "increase", "raise", "up ", "more music"))
        {
            foreach (var t in musicTracks) t["volume"] = Math.Round(EditStudioService.Num(t, "volume") + 4 * amount, 1);
            done.Add(musicTracks.Count > 0 ? $"Music {4 * amount:0} dB louder" : "No music track to change");
        }
        if (musicWord && Has(s, "duck", "under the voice", "under voice", "behind the voice"))
        {
            foreach (var t in musicTracks) t["duck"] = true;
            done.Add("The music now ducks under the voices");
        }
        var voiceClips = clips.OfType<JsonObject>().Where(c => dialogueTracks.Any(t => (string?)t["id"] == (string?)c["track"])).ToList();
        if (voiceClips.Count == 0)
            voiceClips = clips.OfType<JsonObject>().Where(c => (string?)c["type"] is "audio" or "video" && !musicTracks.Any(t => (string?)t["id"] == (string?)c["track"])).ToList();
        if (Has(s, "voice clear", "clearer voice", "clear voice", "voice clearer", "clarity", "dialogue clear", "speech clear", "enhance voice", "voice enhance"))
        {
            foreach (var c in voiceClips) { var a = Obj(c, "audio"); a["voiceClear"] = true; a["denoise"] = Math.Max(EditStudioService.Num(a, "denoise"), 0.3); }
            done.Add($"Clearer voices on {voiceClips.Count} clip(s): rumble cut, presence lifted, gentle compression, light noise reduction");
        }
        if (Has(s, "noise", "hiss", "hum", "denoise"))
        {
            var target = Has(s, "music") ? clips.OfType<JsonObject>().Where(c => musicTracks.Any(t => (string?)t["id"] == (string?)c["track"])).ToList() : voiceClips;
            foreach (var c in target) Obj(c, "audio")["denoise"] = Math.Round(Math.Clamp(0.5 * amount, 0.2, 1), 2);
            done.Add($"Background noise reduced on {target.Count} clip(s)");
        }
        if (Has(s, "louder voice", "voice louder", "increase voice", "voices louder", "dialogue louder"))
        {
            foreach (var t in dialogueTracks) t["volume"] = Math.Round(EditStudioService.Num(t, "volume") + 3 * amount, 1);
            done.Add($"Voices {3 * amount:0} dB louder");
        }
        if (Has(s, "echo")) { foreach (var c in voiceClips) Obj(c, "audio")["echo"] = Math.Round(0.4 * amount, 2); done.Add("Echo on the voices"); }
        if (Has(s, "reverb", "hall", "cave")) { foreach (var c in voiceClips) Obj(c, "audio")["reverb"] = Math.Round(0.4 * amount, 2); done.Add("Room reverb on the voices"); }

        // ---------------------------------------------------------------- text
        var quoted = Regex.Match(text ?? "", "[\"“”'‘’]([^\"“”'‘’]{1,200})[\"“”'‘’]");
        if (quoted.Success && Has(s, "title", "text", "caption", "heading", "write"))
        {
            var tid = EnsureTrack(p, "text", "Text & titles");
            var c = EditStudioService.SubtitleClip(tid, spanStart, Math.Min(spanDur, 5), quoted.Groups[1].Value);
            var tx = (JsonObject)c["text"]!;
            tx["size"] = 84;
            tx["animIn"] = "pop";
            tx["animOut"] = "fade";
            tx["color"] = "#ffe9a8";
            tx["outline"] = 5;
            c["transform"]!["y"] = Has(s, "bottom") ? 0.82 : 0.2;
            c["name"] = "Title";
            clips.Add(c);
            done.Add($"Animated title \"{quoted.Groups[1].Value}\" at {spanStart:0.#} s");
        }
        if (Has(s, "fade in") || Has(s, "fade out") || (Has(s, "fade") && !added.Contains("fade") && done.Count == 0))
        {
            clips.Add(EffectClip(p, "fade", 0, total, 1));
            done.Add("Cinematic fade in at the start and out at the end");
        }

        if (done.Count == 0)
            notes.Add("I did not understand that yet. Try for example: \"make this scene more cinematic\", \"increase brightness slightly\", " +
                      "\"add moonlight\", \"add fog behind the character\", \"add fire on the left\", \"reduce background music\", \"make the voice clearer\", " +
                      "\"add a slow cinematic zoom\", \"add birds flying\", \"add realistic shadows\", \"make the background look deeper\", " +
                      "\"add title 'The Haunted Night'\".");
        return new Result(p, done, notes, done.Count > 0);
    }

    private const string BehindNote = "\"Behind the character\" needs the place and the characters on separate tracks (open a generated video made with layers). " +
                                      "It was put over the whole picture instead.";

    private static bool Has(string s, params string[] words) => words.Any(w => s.Contains(w, StringComparison.Ordinal));

    private static JsonArray Arr(JsonObject o, string key)
    {
        if (o[key] is JsonArray a) return a;
        var n = new JsonArray();
        o[key] = n;
        return n;
    }

    private static JsonObject Obj(JsonObject o, string key)
    {
        if (o[key] is JsonObject a) return a;
        var n = new JsonObject();
        o[key] = n;
        return n;
    }

    private static JsonObject Kf(double t, double v, string ease) => new() { ["t"] = Math.Round(t, 3), ["v"] = v, ["ease"] = ease };

    private static (double X, double Y)? Position(string s)
    {
        double? x = Has(s, " left") ? 0.22 : Has(s, " right") ? 0.78 : Has(s, "center", "centre", "middle") ? 0.5 : null;
        double? y = Has(s, " top", " sky") ? 0.2 : Has(s, "bottom", "ground", "floor") ? 0.88 : null;
        if (x is null && y is null) return null;
        return (x ?? 0.5, y ?? 0.6);
    }

    private static (double, double, string) Span(JsonObject p, JsonObject? sel, double playhead, bool scene, double total)
    {
        if (sel is not null && (string?)sel["type"] is "video" or "image" or "character")
            return (EditStudioService.Num(sel, "start"), Math.Max(0.5, EditStudioService.Num(sel, "dur")), "during the selected clip");
        if (scene)
        {
            // the scene under the playhead = between the markers around it, else the main clip there
            var marks = (p["markers"] as JsonArray ?? []).OfType<JsonObject>().Select(m => EditStudioService.Num(m, "t")).OrderBy(t => t).ToList();
            if (marks.Count > 0)
            {
                double a = marks.Where(t => t <= playhead + 1e-3).DefaultIfEmpty(0).Max();
                double b = marks.Where(t => t > playhead + 1e-3).DefaultIfEmpty(total).Min();
                return (a, Math.Max(0.5, b - a), $"in this scene ({a:0.#}–{b:0.#} s)");
            }
            var under = (p["clips"] as JsonArray ?? []).OfType<JsonObject>()
                .Where(c => (string?)c["type"] is "video" or "image" && EditStudioService.Num(c, "start") <= playhead && playhead < EditStudioService.Num(c, "start") + EditStudioService.Num(c, "dur"))
                .OrderByDescending(c => EditStudioService.Num(c, "dur")).FirstOrDefault();
            if (under is not null)
                return (EditStudioService.Num(under, "start"), EditStudioService.Num(under, "dur"), "during the clip under the playhead");
        }
        return (0, total, "over the whole video");
    }

    private static IEnumerable<JsonObject> ClipsOnRole(JsonObject p, string role)
    {
        var ids = (p["tracks"] as JsonArray ?? []).OfType<JsonObject>().Where(t => (string?)t["role"] == role).Select(t => (string?)t["id"]).ToHashSet();
        return (p["clips"] as JsonArray ?? []).OfType<JsonObject>().Where(c => ids.Contains((string?)c["track"]));
    }

    private static string EnsureTrack(JsonObject p, string role, string name)
    {
        var tracks = Arr(p, "tracks");
        var t = tracks.OfType<JsonObject>().FirstOrDefault(x => (string?)x["role"] == role && (string?)x["kind"] == "video");
        if (t is not null) return (string)t["id"]!;
        var id = role[..2] + EditStudioService.NewId("", 4);
        // above the pictures, below text / subtitles
        int at = tracks.OfType<JsonObject>().ToList().FindIndex(x => (string?)x["kind"] != "video" || (string?)x["role"] is "text" or "subtitle");
        var nt = EditStudioService.Track(id, "video", role, name);
        if (at < 0) tracks.Add(nt); else tracks.Insert(at, nt);
        return id;
    }

    private static string EnsureTrackAfter(JsonObject p, string afterId, string role, string name)
    {
        var tracks = Arr(p, "tracks");
        var list = tracks.OfType<JsonObject>().ToList();
        int i = list.FindIndex(x => (string?)x["id"] == afterId);
        if (i + 1 < list.Count && (string?)list[i + 1]["role"] == role) return (string)list[i + 1]["id"]!;
        var id = "fxbehind" + EditStudioService.NewId("", 4);
        tracks.Insert(i + 1, EditStudioService.Track(id, "video", role, name));
        return id;
    }

    private static JsonObject EffectClip(JsonObject p, string id, double start, double dur, double amount)
    {
        var e = EditCatalog.Effects.First(x => x.Id == id);
        var fx = new JsonObject { ["name"] = id, ["intensity"] = Math.Round(Math.Clamp(e.Intensity * amount, 0.1, 1), 2) };
        if (e.Positioned) { fx["x"] = e.X; fx["y"] = e.Y; fx["size"] = e.Size; }
        if (e.Color is not null) fx["color"] = e.Color;
        return new JsonObject
        {
            ["id"] = EditStudioService.NewId("c"), ["track"] = EnsureTrack(p, "effects", "Effects"), ["type"] = "effect", ["name"] = e.Easy,
            ["start"] = Math.Round(start, 3), ["dur"] = Math.Round(dur, 3), ["effect"] = fx, ["keyframes"] = new JsonObject(),
        };
    }

    private static readonly Lazy<JsonObject?> Presets = new(() =>
    {
        var f = Path.Combine(AppContext.BaseDirectory, "Renderer2D", "studio_presets.json");
        if (!File.Exists(f)) f = Path.Combine(Directory.GetCurrentDirectory(), "Renderer2D", "studio_presets.json");
        return File.Exists(f) ? JsonNode.Parse(File.ReadAllText(f)) as JsonObject : null;
    });

    private static string PresetName(string id) => (string?)Presets.Value?[id]?["name"] ?? id;

    private static void ApplyPreset(JsonObject col, string id, double amount)
    {
        var vals = Presets.Value?[id]?["values"] as JsonObject;
        if (vals is null) return;
        double k = Math.Clamp(amount, 0.4, 1.4);
        foreach (var (key, v) in vals)
        {
            if (v is JsonObject bal)
            {
                var nb = new JsonObject();
                foreach (var (bk, bv) in bal)
                    nb[bk] = new JsonArray((bv as JsonArray ?? []).Select(x => (JsonNode)Math.Round((x?.GetValue<double>() ?? 0) * k, 3)).ToArray());
                col[key] = nb;
            }
            else if (v is JsonValue jv && jv.TryGetValue<double>(out var d)) col[key] = Math.Round(d * k, 3);
        }
        col["preset"] = id;
    }
}
