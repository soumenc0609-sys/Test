using System.Globalization;
using System.Text.RegularExpressions;
using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// 🎬 The shot-by-shot storyboard: what the user sets by hand for a line or a scene, instead of the computer's own
/// choice. Written in the script like the other line tags ("{rec:…}", "{img:…}"), never spoken or shown:
///   • "{shot:close}" / "{shot:close@Lakshmi}" - the camera while this line is spoken (wide = everybody, full = whole
///     body, medium = waist up, close = the face, ecu = eyes and mouth, ots = over the other one's shoulder) and whom
///     it looks at (nobody named = the speaker);
///   • "{pause:1.5}" - seconds of silence after the line;
///   • "{do:Bhoot=bow; Lakshmi=namaste}" - what the others do while the line is spoken;
///   • "[stand=Villager:left, Lakshmi:center, Bhoot:70]" on the scene - where each one stands (a word, or -100 … 100).
/// A line or scene without them is planned by the computer as before.
/// </summary>
public static class Storyboard
{
    public static readonly string[] Shots = { "wide", "full", "medium", "close", "ecu", "ots" };
    public const double MaxPause = 15;

    /// <summary>Every "{…}" tag a line can carry: taken out of any text that is read, searched or spoken.</summary>
    public const string LineTags = @"\{\s*(?:img|rec|cam|shot|pause|do|say|lip|snd|sfx|act)\s*:[^}]*\}";
    // 📝 "{sfx:…}" = the sounds of this line in your own words (from which word to which word)
    private static readonly Regex SfxRx = new(@"\{\s*sfx\s*:\s*([^}]{0,600})\}", RegexOptions.Compiled);

    /// <summary>Takes "{sfx:…}" out of a line: (the text without it, your sound directions or "").</summary>
    public static (string Text, string Plan) TakeSoundPlan(string? text)
    {
        var t = text ?? "";
        if (SfxRx.Match(t) is not { Success: true } m) return (t, "");
        return (Regex.Replace(SfxRx.Replace(t, " "), @"\s+", " ").Trim(), Regex.Replace(m.Groups[1].Value, @"\s+", " ").Trim());
    }
    // 🔔 "{snd:clap}" = the sound played right after this line (SfxService.LineSounds)
    private static readonly Regex SndRx = new(@"\{\s*snd\s*:\s*([a-zA-Z]{2,16})\s*\}", RegexOptions.Compiled);

    /// <summary>Takes "{snd:…}" out of a line: (the text without it, the sound's id or "").</summary>
    public static (string Text, string Sound) TakeSound(string? text)
    {
        var t = text ?? "";
        if (SndRx.Match(t) is not { Success: true } m) return (t, "");
        var id = m.Groups[1].Value.ToLowerInvariant();
        return (Regex.Replace(SndRx.Replace(t, " "), @"\s+", " ").Trim(), SfxService.LineSound(id) is null ? "" : id);
    }

    private static readonly Regex ShotRx = new(@"\{\s*shot\s*:\s*([a-zA-Z]{2,12})\s*(?:@\s*([^}]{1,40}?))?\s*\}", RegexOptions.Compiled);
    private static readonly Regex PauseRx = new(@"\{\s*pause\s*:\s*([0-9]{1,3}(?:[.,][0-9]{1,2})?)\s*\}", RegexOptions.Compiled);
    private static readonly Regex DoRx = new(@"\{\s*do\s*:\s*([^}]{0,300})\}", RegexOptions.Compiled);
    // 🔊 the sound of a line, set by hand: "{say:…}" = the spelling the voice reads instead of the written words
    // (the subtitle keeps the line as written), "{lip:-0.08}" = the mouth of this line that much earlier (-) / later (+)
    private static readonly Regex SayRx = new(@"\{\s*say\s*:\s*([^}]{0,4000})\}", RegexOptions.Compiled);
    private static readonly Regex LipRx = new(@"\{\s*lip\s*:\s*([+-]?[0-9]{0,2}(?:[.,][0-9]{1,3})?)\s*\}", RegexOptions.Compiled);
    public const double MaxLip = 0.5;

    private static readonly Dictionary<string, double> Places = new(StringComparer.OrdinalIgnoreCase)
    {
        ["farleft"] = -100, ["left"] = -66, ["midleft"] = -33, ["center"] = 0, ["centre"] = 0, ["middle"] = 0,
        ["midright"] = 33, ["right"] = 66, ["farright"] = 100,
    };

    /// <summary>What a line's storyboard tags say (names as written; the planner finds the characters).</summary>
    public sealed record LineShot(string Text, string Shot, string? Target, double Pause, List<(string Name, string Action)> Acts, string Say = "", double Lip = 0);

    public static LineShot Take(string? text)
    {
        var t = text ?? "";
        string shot = "";
        string? target = null;
        double pause = 0;
        var acts = new List<(string, string)>();
        if (ShotRx.Match(t) is { Success: true } m)
        {
            var kind = m.Groups[1].Value.ToLowerInvariant();
            kind = kind switch { "closeup" => "close", "extreme" => "ecu", "shoulder" => "ots", "everybody" or "all" => "wide", "body" => "full", "waist" => "medium", _ => kind };
            if (Shots.Contains(kind))
            {
                shot = kind;
                target = m.Groups[2].Success && m.Groups[2].Value.Trim().Length > 0 ? m.Groups[2].Value.Trim() : null;
            }
        }
        if (PauseRx.Match(t) is { Success: true } p
            && double.TryParse(p.Groups[1].Value.Replace(',', '.'), NumberStyles.Float, CultureInfo.InvariantCulture, out var sec))
            pause = Math.Clamp(sec, 0, MaxPause);
        foreach (Match d in DoRx.Matches(t))
            foreach (var part in d.Groups[1].Value.Split(';', ',', '،'))
            {
                var bits = part.Split('=', ':');
                if (bits.Length == 2 && bits[0].Trim().Length > 0 && bits[1].Trim().Length > 0 && acts.Count < 8)
                    acts.Add((bits[0].Trim(), bits[1].Trim().ToLowerInvariant()));
            }
        string say = SayRx.Match(t) is { Success: true } sm ? Regex.Replace(sm.Groups[1].Value, @"\s+", " ").Trim() : "";
        double lip = 0;
        if (LipRx.Match(t) is { Success: true } lm
            && double.TryParse(lm.Groups[1].Value.Replace(',', '.'), NumberStyles.Float, CultureInfo.InvariantCulture, out var shift))
            lip = Math.Round(Math.Clamp(shift, -MaxLip, MaxLip), 3);
        if (ShotRx.IsMatch(t) || PauseRx.IsMatch(t) || DoRx.IsMatch(t) || SayRx.IsMatch(t) || LipRx.IsMatch(t))
            t = Regex.Replace(LipRx.Replace(SayRx.Replace(DoRx.Replace(PauseRx.Replace(ShotRx.Replace(t, " "), " "), " "), " "), " "), @"\s+", " ").Trim();
        return new LineShot(t, shot, target, pause, acts, say, lip);
    }

    /// <summary>"[stand=Name:left, Other:30]" → (name as written, -100 … 100).</summary>
    public static List<(string Name, double At)> ParseStand(string? value)
    {
        var list = new List<(string, double)>();
        foreach (var part in (value ?? "").Split(',', '،', ';'))
        {
            int cut = part.LastIndexOfAny(new[] { ':', '=' });
            if (cut <= 0) continue;
            var name = part[..cut].Trim();
            var where = part[(cut + 1)..].Trim().Replace(" ", "").Replace("-left", "left").Replace("-right", "right");
            if (name.Length == 0) continue;
            if (Places.TryGetValue(where, out var at)) list.Add((name, at));
            else if (double.TryParse(where.TrimEnd('%'), NumberStyles.Float, CultureInfo.InvariantCulture, out var n)) list.Add((name, Math.Clamp(n, -100, 100)));
        }
        return list;
    }

    /// <summary>The words the voice reads for a line: its "say it as" spelling when one was written, else the line -
    /// and in both the 📖 My words spellings. The lip-sync follows the same words.</summary>
    public static string SpokenText(Line line) => MyWords.Spoken(line.Say.Length > 0 ? line.Say : line.Text);

    /// <summary>
    /// 👄 Moves the mouth shapes of the lines whose mouth timing was corrected by hand ("{lip:…}"): every shape that
    /// starts inside such a line (and the closing of the mouth just after it) comes that much earlier / later.
    /// Returns how many lines were moved; the cue file is rewritten in place.
    /// </summary>
    public static int ShiftMouth(string cueFile, IEnumerable<Line> lines)
    {
        var moved = lines.Where(l => Math.Abs(l.LipShift) >= 0.005 && l.End > l.Start).ToList();
        if (moved.Count == 0 || !File.Exists(cueFile)) return 0;
        var root = System.Text.Json.Nodes.JsonNode.Parse(File.ReadAllText(cueFile))!.AsObject();
        if (root["mouthCues"] is not System.Text.Json.Nodes.JsonArray cues) return 0;
        var list = cues.Select(c => (Start: c!["start"]!.GetValue<double>(), End: c["end"]?.GetValue<double>() ?? 0, Value: c["value"]?.GetValue<string>() ?? "X")).ToList();
        for (int i = 0; i < list.Count; i++)
        {
            var c = list[i];
            var line = moved.FirstOrDefault(l => c.Start >= l.Start - 0.02 && c.Start <= l.End + 0.25);
            if (line is null) continue;
            list[i] = (Math.Max(0, c.Start + line.LipShift), c.End, c.Value);
        }
        // in time order again, each shape lasting until the next one starts
        list = list.OrderBy(c => c.Start).ToList();
        var arr = new System.Text.Json.Nodes.JsonArray();
        for (int i = 0; i < list.Count; i++)
        {
            double end = i + 1 < list.Count ? list[i + 1].Start : Math.Max(list[i].End, list[i].Start + 0.05);
            if (end - list[i].Start < 0.001 && i + 1 < list.Count) continue;        // swallowed by the next shape
            arr.Add(new System.Text.Json.Nodes.JsonObject { ["start"] = Math.Round(list[i].Start, 3), ["end"] = Math.Round(end, 3), ["value"] = list[i].Value });
        }
        root["mouthCues"] = arr;
        File.WriteAllText(cueFile, root.ToJsonString());
        return moved.Count;
    }

    /// <summary>What the camera of a line shows, in words (generation log).</summary>
    public static string Describe(string shot) => shot switch
    {
        "wide" => "everybody (wide)", "full" => "whole body", "medium" => "waist up", "close" => "close-up of the face",
        "ecu" => "extreme close-up", "ots" => "over the shoulder", _ => "chosen by the computer",
    };
}
