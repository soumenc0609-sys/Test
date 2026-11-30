using System.Text.RegularExpressions;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// 🚪 WHERE somebody comes into the picture from (2026-11-23, the user: "they should come from the left or right side …
/// wherever it is needed - mother comes from home, she should come from home only, not from the side or the middle").
///
/// People walk into a scene from the side of the picture, body turned the way they go. Out of the DOOR of the house
/// that stands in the place come: the people of the household (mother, grandmother, wife, aunt …), and anybody of whom
/// the words say so ("came out of the house", "ঘর থেকে বেরিয়ে এল", "घर से बाहर आई"). They go back in through it too.
/// Rules and word lists - no AI. The renderer uses the door only where the painted place has a house (the village).
/// </summary>
public static class Entrances
{
    private const RegexOptions Opt = RegexOptions.IgnoreCase | RegexOptions.CultureInvariant | RegexOptions.Compiled;

    /// <summary>The people who are at home when the story is in the village: they come out of the house.</summary>
    private static readonly Regex Household = new(
        @"\b(?:mother|mom|mum|mummy|mamma|mama|ma|grandmother|grandma|granny|wife|aunt|aunty|auntie|housewife|daughter-in-law|bride)\b" +
        @"|(?<![\p{L}\p{M}])(?:মা|মায়ের|আম্মা|ঠাকুমা|ঠাকুরমা|দিদিমা|দিদা|ঠাম্মা|বউ|বৌ|স্ত্রী|গিন্নি|কাকিমা|পিসিমা|মাসিমা|জেঠিমা|বৌদি|বউদি)(?![\p{L}\p{M}])" +
        @"|(?<![\p{L}\p{M}])(?:माँ|मां|माता|अम्मा|दादी|नानी|पत्नी|बहू|चाची|मौसी|बुआ|भाभी|काकी)(?![\p{L}\p{M}])", Opt);

    /// <summary>"came out of the house", "from inside", "ঘর থেকে", "घर से बाहर": told of whoever comes.</summary>
    private static readonly Regex FromTheHouse = new(
        @"\b(?:(?:came|comes|coming|stepped|ran|rushed|walked|hurried) out(?: of (?:the|his|her|their) (?:house|hut|home|room|kitchen|cottage))?|from (?:the |his |her |their )?(?:house|hut|home|kitchen|inside)|out of (?:the|his|her|their) (?:house|hut|home|door))\b" +
        @"|(?:ঘর|ঘরের ভিতর|ঘরের ভেতর|বাড়ি|বাড়ির ভিতর|বাড়ির ভেতর|ভিতর|ভেতর|রান্নাঘর|দরজা দিয়ে)\s*(?:থেকে|দিয়ে)?\s*(?:বেরিয়ে|বের হয়ে|বেরোল|বেরোলেন|বাইরে এ)" +
        @"|(?:घर|अंदर|भीतर|रसोई|झोपड़ी|दरवाज़े|दरवाजे)\s+से\s+(?:बाहर\s+)?(?:आई|आया|आए|निकल|बाहर)", Opt);

    /// <summary>"home" = through the door of the house in the place; null = from the side of the picture.</summary>
    public static string? Via(string? name, string? charBase, string? sceneWords)
    {
        if (Catalog.IsAnimal(charBase ?? "")) return null;
        name ??= "";
        if (Household.IsMatch(name)) return "home";
        var text = sceneWords ?? "";
        if (text.Length == 0 || name.Length == 0) return null;
        // the words say it of this one: their name stands in the same sentence as "came out of the house"
        foreach (var sentence in Regex.Split(text, @"(?<=[.!?।॥])\s+"))
            if (FromTheHouse.IsMatch(sentence) && (sentence.Contains(name, StringComparison.OrdinalIgnoreCase)
                                                   || StoryToScenes.SameName(name, sentence) || Household.IsMatch(sentence) && Household.IsMatch(name)))
                return "home";
        return null;
    }
}
