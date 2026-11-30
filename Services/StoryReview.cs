using System.Text;
using System.Text.RegularExpressions;
using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// 📋 EVERY SENTENCE IS READ BEFORE ANYTHING IS DRAWN (word lists, no AI).
///
/// A video is planned scene by scene; a scene can hold a minute of story. Before the drawing starts, this step goes
/// through the planned story once more, sentence by sentence, and writes down for each one:
///   • the place it names, the things it names, the people and animals it names and what they do, the time of day;
///   • whether each of those IS in the picture the scene will show - a thing or a person the words name and the plan
///     left out is put in (as far as the studio can draw it), so nothing that is named goes missing;
///   • the words it has no picture for (not in the studio's word lists, not in the library, not in "My words") - they
///     are listed plainly, so the user sees what was not understood instead of finding out in the finished video;
///   • how many different pictures the story needs: every sentence that brings a new place, thing or person changes
///     the drawing - the count is the number of drawing moments of the video.
/// The result goes into the video's log ("EVERY SENTENCE, BEFORE DRAWING") and its summary into the job's messages.
/// </summary>
public static class StoryReview
{
    public sealed record Sentence(int Scene, int Line, string Text, string? Place, List<string> Things, List<string> People,
        List<string> Does, string? Time, List<string> PutIn, List<string> LeftOut, List<string> NoPicture, bool NewPicture);

    /// <summary>More objects than this in one scene crowd the picture: what is named beyond it is told, not added.</summary>
    public const int MaxThings = 12;

    private static readonly Regex SentenceRx = new(@"[^।॥.!?\n]+[।॥.!?]*[""”’»)]*", RegexOptions.Compiled);
    private static readonly Regex WordRx = new(@"[\p{L}\p{M}]{3,}", RegexOptions.Compiled);

    // words that carry no picture: joining words, pointers, helpers (Bengali, Hindi, English)
    private static readonly HashSet<string> Empty = new(StringComparer.OrdinalIgnoreCase)
    {
        // English
        "the", "and", "but", "for", "with", "from", "into", "onto", "that", "this", "these", "those", "there", "here", "then", "than", "them", "they",
        "their", "his", "her", "him", "she", "you", "your", "our", "was", "were", "are", "been", "being", "have", "has", "had", "not", "who", "what",
        "when", "where", "which", "while", "will", "would", "could", "should", "shall", "may", "might", "must", "can", "did", "does", "done", "its",
        "one", "two", "all", "any", "some", "every", "each", "very", "much", "many", "more", "most", "only", "also", "just", "even", "still", "once",
        "said", "says", "say", "told", "tell", "asked", "ask", "went", "came", "come", "goes", "going", "got", "get", "how", "why", "yes", "about",
        "after", "before", "again", "always", "never", "now", "day", "days", "time", "name", "called", "upon", "out", "off", "over", "under",
        "beside", "near", "behind", "between", "among", "across", "along", "around", "through", "toward", "towards", "above", "below", "inside",
        "outside", "until", "since", "because", "though", "although", "however", "therefore", "perhaps", "maybe", "indeed", "quite", "rather",
        "too", "well", "soon", "later", "today", "tomorrow", "yesterday", "ago", "away", "back", "down", "far", "long", "little", "big", "great",
        "old", "new", "good", "bad", "happy", "sad", "poor", "rich", "young", "small", "large", "whole", "other", "another", "same", "such", "own",
        "stood", "stand", "stands", "sat", "sit", "sits", "lay", "lie", "lies", "hung", "hang", "flew", "fly", "ran", "run", "runs", "saw", "see",
        "sees", "seen", "look", "looks", "took", "take", "takes", "gave", "give", "gives", "made", "make", "makes", "kept", "keep", "keeps", "left",
        "leave", "put", "let", "knew", "know", "knows", "thought", "think", "felt", "feel", "heard", "hear", "found", "find", "lived", "live",
        "lives", "want", "wants", "like", "likes", "love", "loves", "need", "needs", "tried", "try", "began", "begin", "became", "become", "used",
        "there's", "it's", "was", "nobody", "somebody", "everyone", "someone", "anyone", "nothing", "something", "everything", "anything",
        // Bengali
        "এই", "সেই", "ওই", "ঐ", "এবং", "আর", "কিন্তু", "তবে", "তবু", "অথবা", "কিংবা", "বা", "যে", "যা", "যার", "যাকে", "তার", "তাঁর", "তাকে", "তাঁকে",
        "তিনি", "সে", "তারা", "তাদের", "আমি", "আমার", "আমাকে", "আমরা", "আমাদের", "তুমি", "তোমার", "তোমাকে", "আপনি", "আপনার", "তুই", "তোর",
        "কেউ", "কারও", "কারো", "কিছু", "কোনো", "কোন", "কী", "কি", "কে", "কেন", "কোথায়", "কখন", "কীভাবে", "কেমন", "কত", "না", "নয়", "নেই", "নি",
        "হয়", "হয়ে", "হল", "হলো", "হবে", "ছিল", "ছিলেন", "আছে", "আছেন", "করে", "করতে", "করল", "করলেন", "করেন", "করা", "বলে", "বলল", "বললেন",
        "বলেন", "গেল", "গেলেন", "এল", "এলেন", "যায়", "যান", "আসে", "থেকে", "দিয়ে", "জন্য", "সঙ্গে", "সাথে", "মধ্যে", "ভিতরে", "উপর", "নিচে",
        "কাছে", "দিকে", "পরে", "আগে", "তখন", "এখন", "যখন", "যেন", "যদি", "তাই", "কারণ", "অর্থাৎ", "মতো", "মত", "প্রায়", "খুব", "অনেক", "একটু",
        "একটা", "একটি", "এক", "দুই", "সব", "সবাই", "রোজ", "প্রতিদিন", "আবার", "শুধু", "ও", "তো", "ই", "গোটা", "কিনা", "সন্দেহ", "নাম", "বটে", "বরং",
        "একদিকে", "অন্যদিকে", "মাঝখানে", "যেতেন", "আসতেন", "ফিরে", "রেখেছিলেন", "ক্ষমতা", "শক্তিতে", "হুকুম", "অমান্য",
        // (describing words, and words for a stretch of country: they say how or where, they are not a thing to draw)
        "মরা", "মস্ত", "বড়", "ছোট", "পুরনো", "নতুন", "ভাল", "ভালো", "খারাপ", "গরিব", "ধনী", "সুন্দর", "ভয়ংকর", "অদ্ভুত", "একা", "নিজের", "নিজে",
        "তল্লাট", "তল্লাটে", "জেলা", "জেলার", "জেলাটার", "অঞ্চল", "অঞ্চলে", "এলাকা", "এলাকায়", "দেশ", "দেশে", "পাড়া", "পাড়ায়",
        // (what such a person is: read for how they look - StoryToScenes.ApplyDescription - not a thing of its own)
        "গুনিন", "ওঝা", "তান্ত্রিক", "মন্ত্র", "মন্ত্রের", "মন্ত্রে", "বাবু", "বাবুর", "মশাই", "ঠাকুর",
        // (the words of a movement the studio knows as a whole - "মাথা নোয়ায়" = bows - are not things on their own)
        "মাথা", "নোয়ায়", "নোয়াল", "নোয়ালো", "নত", "নিচু", "হাত", "পা", "চোখ", "মুখ",
        // Hindi
        "और", "या", "लेकिन", "पर", "मगर", "कि", "जो", "यह", "वह", "ये", "वे", "इस", "उस", "उन", "इन", "वो", "मैं", "हम", "तुम", "आप", "मेरा", "मेरी",
        "तुम्हारा", "उसका", "उसकी", "उनका", "अपना", "अपनी", "अपने", "है", "हैं", "था", "थी", "थे", "हो", "होगा", "हुआ", "हुई", "नहीं", "मत", "का", "की",
        "के", "को", "से", "में", "पर", "तक", "लिए", "साथ", "बाद", "पहले", "अब", "तब", "जब", "फिर", "भी", "ही", "तो", "क्या", "कौन", "कहाँ", "कब", "क्यों",
        "कैसे", "एक", "दो", "सब", "कुछ", "कोई", "बहुत", "कहा", "बोला", "बोली", "गया", "गई", "आया", "आई", "कर", "करके", "किया", "रहा", "रही", "रहे",
    };

    // (Bengali / Hindi verb endings: a word that ends like this is something done, not something to draw)
    private static readonly Regex VerbEnd = new(
        @"(ছিলেন|ছিলাম|ছিল|চ্ছিল|চ্ছেন|চ্ছে|য়েছে|য়েছেন|েছেন|েছিল|েছে|ছেন|তেন|লেন|লাম|বেন|ছি|তাম|াচ্ছে|ালেন|ালো|য়েছিল|ता है|ती है|ते हैं|या था|गा|गी|गे|ने लगा|ने लगी)$",
        RegexOptions.Compiled);

    // (Bengali case endings: "খালের" is "খাল", "চরে" is "চর")
    private static readonly string[] CaseEnds = { "গুলোর", "গুলো", "টার", "টির", "টাকে", "টিকে", "দের", "য়ের", "েরও", "টা", "টি", "ের", "কে", "তে", "য়", "রা", "র", "ে", "ও", "ों", "ें", "ी", "े" };

    // "একদিকে নাডুগ্রাম, অন্যদিকে ভ্যালাইগাছি": something on one side and something on the other
    private static readonly Regex TwoSides = new(@"(একদিকে|এক\s*পাশে|এক\s*ধারে|on (the )?one side|एक (तरफ|ओर)).+(অন্যদিকে|অন্য\s*পাশে|আরেক\s*দিকে|ওদিকে|on the other|दूसरी (तरफ|ओर))",
        RegexOptions.IgnoreCase | RegexOptions.Compiled);
    private static readonly Regex VillageName = new(@"[\p{L}\p{M}]{2,}(গ্রাম|গাছি|পুর|ডাঙা|ডাঙ্গা|গঞ্জ|নগর|হাটি|খালি|গাঁ|गाँव|पुर|नगर|village)\b", RegexOptions.IgnoreCase | RegexOptions.Compiled);

    private static string Same(string s) => s.Normalize(NormalizationForm.FormD);
    private static readonly HashSet<string> EmptySame = new(Empty.Select(Same), StringComparer.OrdinalIgnoreCase);
    private static readonly string[] CaseEndsSame = CaseEnds.Select(Same).Distinct().OrderByDescending(e => e.Length).ToArray();

    public static IEnumerable<string> Sentences(string? text)
    {
        foreach (Match m in SentenceRx.Matches(text ?? ""))
        {
            var t = m.Value.Trim();
            if (t.Count(char.IsLetter) >= 3) yield return t;
        }
    }

    /// <summary>Reads the planned story sentence by sentence; things and people the words name and the plan left out
    /// are put into the scene (when <paramref name="fill"/>), the rest is reported.</summary>
    public static List<Sentence> Read(StoryPlan story, VideoRequest req, CharacterStore store, bool fill = true)
    {
        var all = new List<Sentence>();
        StoryToScenes.StoryCast? cast = null;
        try { cast = StoryToScenes.ReadCast(req.Script, store.All()); } catch (Exception) { /* the people are then left to the plan */ }
        bool Known(string w)
        {
            // (the same letter can be written in two ways - "য়" as one sign or as "য" + a dot: both are made alike first;
            // without this "প্রায়", "মায়ের", "নোয়ায়" were not found in the lists although they are in them)
            w = Same(w);
            if (EmptySame.Contains(w) || w.Any(char.IsDigit)) return true;
            bool One(string x) => x.Length >= 2 && (
                KeywordDetector.Background(x) is not null || KeywordDetector.Time(x) is not null || KeywordDetector.Action(x) is not null
                || KeywordDetector.Character(x) is not null || StoryToScenes.ObjectsIn(x).Count > 0 || StoryToScenes.PlaceFromWords(x) is not null
                || StoryToScenes.KnownWord(x) || StoryToScenes.IsRoleWord(x) || store.Find(x) is not null
                || MyWords.MeaningOf(x) is not null || WordLookup.Get(x) is not null
                || story.Characters.Values.Any(c => c.Name.Split(' ').Any(part => StoryToScenes.SameName(part, x))));
            if (One(w)) return true;
            // (a thing's word that is only read as that thing inside a sentence - "a well", not "Well, …")
            if (StoryToScenes.ObjectsIn("the " + w + " is there").Count > 0) return true;
            // (English: "walked", "burning", "slowly" are doings and hows, not things to draw)
            if (w.All(ch => ch < 128) && w.Length > 4 && (w.EndsWith("ed", StringComparison.OrdinalIgnoreCase) || w.EndsWith("ing", StringComparison.OrdinalIgnoreCase)
                                                         || w.EndsWith("ly", StringComparison.OrdinalIgnoreCase))) return true;
            foreach (var end in CaseEndsSame)
                if (w.Length > end.Length + 1 && w.EndsWith(end, StringComparison.Ordinal))
                {
                    var stem = w[..^end.Length];
                    if (EmptySame.Contains(stem) || One(stem)) return true;
                }
            return VerbEnd.IsMatch(w);
        }

        foreach (var s in story.Scenes)
        {
            string? place = null;
            var shownThings = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var shownPeople = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            bool first = true;
            for (int li = 0; li < s.Lines.Count; li++)
            {
                var l = s.Lines[li];
                var speaker = l.SpeakerId is not null && story.Characters.TryGetValue(l.SpeakerId, out var sp) ? sp.Name : null;
                foreach (var text in Sentences(l.Text))
                {
                    // (the same reading as the planner's: what a sentence says is NOT there - "there was no bridge" - or is only wished
                    // for is not put into the picture)
                    var things = StoryToScenes.ObjectsNamed(text, l.SpeakerId is not null).Where(t => Catalog.Has(Catalog.Props, t)).Distinct().ToList();
                    var people = new List<string>();
                    var does = new List<string>();
                    if (speaker is not null) people.Add(speaker);
                    if (cast is not null)
                        try
                        {
                            foreach (var p in StoryToScenes.PeopleIn(cast, text, told: l.SpeakerId is null || cast.Tells(speaker) || cast.TellsLine(speaker, l.Text)))
                            {
                                if (!people.Contains(p.Name, StringComparer.OrdinalIgnoreCase)) people.Add(p.Name);
                                if (p.Action != "idle") does.Add($"{p.Name}: {p.Action}");
                            }
                        }
                        catch (Exception) { /* this sentence's people are left to the plan */ }
                    // 🗣 what a SPOKEN line says somebody else does ("the ghost too bows its head!") is done by that one
                    // while the line is spoken - as the planner already does for what the narrator tells. Only for
                    // somebody who is in the scene, stands idle in it and has no movement of their own on this line.
                    if (fill && cast is not null && l.SpeakerId is not null && !cast.Tells(speaker) && !cast.TellsLine(speaker, l.Text))
                        try
                        {
                            foreach (var p in StoryToScenes.PeopleIn(cast, text, told: true).Where(p => p.Action != "idle" && Catalog.Has(Catalog.Actions, p.Action)))
                            {
                                var m = s.Cast.FirstOrDefault(c => c.Id != l.SpeakerId && story.Characters.TryGetValue(c.Id, out var ch) && StoryToScenes.SameName(ch.Name, p.Name));
                                if (m is null || m.Action is not ("idle" or "") || l.Acts.Any(a => a.Id == m.Id)) continue;
                                if (Catalog.IsAnimal(story.Characters[m.Id].Base) && p.Action is "wave" or "namaste" or "clap" or "point" or "think" or "bow") continue;
                                l.Acts.Add(new LineAct { Id = m.Id, Action = p.Action });
                                does.Remove($"{p.Name}: {p.Action}");
                                does.Add($"{p.Name}: {p.Action} (while this is said)");
                            }
                        }
                        catch (Exception ex) { does.Add("(could not be read: " + ex.GetType().Name + ")"); }
                    var saidPlace = StoryToScenes.PlaceFromWords(text);
                    var time = KeywordDetector.Time(text) ?? StoryToScenes.TimeSaidNow(text);

                    // is each of them in the picture? what is named and missing is put in, as far as it can be drawn
                    var putIn = new List<string>();
                    var leftOut = new List<string>();
                    foreach (var t in things)
                    {
                        if (s.Props.Any(p => p.Name == t) || ScenePlanner.BackgroundHas(s.Background, t) || ScenePlanner.SkyHas(s.Time, s.Background, t)) continue;
                        if (fill && s.BackgroundImage is null && s.Background is not ("image" or "plain" or "studio") && s.Props.Count < MaxThings)
                        {
                            s.Props.Add(new PropRef { Name = t });
                            s.AutoProps.Add(t);
                            putIn.Add(t);
                        }
                        else leftOut.Add(t + " (the picture is full)");
                    }
                    // "a village on one side, a village on the other": huts far off on the left and on the right
                    if (fill && TwoSides.IsMatch(text) && VillageName.Matches(text).Count >= 1 && s.BackgroundImage is null
                        && s.Background is not ("image" or "plain" or "studio" or "room" or "palace" or "school")
                        && !s.Props.Any(p => p.Name == "hut" && p.Pos is "left" or "right") && s.Props.Count + 2 <= MaxThings)
                    {
                        s.Props.Add(new PropRef { Name = "hut", Pos = "left" });
                        s.Props.Add(new PropRef { Name = "hut", Pos = "right" });
                        if (!s.AutoProps.Contains("hut")) s.AutoProps.Add("hut");
                        putIn.Add("a village on the left and one on the right (huts)");
                    }
                    foreach (var name in people)
                    {
                        bool there = s.Cast.Any(c => story.Characters.TryGetValue(c.Id, out var ch) && StoryToScenes.SameName(ch.Name, name));
                        // (a role word standing for somebody who is in the scene under a name - "the sorcerer" = Lakshmi)
                        if (!there && StoryToScenes.RoleKeyFor(name) is { } role)
                            there = s.Cast.Any(c => story.Characters.TryGetValue(c.Id, out var ch) && (StoryToScenes.RoleKeyFor(ch.Name) == role
                                                    || StoryToScenes.BaseForRole(name) == ch.Base));
                        if (!there) leftOut.Add(name + (s.Cast.Count >= ScenePlanner.MaxCast ? " (the scene already has " + ScenePlanner.MaxCast + " people)" : " (not in the scene)"));
                    }
                    var noPicture = WordRx.Matches(text).Select(m => m.Value).Where(w => !Known(w)).Distinct(StringComparer.OrdinalIgnoreCase).Take(8).ToList();

                    // does this sentence change the drawing? (a new place, a thing or somebody not seen before)
                    bool changes = first || (saidPlace is not null && saidPlace != place) || things.Any(t => !shownThings.Contains(t))
                                   || people.Any(p => !shownPeople.Contains(p));
                    first = false;
                    if (saidPlace is not null) place = saidPlace;
                    foreach (var t in things) shownThings.Add(t);
                    foreach (var p in people) shownPeople.Add(p);
                    all.Add(new Sentence(s.Index, li, text, saidPlace, things, people, does, time, putIn, leftOut, noPicture, changes));
                }
            }
        }
        return all;
    }

    /// <summary>The review as text for the video's log, and its one-line summary.</summary>
    public static (string Body, string Summary) Describe(StoryPlan story, List<Sentence> read)
    {
        var sb = new StringBuilder();
        int n = 0;
        foreach (var g in read.GroupBy(x => x.Scene))
        {
            var s = story.Scenes.FirstOrDefault(x => x.Index == g.Key);
            sb.AppendLine($"Scene {g.Key + 1}" + (s is not null ? $" – {s.Background}, {s.Time}" : "") + $": {g.Count()} sentence(s), {g.Count(x => x.NewPicture)} picture moment(s)");
            foreach (var x in g)
            {
                n++;
                var shows = new List<string>();
                if (x.Place is not null) shows.Add("place " + x.Place);
                if (x.Time is not null) shows.Add("time " + x.Time);
                if (x.Things.Count > 0) shows.Add("things: " + string.Join(", ", x.Things));
                if (x.People.Count > 0) shows.Add("who: " + string.Join(", ", x.People));
                if (x.Does.Count > 0) shows.Add("does: " + string.Join(", ", x.Does));
                sb.AppendLine($"  {n,3}. {(x.NewPicture ? "🖼" : "  ")} “{(x.Text.Length > 150 ? x.Text[..150] + "…" : x.Text)}”");
                sb.AppendLine("         shows → " + (shows.Count > 0 ? string.Join(" | ", shows) : "nothing new: the picture stays as it is"));
                if (x.PutIn.Count > 0) sb.AppendLine("         ➕ put into the scene because this sentence names it: " + string.Join(", ", x.PutIn));
                if (x.LeftOut.Count > 0) sb.AppendLine("         ⚠ named but NOT in the picture: " + string.Join(", ", x.LeftOut));
                if (x.NoPicture.Count > 0) sb.AppendLine("         ❓ no picture for: " + string.Join(", ", x.NoPicture));
            }
        }
        var unknown = read.SelectMany(x => x.NoPicture).Distinct(StringComparer.OrdinalIgnoreCase).ToList();
        var left = read.SelectMany(x => x.LeftOut).Distinct(StringComparer.OrdinalIgnoreCase).ToList();
        var put = read.SelectMany(x => x.PutIn).Distinct(StringComparer.OrdinalIgnoreCase).ToList();
        if (unknown.Count > 0)
        {
            sb.AppendLine();
            sb.AppendLine("❓ Words the studio has no picture for: " + string.Join(", ", unknown));
            sb.AppendLine("   (Many are names or describing words and need none. For one that should be seen: write its picture on that");
            sb.AppendLine("    line – 🖼 Picture for this line – or teach the word once under ⚙ Settings → My words.)");
        }
        int pictures = read.Count(x => x.NewPicture);
        var summary = $"📋 Every sentence was read before drawing: {read.Count} sentence(s) in {story.Scenes.Count} scene(s) → {pictures} picture moment(s)." +
                      (put.Count > 0 ? $" Put in because a sentence names it: {string.Join(", ", put)}." : "") +
                      (left.Count > 0 ? $" ⚠ Named but not in the picture: {string.Join(", ", left)}." : "") +
                      (unknown.Count > 0 ? $" ❓ No picture for {unknown.Count} word(s): {string.Join(", ", unknown.Take(12))}{(unknown.Count > 12 ? " …" : "")}." : " Every word that names something is in the picture.");
        return (sb.ToString(), summary);
    }
}
