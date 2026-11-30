using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>🐾 Animal calls come from the words (2026-11-21), and everyday words that only look like a call bring none.</summary>
public sealed class AnimalSoundsTests
{
    [Theory]
    [InlineData("রাতের বেলা দূরে শিয়াল ডাকছে, হুক্কা হুয়া।", "jackal")]
    [InlineData("বিড়ালটা মিয়াও করে উঠল।", "cat")]
    [InlineData("গাছের ডালে কাক কা কা করে ডাকছে।", "crow")]
    [InlineData("পেঁচার ডাক শোনা গেল।", "owl")]
    [InlineData("The dog barked at the stranger.", "dog")]
    [InlineData("The lion roared loudly.", "lion")]
    [InlineData("Suddenly a wolf howled.", "wolf")]
    [InlineData("रात में सियार हुआ-हुआ करने लगे।", "jackal")]
    [InlineData("कुत्ता भौंकने लगा।", "dog")]
    [InlineData("शेर दहाड़ा।", "lion")]
    [InlineData("गाय रंभाने लगी।", "cow")]
    [InlineData("সাপটা ফোঁস করে উঠল।", "snake")]
    [InlineData("বাঘ গর্জন করে লাফ দিল।", "tiger")]
    [InlineData("ঘোড়া চিঁহি করে উঠল।", "horse")]
    [InlineData("ছাগল ম্যা ম্যা করছে।", "goat")]
    public void A_call_in_the_words_is_heard(string text, string animal)
    {
        var calls = AnimalSounds.CallsIn(text);
        Assert.Contains(calls, c => c.Base == animal);
    }

    [Theory]
    [InlineData("মা ডাকল, খোকা খেতে আয়।")]
    [InlineData("ডাকাত দল গ্রামে ঢুকল।")]
    [InlineData("কাকা বাজারে গেলেন। তিনি কাছে এলেন।")]
    [InlineData("ব্যাপারটা কী?")]
    [InlineData("ম্যানেজার এলেন।")]
    [InlineData("The wind howled all night.")]
    [InlineData("उसकी भौंहें तन गईं।")]
    public void Everyday_words_are_no_animal_call(string text) => Assert.Empty(AnimalSounds.CallsIn(text));

    [Fact]
    public void Every_animal_and_bird_has_a_call_and_it_is_clean()
    {
        foreach (var b in Catalog.AnimalBases.Select(o => o.Id).Concat(Catalog.BirdBases.Select(o => o.Id)))
        {
            Assert.True(AnimalSounds.CanMake(b), b);
            var snd = AnimalSounds.Synth(b, 24000, 7);
            Assert.True(snd.Length > 1000, b);
            Assert.All(snd, v => Assert.True(float.IsFinite(v) && Math.Abs(v) <= 0.5f));
        }
    }
}

/// <summary>👑 Describing words in a name (2026-11-21): "Fatty King:" is a fat king with a crown, not a plain man.</summary>
public sealed class DescribedNamesTests
{
    [Theory]
    [InlineData("Fatty King", "fatman", "king")]
    [InlineData("Faty king", "fatman", "king")]
    [InlineData("Fat King", "fatman", "king")]
    [InlineData("Chubby Raja", "fatman", "king")]
    [InlineData("মোটা রাজা", "fatman", "king")]
    [InlineData("मोटा राजा", "fatman", "king")]
    [InlineData("Old Farmer", "oldman", "farmer")]
    [InlineData("Fat Merchant", "fatman", "merchant")]
    public void The_role_is_found_and_the_body_follows_the_describing_word(string name, string body, string role)
    {
        Assert.Equal(body, StoryToScenes.BaseForRole(name));
        Assert.Equal(role, StoryToScenes.RoleKeyFor(name));
    }

    [Fact]
    public void A_name_alone_is_not_split() => Assert.Equal(("Ramu", 0), (StoryToScenes.SplitTraits("Ramu").Role, StoryToScenes.SplitTraits("Ramu").Traits.Count));
}
