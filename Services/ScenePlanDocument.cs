using System.Text.Json;
using System.Text.Json.Serialization;
using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// 📑 THE SCENE PLAN AS A DOCUMENT, AND ITS CHECK BEFORE ANYTHING IS DRAWN.
///
/// The story becomes a plan in memory (ScenePlanner → StoryPlan) and the renderer gets plan.json. Between the two
/// nothing looked at the plan as a whole: a scene that named a place the studio does not have, a person who was not
/// in the cast, an object with no drawing or a line that ended before it began went on to the renderer, which either
/// drew something else without saying so or stopped the whole video.
///
/// 1. <see cref="ScenePlanCheck.Check"/> goes through every scene before the voices are made. What is wrong and can
///    be put right without changing the story is put right (an unknown place → the village, an unknown movement →
///    standing, an object nobody can draw → left out) and SAID - in the video's messages and its log. A scene with
///    nothing left to show or say is taken out, with the reason. If no scene is left the video is not started.
///    One bad scene never stops the others.
/// 2. <see cref="ScenePlanDocument.From"/> writes the checked plan as a versioned document (schemaVersion 1): every
///    scene with its story text, its narration and dialogue in order, its people (who, what they do, how they feel,
///    where they stand), its place, objects, time of day, camera, its times on the sound track, what assets it needs
///    and which of them are missing. It is saved beside the video's log (<video id>.sceneplan.json) and in the work
///    folder; <see cref="ScenePlanDocument.Read"/> reads it back (and refuses a newer version it does not know).
/// Plain rules; nothing here asks an AI.
/// </summary>
public sealed class ScenePlanDocument
{
    public const int Version = 1;

    public int SchemaVersion { get; set; } = Version;
    public string VideoId { get; set; } = "";
    public string Title { get; set; } = "";
    public string Language { get; set; } = "";
    public string Style { get; set; } = "";
    public int Fps { get; set; }
    public int Width { get; set; }
    public int Height { get; set; }
    public double DurationSeconds { get; set; }
    /// <summary>true = made in non-AI production mode (no AI model was asked for any part of this plan).</summary>
    public bool NonAi { get; set; }
    public string VoiceEngine { get; set; } = "";
    public List<PlanCharacter> Characters { get; set; } = new();
    public List<PlanScene> Scenes { get; set; } = new();
    public List<PlanIssue> Issues { get; set; } = new();
    /// <summary>"valid" | "repaired" (something was put right, see Issues) | "invalid".</summary>
    public string Validation { get; set; } = "valid";

    public sealed class PlanCharacter
    {
        public string CharacterId { get; set; } = "";
        public string Name { get; set; } = "";
        public string Body { get; set; } = "";
        public string Outfit { get; set; } = "";
        public string Hair { get; set; } = "";
        public string Voice { get; set; } = "";
        /// <summary>"library" (built in) | "yours" (saved in My characters) | "designed" (made for this video by the studio's rules).</summary>
        public string Source { get; set; } = "";
        public List<int> Scenes { get; set; } = new();
    }

    public sealed class PlanScene
    {
        public string SceneId { get; set; } = "";
        public int Index { get; set; }
        public double Start { get; set; }
        public double End { get; set; }
        public string Text { get; set; } = "";
        public PlanEnvironment Environment { get; set; } = new();
        public List<PlanActor> Characters { get; set; } = new();
        public List<PlanLine> Timeline { get; set; } = new();
        public string Formation { get; set; } = "";
        public string Transition { get; set; } = "cut";
        public List<string> MissingAssets { get; set; } = new();
        public string Validation { get; set; } = "valid";
    }

    public sealed class PlanEnvironment
    {
        public string LocationId { get; set; } = "";
        public string TimeOfDay { get; set; } = "";
        public bool ChosenByRules { get; set; }
        public string? Picture { get; set; }
        public List<PlanObject> Objects { get; set; } = new();
        public bool Music { get; set; }
    }

    public sealed class PlanObject
    {
        public string Name { get; set; } = "";
        public string Position { get; set; } = "auto";
        public int Count { get; set; } = 1;
        public bool OwnAsset { get; set; }
    }

    public sealed class PlanActor
    {
        public string CharacterId { get; set; } = "";
        public string Action { get; set; } = "idle";
        /// <summary>-100 (far left) … 100 (far right); null = placed by the renderer.</summary>
        public double? Position { get; set; }
        /// <summary>Seconds into the video at which they come in; 0 = there from the start of the scene.</summary>
        public double EntersAt { get; set; }
    }

    public sealed class PlanLine
    {
        /// <summary>"narration" | "dialogue".</summary>
        public string Kind { get; set; } = "narration";
        public string? CharacterId { get; set; }
        public string Speaker { get; set; } = "Narrator";
        public string Text { get; set; } = "";
        public double Start { get; set; }
        public double End { get; set; }
        public string Voice { get; set; } = "";
        public string Emotion { get; set; } = "";
        public string Action { get; set; } = "";
        public PlanCamera Camera { get; set; } = new();
        public List<PlanAct> Meanwhile { get; set; } = new();
        public bool OwnRecording { get; set; }
    }

    public sealed class PlanCamera
    {
        /// <summary>"auto" (the renderer's shot rules choose) or wide | full | medium | close | ecu | ots.</summary>
        public string ShotType { get; set; } = "auto";
        public string? Target { get; set; }
    }

    public sealed class PlanAct
    {
        public string CharacterId { get; set; } = "";
        public string Action { get; set; } = "";
        /// <summary>⏱ (added 2026-11-29, optional - a document without them reads as before) video seconds from which /
        /// up to which the movement is played; null = during the whole line.</summary>
        [System.Text.Json.Serialization.JsonIgnore(Condition = System.Text.Json.Serialization.JsonIgnoreCondition.WhenWritingNull)]
        public double? Start { get; set; }
        [System.Text.Json.Serialization.JsonIgnore(Condition = System.Text.Json.Serialization.JsonIgnoreCondition.WhenWritingNull)]
        public double? End { get; set; }
    }

    public sealed class PlanIssue
    {
        public int Scene { get; set; }
        /// <summary>"error" (the scene could not be kept as planned) | "warning" (put right).</summary>
        public string Severity { get; set; } = "warning";
        public string Code { get; set; } = "";
        public string Message { get; set; } = "";
        public bool Repaired { get; set; }
    }

    private static readonly JsonSerializerOptions Json = new()
    {
        WriteIndented = true, PropertyNamingPolicy = JsonNamingPolicy.CamelCase, DefaultIgnoreCondition = JsonIgnoreCondition.WhenWritingNull,
        Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
    };

    public string ToJson() => JsonSerializer.Serialize(this, Json);

    /// <summary>Reads a saved plan. A version newer than this build knows is refused (it may mean something else).</summary>
    public static ScenePlanDocument Read(string json)
    {
        var doc = JsonSerializer.Deserialize<ScenePlanDocument>(json, Json) ?? throw new InvalidDataException("The scene plan is empty.");
        if (doc.SchemaVersion < 1 || doc.SchemaVersion > Version)
            throw new InvalidDataException($"The scene plan is version {doc.SchemaVersion}; this studio reads version 1 to {Version}.");
        return doc;
    }

    /// <summary>The plan of a video as a document (after the voices are timed: the times are those of the sound track).</summary>
    public static ScenePlanDocument From(string videoId, VideoRequest req, StoryPlan story, int fps, int width, int height,
        IReadOnlyList<PlanIssue>? issues = null)
    {
        var doc = new ScenePlanDocument
        {
            VideoId = videoId, Title = req.Title ?? "", Language = req.Language, Style = req.Style, Fps = fps, Width = width, Height = height,
            DurationSeconds = story.Scenes.Count > 0 ? Math.Round(story.Scenes[^1].End, 3) : 0,
            NonAi = PictureAi.NonAi, VoiceEngine = req.TtsEngine,
        };
        foreach (var (id, c) in story.Characters)
        {
            var inScenes = story.Scenes.Where(s => s.Cast.Any(m => m.Id == id)).Select(s => s.Index + 1).ToList();
            if (inScenes.Count == 0) continue;
            doc.Characters.Add(new PlanCharacter
            {
                CharacterId = id, Name = c.Name, Body = c.Base, Outfit = c.Outfit ?? "", Hair = c.Hair ?? "", Voice = c.Voice ?? "",
                Source = c.Builtin ? "library" : id.Length == 7 && id[0] == 'x' && id.Skip(1).All(char.IsDigit) ? "designed" : "yours",
                Scenes = inScenes,
            });
        }
        foreach (var s in story.Scenes)
        {
            var ps = new PlanScene
            {
                SceneId = $"scene_{s.Index + 1:000}", Index = s.Index, Start = Math.Round(s.Start, 3), End = Math.Round(s.End, 3), Text = s.Text,
                Formation = s.Formation,
                Environment = new PlanEnvironment
                {
                    LocationId = s.BackgroundAsset ?? s.Background, TimeOfDay = s.Time, ChosenByRules = s.AutoBg, Music = s.Music,
                    Picture = string.IsNullOrWhiteSpace(s.Picture) ? null : s.Picture,
                    Objects = s.Props.Select(p => new PlanObject { Name = p.Label ?? p.Name, Position = p.Pos, Count = p.Count, OwnAsset = p.Image is not null }).ToList(),
                },
                Characters = s.Cast.Select(c => new PlanActor
                {
                    CharacterId = c.Id, Action = c.Action, Position = s.Stand.TryGetValue(c.Id, out var x) ? x : null,
                    EntersAt = VideoPipeline.AppearTime(story, s, c),
                }).ToList(),
                Timeline = s.Lines.Select(l => new PlanLine
                {
                    Kind = l.SpeakerId is null ? "narration" : "dialogue", CharacterId = l.SpeakerId, Speaker = l.SpeakerName, Text = l.Text,
                    Start = Math.Round(l.Start, 3), End = Math.Round(l.End, 3), Voice = l.Voice, Emotion = l.Tone, Action = l.Action,
                    Camera = new PlanCamera { ShotType = l.Shot.Length > 0 ? l.Shot : "auto", Target = l.ShotTarget },
                    Meanwhile = l.Acts.Select(a => new PlanAct { CharacterId = a.Id, Action = a.Action, Start = a.Start, End = a.End }).ToList(),
                    OwnRecording = l.Recording is not null,
                }).ToList(),
            };
            foreach (var i in issues?.Where(i => i.Scene == s.Index + 1) ?? Enumerable.Empty<PlanIssue>())
            {
                if (i.Code.StartsWith("missing-", StringComparison.Ordinal)) ps.MissingAssets.Add(i.Message);
                ps.Validation = "repaired";
            }
            doc.Scenes.Add(ps);
        }
        if (issues is not null) doc.Issues.AddRange(issues);
        doc.Validation = doc.Issues.Count == 0 ? "valid" : "repaired";
        return doc;
    }
}

/// <summary>The check of a planned story before the voices are made and anything is drawn (see <see cref="ScenePlanDocument"/>).</summary>
public static class ScenePlanCheck
{
    private static readonly HashSet<string> Times = new() { "day", "evening", "night", "spooky" };
    private static readonly HashSet<string> Shots = new() { "wide", "full", "medium", "close", "ecu", "ots" };
    /// <summary>The places with walls and a floor, and what can stand in them (the same lists as Renderer2D/scenery.py:
    /// WALLED, INDOOR_PROPS - the renderer leaves the rest out; here it is said).</summary>
    private static readonly HashSet<string> Walled = new() { "room", "school", "palace", "abandoned", "eatinghouse", "boatcabin" };
    internal static readonly HashSet<string> IndoorThings = new()
    {
        "lamp", "pot", "basket", "sweets", "table", "bench", "bed", "ball", "chest", "throne", "pillar", "sack", "bucket", "ladder", "drum",
        "chair", "stove", "books", "cage", "gold", "umbrella", "toycart", "hammer", "wood", "wheel", "pencil", "thread", "shelves", "bookshelf", "counter", "hospitalbed", "axe", "net", "flowers", "kite", "flag", "bell",
    };

    /// <summary>Checks every scene, puts right what can be put right, takes out a scene with nothing left in it.
    /// Returns what was found (scene numbers are 1-based, as the user sees them). Throws only when no scene is left.</summary>
    public static List<ScenePlanDocument.PlanIssue> Check(StoryPlan story, Func<string, bool>? fileExists = null)
    {
        fileExists ??= File.Exists;
        var found = new List<ScenePlanDocument.PlanIssue>();
        void Say(int scene, string code, string message, bool error = false) =>
            found.Add(new ScenePlanDocument.PlanIssue { Scene = scene, Severity = error ? "error" : "warning", Code = code, Message = message, Repaired = !error });

        foreach (var s in story.Scenes.ToList())
        {
            int n = s.Index + 1;
            // ---- the place and the time
            bool ownPicture = s.BackgroundImage is not null;
            if (ownPicture && !fileExists(s.BackgroundImage!))
            {
                Say(n, "missing-place-picture", $"The picture of the place is not on the disk any more ({Path.GetFileName(s.BackgroundImage)}) – the scene is drawn in the village.");
                (s.BackgroundImage, s.BackgroundAsset, s.Background, ownPicture) = (null, null, "village", false);
            }
            if (!ownPicture && (s.Background == "image" || !Catalog.Has(Catalog.Backgrounds, s.Background)))
            {
                Say(n, "missing-place", $"The studio has no place called “{s.Background}” – the scene is drawn in the village.");
                s.Background = "village";
            }
            if (!Times.Contains(s.Time))
            {
                Say(n, "time", $"“{s.Time}” is not a time of day the studio knows – the scene is drawn by day.");
                s.Time = "day";
            }
            // ---- the people
            foreach (var dup in s.Cast.GroupBy(c => c.Id).Where(g => g.Count() > 1).SelectMany(g => g.Skip(1)).ToList())
            {
                s.Cast.Remove(dup);
                Say(n, "cast-twice", $"“{(story.Characters.TryGetValue(dup.Id, out var d) ? d.Name : dup.Id)}” was in the scene twice – once is kept.");
            }
            foreach (var c in s.Cast.ToList())
            {
                if (!story.Characters.TryGetValue(c.Id, out var ch))
                {
                    s.Cast.Remove(c);
                    Say(n, "missing-character", $"A person of the scene (“{c.Id}”) has no character behind it – left out; lines of theirs are read as a voice.");
                    continue;
                }
                if (!Catalog.IsBase(ch.Base))
                {
                    s.Cast.Remove(c);
                    Say(n, "missing-body", $"“{ch.Name}” has a body the studio cannot draw (“{ch.Base}”) – left out of the picture.");
                    continue;
                }
                if (!Catalog.Has(Catalog.Actions, c.Action))
                {
                    Say(n, "action", $"“{ch.Name}” was to “{c.Action}”, a movement the studio does not have – they stand.");
                    c.Action = "idle";
                }
            }
            var here = s.Cast.Select(c => c.Id).ToHashSet();
            foreach (var key in s.Stand.Keys.Where(k => !here.Contains(k)).ToList()) s.Stand.Remove(key);
            // ---- the objects
            foreach (var p in s.Props.ToList())
            {
                if (p.Image is not null ? !fileExists(p.Image) : !Catalog.Has(Catalog.Props, p.Name))
                {
                    s.Props.Remove(p);
                    Say(n, "missing-object", p.Image is not null
                        ? $"The picture of the object “{p.Label ?? p.Name}” is not on the disk any more – left out."
                        : $"The studio has no drawing for the object “{p.Name}” – left out (teach it under ⚙ Settings → My words, or create it as an asset).");
                }
            }
            // ---- 🔍 the auditor: does the picture make sense as a place in the world? Each scene is looked at before it
            // is drawn for things that cannot be - and they are put right and said.
            bool indoors = Walled.Contains(s.Background) && s.BackgroundImage is null;
            bool dark = s.Time is "night" or "spooky";
            foreach (var p in s.Props.Where(p => p.Image is null).ToList())
            {
                string? why = p.Name switch
                {
                    "sun" when dark => "the sun does not shine at night",
                    "rainbow" when dark => "there is no rainbow at night",
                    "moon" when s.Time == "day" => "the moon is not in the day sky of this scene",
                    "river" or "pond" or "canal" when s.Background is "river" or "sea" or "beach" => "the place is already at the water",
                    _ when indoors && !IndoorThings.Contains(p.Name) => $"a {p.Name} cannot stand inside a room",
                    _ => null,
                };
                if (why is null) continue;
                s.Props.Remove(p);
                Say(n, "sense-object", $"“{p.Name}” was left out of the picture – {why}.");
            }
            // (a boat, a ship, a fishing net, the steps of a ghat need water to be at: where the scene has none, a
            // stretch of river is put under them)
            bool water = s.Background is "river" or "sea" or "beach" || s.Props.Any(p => p.Name is "river" or "pond" or "canal");
            if (!indoors && !water && s.BackgroundImage is null && s.Props.FirstOrDefault(p => p.Image is null && p.Name is "boat" or "ship" or "ghat") is { } afloat)
            {
                s.Props.Insert(0, new PropRef { Name = "river", Pos = afloat.Pos });
                Say(n, "sense-water", $"The scene has a {afloat.Name} but no water – a stretch of river was put under it.");
            }
            foreach (var c in s.Cast)
            {
                if (!story.Characters.TryGetValue(c.Id, out var who)) continue;
                bool bird = Catalog.Has(Catalog.BirdBases, who.Base), ghost = who.Base == "ghost" || (who.Extras ?? new()).Contains("float");
                if (c.Action == "fly" && !bird && !ghost)
                {
                    c.Action = "idle";
                    Say(n, "sense-action", $"“{who.Name}” was to fly – only birds and ghosts do; they stand.");
                }
            }
            // ---- the lines
            foreach (var l in s.Lines.ToList())
            {
                if (string.IsNullOrWhiteSpace(l.Text) && l.Recording is null)
                {
                    s.Lines.Remove(l);
                    Say(n, "empty-line", "A line with no words was taken out.");
                    continue;
                }
                if (l.SpeakerId is not null && !here.Contains(l.SpeakerId))
                {
                    Say(n, "speaker", $"“{l.SpeakerName}” speaks but is not in the picture of this scene – the line is heard as a voice only.");
                    l.SpeakerId = null;
                }
                if (l.Action.Length > 0 && !Catalog.Has(Catalog.Actions, l.Action))
                {
                    Say(n, "action", $"The movement “{l.Action}” on a line of {l.SpeakerName} is not one the studio has – none is played.");
                    l.Action = "";
                }
                if (l.Shot.Length > 0 && !Shots.Contains(l.Shot))
                {
                    Say(n, "shot", $"The camera shot “{l.Shot}” is not one the studio has – the studio chooses the shot.");
                    l.Shot = "";
                }
                if (l.ShotTarget is not null && !here.Contains(l.ShotTarget)) l.ShotTarget = null;
                foreach (var a in l.Acts.Where(a => !here.Contains(a.Id) || !Catalog.Has(Catalog.Actions, a.Action)).ToList()) l.Acts.Remove(a);
            }
            // ---- anything left?
            if (s.Lines.Count == 0 && s.MinDuration <= 0)
            {
                story.Scenes.Remove(s);
                Say(n, "empty-scene", "Nothing is left to show or say in this scene – it is not drawn.", error: true);
            }
        }
        if (story.Scenes.Count == 0)
            throw new InvalidOperationException("No scene of the story can be drawn: " + string.Join(" ", found.Where(f => f.Severity == "error").Select(f => $"Scene {f.Scene}: {f.Message}")));
        return found;
    }
}
