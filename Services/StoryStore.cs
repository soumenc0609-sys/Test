using System.Text.Json;
using System.Text.RegularExpressions;

namespace AnimatedVideoStudio.Services;

/// <summary>A saved example story (your own) shown with the example buttons above the storyboard.</summary>
public sealed class SavedStory
{
    public string Id { get; set; } = "";
    public string Title { get; set; } = "";
    public string Language { get; set; } = "";
    public string Narrator { get; set; } = "";
    public string Script { get; set; } = "";
    /// <summary>Per-video looks (JSON object by character name), kept with the story.</summary>
    public string Looks { get; set; } = "";
    public DateTime SavedUtc { get; set; }
}

/// <summary>
/// The example stories: which built-in examples you deleted (hidden) and your own saved stories.
/// Stored in App_Data/stories.json so they are the same in every browser.
/// </summary>
public sealed class StoryStore
{
    private sealed class Data
    {
        public List<string> Hidden { get; set; } = new();
        public List<SavedStory> Custom { get; set; } = new();
    }

    private static readonly JsonSerializerOptions Json = new() { WriteIndented = true, PropertyNameCaseInsensitive = true };
    private readonly string _file;
    private readonly object _lock = new();
    private Data _data = new();

    public StoryStore(IWebHostEnvironment env)
    {
        var dir = Path.Combine(env.ContentRootPath, "App_Data");
        Directory.CreateDirectory(dir);
        _file = Path.Combine(dir, "stories.json");
        try
        {
            if (File.Exists(_file)) _data = JsonSerializer.Deserialize<Data>(File.ReadAllText(_file), Json) ?? new Data();
        }
        catch (JsonException)
        {
            _data = new Data();
        }
    }

    public object Get()
    {
        lock (_lock) return new { hidden = _data.Hidden.ToList(), custom = _data.Custom.OrderByDescending(s => s.SavedUtc).ToList() };
    }

    public SavedStory Save(SavedStory s)
    {
        s.Title = (s.Title ?? "").Trim();
        if (s.Title.Length == 0) throw new ArgumentException("Give the story a title first.");
        if (s.Title.Length > 80) s.Title = s.Title[..80];
        if (string.IsNullOrWhiteSpace(s.Script)) throw new ArgumentException("The story is empty.");
        if (s.Script.Length > 60_000 || (s.Looks?.Length ?? 0) > 50_000) throw new ArgumentException("The story is too long to save.");
        s.Language = Regex.IsMatch(s.Language ?? "", "^[a-z]{2}-[A-Z]{2}$") ? s.Language! : "";
        s.Narrator = Catalog.VoiceIds.Contains(s.Narrator ?? "") ? s.Narrator! : "";
        s.Looks ??= "";
        s.SavedUtc = DateTime.UtcNow;
        lock (_lock)
        {
            // same title = update that story
            var old = _data.Custom.FirstOrDefault(x => x.Title.Equals(s.Title, StringComparison.CurrentCultureIgnoreCase));
            s.Id = old?.Id ?? "s" + Guid.NewGuid().ToString("N")[..10];
            if (old is not null) _data.Custom.Remove(old);
            _data.Custom.Add(s);
            Write();
        }
        return s;
    }

    /// <summary>Deletes one of your stories, or hides a built-in example.</summary>
    public bool Delete(string id)
    {
        lock (_lock)
        {
            int n = _data.Custom.RemoveAll(x => x.Id == id);
            if (n == 0)
            {
                if (!Regex.IsMatch(id, "^[a-z0-9]{1,20}$")) return false;
                if (!_data.Hidden.Contains(id)) _data.Hidden.Add(id);
            }
            Write();
            return true;
        }
    }

    /// <summary>"↺ Undo": shows one hidden built-in example again</summary>
    public bool Unhide(string id)
    {
        lock (_lock)
        {
            if (!_data.Hidden.Remove(id)) return false;
            Write();
            return true;
        }
    }

    /// <summary>"↺ Undo": one of your saved examples back (same id and date as before it was deleted)</summary>
    public void PutBack(SavedStory s)
    {
        lock (_lock)
        {
            _data.Custom.RemoveAll(x => x.Id == s.Id || x.Title == s.Title);
            _data.Custom.Add(s);
            Write();
        }
    }

    public void RestoreBuiltins()
    {
        lock (_lock)
        {
            _data.Hidden.Clear();
            Write();
        }
    }

    private void Write()
    {
        var tmp = _file + ".tmp";
        File.WriteAllText(tmp, JsonSerializer.Serialize(_data, Json));
        File.Move(tmp, _file, true);
    }
}
