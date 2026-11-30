using System.Text.RegularExpressions;
using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

public sealed record StoryPlan(List<Scene> Scenes, Dictionary<string, CharacterProfile> Characters, List<string> Notes);

/// <summary>
/// Turns the script into scenes. A blank line starts a new scene.
///
///   [bg=village] [time=evening] [cast=Raju:walk, Tuni, Kalu:run] [props=tree*2:left, well]
///   Raju: चलो दोस्तों, जंगल चलते हैं!
///   Tuni (laugh): हाँ, चलो!
///   Narrator: और तीनों दोस्त जंगल की ओर चल पड़े।
///
/// • "Name: text" = that character speaks (name from the character library, or a word like राजा / বাঘ / dog).
///   "Name (action): text" also makes the speaker do something while talking.
/// • "Narrator:" (कथावाचक, কথক) = a voice over, nobody's mouth moves.
/// • Old scripts still work: [character=boy] + plain text = that character says the whole paragraph.
///
/// Priority for background / action: tag → choice in the form → words in the scene → previous scene →
/// the "explain your video" box → default.
/// </summary>
public static class ScenePlanner
{
    public const int MaxCast = 6;

    private static readonly Regex TagRx = new(@"\[\s*([a-zA-Z]+)\s*(?:[:=]\s*([^\]]*?))?\s*\]", RegexOptions.Compiled);
    private static readonly Regex SceneSplit = new(@"\r?\n\s*\r?\n", RegexOptions.Compiled);
    private static readonly Regex SpeakerRx = new(
        @"^\s*(?<name>[^:：\[\]()（）\r\n।!?.]{1,40}?)\s*(?:[(（]\s*(?<act>[^)）]{1,48}?)\s*[)）])?\s*[:：]\s*(?<text>.*)$",
        RegexOptions.Compiled);

    private static readonly HashSet<string> NarratorWords = new(StringComparer.OrdinalIgnoreCase)
    {
        "narrator", "narration", "voice", "voiceover", "story", "कथावाचक", "सूत्रधार", "कहानी", "वाचक", "কথক", "বর্ণনা",
        "গল্প", "কথাকার",
    };

    internal static bool IsNarrator(string name) => NarratorWords.Contains(name.Trim());

    // 🗣 "রামু বলল: …" / "राजू ने कहा: …" / "Ramu said: …": the word for "said" before the colon is not part of the name
    private static readonly Regex SaidVerbRx = new(
        @"(?<![\p{L}\p{M}])(?:বলল|বললো|বললেন|বললে|বলে উঠল|বলে উঠলেন|বলিল|বলিলেন|বলছে|বলছেন|বলে|জিজ্ঞেস করল|জিজ্ঞেস করলেন|" +
        @"জিজ্ঞাসা করল|জিজ্ঞাসা করলেন|উত্তর দিল|উত্তর দিলেন|চেঁচিয়ে উঠল|চিৎকার করে উঠল|ডাকল|ডাকলেন|" +
        @"ने कहा|ने पूछा|कहा|बोला|बोली|बोले|पूछा|कहने लगा|कहने लगी|says|said|asked|replied|shouted|cried)\s*$",
        RegexOptions.IgnoreCase | RegexOptions.Compiled);

    // words that are never a name: "তারপর সে বলল: …" is a sentence of the story, not a speaker called "তারপর সে বলল"
    private static readonly Regex NotANameRx = new(
        @"(?<![\p{L}\p{M}])(?:সে|তিনি|তারা|ও|তখন|তারপর|এরপর|হঠাৎ|সেদিন|সেই|একদিন|আমি|আমরা|তুমি|এই|ওই|" +
        @"वह|वो|उसने|उन्होंने|फिर|तब|अचानक|उस|एक दिन|मैं|हम|तुम|यह|" +
        @"he|she|they|then|suddenly|one day|that|this|i|we|you|and|but)(?![\p{L}\p{M}])",
        RegexOptions.IgnoreCase | RegexOptions.Compiled);

    /// <summary>
    /// The speaker's name of a "Name: text" line, or null when the part before the colon is not a name but part of the
    /// story ("তারপর সে বলল: চলো") - that line is then spoken whole. Before, anything of up to three words before a
    /// colon became a new character and those words were never heard.
    /// </summary>
    public static string? SpeakerName(string beforeColon)
    {
        var name = Regex.Replace(beforeColon ?? "", @"\s+", " ").Trim();
        if (name.Length == 0) return null;
        if (NarratorWords.Contains(name)) return name;
        if (SaidVerbRx.Match(name) is { Success: true } said)
            name = name[..said.Index].Trim().TrimEnd(',', '،');
        // ("রাজু ने" → "রাজু": the Hindi ergative mark after the name)
        name = Regex.Replace(name, @"\s+(?:ने|को)$", "").Trim();
        if (name.Length == 0 || NotANameRx.IsMatch(name)) return null;
        return name;
    }

    private static readonly Regex HexColor = new("^#[0-9a-fA-F]{6}$", RegexOptions.Compiled);

    /// <summary>Applies a per-video look (only valid values; the rest stays as saved).</summary>
    private static CharacterProfile ApplyLook(CharacterProfile c, LookOverride o)
    {
        if (!string.IsNullOrEmpty(o.Hair) && Catalog.Has(Catalog.Hairs, o.Hair)) c.Hair = o.Hair;
        if (!string.IsNullOrEmpty(o.Outfit) && Catalog.Has(Catalog.Outfits, o.Outfit)) c.Outfit = o.Outfit;
        if (o.HairColor is { } hc && HexColor.IsMatch(hc)) c.HairColor = hc.ToLowerInvariant();
        if (o.Top is { } tp && HexColor.IsMatch(tp)) c.Top = tp.ToLowerInvariant();
        if (o.Bottom is { } bt && HexColor.IsMatch(bt)) c.Bottom = bt.ToLowerInvariant();
        if (o.Accent is { } ac && HexColor.IsMatch(ac)) c.Accent = ac.ToLowerInvariant();
        if (o.Extras is not null) c.Extras = o.Extras.Where(e => Catalog.Has(Catalog.Extras, e)).Distinct().Take(12).ToList();
        if (o.Size is { } sz && double.IsFinite(sz)) c.Size = Math.Round(Math.Clamp(sz, 0.6, 1.5), 2);
        return c;
    }

    private static readonly System.Text.Json.JsonSerializerOptions PinJson = new()
    {
        PropertyNameCaseInsensitive = true, PropertyNamingPolicy = System.Text.Json.JsonNamingPolicy.CamelCase,
    };

    /// <summary>The character as it was in a pinned library version (look + voice); null when the spec is unreadable.</summary>
    public static CharacterProfile? FromPinned(CharacterProfile current, PinnedCharacter pin)
    {
        try
        {
            var p = System.Text.Json.JsonSerializer.Deserialize<CharacterProfile>(pin.SpecJson, PinJson);
            if (p is null || string.IsNullOrEmpty(p.Base)) return null;
            p.Id = current.Id;
            p.Builtin = current.Builtin;
            p.Name = string.IsNullOrWhiteSpace(p.Name) ? current.Name : p.Name;
            p.Extras ??= new List<string>();
            p.PreviewUrl = null;
            return p;
        }
        catch (System.Text.Json.JsonException)
        {
            return null;
        }
    }

    /// <summary>🌐 Before planning: the words of the script that neither the library nor the word lists know are
    /// looked up on the internet (Services/WordLookup.cs) - a few seconds the first time a new word is used.</summary>
    public static Task LookUpUnknownWordsAsync(VideoRequest req, CharacterStore store, CancellationToken ct = default) =>
        WordLookup.PrepareAsync(req.Script, w => NarratorWords.Contains(w) || store.Find(w) is not null
                                                 || StoryToScenes.KnownWord(w) || Catalog.Has(Catalog.Backgrounds, w.ToLowerInvariant())
                                                 || KeywordDetector.Background(w) is not null || KeywordDetector.Character(w) is not null, ct);

    /// <summary>The length of a script that counts toward the limit: without the 🖼 picture descriptions
    /// ([show=…]) - they are not spoken and may be as long as the user likes.</summary>
    /// (Only the words count: the settings of a scene card - "[cast=…]", "[stand=…]", "[ref=…]" … - and of a line -
    /// "{shot:…}", "{say:…}", "{img:…}" … - are not spoken. Before, they were counted, so a story with many scene
    /// cards was "too long" although little was said in it.)
    public static int SpokenLength(string? script) =>
        Regex.Replace(Regex.Replace(TagRx.Replace(script ?? "", ""), Storyboard.LineTags, ""), @"[ \t]{2,}", " ").Trim().Length;

    public static StoryPlan Plan(VideoRequest req, CharacterStore store)
    {
        // (🔤 one spelling for every letter - see StoryToScenes.Draft)
        if (req.Script is { } rawScript && !rawScript.IsNormalized(System.Text.NormalizationForm.FormC)) req.Script = rawScript.Normalize(System.Text.NormalizationForm.FormC);
        if (req.Explanation is { } rawWords && !rawWords.IsNormalized(System.Text.NormalizationForm.FormC)) req.Explanation = rawWords.Normalize(System.Text.NormalizationForm.FormC);
        var scenes = new List<Scene>();
        var chars = new Dictionary<string, CharacterProfile>(StringComparer.OrdinalIgnoreCase);
        var notes = new List<string>();
        var adhoc = new Dictionary<string, CharacterProfile>(StringComparer.OrdinalIgnoreCase);
        var looked = new Dictionary<string, CharacterProfile>(StringComparer.OrdinalIgnoreCase);
        var described = new HashSet<string>();
        var voiced = new HashSet<string>();

        string? explBg = BgFromWords(req.Explanation);
        string? explChar = KeywordDetector.Character(req.Explanation);
        string? explAction = KeywordDetector.Action(req.Explanation);
        string? explTime = KeywordDetector.Time(req.Explanation);
        string narratorVoice = Catalog.VoiceIds.Contains(req.NarratorVoice) ? req.NarratorVoice : "female";

        string? prevBg = null, prevTime = null, prevImage = null, prevImageAsset = null, prevToon = null;
        CharacterProfile? prevMain = null;
        var pendingTags = new List<(string Key, string Value)>();

        // ✨ the whole story is read once: who it is about ("the farmer" in scene 3 is the Ramu of scene 1) and how it
        // describes them ("a poor old farmer with a stick") - word lists on this PC, no AI
        StoryToScenes.StoryCast? storyCast = null;
        // (+ what the 🖼 picture boxes of the scenes describe: who is named there is a person of the story too)
        var shown = string.Join("\n", TagRx.Matches(req.Script ?? "").Where(m => NormalizeKey(m.Groups[1].Value) == "show")
            .Select(m => m.Groups[2].Value.Trim()).Where(v => v.Length > 0));
        StoryToScenes.StoryCast Story() => storyCast ??= StoryToScenes.ReadCast(
            (Regex.Replace(TagRx.Replace(req.Script ?? "", " "), Storyboard.LineTags, " ")      // (not the {img:…} / {rec:…} ids)
             + "\n\n" + shown + "\n\n" + (req.Explanation ?? "")).Trim(), store.All());   // every word of the text boxes

        // 🗣 a line is "told" when the narrator says it - or the one who tells the whole story as "I" (their lines are
        // the telling: who is there and who does what is read from them exactly as from a narrator's)
        bool Told(Line l)
        {
            if (l.SpeakerId is null) return true;
            // (… or a sentence of the telling that the Stories page gave to the one it is about: "Raja: রাজা দৌড়াল")
            try { return Story().Tells(l.SpeakerName) || Story().TellsLine(l.SpeakerName, l.Text); } catch (Exception) { return false; }
        }

        CharacterProfile? Resolve(string name, bool allowNew, string? baseHint = null, bool isNew = false)
        {
            name = name.Trim();
            if (name.Length == 0) return null;
            // "Villagers1:" / "Villager 1:" = the villager of the story (the first of a kind), "Villagers2" = a second
            // one - unless the library has somebody called exactly that
            if (char.IsDigit(name[^1]) && store.All().All(x => !x.Name.Equals(name, StringComparison.OrdinalIgnoreCase)))
                name = StoryToScenes.SpeakerAlias(name);
            // a character this video already designed keeps being that one
            adhoc.TryGetValue(CharacterStore.Normalize(name), out var c);
            // - also when the story writes the name in other letters ("Ramu:" speaks, the narrator says "রামু")
            c ??= adhoc.Values.FirstOrDefault(x => !Catalog.IsAnimal(x.Base) && StoryToScenes.SameName(x.Name, name));
            // (isNew: the story reader found nobody like this in the library - a loose library search would turn
            // "Old man" into the father)
            if (c is null && !isNew) c = store.Find(name);
            // 🖼 somebody the computer designed for an earlier video (kept in the gallery) whom this script describes
            // in words: drawn the way it is described now (for this video; a character you made yourself stays)
            if (c is not null && !c.Builtin && (c.Description ?? "").StartsWith("✨ Made by the computer", StringComparison.Ordinal) && !adhoc.ContainsKey(CharacterStore.Normalize(c.Name)) && !described.Contains(c.Id))
            {
                described.Add(c.Id);
                var copy = c.Clone();
                var took = StoryToScenes.ApplyDescription(copy, Story().Text, c.Name);
                if (took.Count > 0)
                {
                    looked[c.Id] = copy;
                    notes.Add($"🖼 \"{c.Name}\" is drawn the way your words describe: {string.Join(", ", took)}.");
                }
            }
            if (c is null && allowNew && LooksLikeName(name))
            {
                c = MakeAdHoc(name, req.StandIns.TryGetValue(name, out var sb) ? sb : baseHint, StoryToScenes.LookFor(Story(), name));
                if (StoryToScenes.ApplyDescription(c, Story().Text, name) is { Count: > 0 } took2)
                    notes.Add($"🖼 \"{name}\" is drawn the way your words describe: {string.Join(", ", took2)}.");
                adhoc[CharacterStore.Normalize(name)] = c;
                if (WordLookup.Get(name) is { Role: not null } lk0)
                    notes.Add($"🌐 \"{name}\" was looked up on {lk0.Source}: “{lk0.Description}” → drawn as: {lk0.Role}.");
                notes.Add($"✨ \"{name}\" is not in the character library – the computer designed it from the story ({Catalog.PeopleBases.Concat(Catalog.AnimalBases).Concat(Catalog.BirdBases).FirstOrDefault(o => o.Id == c.Base)?.Label ?? c.Base}). Create it on the Characters page to choose your own look and voice.");
            }
            if (c is not null)
            {
                if (looked.TryGetValue(c.Id, out var lk)) c = lk;
                else
                {
                    // identity pinning: a re-render draws the exact version the original video used
                    if (req.PinnedCharacters.TryGetValue(c.Id, out var pin))
                    {
                        var pinned = FromPinned(c, pin);
                        if (pinned is not null)
                        {
                            notes.Add($"{c.Name}: the same look as in the original video (character version {pin.Version}).");
                            c = pinned;
                        }
                    }
                    if (req.Looks.TryGetValue(c.Name, out var o) && !o.IsEmpty)
                    {
                        c = ApplyLook(c.Clone(), o);   // for this video only
                        notes.Add($"{c.Name}: look changed for this video (the saved character is unchanged).");
                    }
                    looked[c.Id] = c;
                }
                chars[c.Id] = c;
            }
            return c;
        }

        // 🤖 OPTIONAL ("AI reads my story text" in ⚙ Settings, with a provider and its key): the whole story is given
        // to the AI once; it says for each scene what the words put on screen. Without it (the standard) the studio's
        // own word lists read the story, as always. While you type, only an answer kept from before is used.
        var paragraphs = SceneSplit.Split(req.Script ?? "");
        // 🧭 the story is understood as a whole before any word becomes a picture: what kind of story it is, its mood,
        // and how it speaks of its ghost (Services/StoryMind.cs) - told in the log, used by the casting
        try
        {
            var spoken = Regex.Replace(TagRx.Replace(req.Script ?? "", " "), Storyboard.LineTags, " ");
            if (spoken.Count(char.IsLetter) >= 40)
            {
                var mind = StoryMind.Of(spoken);
                notes.Add($"🧭 The story was read as a whole first: {mind.Summary}.");
                if (Regex.IsMatch(spoken, @"ভূত|প্রেত|भूत|प्रेत|\b(ghosts?|spirits?|bhoot)\b", RegexOptions.IgnoreCase))
                {
                    var (ghostKind, why) = StoryMind.GhostOf(spoken, mind);
                    var ghostLook = ghostKind switch
                    {
                        "tame" => "a thin, tame spirit (not a death's-head)", "shadow" => "a dark shadow with two burning eyes",
                        "white" => "a white veiled figure", _ => "the frightening death's-head ghost",
                    };
                    notes.Add($"🧭 The ghost of this story is drawn as {ghostLook} – {why}. (Another ghost: choose it on the scene card, or write it in the picture box.)");
                }
            }
        }
        catch (Exception) { /* the story is drawn by the usual choices */ }
        var storyAi = !PictureAi.StoryEnabled ? null : PictureAi.ReadStory(paragraphs.Select(p =>
        {
            var show = string.Join(". ", TagRx.Matches(p).Where(m => NormalizeKey(m.Groups[1].Value) == "show").Select(m => m.Groups[2].Value.Trim()).Where(v => v.Length > 0));
            var lines = Regex.Replace(TagRx.Replace(p, " "), Storyboard.LineTags, " ").Trim();
            return (show.Length > 0 ? "PICTURE DESCRIPTION: " + show + "\n" : "") + (lines.Length > 0 ? lines : "(no lines)");
        }).ToList(), req.AiDirector);
        if (PictureAi.StoryEnabled && storyAi is null && req.AiDirector)
            notes.Add($"🤖 The AI could not read the story ({PictureAi.LastError ?? "no answer"}) – the studio's own rules are used for this video.");
        int paragraph = -1;

        foreach (var raw in paragraphs)
        {
            paragraph++;
            var tags = new List<(string Key, string Value)>(pendingTags);
            pendingTags.Clear();
            foreach (Match m in TagRx.Matches(raw))
                tags.Add((NormalizeKey(m.Groups[1].Value), m.Groups[2].Value.Trim()));
            string? Tag(string key) => tags.LastOrDefault(t => t.Key == key).Value;

            var bodyLines = TagRx.Replace(raw, " ").Split('\n').Select(l => Regex.Replace(l, @"\s+", " ").Trim())
                .Where(l => l.Length > 0).ToList();
            var durTag = Tag("dur");
            double dur = durTag is not null && double.TryParse(durTag.Trim().TrimEnd('s', 'S'), System.Globalization.NumberStyles.Float,
                System.Globalization.CultureInfo.InvariantCulture, out var dd) ? Math.Clamp(dd, 0, 120) : 0;
            if (bodyLines.Count == 0 && dur <= 0)
            {
                pendingTags.AddRange(tags); // a paragraph with only tags applies to the next scene
                continue;
            }

            var musicTag = Tag("music")?.Trim().ToLowerInvariant();
            bool music = musicTag is not null && musicTag is not ("off" or "no" or "false" or "0");
            if (music && dur <= 0) dur = 10;   // a dance needs time
            var s = new Scene { Index = scenes.Count, MinDuration = dur, Music = music };
            // 🎼 "[score=sad]" = the background music of this scene, chosen on its card
            if (Tag("score")?.Trim().ToLowerInvariant() is { Length: > 0 } scoreTag && VideoPipeline.ScoreMoods.Contains(scoreTag) && scoreTag != "auto")
                s.Score = scoreTag;
            var allText = string.Join(" ", bodyLines);
            // 🖼 "What should the picture show?": the user's own words for this scene's picture. Never spoken; the
            // place, the time of day, the people and the objects are taken from it before the lines are looked at.
            var showText = string.Join(". ", tags.Where(t => t.Key == "show").Select(t => t.Value.Trim()).Where(v => v.Length > 0));
            s.Picture = showText;
            // 🖼 the box is read as a direction (plain words or written like a prompt): style words out, the "no … /
            // without …" parts aside, the rest part by part (PicturePrompt). From here on showText = what IS in the picture.
            var prompt = PicturePrompt.Read(showText);
            if (showText.Length > 0) showText = prompt.Positive;
            // "[showfirst]": the description was written for one line (🖼 Picture for this line) - where it names a
            // place or a time of day, that comes before the place / time chosen for the whole scene card
            bool showFirst = showText.Length > 0 && tags.Any(t => t.Key == "showfirst");

            // ---- main character (speaks lines without "Name:")
            CharacterProfile? main = null;
            if (Tag("character") is { Length: > 0 } ct) main = Resolve(ct, true);
            if (main is null && req.Character != "auto" && !string.IsNullOrEmpty(req.Character)) main = Resolve(req.Character, false);

            // ---- cast from [cast=...]
            var castActions = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            var castOrder = new List<string>();
            // (whose movement was written by hand in [cast=Name:sit], and whose was read from the story's words)
            var handActed = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var wordActed = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            // ✨ auto: "auto" in [cast=…] / [props=…] (or no such tag at all) = the planner also adds who / what the
            // words of the scene mention; "none" = only what is listed
            static bool Token(string part, string word) => part.Trim().Equals(word, StringComparison.OrdinalIgnoreCase);
            var castParts = tags.Where(t => t.Key == "cast").SelectMany(t => t.Value.Split(',', '،', ';')).ToList();
            bool autoCast = castParts.Any(p => Token(p, "auto")) || (castParts.Count == 0 && !tags.Any(t => t.Key == "character"));
            foreach (var (key, value) in tags.Where(t => t.Key == "cast"))
            {
                foreach (var part in value.Split(',', '،', ';'))
                {
                    if (Token(part, "auto") || Token(part, "none")) continue;
                    var bits = part.Split(':', '=');
                    var c = Resolve(bits[0], true);
                    if (c is null) continue;
                    if (!castOrder.Contains(c.Id)) castOrder.Add(c.Id);
                    if (bits.Length > 1 && ActionId(bits[1]) is { } act) { castActions[c.Id] = act; handActed.Add(c.Id); }
                }
            }

            // ---- dialogue lines
            bool anySpeaker = false;
            var ownVoice = new HashSet<Line>();          // lines with a voice chosen on the line itself
            // 🎬 storyboard: the names written in a line's "{shot:…@Name}" / "{do:Name=…}" (looked up once the cast is known)
            var boarded = new List<(Line Line, Storyboard.LineShot Shot)>();
            foreach (var text in bodyLines)
            {
                var m = SpeakerRx.Match(text);
                // 🗣 only a real name before the colon makes a speaker; otherwise the line is spoken whole (below)
                if (m.Success && SpeakerName(m.Groups["name"].Value) is { } name)
                {
                    bool narrator = NarratorWords.Contains(name);
                    // (a voice chosen on the line of somebody new says what kind of person it is: "(voice=oldman)")
                    var voiceBase = Regex.Match(m.Groups["act"].Value, @"voice\s*=\s*(\w+)", RegexOptions.IgnoreCase) is { Success: true } vb
                                    && Catalog.IsBase(vb.Groups[1].Value.ToLowerInvariant()) && !Catalog.IsAnimal(vb.Groups[1].Value.ToLowerInvariant())
                        ? vb.Groups[1].Value.ToLowerInvariant() : null;
                    var who = narrator ? null : Resolve(name, castOrder.Count > 0 || anySpeaker || name.Split(' ').Length <= 2, voiceBase);
                    // (somebody the computer designed for this video - named in [cast=…] before the line was read - whose
                    // line chooses a voice that is a kind of person: "Villagers1 (voice=oldman)" is an old man)
                    if (who is not null && voiceBase is not null && who.Base != voiceBase && !Catalog.IsAnimal(who.Base) && who.Base != "ghost"
                        && adhoc.ContainsKey(CharacterStore.Normalize(who.Name)) && voiced.Add(who.Id))
                    {
                        var again = MakeAdHoc(who.Name, voiceBase, StoryToScenes.LookFor(Story(), who.Name));
                        again.Id = who.Id;
                        adhoc[CharacterStore.Normalize(who.Name)] = again;
                        looked[again.Id] = again;
                        chars[again.Id] = again;
                        who = again;
                    }
                    if (narrator || who is not null)
                    {
                        anySpeaker = true;
                        var line = NewLine(who, narratorVoice);
                        // ⏺ "{rec:…}" = your own recorded voice for this line (the text stays for subtitles + lip-sync)
                        (line.Text, line.Recording) = Prosody.TakeRecording(m.Groups["text"].Value.Trim());
                        // 📎 "{img:…}" = the pictures attached to this line (shown while it is spoken)
                        (line.Text, var pics) = LinePictures.Take(line.Text);
                        line.Images = pics.Where(id => LinePictures.PathOf(id) is not null).ToList();
                        // 🎥 "{cam:…}" = how the camera shows them (auto = angles, whole, in, out, left, right)
                        (line.Text, line.ImageCamera) = LinePictures.TakeCamera(line.Text);
                        // 🎞 a frame of a reference video (somebody else's video) is only ever a reference: the studio
                        // draws its own scene in its light - the frame is never shown or redrawn, whatever the tag says
                        if (line.Images.Any(LinePictures.IsReferenceFrame)) line.ImageCamera = "reference";
                        // 🎬 "{shot:…}", "{pause:…}", "{do:…}" = the storyboard of this line, set by hand
                        // 🔔 "{snd:clap}" = the sound right after this line; the pause after it is long enough to hear it
                        (line.Text, line.SoundAfter) = Storyboard.TakeSound(line.Text);
                        // 📝 "{sfx:…}" = the sounds of this line in your own words (from which word to which word)
                        (line.Text, line.SoundPlan) = Storyboard.TakeSoundPlan(line.Text);
                        var board = Storyboard.Take(line.Text);
                        line.Text = board.Text;
                        line.Shot = board.Shot;
                        line.PauseAfter = board.Pause;
                        if (SfxService.LineSound(line.SoundAfter) is { Seconds: > 0 } snd) line.PauseAfter = Math.Max(line.PauseAfter, Math.Min(1.6, snd.Seconds));
                        // 🔊 "{say:…}" = how the voice reads this line, 👄 "{lip:…}" = its mouth earlier / later
                        line.Say = board.Say;
                        line.LipShift = board.Lip;
                        if (board.Shot.Length > 0 || board.Acts.Count > 0) boarded.Add((line, board));
                        if (pics.Count > line.Images.Count)
                            notes.Add($"A picture attached to a line of {(narrator ? "the narrator" : name)} is not on the server any more – that line is shown without it.");
                        // "(whisper)", "(sad)", "(दुखी)" = how it is said; a movement word is a movement; both:
                        // "(wave, whisper)"
                        var parts = m.Groups["act"].Value.Split(',', '،', '/').Select(x => x.Trim()).Where(x => x.Length > 0).ToList();
                        // 🔊 "(voice=male)" = this line in another voice (the narrator as a man here and a woman
                        // there, a character in a voice of your choice); for the narrator the bare word is enough
                        foreach (var vp in parts.ToList())
                        {
                            var vm = Regex.Match(vp, @"^voice\s*=\s*(\w+)$", RegexOptions.IgnoreCase);
                            var vid = (vm.Success ? vm.Groups[1].Value : narrator ? vp : "").ToLowerInvariant();
                            if (vid.Length == 0 || !Catalog.VoiceIds.Contains(vid)) { if (vm.Success) parts.Remove(vp); continue; }
                            line.Voice = vid;
                            ownVoice.Add(line);
                            parts.Remove(vp);
                        }
                        line.Tone = parts.Select(Prosody.ToneOf).FirstOrDefault(x => x is not null) ?? "";
                        line.Action = parts.Where(x => Prosody.ToneOf(x) is null || parts.Count == 1)
                            .Select(ActionId).FirstOrDefault(x => x is not null) ?? "";
                        s.Lines.Add(line);
                        if (who is not null && !castOrder.Contains(who.Id)) castOrder.Add(who.Id);
                        continue;
                    }
                }
                // continuation of the previous line, or the main character speaking
                if (s.Lines.Count > 0)
                {
                    s.Lines[^1].Text = (s.Lines[^1].Text + " " + text).Trim();
                }
                else
                {
                    main ??= castOrder.Count > 0 ? null : prevMain ?? Resolve(explChar ?? "boy", false);
                    var line = NewLine(main, narratorVoice);
                    line.Text = text;
                    s.Lines.Add(line);
                    if (main is not null && !castOrder.Contains(main.Id)) castOrder.Insert(0, main.Id);
                }
            }
            s.Lines.RemoveAll(l => l.Text.Length == 0);
            if (s.Lines.Count == 0 && dur <= 0) continue; // nothing to say and no length given
            if (main is not null && !castOrder.Contains(main.Id)) castOrder.Insert(0, main.Id);

            // ✨ auto cast: the people and animals the narration of this scene mentions join it (library characters
            // first, role words like "farmer" / "tiger" / "কৃষক" → the library's one or a new character designed for
            // that role) - found with the same word lists as "paste a whole story" (no AI)
            // 🎨 a line with a picture to redraw (the usual way): the whole picture, redrawn as a cartoon drawing, IS
            // this scene - everything in it is there, so nobody and nothing is added from word lists. Only the people
            // who speak stand in it. A following part of the same card without a picture of its own stays in it.
            // 🤖 OPTIONAL (⚙ Settings: a Google AI Studio key + the switch; otherwise this never runs): an AI model
            // looked at the picture and listed every person, animal and thing in it. The studio draws that scene
            // itself: those people (a speaker of the same kind IS that person), where they stand, what they do, the
            // place, the time of day and the things - then animates it with lip-sync like any other scene.
            PictureAi.Reading? aiSeen = null;
            if (s.Lines.FirstOrDefault(l => l.ImageCamera == "ai" && l.Images.Count > 0) is { } aiLine)
            {
                aiSeen = PictureAi.Read(aiLine.Images[0]);
                if (aiSeen is null)
                {
                    foreach (var l in s.Lines.Where(l => l.ImageCamera == "ai")) l.ImageCamera = "redraw";
                    notes.Add($"Scene {s.Index + 1}: the AI could not read your picture" +
                              (PictureAi.Enabled ? $" ({PictureAi.LastError ?? "no answer"})" : " (AI is switched off or no key is saved in ⚙ Settings)") +
                              " – the picture is redrawn and animated without AI instead.");
                }
            }
            // 🤖 … and, when "AI reads my story text" is on: what the AI says this scene's WORDS must show (asked
            // once for the whole story). A picture's reading comes first; a scene with a redrawn picture needs none.
            bool fromWords = false;
            if (aiSeen is null && storyAi is not null && storyAi.TryGetValue(paragraph, out var told2)
                && !s.Lines.Any(l => l.ImageCamera == "redraw" && l.Images.Count > 0))
            {
                aiSeen = told2;
                fromWords = true;
            }
            {
                if (aiSeen is not null)
                {
                    // 🤖 what the AI saw in an attached PICTURE is who is in it - nobody else is added. What it read from
                    // the WORDS only adds to the studio's own reading: its one-sentence summary of a whole scene never
                    // takes away somebody the words name. (Before, it did: in "…ভূতের কাঁধে চেপে…" the AI answered with the
                    // sorcerer alone, and the ghost every line speaks of was not in the video.)
                    if (!fromWords) autoCast = false;
                    var taken = new HashSet<string>();
                    var labels = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
                    var drawn = new List<string>();
                    int Side(string pos) => pos == "left" ? 0 : pos == "right" ? 2 : 1;
                    foreach (var p in aiSeen.People.OrderBy(p => Side(p.Pos)))
                    {
                        // somebody who speaks in this scene and is this kind of person is the one in the picture
                        // (from the story's words: the one called by that name first)
                        var who = castOrder.Select(id => chars[id]).FirstOrDefault(c => !taken.Contains(c.Id) && StoryToScenes.SameName(c.Name, p.Label))
                                  ?? (fromWords && store.Find(p.Label) is { } lib0 && !taken.Contains(lib0.Id) && Resolve(p.Label, false) is { } known ? known : null)
                                  ?? castOrder.Select(id => chars[id]).FirstOrDefault(c => c.Base == p.Base && !taken.Contains(c.Id));
                        if (who is null)
                        {
                            if (castOrder.Count >= MaxCast) break;
                            labels[p.Label] = labels.TryGetValue(p.Label, out var seenTimes) ? seenTimes + 1 : 1;
                            var name = labels[p.Label] == 1 ? p.Label : $"{p.Label} {labels[p.Label]}";
                            who = Resolve(name, true, p.Base, isNew: true);
                            if (who is null) continue;
                            // (drawn the way the AI describes them: clothes colour, beard, bald, what they hold)
                            if (p.Look.Length > 0 && !who.Builtin) StoryToScenes.ApplyDescription(who, $"{who.Name} {p.Look}.", who.Name);
                        }
                        taken.Add(who.Id);
                        if (!castOrder.Contains(who.Id))
                        {
                            castOrder.Add(who.Id);
                            s.AutoCast.Add(who.Name);
                        }
                        if (p.Action != "idle" && !castActions.ContainsKey(who.Id)) castActions[who.Id] = p.Action;
                        drawn.Add($"{who.Name} ({p.Base}, {p.Pos}{(p.Action != "idle" ? ", " + p.Action : "")})");
                    }
                    notes.Add($"🤖 Scene {s.Index + 1} – the AI read your {(fromWords ? "words" : "picture")}: {aiSeen.Summary}" +
                              (drawn.Count > 0 ? $" Drawn by the studio: {string.Join("; ", drawn)}." : ""));
                }
            }
            string? sceneReadTime = null, sceneToon = null;
            bool redraw =s.Lines.Any(l => l.ImageCamera == "redraw" && l.Images.Count > 0);
            bool carried = !redraw && prevToon is not null && tags.Any(t => t.Key == "part") && !s.Lines.Any(l => l.Images.Count > 0);
            if (redraw || carried) autoCast = false;
            if (autoCast && castOrder.Count < MaxCast)
            {
                var src = string.Join(" ", s.Lines.Where(l => Told(l)).Select(l => l.Text)).Trim();
                // (then the people the spoken lines name - "Mother, the monster is coming!" brings both: every word of
                // the scene's text boxes is read, as asked; take one out again by switching Auto off on the card)
                var said = string.Join("\n", s.Lines.Where(l => !Told(l)).Select(l => l.Text));
                // - but only when nothing is told: someone a line only talks about ("a sage gave it to me", "my son")
                // is not standing in the scene
                // - the ones a line speaks to or says are here / coming still join ("Mother, the monster is coming!")
                // (a family word used to speak to somebody who is already there - a child calling the old beggar
                // "দাদু", a sage saying "बेटा" - does not bring the library's grandfather / boy as well)
                bool KinIsHere(string? role)
                {
                    string[]? bodies = role switch
                    {
                        "grandfather" => new[] { "oldman" },
                        "grandmother" => new[] { "oldwoman" },
                        "mother" or "aunt" or "sister" or "wife" => new[] { "woman", "fatwoman", "oldwoman" },
                        "father" or "uncle" or "brother" or "husband" or "friend" => new[] { "man", "fatman", "tallman", "oldman" },
                        "boy" or "child" => new[] { "boy", "teenboy", "man" },
                        "girl" => new[] { "girl", "teengirl", "woman" },
                        _ => null,
                    };
                    // 👑 among animals "মহারাজ" / "your majesty" is said to the one who is there (the bird flatters the
                    // cat): no king walks into a scene of animals because of it
                    if (role is "king" or "queen" && castOrder.Count >= 1 && castOrder.All(id => Catalog.IsAnimal(chars[id].Base))) return true;
                    return bodies is not null && castOrder.Count >= 2 && castOrder.Any(id => bodies.Contains(chars[id].Base));
                }
                var pictured = showText.Length > 0 ? StoryToScenes.PeopleIn(Story(), showText) : new List<StoryToScenes.StoryPerson>();
                // 🖼 the picture box decides who is in the picture: when it names somebody (or says "no people"), only
                // those are drawn - nobody is added because a spoken line happens to mention them. (Whoever speaks is
                // in the scene anyway.) A box that only describes the place leaves the people to the lines, as before.
                bool boxPeople = pictured.Count > 0 || prompt.NoPeople;
                // (🗣 what the narrator tells as "I" is done by the one who tells the story - "আমি বড় মেয়ে": the girl)
                var mentioned = boxPeople ? pictured : pictured.Concat(src.Length > 0 ? StoryToScenes.PeopleIn(Story(), src, told: true)
                        .Concat(StoryToScenes.PeopleSpokenTo(Story(), said).Where(p => !KinIsHere(p.Role))).ToList()
                    : StoryToScenes.PeopleIn(Story(), said).Select(x => x with { Action = "idle" }).ToList()).ToList();
                var severalOf = new List<(CharacterProfile Who, int More)>();
                foreach (var person in mentioned)
                {
                    if (castOrder.Count >= MaxCast) break;
                    // the scene already has its king / sage … under another name ("Sultan:" speaks, somebody says
                    // "महाराज"): the word means him, not a second one from the library
                    if (person.Role is { } prole && castOrder.Any(id => chars[id].Name != person.Name
                                                                        && StoryToScenes.RoleKeyFor(chars[id].Name) == prole)) continue;
                    var c = Resolve(person.Name, true, person.Base, person.IsNew);
                    if (c is null) continue;
                    // what the story says they do ("sat on the throne", "বসে ছিল") - also for the ones who are in the
                    // scene already because they speak; a movement you chose yourself stays
                    if (person.Action != "idle" && !castActions.ContainsKey(c.Id) && ActionId(person.Action) is { } da) { castActions[c.Id] = da; wordActed.Add(c.Id); }
                    if (castOrder.Contains(c.Id)) continue;
                    castOrder.Add(c.Id);
                    s.AutoCast.Add(c.Name);
                    // ✨ "several ghosts", "কয়েকটি ভূত", "ভূতেরা": more than one of them stand there (two for a plain
                    // plural, three for "several / many"), doing the same
                    // (they come in after everybody who is named: "Tuni and three chicks" used to fill the picture with
                    // the first kind found - and its two more - before the one the words name was reached, 2026-11-30)
                    int more = StoryToScenes.HowMany(Story(), showText + "\n" + (src.Length > 0 ? src : said), person.Name) - 1;
                    if (more > 0 && !System.Text.RegularExpressions.Regex.IsMatch(c.Name, @"\s\d+$")) severalOf.Add((c, more));
                }
                foreach (var (c, count) in severalOf)
                {
                    int more = count;
                    // (several of somebody who has a name: the others are the story's young ones - "three small
                    // tailor birds" beside Tuni are her chicks, not three Tunis)
                    if (StoryToScenes.OthersOfNamed(Story(), c.Name) is { } young)
                    {
                        foreach (var yn in young.Take(more))
                        {
                            if (castOrder.Count >= MaxCast) break;
                            if (Resolve(yn, true, c.Base, isNew: true) is not { } y || castOrder.Contains(y.Id)) continue;
                            castOrder.Add(y.Id);
                            s.AutoCast.Add(y.Name);
                        }
                        continue;
                    }
                    for (int k = 2; more > 0 && castOrder.Count < MaxCast; k++, more--)
                    {
                        var extra = Resolve($"{c.Name} {k}", true, c.Base, isNew: true);
                        if (extra is null || castOrder.Contains(extra.Id)) continue;
                        castOrder.Add(extra.Id);
                        s.AutoCast.Add(extra.Name);
                        if (castActions.TryGetValue(c.Id, out var same)) castActions[extra.Id] = same;
                    }
                }
                // 🏷 a character whose own word (typed for it in the Asset library, any language) stands in the picture
                // box or in the words of the scene comes into the scene too
                foreach (var (cid, word) in UserTagged("char:", boxPeople ? showText : showText + "\n" + src + "\n" + said))
                {
                    if (castOrder.Count >= MaxCast) break;
                    var tagged = store.All().FirstOrDefault(x => x.Id.Equals(cid, StringComparison.OrdinalIgnoreCase));
                    if (tagged is null || Resolve(tagged.Name, true) is not { } tc || castOrder.Contains(tc.Id)) continue;
                    castOrder.Add(tc.Id);
                    s.AutoCast.Add(tc.Name);
                    notes.Add($"🏷 Scene {s.Index + 1}: {tc.Name} is in the scene – the words say “{word}” (a word you gave this character).");
                }
            }

            // voice override for the main character / narrator lines ([voice=…] tag or the form)
            var voiceTag = Tag("voice")?.ToLowerInvariant();
            var voiceOverride = voiceTag is not null && Catalog.VoiceIds.Contains(voiceTag) ? voiceTag
                : Catalog.VoiceIds.Contains(req.Voice) ? req.Voice : null;
            if (voiceOverride is not null)
                foreach (var l in s.Lines.Where(l => !ownVoice.Contains(l) && (main is null ? l.SpeakerId is null : l.SpeakerId == main.Id)))
                    l.Voice = voiceOverride;

            // emotions in a line ("हा हा", "रो", "ভয়") make the speaker act it, if no action was given - and the gestures
            // that go with what is said: "ওই দেখো" points, "হ্যাঁ" nods, "না না" shakes the head, "ভাবছি" thinks, a bow
            // (2026-11-21: before, only the feelings were played and a talking person stood still through every line)
            foreach (var l in s.Lines.Where(l => !Told(l) && l.Action.Length == 0))
                if (KeywordDetector.Action(l.Text) is ("laugh" or "cry" or "angry" or "scared" or "celebrate" or "namaste" or "wave"
                                                       or "point" or "nod" or "no" or "think" or "bow" or "clap") and var emo
                    // "we have no more sorrow", "ভয় নেই", "डरो मत": the feeling is denied, nobody cries
                    && !(emo is "cry" or "angry" or "scared" && NegationRx.IsMatch(l.Text)))
                    l.Action = emo;
            // 🎭 a line without its own tone sounds like what the speaker does (crying → sad, angry → angry)
            foreach (var l in s.Lines.Where(l => l.Tone.Length == 0))
                l.Tone = Prosody.ToneFromAction(l.Action) ?? "";

            // ---- background + time
            var bgTag = Tag("bg");
            if (bgTag is not null && (bgTag.Length == 0 || bgTag.Equals("auto", StringComparison.OrdinalIgnoreCase))) bgTag = null;   // ✨ auto place
            // 🖼 a line's own picture that names a place: that place, whatever the scene card says
            if (showFirst && StoryToScenes.PlaceFromWords(showText) is { } linePlace && linePlace != "night"
                && Catalog.Has(Catalog.Backgrounds, linePlace)) bgTag = null;
            s.AutoBg = bgTag is null && !Catalog.Has(Catalog.Backgrounds, req.Background);
            // ✨ the place the scene names first ("from the forest to the village" → forest); one tree is not a forest
            // (what the narrator tells comes first - "we have no food at home", said on the road, is not the place)
            var toldWords = string.Join(" ", s.Lines.Where(l => Told(l)).Select(l => l.Text)).Trim();
            // (🏷 a built-in place whose own word - typed for it in the Asset library - is written counts like its name)
            var placeWord = (showText.Length > 0 ? TaggedPlace(showText) ?? StoryToScenes.PlaceFromWords(showText) : null)       // 🖼 the described picture first
                            // (a word the user gave a place comes before the studio's own reading of the lines)
                            ?? TaggedPlace(toldWords.Length > 0 ? toldWords : allText)
                            ?? (toldWords.Length > 0 ? StoryToScenes.PlaceFromWords(toldWords) : null) ?? StoryToScenes.PlaceFromWords(allText);
            if (toldWords.Length > 0 && placeWord == "night") placeWord = StoryToScenes.PlaceFromWords(toldWords);
            var timeText = toldWords.Length > 0 ? toldWords : allText;
            // (the time of day too: what the picture box says comes before what the lines say)
            var shownTime = showText.Length > 0 ? KeywordDetector.Time(showText) ?? StoryToScenes.TimeFromWords(showText, placeWord ?? "") : null;
            // (a time the picture box only hints at - "an abandoned ghat" feels like evening - gives way to a time the
            // line itself says in so many words: "রাত্রিবেলা", "at midnight")
            if (showText.Length > 0 && KeywordDetector.Time(showText) is null && KeywordDetector.Time(toldWords.Length > 0 ? toldWords : allText) is { } saidTime)
                shownTime = saidTime;
            var textBg = placeWord is not null && placeWord != "night" && Catalog.Has(Catalog.Backgrounds, placeWord) ? placeWord : null;
            // your imported places come first: [bg=My farm], or the place's name in the scene's words
            var imported = bgTag is not null ? Imported(req, bgTag, "environment")
                : Catalog.Has(Catalog.Backgrounds, req.Background) ? null : ImportedInText(req, allText);
            // 🏞 a LIVE place of the gallery (Asset library → Places: a painted place + time of day + objects, kept under
            // a name and the words that call for it): [bg=Tea stall under thatch], or - while the place is left to the
            // studio - one of its words in what the scene shows / tells ("চায়ের দোকান", "tea stall"). The scene is then
            // set there: the same place, its time of day unless the scene says another, and its objects. It is painted
            // by the renderer as always (nothing is a fixed picture), so it is the same place every time it comes back.
            var live = imported is not null ? null
                : bgTag is not null ? (BgId(bgTag) is null ? LivePlaceFor(bgTag, null) : null)
                : s.AutoBg ? LivePlaceFor(null, showText.Length > 0 ? showText + " " + toldWords : toldWords.Length > 0 ? toldWords : allText) : null;
            if (live is not null)
                notes.Add($"🏞 Scene {s.Index + 1}: set at your saved place “{live.Name}” ({live.Background}, {live.Time}" +
                          (live.Props.Count > 0 ? ", with " + string.Join(", ", live.Props) : "") + ").");
            if (imported is null && live is null && bgTag is not null && BgId(bgTag) is null && Imported(req, bgTag, null) is null)
                notes.Add($"Scene {s.Index + 1}: there is no place called “{bgTag}” (built-in or imported) – another place is used.");
            s.Background = imported is not null ? "image"
                : (bgTag is not null ? BgId(bgTag) : null)
                ?? live?.Background
                ?? (Catalog.Has(Catalog.Backgrounds, req.Background) ? req.Background : null)
                ?? textBg ?? prevBg ?? explBg ?? "village";
            // the stories are set around 1960: a place the computer chose itself is never the modern city (tall
            // buildings, cars) - it is the old town street; a city you chose yourself ([bg=city]) stays
            if (s.AutoBg && imported is null && s.Background == "city") s.Background = "oldtown";
            if (imported is not null)
            {
                s.BackgroundImage = imported.Path;
                s.BackgroundAsset = imported.Id;
            }
            else if (s.Background == "image" && prevBg == "image" && prevImage is not null && bgTag is null)
            {
                // the next scene stays at the same imported place
                s.BackgroundImage = prevImage;
                s.BackgroundAsset = prevImageAsset;
            }
            // 🎭 "{cam:scene}" on a line with a picture: that picture is the place of this scene - the people stand,
            // move and speak (lip-sync) in front of it, instead of the picture filling the screen by itself
            // (🎨 2026-11-29, the user: "a real man's video must be drawn in animation style only" - the picture is first
            // redrawn as a cartoon drawing (flat colours + ink lines, LinePictures.ToonOf); a photograph or a film frame
            // is never put behind the drawn people as it is)
            if (s.Lines.FirstOrDefault(l => l.ImageCamera == "scene" && l.Images.Count > 0) is { } placeLine
                && (LinePictures.ToonOf(placeLine.Images[0]) ?? LinePictures.PathOf(placeLine.Images[0])) is { } placePic)
            {
                s.Background = "image";
                s.BackgroundImage = placePic;
                s.BackgroundAsset = null;
                s.AutoBg = false;
                foreach (var l in s.Lines.Where(l => l.ImageCamera == "scene")) l.Images = new();
                notes.Add($"Scene {s.Index + 1}: your attached picture is the place – the people act in front of it.");
            }
            if (redraw || carried)
            {
                var first = s.Lines.FirstOrDefault(l => l.ImageCamera == "redraw" && l.Images.Count > 0);
                var firstId = first?.Images[0];
                var toon = firstId is not null ? LinePictures.ToonOf(firstId) : prevToon;
                if (toon is not null)
                {
                    // people who speak: the drawing is their place (their lips must be seen - the drawing does not
                    // cover the screen during their lines); the narrator's lines show the drawing by itself
                    if (s.Lines.Any(l => l.SpeakerId is not null))
                    {
                        s.Background = "image";
                        s.BackgroundImage = toon;
                        s.BackgroundAsset = null;
                        s.AutoBg = false;
                    }
                    foreach (var l in s.Lines.Where(l => l.SpeakerId is not null && l.ImageCamera == "redraw")) l.Images = new();
                    if (firstId is not null)
                    {
                        var seenIn = LinePictures.ReadingOf(firstId);
                        if (seenIn is not null) sceneReadTime = seenIn.Time;
                        notes.Add($"🎨 Scene {s.Index + 1}: your picture is redrawn as a cartoon drawing – the whole picture, nothing left out – and animated" +
                                  (seenIn is not null ? $" (in it: {seenIn.Summary})" : "") +
                                  (s.BackgroundImage == toon ? "; the people who speak stand in it." : "."));
                    }
                    else notes.Add($"Scene {s.Index + 1}: stays in the picture of the part before it.");
                    sceneToon = toon;
                }
            }
            // 📐 a picture attached as a reference (the usual way): it is NOT put into the video. The scene is drawn
            // by the studio from the words; from the picture it takes the time of day (dark / warm low light / bright),
            // its light and colours, and mist when the picture is misty (Renderer2D: refImage).
            if (s.BackgroundImage is null && s.Lines.FirstOrDefault(l => l.ImageCamera is "reference" or "ai" && l.Images.Count > 0) is { } refLine
                && LinePictures.PathOf(refLine.Images[0]) is { } refPic)
            {
                s.ReferenceImage = refPic;
                if (aiSeen is null)
                    notes.Add($"Scene {s.Index + 1}: your attached picture is the reference – the scene is drawn by the studio in the picture's time of day, light and colours (the picture itself is not shown).");
            }
            foreach (var l in s.Lines.Where(l => l.ImageCamera is "reference" or "ai")) l.Images = new();
            // 🎞 "[ref=…]" on the scene: a reference picture for the whole scene (a frame of a reference video) - the
            // same as a 📐 reference attached to a line, for a scene that has no line to attach it to
            if (s.ReferenceImage is null && s.BackgroundImage is null && Tag("ref")?.Trim().ToLowerInvariant() is { Length: > 0 } refId
                && LinePictures.PathOf(refId) is { } scenePic)
            {
                s.ReferenceImage = scenePic;
                notes.Add($"Scene {s.Index + 1}: the reference frame sets the time of day, light and colours – the scene is drawn by the studio (the frame itself is not shown).");
            }
            var timeTag = Tag("time")?.ToLowerInvariant();
            s.AutoTime =timeTag is not ("day" or "evening" or "night" or "spooky");
            if (showFirst && shownTime is not null) timeTag = null;        // 🖼 … and its time of day likewise
            s.Time = timeTag is "day" or "evening" or "night" or "spooky" ? timeTag
                : shownTime ?? KeywordDetector.Time(timeText) ?? StoryToScenes.TimeFromWords(timeText, s.Background)
                  ?? StoryToScenes.TimeSaidNow(allText)            // "সন্ধ্যা হয়ে এল", somebody says in the scene
                  ?? (s.Background == prevBg ? prevTime : null) ?? explTime ?? "day";
            if (s.Background == "night") s.Time = "night";
            if (s.Background is "haunted" or "abandoned" && s.Time == "day") s.Time = "spooky";
            // 🎨 the people standing in a redrawn picture are lit like the picture (night / evening / day)
            if (s.AutoTime && (sceneReadTime ?? (carried ? prevTime : null)) is { } picTime) s.Time = picTime;
            // 🏞 a saved live place brings its time of day - unless the scene says its own (a tag, the picture box, a word)
            if (live is not null && s.AutoTime && shownTime is null && KeywordDetector.Time(timeText) is null
                && StoryToScenes.TimeSaidNow(allText) is null)
                s.Time = live.Time;

            // ---- objects
            // 🏞 … and its objects (before the scene's own, which may still add to them)
            if (live is not null)
                foreach (var name in live.Props.Where(n => Catalog.Has(Catalog.Props, n) && s.Props.All(x => x.Name != n)))
                {
                    s.Props.Add(new PropRef { Name = name });
                    s.AutoProps.Add(name);
                }
            foreach (var (key, value) in tags.Where(t => t.Key == "props"))
            {
                foreach (var part in value.Split(',', '،', ';'))
                {
                    if (Token(part, "auto") || Token(part, "none")) continue;
                    var p = ParseImportedProp(part, req) ?? ParseProp(part);
                    if (p is not null)
                    {
                        s.Props.Add(p);
                        continue;
                    }
                    // an animal written as an object ("cow") joins the cast
                    var c = Resolve(part.Split(':')[0].Split('*')[0], false);
                    if (c is not null && Catalog.IsAnimal(c.Base) && !castOrder.Contains(c.Id)) castOrder.Add(c.Id);
                }
            }
            var propParts = tags.Where(t => t.Key == "props").SelectMany(t => t.Value.Split(',', '،', ';')).ToList();
            if ((propParts.Count == 0 || propParts.Any(p => Token(p, "auto"))) && !redraw && !carried)   // (🎨 a redrawn picture has its own things)
            {
                // ✨ auto objects: the things the story tells about in this scene (what people only talk about is not
                // there - unless the scene has no narration at all), without the ones the place or the sky has anyway
                var told = string.Join(" ", s.Lines.Where(l => Told(l)).Select(l => l.Text)).Trim();
                // (🖼 the things the picture box names come first, and up to two more of them than usual may be shown)
                // (every word of every line is read: what the narrator tells first, then what the people say - "look
                // at the banyan by the canal" shows both, as asked; a thing only wished away is the rare exception)
                var spokenWords = string.Join("\n", s.Lines.Where(l => l.SpeakerId is not null).Select(l => l.Text));
                // 🖼 the picture box decides the objects too: when it names things (or says "nothing else"), only those
                // are drawn - not what the lines talk about; and what it says is NOT there ("no trees") never is
                // (🏷 a built-in object whose own word - typed for it in the Asset library - is written counts like its name)
                var boxThings = StoryToScenes.ObjectsIn(showText)
                    .Concat(UserTagged("prop:", showText).Select(f => f.Id).Where(n => Catalog.Has(Catalog.Props, n))).Distinct().ToList();
                var taggedSaid = UserTagged("prop:", told + "\n" + spokenWords).Select(f => f.Id).Where(n => Catalog.Has(Catalog.Props, n)).ToList();
                var notThere = StoryToScenes.ObjectsIn(prompt.Negative);
                // 🏷 YOUR assets first: an object of yours whose name, 🔖 code or tag stands in the picture box or in the
                // words of the scene (English, Hindi or Bengali) is the one that is drawn - not the studio's own drawing
                // of the same thing (your "Old boat" tagged নৌকা comes wherever the story says নৌকা)
                var boxAssets = ImportedNamedIn(req, showText, "prop");
                var mine = boxAssets.Count > 0 || boxThings.Count > 0 || prompt.NoObjects
                    ? boxAssets
                    : boxAssets.Concat(ImportedNamedIn(req, told + "\n" + spokenWords, "prop")).ToList();
                var replaced = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                foreach (var (asset, word) in mine.GroupBy(f => f.Asset.Id).Select(g => g.First()).Take(MaxAutoProps))
                {
                    if (s.Props.Any(x => x.AssetId == asset.Id) || ImportedNamedIn(req, prompt.Negative, "prop").Any(f => f.Asset.Id == asset.Id)) continue;
                    s.Props.Add(new PropRef { Name = "image", Image = asset.Path, AssetId = asset.Id, Label = asset.Name, Pos = "auto" });
                    s.AutoProps.Add(asset.Name);
                    // (the studio's own drawing of what that word means is not drawn as well)
                    foreach (var t in asset.Tags.Append(asset.Name).Append(word))
                        foreach (var same in StoryToScenes.ObjectsIn(t)) replaced.Add(same);
                    notes.Add($"🏷 Scene {s.Index + 1}: your asset “{asset.Name}” ({asset.Code}) is in the scene – the words say “{word}”.");
                }
                notThere = notThere.Concat(replaced).Distinct().ToList();
                bool boxObjects = boxThings.Count > 0 || boxAssets.Count > 0 || prompt.NoObjects;
                foreach (var p in (boxObjects ? boxThings : boxThings.Concat(StoryToScenes.ObjectsNamed(told, spoken: false))
                             .Concat(StoryToScenes.ObjectsNamed(spokenWords, spoken: true)).Concat(taggedSaid)).Distinct().Where(p => !notThere.Contains(p))
                             .Where(p => !BackgroundHas(s.Background, p) && !SkyHas(s.Time, s.Background, p) && !s.Props.Any(x => x.Name == p))
                             .Take(Math.Max(0, MaxAutoProps + (showText.Length > 0 ? 2 : 0) - s.Props.Count)).ToList())
                {
                    // (a palanquin is what the scene is about: it stands in the middle, behind the people)
                    s.Props.Add(new PropRef { Name = p, Pos = p == "palanquin" ? "center" : "auto" });
                    s.AutoProps.Add(p);
                }
            }

            // 📐 the reference picture is READ before anything is drawn (Renderer2D/picread.py): its time of day, the
            // place it shows (village / field / forest - when you chose none and the words name no special place like
            // a palace or a temple) and the things found in it (water, trees, fires, lamps, the moon, mist), each on
            // the side where the picture has it. What a picture cannot tell - who the people are and what they do -
            // still comes from the words of the line and the 🖼 picture box.
            if ((aiSeen is not null ? new LinePictures.Reading(aiSeen.Time, aiSeen.Place, aiSeen.Props, aiSeen.Summary)
                    : s.ReferenceImage is not null ? LinePictures.ReadingOf(Path.GetFileNameWithoutExtension(s.ReferenceImage)) : null) is { } seen)
            {
                var took = new List<string>();
                if (s.AutoBg && s.Background != "image" && seen.Place is { } sp && Catalog.Has(Catalog.Backgrounds, sp) && s.Background != sp
                    && (aiSeen is not null || s.Background is "village" or "field" or "forest" or "sky" or "road" or "forestvillage" or "night"))
                {
                    s.Background = sp;
                    took.Add("place " + sp);
                }
                if (s.AutoTime && !(showFirst && shownTime is not null && Tag("time") is null && shownTime == seen.Time) && s.Time != seen.Time
                    && s.Background is not ("haunted" or "abandoned" or "night"))
                {
                    s.Time = seen.Time;
                    took.Add("time " + seen.Time);
                }
                bool autoObjects = propParts.Count == 0 || propParts.Any(p => Token(p, "auto"));
                foreach (var (name, pos) in seen.Props.Where(p => Catalog.Has(Catalog.Props, p.Name)).Take(5))
                {
                    if (!autoObjects) break;
                    var had = s.Props.FirstOrDefault(x => x.Name == name);
                    if (had is not null)
                    {
                        // the words named it too: it goes to the side where the picture has it
                        if (pos != "auto" && had.Pos is "auto" or "" or null) had.Pos = pos;
                        continue;
                    }
                    if (BackgroundHas(s.Background, name) || SkyHas(s.Time, s.Background, name)) continue;
                    s.Props.Add(new PropRef { Name = name, Pos = pos });
                    s.AutoProps.Add(name);
                    took.Add(name + (pos != "auto" ? " (" + pos.Replace("center", "middle") + ")" : ""));
                }
                notes.Add($"{(aiSeen is not null ? "🤖" : "📐")} Scene {s.Index + 1} – {(aiSeen is not null ? "from the AI's reading" : "read from your picture")}: {seen.Summary}." +
                          (took.Count > 0 ? $" Taken into the scene: {string.Join(", ", took)}." : " (The scene already had all of that.)"));
            }
            else if (s.ReferenceImage is not null)
                notes.Add($"📐 Scene {s.Index + 1}: your picture could not be read (is Python installed?) – only its light and colours are used.");

            // ---- cast + actions
            if (castOrder.Count > MaxCast)
            {
                notes.Add($"Scene {s.Index + 1}: only {MaxCast} characters fit on the screen – the others are not shown.");
                castOrder = castOrder.Take(MaxCast).ToList();
            }
            // 🎬 a scene whose people are written out by name ("[cast=auto, Raju:sit, Maa, Baba]" - the story reader's
            // scenes are) has each one's movement decided already: a name without one stands. One movement word
            // somewhere in the scene is not everybody's ("Raju sat by his mother" made mother and father "fight":
            // মার = mother's / beat).
            bool castNamed = tags.Any(t => t.Key == "cast" && t.Value.Split(',').Select(v => v.Trim())
                .Any(v => v.Length > 0 && !v.Equals("auto", StringComparison.OrdinalIgnoreCase) && !v.Equals("none", StringComparison.OrdinalIgnoreCase)));
            var sceneAction = (Tag("action") is { } at ? ActionId(at) : null)
                              ?? (Catalog.Has(Catalog.Actions, req.Action) ? req.Action : null)
                              // (a feeling the words deny is none: "ভয় পাই না", "I am not afraid")
                              ?? (castOrder.Count == 1 && !castNamed ? KeywordDetector.SceneAction(StoryToScenes.Literal(allText)) : null)
                              ?? (scenes.Count == 0 && castOrder.Count == 1 ? explAction : null);
            // (what the story tells, not a word somebody says: "come with me" does not make everybody walk)
            var toldText = string.Join(" ", s.Lines.Where(l => Told(l)).Select(l => l.Text)).Trim();
            if (castOrder.Count > 1 && !castNamed && KeywordDetector.SceneAction(StoryToScenes.Literal(toldText.Length > 0 ? toldText : allText)) is ("fight" or "dance" or "run" or "walk") and var group)
                sceneAction ??= group;
            // [character=X] [action=Y] (old style) = only X does Y; otherwise the scene action is for everybody
            bool onlyMain = main is not null && tags.Any(t => t.Key == "character");
            // ✨ in a palace the one the story seats ("the king sat on his throne") sits in the middle, at the throne
            if (s.Background == "palace" && castOrder.Count >= 3 && castOrder.Count(id => castActions.TryGetValue(id, out var ca) && ca == "sit") == 1)
            {
                var seated = castOrder.First(id => castActions.TryGetValue(id, out var ca) && ca == "sit");
                castOrder.Remove(seated);
                castOrder.Insert(castOrder.Count / 2 + castOrder.Count % 2, seated);
            }
            foreach (var id in castOrder)
            {
                var act = castActions.TryGetValue(id, out var a) ? a
                    : onlyMain && id != main!.Id ? "idle"
                    : sceneAction ?? "idle";
                if (Catalog.IsAnimal(chars[id].Base) && act is "wave" or "namaste" or "clap" or "point" or "think" or "bow") act = "idle";
                if (music && act == "idle" && !castActions.ContainsKey(id)) act = Catalog.BirdBases.Any(b => b.Id == chars[id].Base) ? "fly" : "dance";
                s.Cast.Add(new CastMember { Id = id, Action = act });
            }
            // 👣 Who is on screen WHEN: a character comes in when the words reach them - at the word of the line that
            // first names them, or just before their own first line - instead of standing there from the first
            // frame while the narrator is still telling of other things (a ghost named half a minute into the scene
            // stood beside the story's hero from second 0). The ones the picture box names are in the picture from
            // the start; so is somebody chosen by hand whom no line names.
            try
            {
                var boxed = showText.Length > 0 ? StoryToScenes.PeopleIn(Story(), showText).Select(p => p.Name).ToList() : new List<string>();
                static string Plain(string n) => Regex.Replace(n, @"\s+\d+$", "");
                bool Same(string a, string b) => Plain(a).Equals(Plain(b), StringComparison.OrdinalIgnoreCase) || StoryToScenes.SameName(Plain(a), Plain(b));
                foreach (var m in s.Cast)
                {
                    var name = chars[m.Id].Name;
                    if (boxed.Any(b => Same(b, name))) continue;
                    int own = s.Lines.FindIndex(l => l.SpeakerId == m.Id);
                    for (int li = 0; li < s.Lines.Count && (own < 0 || li < own) && m.AppearLine < 0; li++)
                    {
                        var text = s.Lines[li].Text;
                        if (!StoryToScenes.PeopleIn(Story(), text).Any(p => Same(p.Name, name))) continue;
                        // the word that names them: the first word after which the word lists know them
                        foreach (Match w in Regex.Matches(text, @"\S+"))
                            if (StoryToScenes.PeopleIn(Story(), text[..(w.Index + w.Length)]).Any(p => Same(p.Name, name)))
                            {
                                m.AppearLine = li;
                                m.AppearFrom = w.Index / (double)Math.Max(1, text.Length);
                                break;
                            }
                    }
                    if (m.AppearLine < 0 && own >= 0) { m.AppearLine = own; m.AppearFrom = 0; }
                }
                // (at least one of them opens the scene: the first to be named / to speak is there from the start
                // when that is within the first lines - an empty stage is for scenes that begin with the place)
            }
            catch (Exception) { /* everybody is there from the start, as before */ }
            // 🚪 where each one comes from: the side of the picture - or the door of the house (Services/Entrances.cs)
            try
            {
                var words = string.Join(" ", s.Lines.Select(l => l.Text));
                foreach (var m in s.Cast) m.Via ??= Entrances.Via(chars[m.Id].Name, chars[m.Id].Base, words);
            }
            catch (Exception) { /* from the side, as everybody */ }
            // 👥 a gathering: the people stand round in a ring and talk among themselves ("[group]" on the scene card;
            // ✨ by itself when the words say people gathered / whispered and three or more people are there)
            var groupTag = Tag("group")?.Trim().ToLowerInvariant();
            int folk = s.Cast.Count(c => !Catalog.IsAnimal(chars[c.Id].Base));
            bool still = s.Cast.All(c => c.Action is "idle" or "" or "talk" or "think" or "laugh" or "angry" or "namaste" or "cry" or "scared");
            if (groupTag is not null)
                s.Formation = groupTag is "off" or "no" or "none" or "false" or "0" or "line" ? "" : "circle";
            else if (folk >= 3 && still && StoryToScenes.SpeaksOfGathering(showText + " " + string.Join(" ", s.Lines.Where(l => Told(l)).Select(l => l.Text))))
            {
                s.Formation = "circle";
                s.AutoFormation = true;
            }
            if (s.Formation == "circle" && folk < 2) s.Formation = "";

            // a speaker who is not on screen any more (cast limit) becomes a voice over
            foreach (var l in s.Lines.Where(l => l.SpeakerId is not null && !castOrder.Contains(l.SpeakerId)))
            {
                l.SpeakerId = null;
            }

            // 🎬 storyboard: the names written by hand → the people of this scene
            string? InScene(string name)
            {
                var want = CharacterStore.Normalize(name);
                return s.Cast.Select(c => c.Id).FirstOrDefault(id => CharacterStore.Normalize(chars[id].Name) == want)
                    ?? s.Cast.Select(c => c.Id).FirstOrDefault(id => StoryToScenes.SameName(chars[id].Name, name));
            }
            foreach (var (line, board) in boarded)
            {
                if (board.Target is not null)
                {
                    line.ShotTarget = InScene(board.Target);
                    if (line.ShotTarget is null)
                        notes.Add($"🎬 Scene {s.Index + 1}: the camera of a line was set on “{board.Target}”, who is not in this scene – it shows the speaker instead.");
                }
                foreach (var (name, action) in board.Acts)
                {
                    if (InScene(name) is not { } id || ActionId(action) is not { } act)
                    {
                        notes.Add($"🎬 Scene {s.Index + 1}: “{name} = {action}” on a line was not understood (who is not in the scene, or the movement is unknown) – left out.");
                        continue;
                    }
                    if (id != line.SpeakerId && !line.Acts.Any(a => a.Id == id)) line.Acts.Add(new LineAct { Id = id, Action = act });
                }
            }
            // 🗣 word by word: what the narrator tells somebody does is done WHILE that line is told ("মাঠ থেকে হেঁটে
            // হেঁটে বাড়ি ফিরছেন" - the mother walks during this line, not through the whole scene and not never).
            // Only with ✨ Auto on; a movement chosen by hand - for the scene ([cast=Maa:sit]) or on the line
            // ("{do:Maa=bow}") - stays as chosen.
            if (autoCast && s.Lines.Count > 0 && s.Cast.Count > 0)
            {
                try
                {
                    static string NoNumber(string n) => Regex.Replace(n, @"\s+\d+$", "");
                    // ⏱ step by step (2026-11-29): every movement a line tells of, in order, each with the place in the
                    // line where its sentence / part of the sentence begins ("Ramu opened the door, looked around and
                    // ran away." = three movements of Ramu on one line)
                    var told = StoryToScenes.LineActionSteps(Story(), s.Lines.Select(l => (l.Text, Told(l))).ToList());
                    CastMember? Member(string name) => s.Cast.FirstOrDefault(c => NoNumber(chars[c.Id].Name).Equals(NoNumber(name), StringComparison.OrdinalIgnoreCase)
                                                                                 || StoryToScenes.SameName(NoNumber(chars[c.Id].Name), NoNumber(name)));
                    var did = new List<string>();
                    // Somebody of whom the words tell several movements of the whole body one after the other ("sat
                    // down … then walked home", "opened the door … ran away") does them one by one, as they are told -
                    // not the first of them all through the scene. Only where that first one was read from the words:
                    // a movement chosen by hand stays the scene's.
                    var bodies = new Dictionary<string, HashSet<string>>(StringComparer.OrdinalIgnoreCase);
                    for (int li = 0; li < s.Lines.Count && li < told.Count; li++)
                        foreach (var (name, action, _) in told[li])
                            if (Member(name) is { } bm && ActionId(action) is { } ba && BodyMovement(ba))
                                (bodies.TryGetValue(bm.Id, out var set) ? set : bodies[bm.Id] = new()).Add(ba);
                    foreach (var m in s.Cast.Where(c => c.Action is not ("idle" or "") && wordActed.Contains(c.Id) && !handActed.Contains(c.Id)
                                                        && bodies.TryGetValue(c.Id, out var set) && set.Count >= 2))
                    {
                        did.Add($"{chars[m.Id].Name} does not {m.Action} all through the scene – the words tell of {string.Join(", then ", bodies[m.Id])}");
                        m.Action = "idle";
                    }
                    var stepped = new HashSet<LineAct>();
                    for (int li = 0; li < s.Lines.Count && li < told.Count; li++)
                        foreach (var (name, action, toldAt) in told[li])
                        {
                            var m = Member(name);
                            if (m is null || ActionId(action) is not { } act || act == m.Action || m.Action is not ("idle" or "")) continue;
                            // (a movement set by hand on this line stays the only one; a second movement of the same
                            // one is added only when it is another movement, told at another place of the line)
                            if (s.Lines[li].Acts.Any(a => a.Id == m.Id && !stepped.Contains(a))) continue;
                            var before = s.Lines[li].Acts.LastOrDefault(a => a.Id == m.Id);
                            if (before is not null && (toldAt < 0 || toldAt <= before.At || before.Action == act)) continue;
                            if (Catalog.IsAnimal(chars[m.Id].Base) && act is "wave" or "namaste" or "clap" or "point" or "think" or "bow") continue;
                            // ⏱ the sentence of the line that tells of it: the movement starts when that sentence is spoken
                            int tellsAt = toldAt;
                            if (tellsAt < 0)
                            {
                                try { tellsAt = StoryToScenes.ActionSentenceAt(s.Lines[li].Text, a => a == action || ActionId(a) == act); }
                                catch (Exception) { tellsAt = -1; }
                            }
                            var step = new LineAct { Id = m.Id, Action = act, At = tellsAt };
                            s.Lines[li].Acts.Add(step);
                            stepped.Add(step);
                            did.Add($"line {li + 1}: {chars[m.Id].Name} {act}");
                        }
                    if (did.Count > 0)
                        notes.Add($"🗣 Scene {s.Index + 1} – done while the words are told: {string.Join("; ", did)}. (Switch ✨ Auto off on the scene card, or choose the movement yourself, to change it.)");
                }
                catch (Exception) { /* the scene plays as before */ }
            }
            // 🖼 the picture box as a direction, part by part: where each one it names stands, what they do, where the
            // objects are, and how the camera looks - for everything the user has not already set by hand
            if (prompt.Clauses.Count > 0)
            {
                var did = new List<string>();
                static string Bare(string n) => Regex.Replace(n, @"\s+\d+$", "");
                foreach (var clause in prompt.Clauses)
                {
                    List<string> named;
                    try { named = StoryToScenes.PeopleIn(Story(), clause).Select(x => x.Name).ToList(); }
                    catch (Exception) { named = new(); }
                    var here = s.Cast.Where(c => named.Any(nm => Bare(nm).Equals(Bare(chars[c.Id].Name), StringComparison.OrdinalIgnoreCase)
                                                               || StoryToScenes.SameName(Bare(nm), Bare(chars[c.Id].Name)))
                                                 || Regex.IsMatch(clause, $@"(?<![\p{{L}}\p{{M}}]){Regex.Escape(chars[c.Id].Name)}(?![\p{{L}}\p{{M}}])", RegexOptions.IgnoreCase)).ToList();
                    var side = PicturePrompt.SideIn(clause);
                    var things = StoryToScenes.ObjectsIn(clause);
                    // (a part with one person and a side: that is where the person stands; with only things: where they are)
                    if (side is not null && here.Count == 1 && !s.Stand.ContainsKey(here[0].Id))
                    {
                        s.Stand[here[0].Id] = PicturePrompt.StandAt(side);
                        did.Add($"{chars[here[0].Id].Name} {side.Replace("far", "far ")}");
                    }
                    if (here.Count == 0 && PicturePrompt.PlaceIn(clause) is { } where)
                    {
                        // (🏷 … and your own assets that this part names by name, code or tag)
                        var mineHere = ImportedNamedIn(req, clause, "prop").Select(f => f.Asset.Id).ToHashSet();
                        foreach (var pr in s.Props.Where(x => (things.Contains(x.Name) || x.AssetId is not null && mineHere.Contains(x.AssetId)) && x.Pos is "auto" or "" or null))
                        {
                            pr.Pos = where;
                            did.Add($"{pr.Label ?? pr.Name} {where}");
                        }
                    }
                    if (here.Count == 1 && here[0].Action is "idle" or "" && PicturePrompt.ActionIn(clause) is { } doing
                        && !(Catalog.IsAnimal(chars[here[0].Id].Base) && doing is "wave" or "namaste" or "clap" or "point" or "think" or "bow"))
                    {
                        here[0].Action = doing;
                        did.Add($"{chars[here[0].Id].Name} {doing}");
                    }
                    if (PicturePrompt.CameraIn(clause) is { } cam)
                    {
                        // the camera of the box holds for the lines of this part that have no camera of their own
                        foreach (var l in s.Lines.Where(l => l.Shot.Length == 0))
                        {
                            l.Shot = cam;
                            if (cam != "wide" && here.Count == 1) l.ShotTarget = here[0].Id;
                        }
                        did.Add("camera: " + Storyboard.Describe(cam) + (cam != "wide" && here.Count == 1 ? " on " + chars[here[0].Id].Name : ""));
                    }
                }
                var who = s.Cast.Count > 0 ? string.Join(", ", s.Cast.Select(c => chars[c.Id].Name + (c.Action is "idle" or "" ? "" : " (" + c.Action + ")"))) : "nobody";
                notes.Add($"🖼 Scene {s.Index + 1} – drawn as your picture box says: place {s.Background}, {s.Time}; in it: {who}" +
                          (s.Props.Count > 0 ? "; objects: " + string.Join(", ", s.Props.Select(x => x.Name + (x.Pos is "auto" or "" or null ? "" : " (" + x.Pos + ")"))) : "") +
                          (did.Count > 0 ? ". Taken from its words: " + string.Join("; ", did) : "") +
                          (prompt.Negative.Length > 0 ? $". Left out as you wrote: “{prompt.Negative}”" : "") + ".");
            }
            foreach (var (name, spot) in tags.Where(t => t.Key == "stand").SelectMany(t => Storyboard.ParseStand(t.Value)))
            {
                if (InScene(name) is { } id) s.Stand[id] = spot;
                else notes.Add($"🎬 Scene {s.Index + 1}: a place to stand was set for “{name}”, who is not in this scene.");
            }

            // 🪑 What a person was doing when the scene before ended is still so when the next one begins in the same
            // place (2026-11-29): somebody who sat, read or slept there and of whom this scene tells no movement stays
            // sitting / reading / asleep - they do not stand up between two scenes. Only with ✨ Auto on and where
            // nothing was chosen by hand (a movement in [cast=…] / [action=…], a picture of the scene or of a line).
            try
            {
                if (autoCast && scenes.Count > 0 && scenes[^1] is { } before && before.Background == s.Background && s.Background != "image"
                    && s.BackgroundAsset is null && before.BackgroundAsset is null && showText.Length == 0 && Tag("action") is null
                    && !s.Lines.Any(l => l.Images.Count > 0) && !before.Lines.Any(l => l.Images.Count > 0))
                {
                    var kept = new List<string>();
                    foreach (var m in s.Cast)
                    {
                        if (m.Action is not ("idle" or "") || handActed.Contains(m.Id)) continue;
                        if (s.Lines.Any(l => l.Acts.Any(a => a.Id == m.Id) || l.SpeakerId == m.Id && BodyMovement(l.Action))) continue;
                        if (before.Cast.FirstOrDefault(c => c.Id == m.Id) is not { } was) continue;
                        // (the last movement of the whole body they made there: a laugh or a nod does not get them up)
                        var last = was.Action;
                        foreach (var l in before.Lines)
                        {
                            if (l.SpeakerId == m.Id && BodyMovement(l.Action)) last = l.Action;
                            foreach (var a in l.Acts.Where(a => a.Id == m.Id && BodyMovement(a.Action)).OrderBy(a => a.At)) last = a.Action;
                        }
                        if (last is not ("sit" or "read" or "sleep")) continue;
                        m.Action = last;
                        kept.Add($"{chars[m.Id].Name} ({(last == "sit" ? "sitting" : last == "read" ? "reading" : "asleep")})");
                    }
                    if (kept.Count > 0)
                        notes.Add($"🪑 Scene {s.Index + 1} – as the scene before left them (same place, no new movement told): {string.Join(", ", kept)}. (Choose a movement for them on the scene card to change it.)");
                }
            }
            catch (Exception) { /* everybody stands, as before */ }

            prevBg = s.Background;
            prevTime = s.Time;
            prevToon = sceneToon;
            prevImage = s.BackgroundImage;
            prevImageAsset = s.BackgroundAsset;
            prevMain = main ?? (castOrder.Count > 0 ? chars[castOrder[0]] : prevMain);
            scenes.Add(s);
        }
        return new StoryPlan(scenes, chars, notes.Distinct().ToList());
    }

    private static readonly Regex NegationRx = new(@"(?<![\p{L}\p{M}])(no|not|never|don't|dont|without|नहीं|मत|ना|না|নেই|নয়|নয়)(?![\p{L}\p{M}])",
        RegexOptions.IgnoreCase | RegexOptions.Compiled);

    private static Line NewLine(CharacterProfile? who, string narratorVoice) => who is null
        ? new Line { SpeakerId = null, SpeakerName = "Narrator", Voice = narratorVoice }
        : new Line
        {
            SpeakerId = who.Id, SpeakerName = who.Name,
            Voice = Catalog.VoiceIds.Contains(who.Voice) ? who.Voice : Catalog.VoiceForBase(who.Base),
            Pitch = who.Pitch, Rate = who.Rate,
        };

    // a name has no digits – except a number at the end for the second / third of a kind ("Ox 2", "बैल 2")
    private static bool LooksLikeName(string s) =>
        s.Length <= 30 && s.Split(' ', StringSplitOptions.RemoveEmptyEntries).Length <= 3
        && !Regex.Replace(s, @"\s\d$", "").Any(char.IsDigit)
        && !Regex.IsMatch(s, @"https?|www\.", RegexOptions.IgnoreCase);

    // 🎨 Create an asset: what a description says the person wears / how the hair is / the usual face (first that fits)
    private static readonly (string Id, Regex Rx)[] OutfitWords =
    {
        ("rags", new Regex(@"\b(?:rags|ragged|torn\s+cloth\w*|tattered|beggar'?s?\s+cloth\w*)\b|ছেঁড়া|फटे", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("plainsaree", new Regex(@"\b(?:plain|white|widow'?s?|cotton)\s+sa(?:ree|ri)\b|থান", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("saree", new Regex(@"\bsa(?:ree|ri)\b|শাড়ি|साड़ी", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("ghagra", new Regex(@"\b(?:ghagra|lehenga|choli)\b|ঘাগরা|घाघरा|लहंगा", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("salwar", new Regex(@"\b(?:salwar|kameez|churidar)\b|সালোয়ার|सलवार", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("frock", new Regex(@"\bfrock\b|ফ্রক|फ्रॉक", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("uniform", new Regex(@"\b(?:school\s+)?uniform\b", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("royal", new Regex(@"\b(?:royal|king'?s|silk)\s+(?:robe|dress|clothes|attire)\b|রাজপোশাক", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("robe", new Regex(@"\b(?:robe|saffron\s+cloth\w*|ascetic'?s?\s+cloth\w*)\b|গেরুয়া|गेरुआ", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("lungi", new Regex(@"\blungi\b|লুঙ্গি|लुंगी", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("dhoti", new Regex(@"\bdhoti\b|ধুতি|धोती", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("kurta", new Regex(@"\b(?:kurta|panjabi|punjabi)\b|পাঞ্জাবি|কুর্তা|कुर्ता", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("shorts", new Regex(@"\b(?:shorts|half\s*pants?)\b|হাফপ্যান্ট", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("shirt", new Regex(@"\b(?:shirt|trousers|pants)\b|শার্ট|शर्ट", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("loincloth", new Regex(@"\b(?:loin\s*cloth|bare[-\s]chested)\b|নেংটি|लंगोट", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
    };

    private static readonly (string Id, Regex Rx)[] HairWords =
    {
        ("bald", new Regex(@"\bbald\b|টাক|गंजा", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("tiki", new Regex(@"\b(?:tiki|shikha|tuft)\b|টিকি|चोटी\s+वाला", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("braid", new Regex(@"\b(?:braid\w*|plait\w*)\b|বিনুনি|বেণী|चोटी", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("pigtails", new Regex(@"\b(?:pigtails?|two\s+braids)\b", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("bun", new Regex(@"\b(?:bun|hair\s+tied|tied\s+hair|khopa)\b|খোঁপা|जूड़ा", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("curly", new Regex(@"\bcurly\b|কোঁকড়া|घुंघराले", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("long", new Regex(@"\b(?:long|open|loose|flowing|matted)\s+(?:\w+\s+)?hair\b|খোলা\s*চুল|লম্বা\s*চুল|लंबे\s+बाल|खुले\s+बाल", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("short", new Regex(@"\bshort\s+(?:\w+\s+)?hair\b|ছোট\s*চুল|छोटे\s+बाल", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
    };

    private static readonly (string Id, Regex Rx)[] ExtraWords =
    {
        ("gamchha", new Regex(@"\b(?:gamchh?a|towel\s+on|cloth\s+(?:on|over)\s+(?:his|her|the)\s+shoulder)\b|গামছা|गमछा", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("bindi", new Regex(@"\b(?:bindi|sindoor|vermilion)\b|টিপ|সিঁদুর|बिंदी|सिंदूर", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("earrings", new Regex(@"\bear\s*rings?\b|কানের\s*দুল|झुमके", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("necklace", new Regex(@"\b(?:necklaces?|jewell?ery|ornaments?)\b|গয়না|हार|गहने", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("janeu", new Regex(@"\b(?:sacred\s+thread|janeu|poita)\b|পৈতে|जनेऊ", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("crown", new Regex(@"\bcrown\b|মুকুট|मुकुट", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("cap", new Regex(@"\b(?:cap|topi)\b|টুপি|टोपी", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("lantern", new Regex(@"\b(?:lantern|hurricane\s+lamp)\b|লণ্ঠন|হারিকেন|लालटेन", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("torch", new Regex(@"\b(?:torch|flashlight|mashal)\b|মশাল|टॉर्च|मशाल", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("oar", new Regex(@"\b(?:oar|paddle)\b|বৈঠা|चप्पू", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("sword", new Regex(@"\bsword\b|তলোয়ার|तलवार", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("gun", new Regex(@"\b(?:gun|rifle|musket)\b|বন্দুক|बंदूक", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("flute", new Regex(@"\bflute\b|বাঁশি|बांसुरी", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("pot", new Regex(@"\b(?:pot|pitcher|kalash)\s+on\s+(?:his|her|the)\s+head\b|মাথায়\s*কলসি", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("handi", new Regex(@"\b(?:clay\s+pot|handi|pitcher)\s+in\s+(?:his|her|the)\s+hand\b", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("bag", new Regex(@"\b(?:bag|jhola|satchel|bundle)\b|ঝোলা|थैला|झोला", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("flower", new Regex(@"\bflowers?\s+in\s+(?:her|the)\s+hair\b", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("horns", new Regex(@"\bhorns?\b|শিং|सींग", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
    };

    private static readonly (string Id, Regex Rx)[] MoodWords =
    {
        ("angry", new Regex(@"\b(?:angry|furious|fierce|stern|menacing|cruel)\b|রাগী|क्रोधित|गुस्सैल", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("scared", new Regex(@"\b(?:scared|frightened|afraid|worried|anxious|nervous)\b|ভীত|डरा", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("sad", new Regex(@"\b(?:sad|sorrowful|tired|weary|gloomy|grieving)\b|দুঃখী|उदास", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("happy", new Regex(@"\b(?:happy|smiling|cheerful|kind|gentle|friendly|jolly)\b|হাসিখুশি|खुश|मुस्कुरा", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
        ("serious", new Regex(@"\b(?:serious|grave|solemn|wise|calm|dignified)\b|গম্ভীর|गंभीर", RegexOptions.IgnoreCase | RegexOptions.Compiled)),
    };

    /// <summary>
    /// 🎨 Create an asset, without AI: a character put together from a description in words. Who it is comes from the
    /// first person / animal word ("an old fisherman …", "একজন চাষি") - that gives the body and what such a person
    /// wears in a village story around 1960; then the description is read for age, height, skin, hair, the kind and
    /// colour of the clothes, what they wear and carry, and the usual face. Word lists only. Null = the words name
    /// nobody the studio can draw. <paramref name="taken"/>: what was taken over, for the note on the page.
    /// </summary>
    public static CharacterProfile? DesignFromWords(string? text, out string who, out List<string> taken)
    {
        who = "";
        taken = new List<string>();
        if (StoryToScenes.RoleInWords(text) is not { } role) return null;
        who = role.Display;
        var c = Design(role.Display, role.Base, null);
        c.Id = "";
        c.Proportion = "realistic";          // (the 3D types: a normal head, not a big cartoon head)
        if (Catalog.IsAnimal(c.Base)) return c;
        ReadLook(c, text, taken);
        taken = taken.Distinct().ToList();
        return c;
    }

    /// <summary>Is the person the words describe old? A stated age decides ("40–45 years old" is not old, "70 years old"
    /// is); else "an old man / an elderly priest" - but not "an old dhoti" or "old teeth".</summary>
    private static bool SaysOld(string words)
    {
        var age = Regex.Match(words, @"\b(\d{1,3})\s*(?:[-–—]|to)?\s*(\d{1,3})?\s*[-\s]?years?[-\s]old\b", RegexOptions.IgnoreCase);
        if (age.Success && int.TryParse(age.Groups[1].Value, out var years)) return years >= 60;
        return Regex.IsMatch(words, @"\b(?:elderly|aged|grey[-\s]haired|white[-\s]haired)\b|\b(?:very\s+)?old\s+(?:and\s+\w+\s+)?(?:\w+\s+)?(?:man|woman|lady|person|male|female|farmer|fisherman|villager|priest|sage|beggar|king|queen|widow|ghost|spirit|boatman|merchant|servant|\w+man|\w+woman)\b|বুড়ো|বুড়ি|বৃদ্ধ|बूढ़ा|बूढ़ी|वृद्ध",
            RegexOptions.IgnoreCase);
    }

    /// <summary>
    /// 👻 A ghost that is a PERSON ("a male ghost that looks like a real human, tall, extremely thin, long messy black
    /// hair, pale greyish skin, an old torn white dhoti, floating"): a human body of the studio made into a spirit - it
    /// floats (no feet, the cloth fades into a wisp), its skin is drained, its eyes glow - and then read like any
    /// described character. <paramref name="look"/>: 0 = as described, 1 = the same ghost in rags, darker and ashen.
    /// It speaks, moves its lips, blinks, turns its head and uses every movement of the studio's people.
    /// </summary>
    public static CharacterProfile HumanGhostFromWords(string? text, out List<string> taken, int look = 0)
    {
        taken = new List<string>();
        var words = RomanWords.Expand(text ?? "");
        bool female = Regex.IsMatch(words, @"\b(?:female|woman|lady|girl|she|her|bride|widow|petni|shakchunni|chudail|churel)\b|পেত্নী|পেতনি|শাকচুন্নি|चुड़ैल", RegexOptions.IgnoreCase)
                      && !Regex.IsMatch(words, @"\b(?:male|man|he|his)\b", RegexOptions.IgnoreCase);
        bool thin = Regex.IsMatch(words, @"\b(?:tall|thin|lean|bony|gaunt|skinny|lanky|skeletal)\b|লম্বা|রোগা|लंबा|पतला", RegexOptions.IgnoreCase);
        var c = Design(female ? "Wife" : "Villager", female ? "woman" : thin ? "tallman" : "man", null);
        c.Id = "";
        c.Proportion = "realistic";
        c.Extras = new List<string>();
        c.Outfit = female ? "plainsaree" : "dhoti";
        c.Top = female ? "#dcd9cc" : "#8f9187";
        c.Bottom = female ? "#d2cfc0" : "#7c7f76";
        c.Accent = "#8c8c86";
        c.Hair = "long";
        c.HairColor = "#15100d";
        ReadLook(c, text, taken);
        // what makes it a spirit, whatever the words chose for the body and the clothes
        c.Extras.RemoveAll(e => e is "float" or "bindi" or "earrings" or "necklace" or "handbag");
        c.Extras.Insert(0, "float");
        if (!taken.Any(t => t.EndsWith("skin", StringComparison.Ordinal))) c.Skin = look == 1 ? "#7f9390" : "#93a8a0";
        c.Mood = "angry";                    // (a ghost of a horror story never has the kind face "smiling frighteningly" would give)
        taken.RemoveAll(t => t.EndsWith(" face", StringComparison.Ordinal));
        c.Voice = female ? "female" : "male";
        c.Pitch = female ? -10 : -25;
        c.Rate = -10;
        if (look == 1)
        {
            c.Outfit = "rags";
            c.Top = "#aaa596";
            c.Bottom = "#99948a";
            if (!female && !c.Extras.Contains("beard") && !c.Extras.Contains("longbeard")) c.Extras.Add("beard");
        }
        taken.Insert(0, female ? "a woman's spirit" : thin ? "a tall thin man's spirit" : "a man's spirit");
        taken.Add("floats");
        taken = taken.Distinct().ToList();
        return c;
    }

    /// <summary>
    /// Other looks of a character made from words, for the user to choose from: the same person with what the words
    /// did NOT fix changed - other colours of the clothes, another build, other hair. What the words named stays.
    /// </summary>
    public static List<(CharacterProfile Look, string Label)> OtherLooks(CharacterProfile c, IReadOnlyCollection<string> taken, string? text = null)
    {
        var list = new List<(CharacterProfile, string)>();
        if (Catalog.IsAnimal(c.Base) || c.Base == "ghost") return list;
        var words = (text ?? "").ToLowerInvariant().Replace("moustache", "mustache");
        // (named in what was taken over - or simply written in the description, like a moustache the role has anyway)
        bool Said(string part) => taken.Any(t => t.Contains(part, StringComparison.OrdinalIgnoreCase)) || words.Contains(part, StringComparison.Ordinal);
        bool woman = c.Base is "woman" or "girl" or "oldwoman" or "fatwoman" or "teengirl";
        bool spirit = c.Extras.Contains("float");
        // 1. other colours of the clothes (earth colours of a village around 1960), and the other usual hair
        var a = c.Clone();
        var changed = new List<string>();
        if (!Said("clothes") && !spirit)
        {
            (a.Top, a.Bottom, a.Accent) = woman ? ("#2f6f5e", "#2f6f5e", "#d9a441") : ("#d9cfb8", "#7a5c3e", "#8e3b2f");
            changed.Add("other colours");
        }
        if (!Said("hair"))
        {
            a.Hair = woman ? (c.Hair == "bun" ? "braid" : "bun") : c.Hair == "bald" ? "short" : c.Hair == "short" ? "curly" : "short";
            changed.Add(woman ? (a.Hair == "bun" ? "hair in a bun" : "a long braid") : a.Hair + " hair");
        }
        if (!woman && !Said("beard") && !Said("mustache") && !spirit)
        {
            if (a.Extras.Remove("mustache")) changed.Add("no moustache");
            else { a.Extras.Add("mustache"); changed.Add("a moustache"); }
        }
        if (changed.Count > 0) list.Add((a, string.Join(", ", changed)));
        // 2. another build (and a shade darker or lighter skin)
        var b = c.Clone();
        changed = new List<string>();
        if (!Said("old") && !Said("round") && !Said("thin") && !Said("tall"))
        {
            var other = c.Base switch { "man" => "tallman", "tallman" => "man", "fatman" => "man", "woman" => "fatwoman", "fatwoman" => "woman", _ => c.Base };
            if (other != c.Base) { b.Base = other; changed.Add(other is "tallman" ? "tall and thin" : other is "fatwoman" ? "a rounder body" : "the usual build"); }
        }
        if (!Said("skin") && !spirit)
        {
            b.Skin = c.Skin is "#c98a55" or "#8a5637" ? "#dba878" : "#b97a48";
            changed.Add(b.Skin == "#dba878" ? "lighter skin" : "darker skin");
        }
        if (!Said("clothes") && !spirit) { (b.Top, b.Bottom) = woman ? ("#a8432f", "#a8432f") : ("#efe9d8", "#4f6f7a"); changed.Add("other colours"); }
        if (changed.Count > 0) list.Add((b, string.Join(", ", changed)));
        return list;
    }

    /// <summary>Reads a description for how a person looks and changes the character accordingly (what was taken over
    /// goes into <paramref name="taken"/>).</summary>
    private static void ReadLook(CharacterProfile c, string? text, List<string> taken)
    {
        var words = RomanWords.Expand(text ?? "");
        bool woman = c.Base is "woman" or "girl" or "oldwoman" or "fatwoman" or "teengirl";
        // age and build, when the words say another one than the role's usual body
        if (SaysOld(words) && c.Base is "man" or "tallman" or "fatman" or "woman" or "fatwoman")
        {
            c.Base = woman ? "oldwoman" : "oldman";
            c.Voice = Catalog.VoiceForBase(c.Base);
            c.HairColor = "#e6e3dc";
            taken.Add("old");
        }
        else if (Regex.IsMatch(words, @"\b(?:fat|fatt?y|fattie|stout|plump|chubby|obese|overweight|tubby|podgy|rotund|bulky|pot[-\s]?bell\w+|big[-\s]bell\w+|heavy[-\s]?set|round|motu)\b|মোটা|মোটকা|মোটু|ভুঁড়ি|নাদুসনুদুস|হোঁৎকা|मोटा|मोटी|मोटू|तोंद|गोल-मटोल", RegexOptions.IgnoreCase) && c.Base is "man" or "tallman" or "woman")
        {
            c.Base = woman ? "fatwoman" : "fatman";
            taken.Add("round body");
        }
        else if (Regex.IsMatch(words, @"\b(?:thin|lean|skinny|lanky|gaunt)\b|রোগা|दुबला", RegexOptions.IgnoreCase) && c.Base == "man")
        {
            c.Base = "tallman";
            taken.Add("thin");
        }
        if (OutfitWords.FirstOrDefault(o => o.Rx.IsMatch(words)).Id is { } outfit && outfit != c.Outfit)
        {
            c.Outfit = outfit;
            taken.Add(Catalog.Outfits.First(o => o.Id == outfit).Label.ToLowerInvariant());
        }
        if (HairWords.FirstOrDefault(o => o.Rx.IsMatch(words)).Id is { } hair && !(woman && hair == "bald"))
        {
            c.Hair = hair;
            taken.Add(hair + " hair");
        }
        foreach (var (id, rx) in ExtraWords)
            if (rx.IsMatch(words) && !c.Extras.Contains(id) && c.Extras.Count < 8)
            {
                if (id is "crown" or "cap") c.Extras.RemoveAll(x => x is "turban" or "crown" or "cap");
                c.Extras.Add(id);
                taken.Add(Catalog.Extras.First(e => e.Id == id).Label.ToLowerInvariant());
            }
        if (MoodWords.FirstOrDefault(o => o.Rx.IsMatch(words)).Id is { } mood)
        {
            c.Mood = mood;
            taken.Add(mood + " face");
        }
        // height, skin, beard, the colour of the clothes, necklaces, stick, turban, glasses … (the story reader's own rules;
        // they read the sentences that name the person - here the whole description is about them)
        // (every part between commas is read by itself: "white moustache, blue lungi" must not give a white lungi)
        var one = "Zqx " + Regex.Replace(text ?? "", @"[.!?।॥,،\r\n]+", " ; ");
        string topWas = c.Top, bottomWas = c.Bottom;
        taken.AddRange(StoryToScenes.ApplyDescription(c, one, "Zqx"));
        // "a blue lungi" colours what is worn below, "a white kurta" what is worn above - not both
        const string colour = @"(?:red|crimson|maroon|saffron|orange|white|black|blue|green|yellow|brown|grey|gray|pink|purple)";
        bool below = Regex.IsMatch(words, $@"\b{colour}\b[^.;:,]{{0,25}}?\b(?:lungi|dhoti|trousers|pants|shorts|skirt|pajama|pyjama)\b", RegexOptions.IgnoreCase);
        bool above = Regex.IsMatch(words, $@"\b{colour}\b[^.;:,]{{0,25}}?\b(?:kurta|shirt|vest|blouse|panjabi|punjabi|jacket|coat)\b", RegexOptions.IgnoreCase);
        if (below && !above) c.Top = topWas;
        else if (above && !below) c.Bottom = bottomWas;
    }

    /// <summary>A character that is not in the library: guess the body from the name, colours from the name.</summary>
    private static CharacterProfile MakeAdHoc(string name, string? baseHint = null, StoryToScenes.StoryLook? look = null)
    {
        var made = Design(name, baseHint, look);
        // ➕ one of your own types ("Tailorbird - drawn like the sparrow, green and yellow, small"): its size and colours
        if (CustomTypes.Find(look?.Role) is { } own && look?.Role?.StartsWith(CustomTypes.RolePrefix, StringComparison.Ordinal) == true)
        {
            if (own.Top.Length > 0) made.Top = own.Top;
            if (own.Accent.Length > 0) made.Accent = own.Accent;
            made.Size = own.Size;
        }
        // 👻 a ghost the story brings in is a ghost in a person's shape (pale, long loose hair, white clothes, hovering,
        // see-through - as Petni is), never the old sheet / death's-head body
        if (made.Base == "ghost") HumanGhost(made);
        if (look is null) return made;
        // ✨ how the story describes them: size, poor / rich clothes, what they hold or wear
        if (look.Size is > 0 and not 1.0) made.Size = look.Size;
        if (Catalog.IsAnimal(made.Base)) return made;
        if (look.Poor)
        {
            // worn, washed-out clothes and nothing shiny
            made.Top = "#b3a78c";
            made.Accent = "#8c7f66";
            if (made.Outfit is "kurta" or "shirt" or "royal") made.Outfit = made.Base is "boy" or "teenboy" ? "shorts" : "lungi";
            made.Extras.RemoveAll(e => e is "necklace" or "earrings" or "crown" or "handbag");
        }
        else if (look.Rich)
        {
            made.Accent = "#c9a227";
            bool woman = made.Base is "woman" or "girl" or "oldwoman" or "fatwoman" or "teengirl";
            foreach (var e in woman ? new[] { "necklace", "earrings" } : new[] { "shawl" })
                if (!made.Extras.Contains(e)) made.Extras.Add(e);
        }
        foreach (var e in look.Extras.Where(e => Catalog.Has(Catalog.Extras, e)))
        {
            if (made.Extras.Contains(e)) continue;
            // one thing per hand / head
            if (e is "turban" or "crown") made.Extras.RemoveAll(x => x is "cap" or "turban" or "crown");
            if (e is "beard" or "longbeard") made.Extras.RemoveAll(x => x is "beard" or "longbeard");
            made.Extras.Add(e);
        }
        return made;
    }

    /// <summary>Turns a character into a ghost in a person's shape: a tall pale man in white with long loose hair who
    /// hovers ("float": see-through, glowing, glides instead of walking). What the caller sets afterwards stays.</summary>
    public static void HumanGhost(CharacterProfile c)
    {
        c.Base = "tallman";
        // (grey-green skin, a dark worn lungi: pale skin in white clothes with a wide glow read as a figure under a sheet)
        c.Skin = "#8ea69c";
        c.Top = "#55595c";
        c.Bottom = "#55595c";
        c.Accent = "#7a1f1f";
        c.HairColor = "#0d0b0a";
        c.Outfit = "lungi";
        c.Hair = "long";
        c.Extras = (c.Extras ?? new()).Where(e => e is not ("wraith" or "shadow" or "veiled")).Append("float").Distinct().ToList();
        if (c.Size is < 1.0 or 0) c.Size = 1.05;
        if (string.IsNullOrEmpty(c.Voice) || c.Voice == "auto") c.Voice = "male";
    }

    private static CharacterProfile Design(string name, string? baseHint, StoryToScenes.StoryLook? look)
    {
        // the body: what the pasted story said ("Ramu, a farmer" → man), how the story describes them ("an old
        // farmer" → old man, "Sita" → woman), a role word ("Ox" → cow), the name ("Boy")
        var type = KeywordDetector.Character(name);
        var b = baseHint is not null && Catalog.IsBase(baseHint) ? baseHint
            : look?.Base is { } lb && Catalog.IsBase(lb) ? lb
            : StoryToScenes.BaseForRole(name) ?? type switch
            {
                "grandfather" => "oldman", "grandmother" => "oldwoman", null => "man", var t => t,
            };
        int h = 0;
        foreach (var ch in name) h = h * 31 + ch;
        h = Math.Abs(h);
        string[] tops = { "#e67e22", "#2e86de", "#27ae60", "#8e44ad", "#c0392b", "#16a085", "#f1c40f", "#d35400" };
        string[] bottoms = { "#f4f1e8", "#2c3e50", "#7f8c8d", "#f4f1e8" };
        bool female = b is "woman" or "girl" or "oldwoman" or "fatwoman" or "teengirl";
        if (Catalog.IsAnimal(b))
        {
            // an animal: its natural colour (cattle white / grey / brown, so two oxen do not look the same)
            string[] cattle = { "#e9e4d8", "#bdb3a2", "#8f7a63", "#d8cfbf" };
            return new CharacterProfile
            {
                Id = "x" + (h % 1000000).ToString("000000"), Name = name, Base = b, Voice = Catalog.VoiceForBase(b), Pitch = (h % 21) - 10,
                Top = b is "cow" or "buffalo" ? cattle[h % cattle.Length] : "", Accent = "",
            };
        }
        var made = new CharacterProfile
        {
            Id = "x" + (h % 1000000).ToString("000000"), Name = name, Base = b,
            Voice = Catalog.VoiceForBase(b), Pitch = (h % 21) - 10,
            Skin = new[] { "#e8b78c", "#dba878", "#c98a55", "#f0c8a0" }[h % 4], Top = tops[h % tops.Length], Bottom = bottoms[(h / 7) % bottoms.Length],
            Accent = tops[(h / 3) % tops.Length], HairColor = b.StartsWith("old") ? "#e6e3dc" : "#15100d",
            // village / small-town India around 1960: girls in a ghagra-choli or a frock, boys in a kurta or shirt and
            // shorts, old women in a plain cotton saree
            Outfit = female ? (b == "girl" ? (h % 2 == 0 ? "ghagra" : "frock") : b == "teengirl" ? (h % 2 == 0 ? "ghagra" : "salwar")
                                : b == "oldwoman" ? "plainsaree" : "saree")
                            : (b is "boy" or "teenboy" ? (h % 2 == 0 ? "kurta" : "shorts") : "kurta"),
            Hair = female ? (b == "girl" ? "pigtails" : b == "teengirl" ? "braid" : "bun") : b == "oldman" ? "bald" : "short",
            Extras = b == "man" && h % 2 == 0 ? new() { "mustache" } : new(),
        };
        // ✨ designed for its role: what such a person wears and carries in a Bengali / Hindi village story
        string[] earth = { "#8a6f4d", "#6f7f5a", "#7a6a8a", "#9a5f4a", "#4f7a80" };
        switch (look?.Role ?? StoryToScenes.RoleKeyFor(name))
        {
            case "farmer": case "woodcutter": case "fisherman": case "potter": case "washerman": case "villager":
                made.Outfit = "lungi"; made.Top = "#e9e2d0"; made.Bottom = earth[h % earth.Length]; made.Accent = "#c0392b";
                made.Extras = new() { "gamchha", "mustache" };
                break;
            case "boatman":
                made.Outfit = "lungi"; made.Top = "#e9e2d0"; made.Bottom = "#4f7a80"; made.Extras = new() { "gamchha", "oar" };
                break;
            case "merchant":
                made.Outfit = "dhoti"; made.Top = "#f4f1e8"; made.Bottom = "#f4f1e8"; made.Accent = "#b8860b";
                made.Extras = new() { "mustache", "cap", "handbag" };
                break;
            case "doctor":
                made.Outfit = "shirt"; made.Top = "#f4f4f4"; made.Bottom = "#2c3e50"; made.Extras = new() { "glasses", "handbag" };
                break;
            case "barber": case "husband":
                made.Outfit = "shirt"; made.Top = earth[h % earth.Length]; made.Bottom = "#2c3e50"; made.Extras = new() { "mustache" };
                break;
            case "oldman":
                made.Outfit = "dhoti"; made.Top = "#f4f1e8"; made.Bottom = "#f4f1e8"; made.Hair = "bald"; made.Extras = new() { "stick", "beard" };
                break;
            case "oldwoman":
                made.Outfit = "saree"; made.Top = "#f4f1e8"; made.Bottom = "#f4f1e8"; made.Accent = "#c0392b"; made.Hair = "bun";
                break;
            case "wife":
                made.Outfit = "saree"; made.Accent = "#f1c40f"; made.Hair = "bun"; made.Extras = new() { "bindi", "earrings" };
                break;
            case "weaver": case "blacksmith": case "servant":
                made.Outfit = "lungi"; made.Top = "#e9e2d0"; made.Bottom = earth[h % earth.Length]; made.Accent = "#8a6f4d";
                made.Extras = new() { "gamchha" };
                break;
            case "milkman":
                made.Outfit = "dhoti"; made.Top = "#f4f1e8"; made.Bottom = "#f4f1e8"; made.Accent = "#2e86de";
                made.Extras = new() { "mustache", "gamchha", "handi" };
                break;
            case "prince":
                made.Outfit = "royal"; made.Top = "#27408b"; made.Bottom = "#f4f1e8"; made.Accent = "#c9a227"; made.Hair = "short";
                made.Extras = new() { "crown", "sword" };
                break;
            case "princess":
                made.Outfit = "saree"; made.Top = "#b03060"; made.Bottom = "#b03060"; made.Accent = "#c9a227"; made.Hair = "braid";
                made.Extras = new() { "crown", "necklace", "earrings", "bindi" };
                break;
            case "hunter":
                made.Outfit = "shirt"; made.Top = "#5d6b3a"; made.Bottom = "#4a3f2f"; made.Accent = "#8a6f4d";
                made.Extras = new() { "mustache", "turban", "gun" };
                break;
            case "shepherd":
                made.Outfit = "lungi"; made.Top = "#e9e2d0"; made.Bottom = earth[h % earth.Length]; made.Accent = "#c0392b";
                made.Extras = new() { "gamchha", "stick" };
                break;
            case "beggar":
                // patched, faded rags (a man's vest and lungi, a woman's saree)
                made.Outfit = "rags"; made.Top = "#9c927c"; made.Bottom = "#7d745f"; made.Accent = "#6b624f";
                made.Hair = female ? "bun" : "short";
                made.Extras = female ? new() { "stick", "bag" } : new() { "beard", "stick", "bag" };
                break;
            case "witch":
                made.Outfit = "saree"; made.Top = "#e8e6df"; made.Bottom = "#e8e6df"; made.Accent = "#7a1f1f"; made.Hair = "long";
                made.HairColor = "#d9d6cf"; made.Mood = "angry"; made.Skin = "#a9b3a0";
                break;
            case "police":
                made.Outfit = "shirt"; made.Top = "#b59b6a"; made.Bottom = "#a08a5c"; made.Accent = "#5a4a2a";
                made.Extras = new() { "mustache", "cap", "stick" };
                break;
            case "maid":
                made.Outfit = "saree"; made.Top = "#b9c4a8"; made.Bottom = "#b9c4a8"; made.Accent = "#6f7f5a"; made.Hair = "bun";
                break;
            case "tailor":
                made.Outfit = "shirt"; made.Top = "#dfe6ee"; made.Bottom = "#4a4f57"; made.Extras = new() { "glasses", "mustache" };
                break;
            case "landlord":
                made.Outfit = "dhoti"; made.Top = "#f4f1e8"; made.Bottom = "#f4f1e8"; made.Accent = "#8e1b1b";
                made.Extras = new() { "mustache", "turban", "shawl", "stick" };
                break;
            case "moneylender":
                made.Outfit = "dhoti"; made.Top = "#f4f1e8"; made.Bottom = "#f4f1e8"; made.Accent = "#b8860b";
                made.Extras = new() { "mustache", "cap", "glasses", "handbag" };
                break;
            case "student":
                made.Outfit = "uniform"; made.Top = "#f4f4f4"; made.Bottom = "#27408b"; made.Extras = new() { "bag" };
                break;
            case "traveller":
                made.Outfit = "kurta"; made.Top = earth[h % earth.Length]; made.Bottom = "#f4f1e8"; made.Extras = new() { "turban", "bag", "stick" };
                break;
            case "youngman": case "friend": case "brother":
                made.Outfit = h % 2 == 0 ? "shirt" : "kurta"; made.Extras = new();
                break;
            case "youngwoman": case "sister":
                made.Outfit = h % 2 == 0 ? "salwar" : "saree"; made.Hair = "braid"; made.Extras = new() { "bindi" };
                break;
            case "uncle":
                made.Outfit = "kurta"; made.Extras = new() { "mustache", "glasses" };
                break;
            case "aunt":
                made.Outfit = "saree"; made.Hair = "bun"; made.Extras = new() { "bindi", "glasses" };
                break;
        }
        return made;
    }

    private static string NormalizeKey(string key) => key.ToLowerInvariant() switch
    {
        "char" or "c" or "who" or "speaker" => "character",
        "background" or "scene" or "place" or "b" or "where" => "bg",
        "act" or "a" or "do" or "move" or "movement" => "action",
        "v" or "tts" => "voice",
        "characters" or "with" or "people" => "cast",
        "prop" or "objects" or "object" or "add" or "things" => "props",
        "t" or "when" or "light" => "time",
        "duration" or "seconds" or "sec" or "len" or "length" => "dur",
        "picture" or "image" or "looks" or "describe" => "show",      // 🖼 the user's own description of the scene's picture
        "gather" or "gathering" or "circle" or "crowd" or "formation" or "together" => "group",   // 👥 people standing round, talking
        var k => k,
    };

    /// <summary>A movement of the whole body (sitting down, walking off, opening a door …) - not a gesture or a feeling
    /// that somebody shows where they are (a laugh, a nod, pointing).</summary>
    public static bool BodyMovement(string? action) => action is "sit" or "read" or "sleep" or "walk" or "run" or "enter" or "exit" or "cross"
        or "ride" or "drive" or "jump" or "dance" or "fall" or "fight" or "fly" or "push" or "search" or "work";

    public static string? ActionId(string? v)
    {
        v = (v ?? "").Trim().ToLowerInvariant();
        if (v.Length == 0) return null;
        if (Catalog.Has(Catalog.Actions, v)) return v;
        return v switch
        {
            "talk" or "stand" or "speak" => "idle",
            "punch" or "hit" or "attack" or "kick" => "fight",
            "chase" or "flee" => "run",
            "cycle" or "cycling" or "bicycle" or "bike" or "riding" => "ride",
            "crossing" or "passing" or "pass" or "crossed" => "cross",
            "driving" or "car" => "drive",
            "come" or "arrive" => "enter",
            "leave" or "go" => "exit",
            "yes" => "nod",
            "shake" => "no",
            "happy" or "hooray" => "celebrate",
            "sad" => "cry",
            "afraid" or "fear" => "scared",
            _ => KeywordDetector.Action(v),
        };
    }

    private static string? BgId(string v)
    {
        v = v.Trim().ToLowerInvariant();
        if (Catalog.Has(Catalog.Backgrounds, v)) return v;
        // a shop / a market of the 1960s: the old town street with its shops, the village market
        if (v is "shop" or "sweetshop" or "sweet shop" or "store" or "tea stall" or "teashop" or "tea shop" or "bazaar" or "bazar" or "dukan" or "दुकान" or "দোকান")
            return "oldtown";
        if (v is "market" or "hat" or "mela" or "fair" or "हाट" or "বাজার" or "হাট" or "बाज़ार" or "बाजार") return "haat";
        // 🌐 a place word the lists do not know, looked up on the internet ([bg=fort] → palace)
        if (WordLookup.PlaceFor(v) is { } looked && Catalog.Has(Catalog.Backgrounds, looked)) return looked;
        return v switch
        {
            "park" or "garden" => "sky",
            "home" or "house" => "room",
            "court" or "darbar" or "king" => "palace",
            "farm" => "field",
            "ocean" or "ship" => "sea",
            "seaside" or "shore" => "beach",
            "town" or "street" or "market" => "city",
            "highway" => "road",
            "train" or "railway" or "platform" => "station",
            "ruin" or "hospital" or "haunted house" or "old house" => "abandoned",
            "lake" or "riverbank" => "river",
            "hills" or "hill" => "mountain",
            "ghost" or "graveyard" or "shmashan" or "bhoot" or "শ্মশান" or "श्मशान" => "haunted",
            _ => KeywordDetector.Background(v) ?? (v.Contains("jungle") ? "jungle" : null),
        };
    }

    /// <summary>Background from words in a text; "night" words set the time instead (except as a last resort).</summary>
    private static string? BgFromWords(string? text)
    {
        var bg = KeywordDetector.Background(text);
        return bg == "night" ? null : bg;
    }

    public const int MaxAutoProps = 7;      // (was 4: things the dialogue names were left out of a busy scene)

    private static readonly HashSet<string> OutdoorOnly = new()
    {
        "river", "mountain", "hill", "pond", "boat", "cave", "tree", "banyan", "palm", "banana", "pine", "bush", "sun", "moon", "clouds",
        "rainbow", "birds", "kite", "fog", "bridge", "tent", "cart", "haystack", "well", "hut", "house", "palace", "temple", "ship", "car",
        "building", "road", "streetlight", "plough", "baretree", "grave", "ruin", "fence", "campfire", "stall", "gate",
        "zamindarbari", "bhuterbari", "busstop",
    };

    /// <summary>What the painted place shows anyway (no second one), or what can't be there (no river in a room).</summary>
    public static bool BackgroundHas(string bg, string prop) => (bg, prop) switch
    {
        ("river", "river" or "boat") => true,
        ("temple", "temple") => true,
        ("mountain", "mountain") => true,
        ("palace", "throne") => true,
        // (no "well": none of the painted places has one - a well the words name is drawn as an object)
        ("village" or "night" or "haunted", "hut" or "tree" or "fence") => true,
        ("forest" or "jungle", "tree" or "bush") => true,
        ("field", "tree") => true,
        ("haunted", "grave" or "baretree" or "fog") => true,
        ("beach", "boat") => true,
        ("sea", "ship" or "boat") => true,
        ("city", "building" or "road" or "car" or "streetlight") => true,
        ("road", "road" or "car") => true,
        ("forestvillage", "hut" or "tree") => true,
        ("station", "streetlight" or "bench") => true,
        ("eatinghouse", "table" or "bench" or "counter" or "shelves" or "lamp") => true,
        ("boatcabin", "boat" or "river" or "lamp") => true,
        ("room" or "school" or "palace" or "abandoned" or "eatinghouse" or "boatcabin", _) => OutdoorOnly.Contains(prop),
        _ => false,
    };

    /// <summary>The night sky already has its moon and the evening its low sun; no sun at night.</summary>
    public static bool SkyHas(string time, string bg, string prop) => prop switch
    {
        "moon" => time is "night" or "spooky" || bg is "night" or "haunted",
        "sun" => time != "day",
        "rainbow" or "kite" => time is "night" or "spooky",
        _ => false,
    };

    /// <summary>"tree", "tree*3", "hut:left", "tree*2:right", "पेड़" …</summary>
    public static PropRef? ParseProp(string part)
    {
        var m = Regex.Match(part.Trim(), @"^(?<n>[^*:=]+?)\s*(?:[*x×]\s*(?<c>\d+))?\s*(?:[:=]\s*(?<p>\w+))?$", RegexOptions.IgnoreCase);
        if (!m.Success) return null;
        var name = m.Groups["n"].Value.Trim().ToLowerInvariant();
        if (!Catalog.Has(Catalog.Props, name))
        {
            name = name switch
            {
                "trees" => "tree", "coconut" or "palms" => "palm", "flower" => "flowers", "rocks" or "stone" => "rock",
                "mountains" => "mountain", "huts" or "home" => "hut", "fire" => "campfire", "treasure" => "chest",
                "laddu" or "mithai" => "sweets", "diya" => "lamp", "bird" => "birds",
                _ => KeywordDetector.Props(name, 1).FirstOrDefault() ?? name,
            };
            if (!Catalog.Has(Catalog.Props, name)) return null;
        }
        var pos = m.Groups["p"].Success ? m.Groups["p"].Value.ToLowerInvariant() : "auto";
        if (!Catalog.Has(Catalog.PropPositions, pos)) pos = "auto";
        int count = m.Groups["c"].Success && int.TryParse(m.Groups["c"].Value, out var c) ? Math.Clamp(c, 1, 6) : 1;
        return new PropRef { Name = name, Pos = pos, Count = count };
    }

    // ------------------------------------------------------------------ your imported places / objects (Phase 2)

    /// <summary>an imported asset of this type by its name (or the same name written another way: "my_farm" =
    /// "My farm"); type null = any type</summary>
    public static ImportedAsset? Imported(VideoRequest req, string name, string? type)
    {
        if (req.Imports is not { Count: > 0 }) return null;
        var slug = AssetImportService.Slug(name);
        return req.Imports.Values.FirstOrDefault(a => (type is null || a.Type == type)
                                                     && (string.Equals(a.Name, name.Trim(), StringComparison.OrdinalIgnoreCase)
                                                         || AssetImportService.Slug(a.Name) == slug))
               // 🔖 … or by its code ("A7K2QM"), 🏷 or by one of its tags ("নৌকা", "boat", "नाव")
               ?? req.Imports.Values.FirstOrDefault(a => (type is null || a.Type == type) && a.Code.Length > 0
                                                         && string.Equals(a.Code, name.Trim().TrimStart('#'), StringComparison.OrdinalIgnoreCase))
               ?? req.Imports.Values.FirstOrDefault(a => (type is null || a.Type == type)
                                                         && a.Tags.Any(t => string.Equals(t, name.Trim(), StringComparison.OrdinalIgnoreCase)));
    }

    /// <summary>
    /// 🏷 The word of an asset as it may stand in a story - in English, Hindi or Bengali: a whole word, with the usual
    /// endings (boats; নৌকায়, নৌকার; नावों) - never part of another word ("cart" is not in "cartoon").
    /// </summary>
    private static Regex WordRx(string word)
    {
        bool ascii = word.All(ch => ch < 128);
        var tail = ascii ? (word.Length >= 3 ? "(?:s|es|'s)?" : "") : @"[\p{L}\p{M}]{0,3}";
        return new Regex($@"(?<![\p{{L}}\p{{M}}\p{{N}}]){Regex.Escape(word).Replace(@"\ ", @"[\s-]+")}{tail}(?![\p{{L}}\p{{M}}\p{{N}}])",
            RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);
    }

    /// <summary>🏷 The assets of one kind ("char:", "prop:", "env:") whose user-typed word stands in the text: (the
    /// asset's id without the prefix, the word found), in the order the text names them.</summary>
    private static List<(string Id, string Word)> UserTagged(string prefix, string? text)
    {
        var hits = new List<(string Id, string Word, int At)>();
        if (string.IsNullOrWhiteSpace(text)) return new();
        foreach (var (id, words) in AssetLibrary.UserTagsNow())
        {
            if (!id.StartsWith(prefix, StringComparison.Ordinal)) continue;
            foreach (var w in words.Where(w => w.Length >= 2).OrderByDescending(w => w.Length))
            {
                var m = WordRx(w).Match(text);
                if (!m.Success) continue;
                hits.Add((id[prefix.Length..], m.Value, m.Index));
                break;
            }
        }
        return hits.OrderBy(h => h.At).Select(h => (h.Id, h.Word)).ToList();
    }

    private static string? TaggedPlace(string? text) =>
        UserTagged("env:", text).Select(f => f.Id).FirstOrDefault(id => Catalog.Has(Catalog.Backgrounds, id));

    /// <summary>
    /// 🏷 Your assets of this type that the words name - by their name, their 🔖 code or one of their tags - in the
    /// order the words name them, each with the word that brought it in.
    /// </summary>
    public static List<(ImportedAsset Asset, string Word)> ImportedNamedIn(VideoRequest req, string? text, string type)
    {
        var found = new List<(ImportedAsset Asset, string Word, int At)>();
        if (req.Imports is not { Count: > 0 } || string.IsNullOrWhiteSpace(text)) return new();
        foreach (var a in req.Imports.Values.Where(a => a.Type == type))
        {
            var words = new[] { a.Name, a.Code }.Concat(a.Tags).Where(w => w.Length >= 2).Distinct(StringComparer.OrdinalIgnoreCase)
                .OrderByDescending(w => w.Length);
            foreach (var w in words)
            {
                var m = WordRx(w).Match(text);
                if (!m.Success) continue;
                found.Add((a, m.Value, m.Index));
                break;
            }
        }
        return found.OrderBy(f => f.At).Select(f => (f.Asset, f.Word)).ToList();
    }

    /// <summary>🏞 A live place of the gallery: one of the studio's painted places at a time of day with objects, under a
    /// name, with the words (any language) that call for it in a story.</summary>
    public sealed record LivePlace(string Name, string Background, string Time, IReadOnlyList<string> Props, IReadOnlyList<string> Words);

    /// <summary>The live places kept in the asset library (set once at start-up; null in the tests = none).</summary>
    public static Func<IReadOnlyList<LivePlace>>? LivePlaces { get; set; }

    /// <summary>The live place called <paramref name="named"/> ([bg=…]), or - with a text - the one whose name or one
    /// of whose words stands in it (the longest word wins: "tea stall" before "stall").</summary>
    public static LivePlace? LivePlaceFor(string? named, string? text)
    {
        IReadOnlyList<LivePlace> all;
        try { all = LivePlaces?.Invoke() ?? Array.Empty<LivePlace>(); }
        catch (Exception) { return null; }            // (the library cannot be read now: the studio's own rules choose)
        if (all.Count == 0) return null;
        if (!string.IsNullOrWhiteSpace(named))
        {
            var slug = AssetImportService.Slug(named);
            return all.FirstOrDefault(p => string.Equals(p.Name, named.Trim(), StringComparison.OrdinalIgnoreCase) || AssetImportService.Slug(p.Name) == slug);
        }
        if (string.IsNullOrWhiteSpace(text)) return null;
        return all.SelectMany(p => p.Words.Append(p.Name).Where(w => w.Trim().Length >= 3).Select(w => (Place: p, Word: w.Trim())))
            .OrderByDescending(x => x.Word.Length)
            .FirstOrDefault(x => WordRx(x.Word).IsMatch(text)).Place;
    }

    /// <summary>an imported place whose name is written in the scene ("…at the Rajbari ghat…"), longest name first</summary>
    public static ImportedAsset? ImportedInText(VideoRequest req, string text)
    {
        if (req.Imports is not { Count: > 0 } || string.IsNullOrWhiteSpace(text)) return null;
        foreach (var a in req.Imports.Values.Where(a => a.Type == "environment" && a.Name.Length >= 3).OrderByDescending(a => a.Name.Length))
            if (Regex.IsMatch(text, @"(?<![\p{L}\p{M}\p{N}])" + Regex.Escape(a.Name) + @"(?![\p{L}\p{M}\p{N}])", RegexOptions.IgnoreCase))
                return a;
        // 🔖 🏷 … or a place of yours whose code or tag is written there
        return ImportedNamedIn(req, text, "environment").Select(f => f.Asset).FirstOrDefault();
    }

    /// <summary>"Red cart", "Red cart*2:left" → your imported object (drawn from its picture)</summary>
    public static PropRef? ParseImportedProp(string part, VideoRequest req)
    {
        if (req.Imports is not { Count: > 0 }) return null;
        var m = Regex.Match(part.Trim(), @"^(?<n>[^*:=]+?)\s*(?:[*x×]\s*(?<c>\d+))?\s*(?:[:=]\s*(?<p>\w+))?$", RegexOptions.IgnoreCase);
        if (!m.Success || Imported(req, m.Groups["n"].Value, "prop") is not { } a) return null;
        var pos = m.Groups["p"].Success ? m.Groups["p"].Value.ToLowerInvariant() : "auto";
        if (!Catalog.Has(Catalog.PropPositions, pos)) pos = "auto";
        int count = m.Groups["c"].Success && int.TryParse(m.Groups["c"].Value, out var c) ? Math.Clamp(c, 1, 6) : 1;
        return new PropRef { Name = "image", Image = a.Path, AssetId = a.Id, Label = a.Name, Pos = pos, Count = count };
    }
}
