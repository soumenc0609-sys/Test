using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// 🎨 Create an asset (Asset library): the user says in words what the thing is, how it should be drawn and what it
/// should do - with a picture of it, or without one - and gets several drawings to choose from, each with a moving
/// preview. The chosen one goes into the library with its movement.
///   • with a picture: the studio draws its own cartoon of it (AssetRedrawService - nothing of the picture is kept),
///     a few times with another hand each (colour choices, shapes);
///   • without a picture: the studio draws the thing itself, when the words name something it can draw (its own
///     objects - a boat, a flag, a lamp, a cart …), a few ways;
///   • 🤖 only while an AI key is saved in ⚙ Settings (PictureAi.AssetsEnabled): from words alone the AI designs the
///     thing - an object as a list of flat shapes that Renderer2D/ai_shapes.py paints (so the drawing is still the
///     studio's own code), a person or an animal as a character put together from the studio's own parts. With no
///     key none of that runs and the lines above are all there is;
///   • what it does (sways, bobs, flickers, turns, swings …) is read from the words (word lists, no AI) and can be
///     changed before saving. Renderer2D/motion.py makes the movement - in the preview and in every video.
/// Kept as a see-through PNG (the format the scenes use for objects) with a small ".motion.json" next to it.
/// </summary>
public static class AssetMaker
{
    private const RegexOptions Opt = RegexOptions.IgnoreCase | RegexOptions.CultureInvariant;

    /// <summary>The movements an asset can have: id → what it looks like.</summary>
    public static readonly (string Id, string Label)[] Motions =
    {
        ("none", "Stands still"), ("sway", "Sways gently (tree, plant, flag)"), ("swing", "Swings from where it hangs (bell, lantern)"),
        ("bob", "Bobs on the water (boat)"), ("float", "Floats in the air (kite, cloud, spirit)"), ("spin", "Turns round and round (wheel, fan)"),
        ("flicker", "Flickers and glows (lamp, fire)"), ("pulse", "Grows and shrinks a little (glowing thing)"), ("bounce", "Bounces (ball)"),
        ("shake", "Shakes / trembles (engine, rattling thing)"), ("drift", "Moves slowly to and fro (cart, boat passing)"),
    };

    // what the user wrote it should do → a movement (the first that fits)
    private static readonly (string Id, Regex Rx)[] Words =
    {
        ("none", new Regex(@"\b(?:stands?\s+still|does\s+not\s+move|doesn'?t\s+move|no\s+movement|not\s+moving|static|fixed)\b|নড়বে\s*না|স্থির|हिलेगा\s+नहीं|स्थिर", Opt | RegexOptions.Compiled)),
        ("spin", new Regex(@"\b(?:spin(?:s|ning)?|rotat(?:es?|ing)|turn(?:s|ing)?\s+(?:round|around)|revolv(?:es?|ing)|whirl(?:s|ing)?)\b|ঘুর|ঘোরে|घूम", Opt | RegexOptions.Compiled)),
        ("flicker", new Regex(@"\b(?:flicker(?:s|ing)?|glow(?:s|ing)?|burn(?:s|ing)?|flame|blink(?:s|ing)?|twinkl(?:es?|ing)|shin(?:es?|ing)|lit)\b|জ্বল|টিমটিম|দপদপ|जल|टिमटिमा|चमक", Opt | RegexOptions.Compiled)),
        ("swing", new Regex(@"\b(?:swing(?:s|ing)?|hang(?:s|ing)?|dangl(?:es?|ing)|pendulum|ring(?:s|ing)?)\b|দোল|ঝুল|झूल|लटक", Opt | RegexOptions.Compiled)),
        ("bob", new Regex(@"\b(?:bob(?:s|bing)?|rock(?:s|ing)?\s+on|on\s+the\s+water|on\s+the\s+waves|float(?:s|ing)?\s+on)\b|জলে\s*ভাস|ঢেউ|पानी\s+पर", Opt | RegexOptions.Compiled)),
        ("float", new Regex(@"\b(?:float(?:s|ing)?|hover(?:s|ing)?|fl(?:y|ies|ying)|in\s+the\s+air|levitat(?:es?|ing))\b|ভাস|উড়|हवा\s+में|उड़|तैर", Opt | RegexOptions.Compiled)),
        ("bounce", new Regex(@"\b(?:bounc(?:es?|ing)|jump(?:s|ing)?|hop(?:s|ping)?)\b|লাফ|उछल|कूद", Opt | RegexOptions.Compiled)),
        ("shake", new Regex(@"\b(?:shak(?:es?|ing)|trembl(?:es?|ing)|vibrat(?:es?|ing)|rattl(?:es?|ing)|shiver(?:s|ing)?|rumbl(?:es?|ing))\b|কাঁপ|काँप|कांप|हिल", Opt | RegexOptions.Compiled)),
        ("drift", new Regex(@"\b(?:mov(?:es?|ing)\s+(?:slowly|across|along|to\s+and\s+fro|back\s+and\s+forth)|pass(?:es|ing)?|glid(?:es?|ing)|roll(?:s|ing)?|driv(?:es?|ing)|sail(?:s|ing)?)\b|চলে|চলছে|এগিয়ে|चल\s+रह|गुज़र", Opt | RegexOptions.Compiled)),
        ("pulse", new Regex(@"\b(?:puls(?:es?|ing|ating)|breath(?:es?|ing)|throb(?:s|bing)?|beat(?:s|ing)?)\b|স্পন্দ|धड़क", Opt | RegexOptions.Compiled)),
        ("sway", new Regex(@"\b(?:sway(?:s|ing)?|wav(?:es?|ing)|flutter(?:s|ing)?|rustl(?:es?|ing)|bend(?:s|ing)?|in\s+the\s+(?:wind|breeze)|mov(?:es?|ing))\b|দোলে|নড়|হাওয়ায়|हवा\s+से|लहरा|झूम", Opt | RegexOptions.Compiled)),
    };

    // what a thing does by itself, when the words do not say
    private static readonly Dictionary<string, string> Usual = new(StringComparer.OrdinalIgnoreCase)
    {
        ["boat"] = "bob", ["ship"] = "bob", ["flag"] = "sway", ["tree"] = "sway", ["banyan"] = "sway", ["palm"] = "sway", ["banana"] = "sway",
        ["bush"] = "sway", ["flowers"] = "sway", ["lamp"] = "flicker", ["campfire"] = "flicker", ["streetlight"] = "flicker", ["stove"] = "flicker",
        ["bell"] = "swing", ["swing"] = "swing", ["cage"] = "swing", ["kite"] = "float", ["clouds"] = "float", ["birds"] = "float",
        ["ball"] = "bounce", ["umbrella"] = "sway", ["net"] = "sway", ["tent"] = "sway",
    };

    /// <summary>The movement the words ask for; else what the thing usually does; else it stands still.</summary>
    public static string MotionFromText(string? does, string? thing = null)
    {
        var hit = Words.FirstOrDefault(w => w.Rx.IsMatch(does ?? "")).Id;
        if (hit is not null) return hit;
        return thing is not null && Usual.TryGetValue(thing, out var u) ? u : "none";
    }

    public static bool IsMotion(string? id) => Motions.Any(m => m.Id == id);

    // (no limit the user would ever meet: two words or two thousand - only something far beyond any description is refused)
    public const int MaxText = 1_000_000;

    // 👻 words that say the description is of ghosts / spirits (English, Hindi, Bengali)
    private static readonly Regex GhostRx = new(
        @"\b(?:ghosts?|ghostly|spirits?|phantoms?|apparitions?|spect(?:re|er)s?|wraiths?|undead|supernatural\s+(?:being|figure|creature|character|ghost)s?|skeletal|skeletons?|bhoot|bhut|bhuter|petni|pret|chudail|churel)\b|ভূত|ভুত|প্রেত|পেত্নী|পেতনি|শাকচুন্নি|ব্রহ্মদৈত্য|अशरीरी|भूत|प्रेत|चुड़ैल|आत्मा",
        Opt | RegexOptions.Compiled);

    // the ghosts the studio can draw (Renderer2D/animals2d.py), and the words that ask for each
    private static readonly (string Id, string Label, Regex Rx)[] GhostKinds =
    {
        ("skeleton", "Skeletal ghost", new Regex(@"\b(?:skelet\w+|skull\w*|bon(?:e|es|y)|ancient|ribs?)\b|কঙ্কাল|हड्डी|कंकाल", Opt | RegexOptions.Compiled)),
        ("shadow", "Dark shadow ghost", new Regex(@"\b(?:silhouettes?|shadow\w*|dark(?:ness)?|black|faceless|unclear\s+faces?|no\s+face|featureless)\b|ছায়া|অন্ধকার|छाया|अंधेर", Opt | RegexOptions.Compiled)),
        ("wraith", "Tall thin wraith", new Regex(@"\b(?:wraiths?|tall|thin|elongat\w+|stretched|unnatural\s+(?:body\s+)?proportions?|distorted|long\s+(?:arms?|limbs?|fingers?))\b|লম্বা|রোগা|लंबा|पतला", Opt | RegexOptions.Compiled)),
        ("veiled", "Veiled ghost", new Regex(@"\b(?:veil\w*|hair\s+(?:over|covering|hiding)|hidden\s+face|woman|female|saree|sari|petni|chudail|churel)\b|পেত্নী|পেতনি|শাকচুন্নি|চুল|चुड़ैल|बाल", Opt | RegexOptions.Compiled)),
    };

    // what surrounds a figure in a description - never the thing to make an asset of
    private static readonly HashSet<string> Ambient = new(StringComparer.OrdinalIgnoreCase) { "fog", "clouds", "moon", "sun", "rainbow", "birds" };

    // 🎨 a colour the description gives a thing (English, Bengali, Hindi) → the colour it is drawn in
    private static readonly (string Name, int R, int G, int B, Regex Rx)[] ColourWords =
    {
        ("red", 192, 48, 40, new Regex(@"\b(?:red|crimson|scarlet)\b|লাল|लाल", Opt | RegexOptions.Compiled)),
        ("maroon", 120, 32, 36, new Regex(@"\bmaroon\b|মেরুন", Opt | RegexOptions.Compiled)),
        ("saffron", 226, 124, 30, new Regex(@"\b(?:saffron|orange)\b|গেরুয়া|কমলা|केसरिया|नारंगी", Opt | RegexOptions.Compiled)),
        ("yellow", 232, 190, 40, new Regex(@"\b(?:yellow|golden)\b|হলুদ|সোনালি|पीला|सुनहरा", Opt | RegexOptions.Compiled)),
        ("green", 52, 140, 74, new Regex(@"\bgreen\b|সবুজ|हरा", Opt | RegexOptions.Compiled)),
        ("blue", 44, 104, 180, new Regex(@"\b(?:blue|indigo)\b|নীল|नीला", Opt | RegexOptions.Compiled)),
        ("purple", 122, 74, 160, new Regex(@"\b(?:purple|violet)\b|বেগুনি|बैंगनी", Opt | RegexOptions.Compiled)),
        ("pink", 226, 130, 160, new Regex(@"\bpink\b|গোলাপি|गुलाबी", Opt | RegexOptions.Compiled)),
        ("brown", 122, 84, 48, new Regex(@"\bbrown\b|বাদামি|খয়েরি|भूरा", Opt | RegexOptions.Compiled)),
        ("white", 240, 238, 230, new Regex(@"\bwhite\b|সাদা|सफेद|सफ़ेद", Opt | RegexOptions.Compiled)),
        ("black", 40, 36, 34, new Regex(@"\bblack\b|কালো|काला", Opt | RegexOptions.Compiled)),
        ("grey", 128, 132, 134, new Regex(@"\b(?:grey|gray)\b|ধূসর|स्लेटी", Opt | RegexOptions.Compiled)),
    };

    // 🧭 words that say the description is of a whole place / scene, not of one thing
    private static readonly Regex PlaceCueRx = new(
        @"\b(?:background|backdrop|landscape|scenery|scene\s+of|establishing\s+shot|wide\s+shot|aerial|panoram\w+|view\s+of|environment|setting|location|" +
        @"countryside|skyline|interior\s+of|inside\s+of|street\s+scene|a\s+place|village\s+scene|composition)\b|পটভূমি|দৃশ্য|প্রাকৃতিক|पृष्ठभूमि|दृश्य|परिदृश्य",
        Opt | RegexOptions.Compiled);

    // … and words that say it is about somebody (how they look, what they wear)
    private static readonly Regex PersonCueRx = new(
        @"\b(?:character|person|portrait|wearing|wears|dressed|clothes|clothing|years?\s+old|aged|face|beard|moustache|mustache|hair|skin|eyes|expression|" +
        @"tall|short|thin|fat|his|her|he|she)\b|চরিত্র|পরনে|মুখ|চুল|दाढ़ी|चेहरा|पहने|चरित्र",
        Opt | RegexOptions.Compiled);

    // 🏞 what a place description calls things, in words the object lists do not carry
    private static readonly (string Id, Regex Rx)[] PlaceThings =
    {
        ("hut", new Regex(@"\b(?:mud|thatched|clay|village|traditional)\s+(?:houses?|huts?|cottages?|homes?)\b|\bhuts\b|মাটির\s*(?:ঘর|বাড়ি)|কুঁড়েঘর|कच्चे\s+घर|झोपड़", Opt | RegexOptions.Compiled)),
        ("road", new Regex(@"\b(?:paths?|lanes?|tracks?|trails?|dirt\s+road)\b|মেঠো\s*পথ|পথ|पगडंडी|रास्ता", Opt | RegexOptions.Compiled)),
        ("banyan", new Regex(@"\b(?:old|ancient|huge|giant)\s+trees?\b|\bbanyan\b|বটগাছ|বুড়ো\s*গাছ|बरगद", Opt | RegexOptions.Compiled)),
        ("pond", new Regex(@"\b(?:pond|lotus|tank)\b|পুকুর|तालाब", Opt | RegexOptions.Compiled)),
        ("ghat", new Regex(@"\b(?:ghat|steps\s+(?:down\s+)?(?:to|into)\s+the\s+(?:water|river|pond|canal)|bathing\s+steps)\b|ঘাট|घाट", Opt | RegexOptions.Compiled)),
        ("boat", new Regex(@"\b(?:boats?|dinghy|dingi|nouka)\b|নৌকা|ডিঙি|नाव", Opt | RegexOptions.Compiled)),
        ("well", new Regex(@"\bwell\b(?!\s+(?:as|known|lit|kept))|কুয়ো|कुआँ|कुआं", Opt | RegexOptions.Compiled)),
        ("temple", new Regex(@"\b(?:temple|shrine|mandir)\b|মন্দির|मंदिर", Opt | RegexOptions.Compiled)),
        ("palm", new Regex(@"\b(?:palms?|coconut\s+trees?|date\s+palms?)\b|তালগাছ|নারকেল\s*গাছ|ताड़|नारियल", Opt | RegexOptions.Compiled)),
        ("cart", new Regex(@"\b(?:bullock\s+cart|ox\s+cart|cart)\b|গরুর\s*গাড়ি|बैलगाड़ी", Opt | RegexOptions.Compiled)),
        ("haystack", new Regex(@"\b(?:haystacks?|straw\s+(?:pile|heap)s?)\b|খড়ের\s*গাদা|पुआल", Opt | RegexOptions.Compiled)),
        ("fog", new Regex(@"\b(?:mist\w*|fog\w*|haze|hazy)\b|কুয়াশা|कोहरा|धुंध", Opt | RegexOptions.Compiled)),
        ("moon", new Regex(@"\b(?:moon\w*|full\s+moon)\b|চাঁদ|चाँद|चांद", Opt | RegexOptions.Compiled)),
        ("birds", new Regex(@"\b(?:birds|flock)\b|পাখি|पक्षी", Opt | RegexOptions.Compiled)),
        ("clouds", new Regex(@"\bclouds?\b|মেঘ|बादल", Opt | RegexOptions.Compiled)),
        ("ruin", new Regex(@"\b(?:ruins?|ruined|broken\s+(?:house|hut)|abandoned\s+(?:house|hut))\b|ভাঙা\s*(?:ঘর|বাড়ি)|खंडहर", Opt | RegexOptions.Compiled)),
        ("baretree", new Regex(@"\b(?:dead|bare|leafless|withered)\s+trees?\b|শুকনো\s*গাছ|सूखा\s+पेड़", Opt | RegexOptions.Compiled)),
        ("fence", new Regex(@"\b(?:fence|fencing|bamboo\s+fence)\b|বেড়া|बाड़", Opt | RegexOptions.Compiled)),
    };

    // the places nearest to each place: shown as other ways to paint what was described
    private static readonly Dictionary<string, string[]> NearPlaces = new()
    {
        ["village"] = new[] { "forestvillage", "field" }, ["forestvillage"] = new[] { "village", "forest" }, ["field"] = new[] { "village", "road" },
        ["forest"] = new[] { "jungle", "forestvillage" }, ["jungle"] = new[] { "forest", "forestvillage" }, ["river"] = new[] { "field", "village" },
        ["road"] = new[] { "field", "village" }, ["haunted"] = new[] { "abandoned", "forest" }, ["abandoned"] = new[] { "haunted", "room" },
        ["room"] = new[] { "abandoned", "school" }, ["palace"] = new[] { "temple", "room" }, ["temple"] = new[] { "palace", "village" },
        ["oldtown"] = new[] { "haat", "city" }, ["haat"] = new[] { "oldtown", "village" }, ["city"] = new[] { "oldtown", "road" },
        ["sea"] = new[] { "beach", "river" }, ["beach"] = new[] { "sea", "river" }, ["mountain"] = new[] { "forest", "field" },
        ["station"] = new[] { "oldtown", "road" }, ["school"] = new[] { "room", "village" }, ["sky"] = new[] { "field", "village" },
    };

    /// <summary>
    /// 📋 The template a description can be written in (one "Label: value" a line; any line may be left empty or out):
    ///   Type: place / character / object · Name: … · What it is: … · Looks: … · Clothes and colours: … ·
    ///   Wears / carries: … · Place and time of day: … · Things in it: … · What it does: …
    /// "Type", "Name" and "What it does" are taken out; the values of the other lines are read as the description (the
    /// labels themselves are not - "Looks" or "Place" are no words about the thing). Text without labels comes back as it is.
    /// </summary>
    public static (string Kind, string Name, string Does, string Text) ReadTemplate(string? raw)
    {
        string kind = "auto", name = "", does = "";
        var kept = new List<string>();
        foreach (var line in (raw ?? "").Replace("\r\n", "\n").Split('\n'))
        {
            var m = Regex.Match(line, @"^\s*(?:[-•*]\s*)?(?<k>[A-Za-z][A-Za-z /,()&]{1,40}?)\s*[:=]\s*(?<v>.*)$");
            if (!m.Success || !TemplateLabels.TryGetValue(Regex.Replace(m.Groups["k"].Value.ToLowerInvariant(), @"\s*\(.*$", "").Trim(), out var what))
            {
                if (line.Trim().Length > 0) kept.Add(line.Trim());
                continue;
            }
            var v = m.Groups["v"].Value.Trim();
            // (a line left as the template gives it - "place / character / object", "…" - says nothing)
            if (v.Length == 0 || v is "…" or "..." || Regex.IsMatch(v, @"^place\s*/\s*character\s*/\s*object$", RegexOptions.IgnoreCase)) continue;
            if (what == "type")
            {
                var t = v.ToLowerInvariant();
                kind = Regex.IsMatch(t, @"place|background|scene|location") ? "place" : Regex.IsMatch(t, @"character|person|people|animal|man|woman") ? "character"
                     : Regex.IsMatch(t, @"object|thing|prop") ? "object" : kind;
            }
            else if (what == "name") name = Regex.Replace(v, @"\s+", " ");
            else if (what == "does") does = v;
            else kept.Add(v.TrimEnd('.', ';') + ".");
        }
        if (name.Length > 60) name = name[..60];
        return (kind, name, does, string.Join(" ", kept));
    }

    private static readonly Dictionary<string, string> TemplateLabels = new(StringComparer.OrdinalIgnoreCase)
    {
        ["type"] = "type", ["kind"] = "type", ["name"] = "name", ["what it does"] = "does", ["does"] = "does", ["movement"] = "does",
        ["what it is"] = "text", ["who it is"] = "text", ["what"] = "text", ["who"] = "text", ["looks"] = "text", ["look"] = "text",
        ["age and body"] = "text", ["face"] = "text", ["hair"] = "text", ["skin"] = "text", ["clothes"] = "text", ["clothes and colours"] = "text",
        ["clothes and colors"] = "text", ["colours"] = "text", ["colors"] = "text", ["wears / carries"] = "text", ["wears"] = "text", ["carries"] = "text",
        ["place"] = "text", ["place and time of day"] = "text", ["time of day"] = "text", ["time"] = "text", ["things in it"] = "text",
        ["things"] = "text", ["mood"] = "text", ["details"] = "text", ["material"] = "text", ["size"] = "text", ["description"] = "text",
    };

    private static readonly Regex TokenRx = new("^[a-f0-9]{12}$", RegexOptions.Compiled);
    private static readonly Regex FileRx = new(@"^\d\.(?:png|gif)$", RegexOptions.Compiled);

    public sealed record SaveRequest(string? Token, int Index, string? Name, string? Tags, string? Description, string? Motion);
    /// <summary>POST /api/assets/places/preset: a live place for the gallery (place id, time of day, object ids).</summary>
    public sealed record PlacePreset(string? Name, string? Background, string? Time, string[]? Props, string? Description, string[]? Tags, string[]? Words = null);

    public static void Map(WebApplication app)
    {
        string Root(StudioPaths p) => Path.Combine(p.WorkDir, "assetmaker");

        app.MapGet("/api/assets/make/motions", () => Results.Ok(Motions.Select(m => new { id = m.Id, label = m.Label })));

        // 🏞 A LIVE place for the gallery: one of the studio's painted places at a time of day with chosen objects - kept
        // as "this place, this time, these things" (not as a finished picture), so a scene set there is painted by the
        // renderer as always: its clouds drift, its trees sway, its water moves, and the people stand in it as their own
        // layer. Its gallery picture shows the place ALONE (nobody in it).
        app.MapPost("/api/assets/places/preset", async (PlacePreset body, PreviewService previews, AssetLibrary lib, CharacterStore chars, CancellationToken ct) =>
        {
            var bg = (body.Background ?? "").Trim().ToLowerInvariant();
            var time = (body.Time ?? "day").Trim().ToLowerInvariant();
            var name = Regex.Replace(body.Name ?? "", @"\s+", " ").Trim();
            if (name.Length < 2 || name.Length > 80) return Results.BadRequest(new { error = "Give the place a name (2 to 80 letters)." });
            if (bg is "image" or "plain" or "studio" || !Catalog.Has(Catalog.Backgrounds, bg))
                return Results.BadRequest(new { error = "Unknown place. The studio paints: " + string.Join(", ", Catalog.Backgrounds.Select(b => b.Id)) });
            if (!Catalog.Has(Catalog.Times, time)) return Results.BadRequest(new { error = "Unknown time of day: " + string.Join(", ", Catalog.Times.Select(t => t.Id)) });
            var things = (body.Props ?? Array.Empty<string>()).Select(p => (p ?? "").Trim().ToLowerInvariant())
                .Where(p => Catalog.Has(Catalog.Props, p)).Distinct().OrderBy(p => p).Take(ScenePlanner.MaxAutoProps).ToList();
            var key = $"{Renderer2DService.StyleId}|{bg}|{time}|{string.Join(",", things)}";
            var hash = Convert.ToHexString(System.Security.Cryptography.SHA1.HashData(System.Text.Encoding.UTF8.GetBytes(key)))[..12].ToLowerInvariant();
            string? thumb = null;
            try
            {
                // (a scene with no people: one line by the narrator that names nobody)
                var req = new VideoRequest
                {
                    Style = Renderer2DService.StyleId, Language = "en-IN", Title = name,
                    Script = $"[bg={bg}] [time={time}] [props={(things.Count > 0 ? string.Join(", ", things) : "none")}]\nNarrator: Here.",
                };
                var url = await previews.SceneAsync(req, 0, ct);
                var made = Path.Combine(chars.PreviewDir, "scenes", Path.GetFileName(url));
                // (kept in a folder of its own: "previews/scenes" holds only the latest few scene previews - the older
                // ones are cleared away, and the first place pictures went with them)
                Directory.CreateDirectory(Path.Combine(chars.PreviewDir, "places"));
                var keep = Path.Combine(chars.PreviewDir, "places", "place-" + hash + ".png");
                if (File.Exists(made)) { File.Copy(made, keep, true); thumb = "previews/places/place-" + hash + ".png"; }
            }
            catch (Exception ex) when (ex is not OperationCanceledException) { /* listed without a picture: told below */ _ = ex; }
            var place = Catalog.Backgrounds.First(b => b.Id == bg).Label.Split('(')[0].Trim();
            // 🏷 the words that call for this place in a story, in any language ("tea stall", "চায়ের দোকান", "चाय की दुकान"):
            // a scene whose words have one of them is set here (ScenePlanner.LivePlaceFor)
            var words = (body.Words ?? Array.Empty<string>()).Select(t => Regex.Replace(t ?? "", @"\s+", " ").Trim())
                .Where(t => t.Length is >= 3 and <= 60).Distinct(StringComparer.OrdinalIgnoreCase).Take(30).ToList();
            var tags = words.Concat((body.Tags ?? Array.Empty<string>()).Select(t => (t ?? "").Trim()).Where(t => t.Length > 0))
                .Concat(new[] { bg, time, "scene", "live place" }).Concat(things);
            var desc = string.IsNullOrWhiteSpace(body.Description)
                ? $"🏞 {place}, {time}" + (things.Count > 0 ? ", with " + string.Join(", ", things) : "") + ". Painted by the studio whenever a scene is set there - nothing in it is a fixed picture, so it moves (clouds, trees, water) and the people stand in it on their own layer."
                : body.Description!.Trim();
            lib.Upsert("env:scene-" + hash, "environment", name, desc.Length > 900 ? desc[..900] : desc, "scene", bg,
                new { background = bg, time, props = things, style = Renderer2DService.StyleId, words }, tags, thumb, "a live place");
            lib.SetArchived("env:scene-" + hash, false);
            return Results.Ok(new { id = "env:scene-" + hash, name, background = bg, time, props = things, picture = thumb, words,
                use = $"[bg={bg}] [time={time}]" + (things.Count > 0 ? $" [props={string.Join(", ", things)}]" : "") });
        });

        // the drawings to choose from, each with a moving preview
        app.MapPost("/api/assets/make/preview", async (HttpRequest http, StudioPaths paths, ToolLocator tools, ToolRunner run,
            AssetRedrawService redraw, PreviewService previews, CharacterStore chars, CancellationToken ct) =>
        {
            if (!http.HasFormContentType) return Results.BadRequest(new { error = "Expected form data." });
            IFormCollection form;
            try { form = await http.ReadFormAsync(new Microsoft.AspNetCore.Http.Features.FormOptions { MultipartBodyLengthLimit = 26L << 20 }, ct); }
            catch (Exception ex) when (ex is InvalidDataException or BadHttpRequestException) { return Results.BadRequest(new { error = "The picture is too big (25 MB at most)." }); }
            // 📋 the description may be written in the template ("Type: … / Name: … / Looks: …"): its Type, Name and
            // "What it does" lines are taken out, the other lines are read without their labels
            var tpl = ReadTemplate(form["text"].ToString());
            var text = Regex.Replace(tpl.Text, @"\s+", " ").Trim();
            var does = Regex.Replace(form["does"].ToString(), @"\s+", " ").Trim();
            if (does.Length == 0) does = Regex.Replace(tpl.Does, @"\s+", " ").Trim();
            // what it is: chosen on the page ("What is it?"), else written in the template, else worked out from the words
            var asked = form["kind"].ToString().Trim().ToLowerInvariant();
            if (asked is not ("object" or "character" or "place")) asked = tpl.Kind;
            var file = form.Files["file"];
            if (text.Length == 0 && file is not { Length: > 0 })
                return Results.BadRequest(new { error = "Say what it is (and how it should look), or choose a picture of it." });
            // (a description may be as long as the user likes to write it - a whole prompt with many sentences)
            if (text.Length > MaxText || does.Length > MaxText) return Results.BadRequest(new { error = $"That is a very long description – keep it under {MaxText} letters." });
            if (tools.Python is not { } python) return Results.BadRequest(new { error = "Python is not installed yet (see the status bar)." });
            var script = Path.Combine(Path.GetDirectoryName(paths.Renderer2DScript)!, "asset_maker.py");
            if (!File.Exists(script)) return Results.BadRequest(new { error = "asset_maker.py is missing next to the website. Rebuild / republish." });

            // (drawings nobody chose are cleared away after a day)
            try
            {
                if (Directory.Exists(Root(paths)))
                    foreach (var old in Directory.GetDirectories(Root(paths)).Where(d => Directory.GetCreationTimeUtc(d) < DateTime.UtcNow.AddDays(-1)))
                        try { Directory.Delete(old, true); } catch (IOException) { }
            }
            catch (IOException) { }

            var token = Guid.NewGuid().ToString("N")[..12];
            var dir = Path.Combine(Root(paths), token);
            var outDir = Path.Combine(dir, "out");
            Directory.CreateDirectory(outDir);
            var plan = new JsonObject { ["outDir"] = outDir };
            // the words are read as a direction: style / quality words out, "no … / without …" parts aside (PicturePrompt)
            var prompt = PicturePrompt.Read(text);
            // 👻 a description of ghosts / spirits: the studio's ghost characters, each kind a preview
            bool ghosts = file is not { Length: > 0 } && GhostRx.IsMatch(text);
            // (mist, fog, darkness, shadows round a figure are its air, not things to make an asset of)
            var things = StoryToScenes.ObjectsIn(prompt.Positive).Where(n => Catalog.Has(Catalog.Props, n) && !Ambient.Contains(n)).Distinct().Take(2).ToList();
            string from;
            // 🧭 what the words describe: a PLACE (a whole scene: "a village beside a dried canal at sunset"), a CHARACTER
            // (a person or an animal: "an old fisherman with a white moustache") or an OBJECT (one thing)
            var role = StoryToScenes.RoleInWords(prompt.Positive);
            var kind = file is { Length: > 0 } || ghosts ? "object" : asked;
            if (kind is not ("object" or "character" or "place"))
                kind = PlaceCueRx.IsMatch(text) ? "place"
                    : role is not null && (things.Count == 0 || PersonCueRx.IsMatch(text)) ? "character"
                    : things.Count == 0 && StoryToScenes.PlaceFromWords(text) is not null ? "place"
                    : "object";
            if (kind == "place")
            {
                // 🏞 a place: painted by the scene renderer itself - the place the words name, the time of day and its
                // light, every thing they name standing in it - a few ways to choose from. Saved as a place of the library.
                var bg = StoryToScenes.PlaceFromWords(text) ?? "village";
                var time = KeywordDetector.Time(text) ?? StoryToScenes.TimeFromWords(text, bg) ?? "day";
                if (bg == "night") { bg = "village"; if (time == "day") time = "night"; }
                if (bg is "image" or "plain" || !Catalog.Has(Catalog.Backgrounds, bg)) bg = "village";
                if (!Catalog.Has(Catalog.Times, time)) time = "day";
                var inIt = StoryToScenes.ObjectsIn(prompt.Positive).Where(n => Catalog.Has(Catalog.Props, n)).Distinct().Take(10).ToList();
                string? aiPlace = null;
                if (PictureAi.AssetsEnabled && PictureAi.StoryEnabled && PictureAi.ReadStory(new[] { text }, true) is { } read && read.TryGetValue(0, out var seen))
                {
                    // 🤖 (only with an AI key saved in ⚙ Settings) the AI reads the description: place, time, things
                    if (seen.Place is { } sp && sp is not ("image" or "plain" or "night")) bg = sp;
                    time = seen.Time is "day" or "evening" or "night" ? (time == "spooky" ? time : seen.Time) : time;
                    foreach (var (n, _) in seen.Props) if (!inIt.Contains(n) && inIt.Count < 12) inIt.Add(n);
                    aiPlace = seen.Summary;
                }
                // things a place description names in words the story reader's object lists do not carry ("mud houses",
                // "narrow village paths", "old trees")
                foreach (var (id, rx) in PlaceThings)
                    if (rx.IsMatch(text) && !inIt.Contains(id) && inIt.Count < 12 && !(id is "hut" or "road" && bg is "village" or "forestvillage" or "night" or "haunted"))     // (a village has its huts and its path already)
                        inIt.Add(id);
                // (several of a thing when the words say so: "old trees", "many boats")
                var many = inIt.Where(n => Regex.IsMatch(text, $@"\b(?:two|three|several|many|few|rows?\s+of|groups?\s+of)\b[^.;,]{{0,30}}\b{Regex.Escape(Catalog.Props.First(p => p.Id == n).Label.Split(' ')[0])}", Opt)
                                           || (n is "tree" or "banyan" or "palm" or "hut" or "boat" or "haystack" or "bush" or "rock" && Regex.IsMatch(text, n == "hut" ? @"\b(?:houses|huts|cottages)\b" : n == "banyan" ? @"\bold\s+trees\b" : $@"\b{n}(?:s|es)\b", Opt))).ToHashSet();
                JsonArray PropsOf(IEnumerable<string> names) => new(names.Select(n => (JsonNode?)new JsonObject { ["name"] = n, ["pos"] = "auto", ["count"] = many.Contains(n) ? 2 : 1 }).ToArray());
                string LabelOf(string b, string t, bool with) =>
                    $"{Catalog.Backgrounds.First(o => o.Id == b).Label.Split('(')[0].Trim()}, {Catalog.Times.First(o => o.Id == t).Label.Split('(')[0].Trim().ToLowerInvariant()}" +
                    (with && inIt.Count > 0 ? " – with " + string.Join(", ", inIt.Select(n => Catalog.Props.First(p => p.Id == n).Label.ToLowerInvariant()).Take(6)) + (inIt.Count > 6 ? " …" : "") : "");
                var ways = new List<(string Bg, string Time, bool With)> { (bg, time, true) };
                foreach (var other in NearPlaces.TryGetValue(bg, out var near) ? near : new[] { "village", "field" })
                    if (other != bg) ways.Add((other, time, true));
                if (inIt.Count > 0) ways.Add((bg, time, false));
                plan["places"] = new JsonArray(ways.Take(4).Select(w => (JsonNode?)new JsonObject
                {
                    ["bg"] = w.Bg, ["time"] = w.Time, ["props"] = w.With ? PropsOf(inIt) : new JsonArray(), ["label"] = LabelOf(w.Bg, w.Time, w.With),
                }).ToArray());
                var placePlan = Path.Combine(dir, "plan.json");
                await File.WriteAllTextAsync(placePlan, plan.ToJsonString(), ct);
                var pr = await run.RunAsync(python, new[] { "-s", script, placePlan }, dir, null, TimeSpan.FromMinutes(6), ct,
                    new Dictionary<string, string> { ["PYTHONIOENCODING"] = "utf-8" });
                var pjson = pr.OutputTail.Split('\n').Select(l => l.Trim()).LastOrDefault(l => l.StartsWith("{\"ok\"", StringComparison.Ordinal));
                if (pr.ExitCode != 0 || pjson is null)
                    return Results.BadRequest(new { error = "The place could not be painted: " + ToolRunner.LastLines(pr.OutputTail, 2) });
                using var pdoc = JsonDocument.Parse(pjson);
                var placeItems = pdoc.RootElement.GetProperty("items").EnumerateArray().Select((e, i) => new
                {
                    index = i, label = e.GetProperty("label").GetString(),
                    png = $"api/assets/make/{token}/{e.GetProperty("png").GetString()}", gif = $"api/assets/make/{token}/{e.GetProperty("gif").GetString()}",
                }).ToList();
                if (placeItems.Count == 0) return Results.BadRequest(new { error = "The place could not be painted. Try other words." });
                await File.WriteAllTextAsync(Path.Combine(dir, "meta.json"),
                    new JsonObject { ["motion"] = "none", ["text"] = text, ["does"] = does, ["place"] = bg, ["time"] = time, ["things"] = PropsOf(inIt) }.ToJsonString(), ct);
                // what the studio cannot do with a place, said plainly when the words ask for it
                var cannot = new List<string>();
                if (Regex.IsMatch(text, @"\b(?:aerial|bird'?s[-\s]eye|from\s+above|top[-\s]down|drone)\b", Opt)) cannot.Add("a view from above (the studio paints every place at eye level, as the scenes of a video show it)");
                if (Regex.IsMatch(text, @"\b(?:photo\s?real\w*|3d|hyper[-\s]?real\w*)\b", Opt)) cannot.Add("a photograph-like or 3D picture (it is a painted 2D picture)");
                if (Regex.IsMatch(text, @"\b(?:two|three|several|many)\s+(?:small\s+|traditional\s+|\w+\s+)?villages\b", Opt)) cannot.Add("several separate villages in one picture (one village is painted)");
                return Results.Ok(new
                {
                    token, items = placeItems, motion = "none", motionLabel = Motions[0].Label, kind = "place",
                    from = "your description – painted by the studio as a place",
                    note = (aiPlace is { Length: > 0 } ? "🤖 " + aiPlace + " " : "") +
                           $"Understood as: {LabelOf(bg, time, true)}. Painted in the studio's realistic 2D story style, with the light of that time of day. " +
                           (cannot.Count > 0 ? "Not possible: " + string.Join("; ", cannot) + ". " : "") +
                           "Things the words name that the studio has no drawing for are left out – name them in the box and paint again, or add a picture of the place.",
                    suggestedName = tpl.Name.Length > 0 ? tpl.Name : "", suggestedTags = "",
                });
            }
            // 🤖 only while an AI key is saved in ⚙ Settings (and "create assets" is ticked there): the AI designs what the
            // words describe - a character from the studio's own parts, or an object as shapes the studio's code paints.
            // Without a key this is null and everything below is the studio's own code, as always.
            PictureAi.AssetDesign? ai = null;
            string? aiNote = null;
            if (file is not { Length: > 0 } && !ghosts && text.Length > 0 && PictureAi.AssetsEnabled)
            {
                ai = await PictureAi.DesignAssetAsync(text, does);
                if (ai is null)
                    aiNote = $"🤖 The AI could not design it ({PictureAi.LastError ?? "no answer"}) – this is the studio's own drawing.";
            }
            // 🧍 the characters made for this description, shown to choose from: every one is drawn as the studio draws it
            // (unless it comes with its own preview), and all of them are kept so that the chosen one can be saved
            async Task<IResult> ShowCharacters(List<(CharacterProfile Who, string Label, string? Png, string? Gif)> list, string fromText, string noteText,
                string nameHint, string tagHint)
            {
                var shown = new List<object>();
                var kept = new JsonArray();
                string? why = null;
                var clean = new List<CharacterProfile?>();
                foreach (var (who0, _, _, _) in list)
                    try { clean.Add(CharacterStore.Sanitize(who0)); }
                    catch (ArgumentException ex) { why = ex.Message; clean.Add(null); }
                // 🎞 a MOVING preview of every new character (it breathes, blinks, lifts a hand and speaks; a spirit floats):
                // drawn by the code that draws the people of a video, so it is what a video will show
                var moving = new Dictionary<int, (string Png, string Gif)>();
                var toDraw = Enumerable.Range(0, list.Count).Where(i => list[i].Png is null && clean[i] is not null).ToList();
                if (toDraw.Count > 0)
                {
                    try
                    {
                        int startAt = Directory.Exists(outDir) ? Directory.GetFiles(outDir, "?.png").Length : 0;
                        var peoplePlan = new JsonObject
                        {
                            ["outDir"] = outDir, ["startAt"] = startAt,
                            ["people"] = new JsonArray(toDraw.Take(Math.Max(0, 10 - startAt)).Select(i => (JsonNode?)new JsonObject
                            {
                                ["of"] = i, ["label"] = list[i].Label, ["spec"] = JsonSerializer.SerializeToNode(chars.ToSpec(clean[i]!)),
                            }).ToArray()),
                        };
                        var peoplePath = Path.Combine(dir, "plan-people.json");
                        await File.WriteAllTextAsync(peoplePath, peoplePlan.ToJsonString(), ct);
                        var pr = await run.RunAsync(python, new[] { "-s", script, peoplePath }, dir, null, TimeSpan.FromMinutes(4), ct,
                            new Dictionary<string, string> { ["PYTHONIOENCODING"] = "utf-8" });
                        var pj = pr.OutputTail.Split('\n').Select(l => l.Trim()).LastOrDefault(l => l.StartsWith("{\"ok\"", StringComparison.Ordinal));
                        if (pj is not null)
                        {
                            using var pd = JsonDocument.Parse(pj);
                            foreach (var e in pd.RootElement.GetProperty("items").EnumerateArray())
                                if (e.GetProperty("png").ValueKind == JsonValueKind.String && e.GetProperty("of").TryGetInt32(out var of))
                                    moving[of] = ($"api/assets/make/{token}/{e.GetProperty("png").GetString()}", $"api/assets/make/{token}/{e.GetProperty("gif").GetString()}");
                        }
                    }
                    catch (Exception ex) when (ex is not OperationCanceledException) { why = ex.Message; }
                }
                for (int i = 0; i < list.Count; i++)
                {
                    if (clean[i] is not { } p) continue;
                    string? url = list[i].Png, gif = list[i].Gif;
                    if (url is null && moving.TryGetValue(i, out var mv)) (url, gif) = (mv.Png, mv.Gif);
                    if (url is null)
                    {
                        // (no moving preview could be made: the still picture the character editor shows)
                        try { url = await previews.CharacterAsync(p, Renderer2DService.StyleId, ct); }
                        catch (Exception ex) when (ex is not OperationCanceledException) { why = ex.Message; continue; }
                    }
                    shown.Add(new { index = shown.Count, label = list[i].Label, png = url, gif = gif ?? url });
                    kept.Add(JsonSerializer.SerializeToNode(p));
                }
                if (shown.Count == 0) return Results.BadRequest(new { error = "The character could not be drawn: " + (why ?? "no drawing was made") });
                await File.WriteAllTextAsync(Path.Combine(dir, "meta.json"),
                    new JsonObject { ["motion"] = "none", ["text"] = text, ["does"] = does, ["characters"] = kept }.ToJsonString(), ct);
                return Results.Ok(new
                {
                    token, motion = "none", motionLabel = Motions[0].Label, kind = "character", items = shown, from = fromText, note = noteText,
                    suggestedName = nameHint, suggestedTags = tagHint,
                });
            }
            string MadeFrom() => "🎨 Made from your words: " + (text.Length > 240 ? text[..240] + "…" : text);
            string BodyOf(CharacterProfile p) => Catalog.PeopleBases.Concat(Catalog.AnimalBases).Concat(Catalog.BirdBases).First(o => o.Id == p.Base).Label.Split('(')[0].Trim().ToLowerInvariant();

            try
            {
                if (kind == "character" && (ai is null || (asked == "character" && ai.Character is null)))
                {
                    // 🧍 a character from the words, by the studio's own rules (no AI): who it is gives the body and what
                    // such a person wears; the description gives age, build, skin, hair, clothes and their colour, what they
                    // wear and carry, the usual face. Shown as the studio draws it, saved in My characters.
                    var made = ScenePlanner.DesignFromWords(prompt.Positive, out var who, out var taken);
                    if (made is null)
                        return Results.BadRequest(new
                        {
                            error = (aiNote is not null ? aiNote.Replace(" – this is the studio's own drawing.", ". ") : "") +
                                    "The words do not name a person or an animal the studio knows. Say who it is with a plain word – for example: an old man, " +
                                    "a woman, a boy, a farmer, a fisherman, a priest, a king, a ghost, a cow, a dog, a crow – and then how they look.",
                        });
                    made.Name = tpl.Name.Length >= 2 ? tpl.Name : who;
                    made.Description = MadeFrom();
                    // new characters every time, also when one like it is already in the gallery: as described first,
                    // then the same person with what the words left open changed - the user decides which one to keep
                    var looks = new List<(CharacterProfile, string, string?, string?)> { (made, $"{who} – as you described ({BodyOf(made)})", null, null) };
                    foreach (var (other, how) in ScenePlanner.OtherLooks(made, taken, text))
                        looks.Add((other, $"{who} – another look: {how}", null, null));
                    return await ShowCharacters(looks, "your description – new characters put together by the studio from its own parts",
                        (aiNote is not null ? aiNote.Replace(" – this is the studio's own drawing.", ". ") : "") +
                        $"Understood as: {who}" + (taken.Count > 0 ? " – taken from your words: " + string.Join(", ", taken) + "." : ". Nothing else in the words matched a part the studio has.") +
                        " The first one is as you described; the others change only what your words left open, so that you can choose. " +
                        "Drawn in the studio's realistic 2D story style (grown-up proportions, not big cartoon heads). What the words say and the studio has no part for is left out; " +
                        "after saving you can change every part under My characters.",
                        tpl.Name.Length >= 2 ? tpl.Name : "", "");
                }
                if (ai is { Character: { } designed })
                {
                    // 🤖 a character: put together from the studio's own bodies, clothes, hair and things to carry; shown as
                    // the studio draws it, saved in My characters (it speaks, moves its lips, takes part in scenes)
                    designed.Proportion = "realistic";
                    var looks = new List<(CharacterProfile, string, string?, string?)> { (designed, "🤖 " + BodyOf(designed) + (ai.Summary.Length > 0 ? " – " + ai.Summary : ""), null, null) };
                    foreach (var (other, how) in ScenePlanner.OtherLooks(designed, Array.Empty<string>()).Take(1))
                        looks.Add((other, "another look: " + how, null, null));
                    return await ShowCharacters(looks, "your description – designed by the AI, built from the studio's own character parts",
                        "The AI chose the body, clothes, hair, colours and what the character carries from the studio's own parts; the studio draws " +
                        "and animates it. After saving you can change any part under My characters.", ai.Name, string.Join(", ", ai.Tags));
                }
                if (ai is not null)
                {
                    plan["designs"] = new JsonArray(ai.Drawings.Select(d => (JsonNode?)new JsonObject
                    {
                        ["label"] = d.Label.Length > 0 ? d.Label : "designed by the AI", ["drawing"] = JsonNode.Parse(d.DrawingJson),
                    }).ToArray());
                    // (what the AI says the thing is, when the studio's word lists did not find it: its own drawing is shown too)
                    if (things.Count == 0 && ai.Thing is not null && !Ambient.Contains(ai.Thing)) things.Add(ai.Thing);
                }
                if (file is { Length: > 0 })
                {
                    // ✏ the studio's own cartoon of the picture, three times with another hand
                    var ext = Path.GetExtension(file.FileName).ToLowerInvariant();
                    var upload = Path.Combine(dir, "upload" + ext);
                    await using (var fs = File.Create(upload)) await file.CopyToAsync(fs, ct);
                    var sources = new JsonArray();
                    string? why = null;
                    // ✏ the studio's own cartoon of the picture (nothing of the picture is kept); the asset maker then
                    // shows that drawing a few ways - as drawn, bold outline, simpler colours, stronger colours
                    try
                    {
                        var d = await redraw.RedrawAsync(upload, file.FileName, "object", Path.Combine(dir, "draw"), ct);
                        sources.Add(new JsonObject { ["png"] = d.Png, ["label"] = $"Drawn from your picture ({d.Colours} colours, {d.Shapes} shapes)", ["vary"] = true });
                    }
                    catch (ArgumentException ex) { why = ex.Message; }
                    if (sources.Count == 0) return Results.BadRequest(new { error = why ?? "The picture could not be drawn." });
                    plan["sources"] = sources;
                    from = "your picture";
                }
                else if (ghosts)
                {
                    // the kinds the words ask for first ("skeletal", "dark silhouettes with unclear faces", "unnatural
                    // proportions", "hair over the face"), then the others - all four are shown to choose from
                    var kinds = GhostKinds.OrderByDescending(k => k.Rx.IsMatch(text)).Select(k => k.Id).ToList();
                    plan["ghosts"] = new JsonArray(kinds.Select(k => (JsonNode?)JsonValue.Create(k)).ToArray());
                    from = "your description – the studio's own ghost characters";
                }
                else
                {
                    if (things.Count == 0 && ai is null)
                        return Results.BadRequest(new
                        {
                            error = (aiNote is not null ? aiNote.Replace(" – this is the studio's own drawing.", ". ") : "") +
                                    "The studio cannot draw this from words alone: it has no drawing of its own for it. Add a picture of it " +
                                    "(it is redrawn as the studio's own cartoon), or name something it can draw, for example: " +
                                    string.Join(", ", Catalog.Props.Select(p => p.Label).Take(28)) + " …" +
                                    (aiNote is null && !PictureAi.AssetsEnabled ? " (With an AI key saved in ⚙ Settings the AI designs things the studio has no drawing for.)" : ""),
                        });
                    if (things.Count > 0) plan["names"] = new JsonArray(things.Select(t => (JsonNode?)JsonValue.Create(t)).ToArray());
                    // 🎨 the colour the words give the thing ("a red flag", "নীল নৌকা"): it is drawn in that colour first
                    var col = ColourWords.FirstOrDefault(c => c.Rx.IsMatch(prompt.Positive));
                    if (things.Count > 0 && col.Name is not null)
                        plan["tint"] = new JsonObject { ["name"] = col.Name, ["rgb"] = new JsonArray(col.R, col.G, col.B) };
                    var own = things.Count > 0 ? "the studio's own drawing of: " + string.Join(", ", things.Select(t => Catalog.Props.First(p => p.Id == t).Label)) : "";
                    from = ai is null ? own : "your description – designed by the AI, drawn by the studio's own code" + (own.Length > 0 ? "; and " + own : "");
                }
                var motion = ghosts ? "float" : MotionFromText(does.Length > 0 ? does : text, things.FirstOrDefault());
                // (the words did not say what it does: the AI's idea of it, when it has one)
                if (motion == "none" && ai?.Motion is { } aiMotion && !Words[0].Rx.IsMatch(does.Length > 0 ? does : text)) motion = aiMotion;
                plan["motion"] = motion;
                var planPath = Path.Combine(dir, "plan.json");
                await File.WriteAllTextAsync(planPath, plan.ToJsonString(), ct);
                var r = await run.RunAsync(python, new[] { "-s", script, planPath }, dir, null, TimeSpan.FromMinutes(3), ct,
                    new Dictionary<string, string> { ["PYTHONIOENCODING"] = "utf-8" });
                var json = r.OutputTail.Split('\n').Select(l => l.Trim()).LastOrDefault(l => l.StartsWith("{\"ok\"", StringComparison.Ordinal));
                if (r.ExitCode != 0 || json is null)
                {
                    var err = r.OutputTail.Split('\n').Select(l => l.Trim()).LastOrDefault(l => l.StartsWith("MAKER-ERROR", StringComparison.Ordinal));
                    return Results.BadRequest(new { error = err is not null ? err[12..].Trim() : "The previews could not be made: " + ToolRunner.LastLines(r.OutputTail, 2) });
                }
                using var doc = JsonDocument.Parse(json);
                var items = doc.RootElement.GetProperty("items").EnumerateArray().Select((e, i) => new
                {
                    index = i, label = e.GetProperty("label").GetString(),
                    png = $"api/assets/make/{token}/{e.GetProperty("png").GetString()}", gif = $"api/assets/make/{token}/{e.GetProperty("gif").GetString()}",
                }).ToList();
                if (items.Count == 0) return Results.BadRequest(new { error = "Nothing could be drawn from this. Try other words or another picture." });
                if (ghosts)
                {
                    // 👻 NEW ghosts made from the description come first - a spirit with a human body, built from what the
                    // words say (who, build, hair, clothes), in two looks - then the ghost designs the studio already has.
                    // Nothing is held back because a ghost is in the gallery already: the user decides which one to keep.
                    var spirit = ScenePlanner.HumanGhostFromWords(prompt.Positive, out var taken, 0);
                    var ragged = ScenePlanner.HumanGhostFromWords(prompt.Positive, out _, 1);
                    foreach (var g in new[] { spirit, ragged }) { g.Name = tpl.Name.Length >= 2 ? tpl.Name : "Ghost"; g.Description = "👻 " + MadeFrom(); }
                    var all = new List<(CharacterProfile, string, string?, string?)>
                    {
                        (spirit, "NEW – a human ghost as you described: " + string.Join(", ", taken.Take(7)), null, null),
                        (ragged, "NEW – the same ghost in rags: ashen skin, torn cloth" + (ragged.Extras.Contains("beard") ? ", a beard" : ""), null, null),
                    };
                    var kindIds = plan["ghosts"]!.AsArray().Select(k => (string?)k ?? "").ToList();
                    for (int i = 0; i < items.Count && i < kindIds.Count; i++)
                    {
                        var kid = kindIds[i];
                        all.Add((new CharacterProfile
                        {
                            Name = "Ghost", Base = "ghost", Voice = "male", Pitch = -25,
                            Extras = kid == "skeleton" ? new List<string>() : new List<string> { kid },
                            Description = "👻 " + GhostKinds.First(k => k.Id == kid).Label + (text.Length > 0 ? " – chosen for your words: " + (text.Length > 200 ? text[..200] + "…" : text) : ""),
                        }, "Already in the studio – " + items[i].label, items[i].png, items[i].gif));
                    }
                    var cannot = new List<string>();
                    if (Regex.IsMatch(text, @"\b(?:blender|bpy|fbx|glb|3d\s+(?:body|model|character)|\.blend)\b", Opt)) cannot.Add("a 3D model or an FBX / GLB / .blend file (these are 2D characters of the studio, used directly in your videos)");
                    if (Regex.IsMatch(text, @"\bfingers?\b", Opt)) cannot.Add("fingers that move one by one");
                    if (Regex.IsMatch(text, @"\b(?:side|back|multiple)\s+views?\b", Opt)) cannot.Add("separate side and back reference views");
                    return await ShowCharacters(all, "your description – two new ghosts made from your words, then the ghost designs the studio already has",
                        "The first two are NEW: a spirit with a real human body, put together from your words (" + string.Join(", ", taken) + "). They float, have no feet, " +
                        "pale skin and glowing eyes, and they speak, move their lips, blink, turn their head, walk and gesture like every character of the studio; their hair " +
                        "and cloth swing as they move. The others are the ghost designs that were there before – choose whichever you like, they do not replace each other. " +
                        (cannot.Count > 0 ? "Not possible here: " + string.Join("; ", cannot) + ". " : "") +
                        "After saving you can change every part of a new ghost under My characters.",
                        tpl.Name.Length >= 2 ? tpl.Name : "", "");
                }
                await File.WriteAllTextAsync(Path.Combine(dir, "meta.json"),
                    new JsonObject
                    {
                        ["motion"] = motion, ["text"] = text, ["does"] = does, ["thing"] = ghosts ? null : things.FirstOrDefault(),
                        // 🤖 the words the AI gave for the thing (they bring it into a story, next to the ones typed)
                        ["aiTags"] = ai is null ? null : new JsonArray(ai.Tags.Select(t => (JsonNode?)JsonValue.Create(t)).ToArray()),
                        // 👻 a character (not an object): which ghost each preview is
                        ["ghosts"] = ghosts ? plan["ghosts"]!.DeepClone() : null,
                        // how tall each drawing stands in a scene (stage units; null = as tall as any imported object)
                        ["units"] = new JsonArray(doc.RootElement.GetProperty("items").EnumerateArray()
                            .Select(e => e.TryGetProperty("units", out var u) && u.ValueKind == JsonValueKind.Number ? (JsonNode?)JsonValue.Create(u.GetDouble()) : null).ToArray()),
                    }.ToJsonString(), ct);
                return Results.Ok(new
                {
                    token, items, motion, motionLabel = Motions.First(m => m.Id == motion).Label, from,
                    // "character" = saved in My characters (it speaks, moves its lips, takes part in scenes); else an object
                    kind = ghosts ? "character" : "object",
                    note = ghosts
                        ? "These are the ghost designs the studio can draw itself, each seen from the front, whole body, floating, reaching and speaking. " +
                          "Not possible without a drawing program or AI: a brand-new design invented from your words, and side / back views. " +
                          "The one you save keeps exactly this design in every scene of every video."
                        : ai is not null
                            ? "🤖 " + (ai.Summary.Length > 0 ? ai.Summary + " " : "") + "The AI only said which shapes and colours; every drawing here was painted by the studio's own code."
                            : aiNote,
                    suggestedName = ghosts ? "" : ai is { Name.Length: >= 2 } ? ai.Name
                        : things.Count > 0 && file is null ? "My " + Catalog.Props.First(p => p.Id == things[0]).Label.ToLowerInvariant() : Path.GetFileNameWithoutExtension(file?.FileName ?? ""),
                    suggestedTags = ai is null ? "" : string.Join(", ", ai.Tags),
                });
            }
            catch (ToolMissingException ex) { return Results.BadRequest(new { error = ex.Message }); }
            catch (ArgumentException ex) { return Results.BadRequest(new { error = ex.Message }); }
        });

        // the same drawings with another movement (the user changed "what it does"): only the previews are made again
        app.MapPost("/api/assets/make/{token}/motion", async (string token, string motion, StudioPaths paths, ToolLocator tools, ToolRunner run, CancellationToken ct) =>
        {
            var dir = Path.Combine(Root(paths), token);
            if (!TokenRx.IsMatch(token) || !Directory.Exists(dir) || !IsMotion(motion) || tools.Python is not { } python) return Results.NotFound();
            var outDir = Path.Combine(dir, "out");
            var pngs = Directory.GetFiles(outDir, "?.png").OrderBy(f => f, StringComparer.Ordinal).ToList();
            if (pngs.Count == 0) return Results.NotFound();
            var plan = new JsonObject
            {
                ["outDir"] = outDir, ["motion"] = motion,
                ["sources"] = new JsonArray(pngs.Select(f => (JsonNode?)new JsonObject { ["png"] = f + ".keep", ["label"] = "" }).ToArray()),
            };
            // (the maker writes 0.png … anew: the drawings are read from copies)
            foreach (var f in pngs) File.Copy(f, f + ".keep", true);
            var planPath = Path.Combine(dir, "plan-motion.json");
            await File.WriteAllTextAsync(planPath, plan.ToJsonString(), ct);
            var r = await run.RunAsync(python, new[] { "-s", Path.Combine(Path.GetDirectoryName(paths.Renderer2DScript)!, "asset_maker.py"), planPath }, dir, null,
                TimeSpan.FromMinutes(3), ct, new Dictionary<string, string> { ["PYTHONIOENCODING"] = "utf-8" });
            foreach (var f in pngs) try { File.Delete(f + ".keep"); } catch (IOException) { }
            if (r.ExitCode != 0) return Results.BadRequest(new { error = "The previews could not be made again." });
            try
            {
                var meta = JsonNode.Parse(await File.ReadAllTextAsync(Path.Combine(dir, "meta.json"), ct))!.AsObject();
                meta["motion"] = motion;
                await File.WriteAllTextAsync(Path.Combine(dir, "meta.json"), meta.ToJsonString(), ct);
            }
            catch (Exception ex) when (ex is IOException or JsonException) { /* the save request names the movement too */ }
            return Results.Ok(new { motion, motionLabel = Motions.First(m => m.Id == motion).Label, stamp = DateTime.UtcNow.Ticks });
        });

        app.MapGet("/api/assets/make/{token}/{file}", (string token, string file, StudioPaths paths) =>
        {
            if (!TokenRx.IsMatch(token) || !FileRx.IsMatch(file)) return Results.NotFound();
            var f = Path.Combine(Root(paths), token, "out", file);
            return File.Exists(f) ? Results.File(f, file.EndsWith(".gif") ? "image/gif" : "image/png") : Results.NotFound();
        });

        // the chosen drawing goes into the library, with its movement
        app.MapPost("/api/assets/make/save", async (SaveRequest body, StudioPaths paths, AssetImportService imports, AssetLibrary lib, CharacterStore store, ThumbnailService thumbs, CancellationToken ct) =>
        {
            var token = body.Token ?? "";
            var dir = Path.Combine(Root(paths), token);
            if (!TokenRx.IsMatch(token) || !Directory.Exists(dir)) return Results.BadRequest(new { error = "These previews are not there any more – make them again." });
            var png = Path.Combine(dir, "out", $"{Math.Clamp(body.Index, 0, 9)}.png");
            string motion = "none", text = "";
            double? height = null;
            string thing = "";
            string? ghostKind = null, placeBg = null;
            string placeTime = "day";
            CharacterProfile? aiCharacter = null;
            var aiTags = new List<string>();
            if (File.Exists(Path.Combine(dir, "meta.json")))
            {
                // 🧍 characters made from the description (by the studio's rules or the AI): the one that was chosen
                try
                {
                    var m = JsonNode.Parse(await File.ReadAllTextAsync(Path.Combine(dir, "meta.json"), ct))!.AsObject();
                    if (m["characters"] is JsonArray made && body.Index >= 0 && body.Index < made.Count && made[body.Index] is JsonObject chosen)
                        aiCharacter = chosen.Deserialize<CharacterProfile>();
                    else if (m["characters"] is JsonArray) return Results.BadRequest(new { error = "Choose one of the characters first." });
                }
                catch (Exception ex) when (ex is IOException or JsonException) { /* told below */ }
            }
            if (aiCharacter is not null)
            {
                var charName = Regex.Replace(body.Name ?? "", @"\s+", " ").Trim();
                if (charName.Length < 2) return Results.BadRequest(new { error = "Give it a name of at least two letters." });
                // a character of that name is in the gallery already: this one is NEW and is kept next to it under the
                // next free number ("Ghost 2") - nothing in the gallery is changed or replaced
                string? clash = null;
                if (store.Find(charName) is not null)
                {
                    clash = charName;
                    int n = 2;
                    while (store.Find($"{clash} {n}") is not null && n < 200) n++;
                    charName = $"{clash} {n}";
                }
                try
                {
                    aiCharacter.Id = "";
                    aiCharacter.Name = charName;
                    var c = store.Save(aiCharacter);
                    try { lib.SyncCharacters(store); } catch (Exception) { /* listed at the next start */ }
                    thumbs.Kick();
                    var typed = (body.Tags ?? "").Split(new[] { ',', ';', '،', '\n' }, StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
                    if (typed.Length > 0) lib.SetUserTags("char:" + c.Id, typed);
                    try { Directory.Delete(dir, true); } catch (IOException) { }
                    return Results.Ok(new
                    {
                        id = "char:" + c.Id, character = c.Name, code = AssetLibrary.CodeOf("char:" + c.Id), tags = typed,
                        message = (clash is not null ? $"“{clash}” is already in the gallery and stays as it is – the new one is saved as “{c.Name}”. " : "") +
                                  $"“{c.Name}” is in My characters (put together from the studio's own parts – change any part there). Use it like any " +
                                  $"character: pick it on a scene card or write “{c.Name}: …” in a story" +
                                  (typed.Length > 0 ? $"; a story that says {string.Join(", ", typed.Take(8))} brings it in too." : "."),
                    });
                }
                catch (ArgumentException ex) { return Results.BadRequest(new { error = ex.Message }); }
            }
            if (!File.Exists(png)) return Results.BadRequest(new { error = "That drawing is not there any more – make the previews again." });
            try
            {
                var meta = JsonNode.Parse(await File.ReadAllTextAsync(Path.Combine(dir, "meta.json"), ct))!.AsObject();
                if (meta["aiTags"] is JsonArray at) aiTags.AddRange(at.Select(t => (string?)t ?? "").Where(t => t.Length > 0));
                placeBg = (string?)meta["place"];
                placeTime = (string?)meta["time"] ?? "day";
                if (meta["ghosts"] is JsonArray gk && body.Index >= 0 && body.Index < gk.Count) ghostKind = (string?)gk[body.Index];
                motion = (string?)meta["motion"] ?? "none";
                text = ((string?)meta["text"] ?? "") + (((string?)meta["does"] ?? "").Length > 0 ? " – " + (string?)meta["does"] : "");
                thing = (string?)meta["thing"] ?? "";
                if (meta["units"] is JsonArray units && body.Index >= 0 && body.Index < units.Count && units[body.Index] is JsonValue uv && uv.TryGetValue<double>(out var hu))
                    height = hu;
            }
            catch (Exception ex) when (ex is IOException or JsonException) { /* stands still */ }
            if (IsMotion(body.Motion)) motion = body.Motion!;
            var name = Regex.Replace(body.Name ?? "", @"\s+", " ").Trim();
            if (name.Length < 2) return Results.BadRequest(new { error = "Give it a name of at least two letters." });
            if (ghostKind is not null)
            {
                // 👻 a ghost character: saved in My characters with this design (it speaks, its jaw moves, it floats and
                // reaches) - the same design in every scene from now on
                if (store.Find(name) is not null) return Results.BadRequest(new { error = $"A character is already called “{name}” – give this one another name." });
                try
                {
                    var c = store.Save(new CharacterProfile
                    {
                        Name = name, Base = "ghost", Voice = "male", Pitch = -25,
                        Extras = ghostKind == "skeleton" ? new List<string>() : new List<string> { ghostKind },
                        Description = "👻 " + GhostKinds.First(k => k.Id == ghostKind).Label + (text.Length > 0 ? " – made from your words: " + (text.Length > 240 ? text[..240] + "…" : text) : ""),
                    });
                    try { lib.SyncCharacters(store); } catch (Exception) { /* listed at the next start */ }
                    thumbs.Kick();
                    var typed = (body.Tags ?? "").Split(new[] { ',', ';', '،', '\n' }, StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
                    if (typed.Length > 0) lib.SetUserTags("char:" + c.Id, typed);
                    try { Directory.Delete(dir, true); } catch (IOException) { }
                    return Results.Ok(new
                    {
                        id = "char:" + c.Id, character = c.Name, code = AssetLibrary.CodeOf("char:" + c.Id), tags = typed,
                        message = $"“{c.Name}” is in My characters. Use it like any character: pick it on a scene card or write “{c.Name}: …” in a story" +
                                  (typed.Length > 0 ? $"; a story that says {string.Join(", ", typed.Take(8))} brings it in too." : "."),
                    });
                }
                catch (ArgumentException ex) { return Results.BadRequest(new { error = ex.Message }); }
            }
            if (placeBg is not null)
            {
                // 🏞 a painted place: saved with the places of the library - a scene uses it with [bg=Name], and a story
                // that says one of its 🏷 words is set there
                try
                {
                    var typed = (body.Tags ?? "").Split(new[] { ',', ';', '،', '\n' }, StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
                    var placeDesc = string.IsNullOrWhiteSpace(body.Description)
                        ? $"🎨 Painted by the studio{(text.Length > 0 ? " from your words: “" + (text.Length > 150 ? text[..150] + "…" : text) + "”" : "")}. Use it as a place: [bg={name}]."
                        : body.Description!.Trim();
                    var pr = await imports.ImportAsync(png, name + ".png", "environment", name, placeDesc, typed.Append("made").Append(placeTime), ct, redraw: false);
                    try { Directory.Delete(dir, true); } catch (IOException) { }
                    var savedPlace = lib.Get(pr.Id)?.Asset;
                    var placeWords = (savedPlace?.Tags ?? Array.Empty<string>()).Where(t => !AssetImportService.FilingTags.Contains(t)).ToList();
                    return Results.Ok(new
                    {
                        id = pr.Id, version = pr.Version, motion = "none", code = AssetLibrary.CodeOf(pr.Id), tags = placeWords, place = true,
                        message = pr.Message + $" It is with the places now. Set a scene there with [bg={name}] or choose it as the scene's place; its code is {AssetLibrary.CodeOf(pr.Id)}.",
                    });
                }
                catch (ArgumentException ex) { return Results.BadRequest(new { error = ex.Message }); }
                catch (ToolMissingException ex) { return Results.BadRequest(new { error = ex.Message }); }
            }
            var what = Motions.First(m => m.Id == motion).Label;
            var desc = string.IsNullOrWhiteSpace(body.Description)
                ? $"🎨 Made in the studio{(text.Length > 0 ? " from your words: “" + (text.Length > 150 ? text[..150] + "…" : text) + "”" : "")}. {what}. Put it in a scene: [props={name}:left]."
                : body.Description!.Trim();
            try
            {
                // 🏷 the words that bring it into a story: the ones the user typed (any language), and - when the studio
                // knows what the thing is - every word its story readers know for it, in English, Hindi and Bengali
                // ("boat" → boat, नाव, নৌকা …), so the asset comes wherever a story names the thing
                var known = thing.Length > 0 ? KeywordDetector.WordsForProp(thing) : Array.Empty<string>();
                var tags = (body.Tags ?? "").Split(new[] { ',', ';', '،', '\n' }, StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries)
                    .Concat(known).Concat(aiTags).Append("made").Append(motion == "none" ? "still" : "moving");
                var r = await imports.ImportAsync(png, name + ".png", "prop", name, desc, tags, ct, redraw: false);
                // 🎞 its movement, next to the picture the scenes use (Renderer2D/motion.py reads it there)
                var main = lib.Files(r.Id).FirstOrDefault(f => f.Version == r.Version && f.Role == "main");
                if (main is not null)
                {
                    var picture = Path.Combine(lib.AssetsDir, main.Path.Replace('/', Path.DirectorySeparatorChar));
                    await File.WriteAllTextAsync(Path.ChangeExtension(picture, ".motion.json"),
                        new JsonObject { ["motion"] = motion, ["amount"] = 1.0, ["speed"] = 1.0, ["height"] = height }.ToJsonString(), ct);
                }
                try { Directory.Delete(dir, true); } catch (IOException) { }
                var saved = lib.Get(r.Id)?.Asset;
                var words = (saved?.Tags ?? Array.Empty<string>()).Where(t => !AssetImportService.FilingTags.Contains(t)).ToList();
                return Results.Ok(new
                {
                    id = r.Id, version = r.Version, motion, code = AssetLibrary.CodeOf(r.Id), tags = words,
                    message = r.Message + $" {what}. Its code is {AssetLibrary.CodeOf(r.Id)}; a story brings it in with: {string.Join(", ", words.Take(14))}{(words.Count > 14 ? " …" : "")}.",
                });
            }
            catch (ArgumentException ex) { return Results.BadRequest(new { error = ex.Message }); }
            catch (ToolMissingException ex) { return Results.BadRequest(new { error = ex.Message }); }
        });
    }
}
