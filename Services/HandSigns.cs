using System.Text.RegularExpressions;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// ✋ WHICH HAND SIGN A SPOKEN LINE IS SAID WITH (word lists, no AI).
///
/// People do not only open a palm or raise a finger while they talk: "চুপ!" is said with a finger on the lips, "থামো!"
/// with the flat hand held up, "এদিকে এসো" with a beckoning hand, "শাবাশ!" with a thumb up, and somebody who says "তিনটে"
/// shows three fingers. The sign goes into plan.json on the line ("sign"); the renderer makes it on the first
/// phrase of the line instead of a gesture chosen by chance.
///
/// Signs: quiet | stop | come | thumb | one | two | three | four | five.   Empty = no special sign.
/// A number is only shown when it stands as a count ("তিনটে", "three days") - never inside another word ("তিনি").
/// </summary>
public static class HandSigns
{
    private const RegexOptions Opt = RegexOptions.IgnoreCase | RegexOptions.CultureInvariant | RegexOptions.Compiled;
    private const string B = @"(?<![\p{L}\p{M}])";          // not inside a word (before)
    private const string E = @"(?![\p{L}\p{M}])";           // … (after)
    // what a Bengali number carries when it counts something
    private const string Bn = @"(?:টি|টা|টে|টো|জন|খানা|খানি|দিন|বার|বছর|মাস|টাকা)?";

    private static readonly (string Sign, Regex Rx)[] Rules =
    {
        ("quiet", new Regex(B + @"(?:quiet|silence|hush|shh+|be\s+silent)" + E + @"|" + B + @"চুপ|" + B + @"শ্‌?শ্‌?শ|" + B + @"चुप|" + B + @"खामोश", Opt)),
        ("stop", new Regex(B + @"(?:stop|halt|wait|hold\s+on)" + E + @"|" + B + @"থাম|" + B + @"দাঁড়া[ওন]|" + B + @"সবুর|" + B + @"रुको|" + B + @"रुक\s+जा|" + B + @"ठहर", Opt)),
        ("come", new Regex(B + @"(?:come\s+here|come\s+on|come\s+closer|come\s+with\s+me)" + E + @"|এদিকে\s+(?:এসো|আয়|আসুন)|কাছে\s+(?:এসো|আয়|আসুন)|" + B + @"इधर\s+आ|" + B + @"पास\s+आ", Opt)),
        ("thumb", new Regex(B + @"(?:well\s+done|bravo|very\s+good|excellent|great\s+job)" + E + @"|" + B + @"[শস]াবাশ|" + B + @"বাহ্?" + E + @"|" + B + @"शाबाश|" + B + @"वाह" + E, Opt)),
        ("five", new Regex(B + @"five" + E + @"|" + B + @"পাঁচ" + Bn + E + @"|" + B + @"पा[ँं]च" + E, Opt)),
        ("four", new Regex(B + @"four" + E + @"|" + B + @"চার" + Bn + E + @"|" + B + @"चार" + E, Opt)),
        ("three", new Regex(B + @"three" + E + @"|" + B + @"তিন" + Bn + E + @"|" + B + @"तीन" + E, Opt)),
        ("two", new Regex(B + @"two" + E + @"|" + B + @"(?:দুই|দুটো|দুটি|দুটা|দু['’]?জন|দু['’]?দিন|দু['’]?বার)" + E, Opt)),
        ("one", new Regex(B + @"(?:only\s+one|just\s+one|one\s+thing)" + E + @"|" + B + @"একটাই|" + B + @"একটিমাত্র|" + B + @"একটা\s+কথা|" + B + @"एक\s+ही" + E + @"|" + B + @"एक\s+बात" + E, Opt)),
    };

    /// <summary>The sign the words of a spoken line ask for, or "" (the earliest one in the line wins).</summary>
    public static string Of(string? text)
    {
        if (string.IsNullOrWhiteSpace(text)) return "";
        var t = Regex.Replace(text.Normalize(System.Text.NormalizationForm.FormC), @"\[[^\]]*\]|\{[^}]*\}", " ");
        string best = "";
        int at = int.MaxValue;
        foreach (var (sign, rx) in Rules)
        {
            var m = rx.Match(t);
            if (m.Success && m.Index < at) { at = m.Index; best = sign; }
        }
        return best;
    }
}
