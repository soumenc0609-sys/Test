using System.Text.Json;
using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>👄 Mouth timing set by hand: only the scene that was edited changes, the rest of the cue file stays.</summary>
public class MouthEditTests : IDisposable
{
    private readonly string _dir = Path.Combine(Path.GetTempPath(), "avs-mouth-" + Guid.NewGuid().ToString("N")[..8]);

    public MouthEditTests() => Directory.CreateDirectory(_dir);
    public void Dispose() { try { Directory.Delete(_dir, true); } catch (IOException) { } }

    private string CueFile()
    {
        // scene 1: 0-4 s, scene 2: 4-8 s, scene 3: 8-12 s
        var f = Path.Combine(_dir, "cues.json");
        File.WriteAllText(f, """
            {"metadata":{"duration":12},"report":{"summary":{"cues":9}},
             "mouthCues":[{"start":0,"end":1,"value":"X"},{"start":1,"end":1.3,"value":"D"},{"start":1.3,"end":2,"value":"B"},{"start":2,"end":5,"value":"X"},
                          {"start":5,"end":5.4,"value":"C"},{"start":5.4,"end":6,"value":"A"},{"start":6,"end":9,"value":"X"},
                          {"start":9,"end":9.5,"value":"E"},{"start":9.5,"end":12,"value":"X"}]}
            """);
        return f;
    }

    private static List<(double Start, double End, string Value)> Load(string f)
    {
        using var doc = JsonDocument.Parse(File.ReadAllText(f));
        return doc.RootElement.GetProperty("mouthCues").EnumerateArray()
            .Select(c => (c.GetProperty("start").GetDouble(), c.GetProperty("end").GetDouble(), c.GetProperty("value").GetString()!)).ToList();
    }

    [Fact]
    public void Only_the_edited_scene_changes()
    {
        var src = CueFile();
        var outFile = Path.Combine(_dir, "edited.json");
        int n = MouthEdit.Replace(src, 4, 8, new[] { new MouthCue(4, "X"), new MouthCue(4.9, "D"), new MouthCue(5.3, "F"), new MouthCue(5.9, "X") }, outFile);
        Assert.Equal(4, n);
        var cues = Load(outFile);
        // before and after the scene: as they were
        Assert.Contains((1.0, 1.3, "D"), cues);
        Assert.Contains((1.3, 2.0, "B"), cues);
        Assert.Contains((9.0, 9.5, "E"), cues);
        // inside: what was set by hand, and nothing of the old scene
        Assert.Contains((4.9, 5.3, "D"), cues);
        Assert.Contains((5.3, 5.9, "F"), cues);
        Assert.DoesNotContain(cues, c => c.Value is "C" or "A");
        // in time order, each shape lasting until the next one, no shape twice in a row
        for (int i = 1; i < cues.Count; i++)
        {
            Assert.True(cues[i].Start > cues[i - 1].Start);
            Assert.Equal(cues[i].Start, cues[i - 1].End, 3);
            Assert.NotEqual(cues[i].Value, cues[i - 1].Value);
        }
        // the rest of the file is kept; the original file is untouched
        using var doc = JsonDocument.Parse(File.ReadAllText(outFile));
        Assert.True(doc.RootElement.TryGetProperty("report", out _));
        Assert.True(doc.RootElement.GetProperty("editedByHand").GetBoolean());
        Assert.Equal(9, Load(src).Count);
    }

    [Fact]
    public void A_mouth_left_open_at_the_end_of_the_scene_is_closed_there()
    {
        var outFile = Path.Combine(_dir, "edited.json");
        MouthEdit.Replace(CueFile(), 4, 8, new[] { new MouthCue(5, "D") }, outFile);
        var cues = Load(outFile);
        Assert.Contains((5.0, 8.0, "D"), cues);
        Assert.Equal("X", cues.First(c => Math.Abs(c.Start - 8) < 0.001).Value);      // at rest when the scene ends
        Assert.Contains((9.0, 9.5, "E"), cues);
    }

    [Fact]
    public void What_the_page_sends_is_checked()
    {
        var clean = MouthEdit.Clean(new[]
        {
            new MouthCue(5.2, "D"), new MouthCue(4.5, "A"), new MouthCue(4.5, "B"),      // out of order; two at the same moment
            new MouthCue(5.6, "D"), new MouthCue(1.0, "C"), new MouthCue(99, "C"),       // the same shape again; outside the scene
        }, 4, 8);
        Assert.Equal(new[] { new MouthCue(4.5, "B"), new MouthCue(5.2, "D") }, clean);
        Assert.Throws<ArgumentException>(() => MouthEdit.Clean(new[] { new MouthCue(5, "Z") }, 4, 8));
        Assert.Throws<ArgumentException>(() => MouthEdit.Clean(new[] { new MouthCue(double.NaN, "A") }, 4, 8));
        Assert.Empty(MouthEdit.Clean(null, 4, 8));
    }

    [Fact]
    public void The_loudness_picture_follows_the_voice()
    {
        // one second of silence, one second of a loud tone, one second of a quiet tone
        const int rate = 16000;
        var data = new byte[rate * 3 * 2];
        for (int i = rate; i < rate * 3; i++)
        {
            short v = (short)(Math.Sin(i * 2 * Math.PI * 220 / rate) * (i < rate * 2 ? 20000 : 5000));
            BitConverter.GetBytes(v).CopyTo(data, i * 2);
        }
        var wav = Path.Combine(_dir, "v.wav");
        WavUtil.Write(wav, rate, 1, 16, data);
        var env = MouthEdit.Envelope(wav, 0, 3, 0.1);
        Assert.Equal(30, env.Length);
        Assert.True(env[..10].All(v => v < 0.01));
        Assert.True(env[10..20].All(v => v > 0.9));
        Assert.True(env[20..].All(v => v is > 0.2 and < 0.3));
        Assert.Equal(10, MouthEdit.Envelope(wav, 2.5, 3.5, 0.1).Length);      // past the end of the file: silence, no error
    }
}
