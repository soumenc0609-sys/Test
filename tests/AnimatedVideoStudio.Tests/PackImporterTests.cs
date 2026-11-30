using System.IO.Compression;
using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>📦 Packs from the internet: only CC0 / public domain comes in, and only pictures are taken out of a zip.
/// No test here goes on the internet.</summary>
public class PackImporterTests
{
    [Theory]
    [InlineData("CC0", true)]
    [InlineData("CC0-1.0", true)]
    [InlineData("Creative Commons Zero v1.0 Universal", true)]
    [InlineData("CC-BY 3.0", false)]
    [InlineData("CC-BY-SA 4.0", false)]
    [InlineData("GPL 3.0", false)]
    [InlineData("the author's own conditions (no reselling / passing on, or personal use only)", false)]
    public void Only_cc0_is_let_in(string licence, bool ok) => Assert.Equal(ok, PackImporter.Judge(new[] { licence }).Ok);

    [Fact]
    public void A_piece_offered_under_several_licences_comes_in_when_one_of_them_is_cc0()
    {
        Assert.True(PackImporter.Judge(new[] { "CC-BY 3.0", "CC0" }).Ok);
        Assert.False(PackImporter.Judge(new[] { "CC-BY 3.0", "GPL 2.0" }).Ok);
        Assert.False(PackImporter.Judge(Array.Empty<string>()).Ok);           // no licence stated: not let in
    }

    [Fact]
    public void An_opengameart_page_is_read_for_its_licence_and_files()
    {
        const string html = """
            <div class="field field-name-field-art-licenses"><div class="field-label">License(s):&nbsp;</div><div class="field-items">
            <div class='license-icon'><a href='http://creativecommons.org/licenses/by/3.0/'><img src='https://opengameart.org/sites/default/files/license_images/cc-by.png'><div class='license-name'>CC-BY 3.0</div></a></div>
            <div class='license-icon'><a href='http://creativecommons.org/publicdomain/zero/1.0/'><div class='license-name'>CC0</div></a></div></div></div>
            <div class="field field-name-collect"><div class='license-name'>GPL 9</div></div>
            <a href="https://opengameart.org/sites/default/files/styles/medium/public/preview.png">preview</a>
            <a href="https://opengameart.org/sites/default/files/town.png">town.png</a>
            <a href="https://opengameart.org/sites/default/files/layers.zip">layers.zip</a>
            <a href="https://opengameart.org/sites/default/files/song.ogg">song.ogg</a>
            """;
        Assert.Equal(new[] { "CC-BY 3.0", "CC0" }, PackImporter.OpenGameArtLicences(html));      // (not what stands in the other blocks)
        Assert.Equal(new[] { "https://opengameart.org/sites/default/files/town.png", "https://opengameart.org/sites/default/files/layers.zip" },
            PackImporter.OpenGameArtFiles(html));
        Assert.Empty(PackImporter.OpenGameArtLicences("<html>a collection page</html>"));
    }

    [Fact]
    public void An_itch_page_with_conditions_is_not_cc0_even_when_it_says_free()
    {
        Assert.Contains("own conditions", PackImporter.ItchLicences("<p>Free! Feel free to use as long as you are not reselling or redistributing these assets.</p>")[0]);
        Assert.StartsWith("CC0", PackImporter.ItchLicences("<h1>Free CC0 village pack</h1><p>Use it for anything.</p>")[0]);
        Assert.Equal("Creative Commons Attribution_ShareAlike v4.0 International",
            PackImporter.ItchLicences("<table><tr><td>License</td><td><a href='x'>Creative Commons Attribution_ShareAlike v4.0 International</a></td></tr></table> CC0 is nice")[0]);
        Assert.Empty(PackImporter.ItchLicences("<p>A pack of trees.</p>"));
    }

    [Theory]
    [InlineData("http://localhost/pack.zip")]
    [InlineData("http://127.0.0.1/pack.zip")]
    [InlineData("http://192.168.1.5/pack.zip")]
    [InlineData("file:///C:/Windows/win.ini")]
    [InlineData("http://printer/pack.zip")]
    [InlineData("not a link")]
    public void Only_public_web_addresses_are_fetched(string url) => Assert.Null(PackImporter.PublicUrl(url));

    [Fact]
    public void Only_pictures_come_out_of_a_zip_under_new_names()
    {
        var dir = Path.Combine(Path.GetTempPath(), "avs-pack-" + Guid.NewGuid().ToString("N")[..8]);
        Directory.CreateDirectory(Path.Combine(dir, "out"));
        try
        {
            var zip = Path.Combine(dir, "p.zip");
            using (var z = ZipFile.Open(zip, ZipArchiveMode.Create))
            {
                void Add(string name, byte[] data) { using var s = z.CreateEntry(name).Open(); s.Write(data); }
                Add("pack/trees/oak.png", new byte[] { 1, 2, 3 });
                Add("../../evil.png", new byte[] { 4, 5 });                 // a name that points outside the folder
                Add("pack/run.exe", new byte[] { 6 });
                Add("pack/readme.txt", new byte[] { 7 });
                Add("__MACOSX/pack/._oak.png", new byte[] { 8 });
                Add("pack/empty.png", Array.Empty<byte>());
                Add("pack/sky.JPG", new byte[] { 9, 9 });
            }
            var got = PackImporter.TakePictures(zip, Path.Combine(dir, "out"), 0, 100);
            Assert.Equal(3, got.Count);
            Assert.All(got, g => Assert.StartsWith(Path.Combine(dir, "out"), Path.GetFullPath(g.File)));     // nothing lands outside
            // (numbered in the order of their names in the pack; the names themselves are not used on the disk)
            Assert.Equal(new[] { "0000.png", "0001.jpg", "0002.png" }, got.Select(g => Path.GetFileName(g.File)).OrderBy(n => n));
            Assert.Equal(3, Directory.GetFiles(Path.Combine(dir, "out")).Length);
            Assert.False(File.Exists(Path.Combine(Path.GetDirectoryName(dir)!, "evil.png")));
            Assert.Single(PackImporter.TakePictures(zip, Path.Combine(dir, "out"), 10, 1));                   // no more than there is room for
        }
        finally { try { Directory.Delete(dir, true); } catch (IOException) { } }
    }
}
