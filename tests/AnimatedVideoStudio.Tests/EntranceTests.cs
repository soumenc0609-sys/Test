using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>🚪 2026-11-23, the user: "they should come from the left or right side … mother comes from home, she should
/// come from home only". The household comes out of the house door; so does anybody the words say came out of it;
/// everybody else walks in from the side of the picture.</summary>
public sealed class EntranceTests
{
    [Theory]
    [InlineData("Mother")]
    [InlineData("মা")]
    [InlineData("ঠাকুমা")]
    [InlineData("माँ")]
    [InlineData("दादी")]
    [InlineData("Raju's wife")]
    public void The_household_comes_out_of_the_house(string name) => Assert.Equal("home", Entrances.Via(name, "woman", "Raju stood in the yard."));

    [Theory]
    [InlineData("Raju", "Raju came out of the house and looked at the sky.")]
    [InlineData("রাজু", "রাজু ঘর থেকে বেরিয়ে এল।")]
    [InlineData("राजू", "राजू घर से बाहर आया।")]
    public void Who_the_words_bring_out_of_the_house_comes_through_the_door(string name, string words) =>
        Assert.Equal("home", Entrances.Via(name, "boy", words));

    [Theory]
    [InlineData("Raju", "boy", "Raju walked up to the old man.")]
    [InlineData("Farmer", "man", "The farmer came from the field.")]
    [InlineData("Dog", "dog", "The dog came out of the house.")]
    public void Everybody_else_comes_from_the_side(string name, string charBase, string words) => Assert.Null(Entrances.Via(name, charBase, words));
}
