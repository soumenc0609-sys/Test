using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

public sealed class CleanupRequest
{
    public List<string>? What { get; set; }
}

/// <summary>
/// 🧹 ⚙ Settings → Clean up: the files the studio keeps on this PC, by kind, with their size - and deleting a kind.
/// Nothing that a running or waiting video needs is touched. Your characters, your imported files, your recordings,
/// your voices and your saved keys are never part of a clean-up.
/// </summary>
public static class Cleanup
{
    public sealed record Kind(string Id, string Label, string Detail, int Files, long Bytes);

    private static string Data(string root, params string[] parts) => Path.Combine(new[] { root, "App_Data" }.Concat(parts).ToArray());

    private static (int Files, long Bytes) Size(string dir, Func<string, bool>? keep = null)
    {
        int n = 0;
        long b = 0;
        try
        {
            if (!Directory.Exists(dir)) return (0, 0);
            foreach (var f in Directory.EnumerateFiles(dir, "*", SearchOption.AllDirectories))
            {
                if (keep is not null && keep(f)) continue;
                try { b += new FileInfo(f).Length; n++; } catch (IOException) { /* just gone */ }
            }
        }
        catch (Exception) { /* unreadable folder: shown as empty */ }
        return (n, b);
    }

    private static bool Busy(JobStore jobs, string id) =>
        jobs.TryGet(id, out var j) && j.Status is JobStatus.Running or JobStatus.Queued;

    // the work folders of videos that are not being made (and not the import / listen folders in use)
    private static IEnumerable<string> IdleWork(JobStore jobs, StudioPaths paths) =>
        !Directory.Exists(paths.WorkDir) ? Enumerable.Empty<string>()
            : Directory.EnumerateDirectories(paths.WorkDir).Where(d => Path.GetFileName(d) is not "import" && !Busy(jobs, Path.GetFileName(d)));

    public static List<Kind> Kinds(string root, JobStore jobs, StudioPaths paths)
    {
        var list = new List<Kind>();
        void Add(string id, string label, string detail, (int Files, long Bytes) s) => list.Add(new Kind(id, label, detail, s.Files, s.Bytes));
        Add("logs", "📄 Log files of your videos", "One text file per video (what was asked, what was understood, every step). Videos stay.",
            Size(Data(root, "logs")));
        var finished = jobs.All().Where(j => j.Status is not (JobStatus.Running or JobStatus.Queued)).ToList();
        long videoBytes = 0;
        int videoFiles = 0;
        try
        {
            foreach (var f in Directory.Exists(paths.OutputDir) ? Directory.EnumerateFiles(paths.OutputDir, "*", SearchOption.AllDirectories) : Enumerable.Empty<string>())
            {
                var name = Path.GetFileName(f);
                if (finished.Any(j => name.StartsWith(j.Id, StringComparison.Ordinal))) { videoBytes += new FileInfo(f).Length; videoFiles++; }
            }
        }
        catch (Exception) { /* shown as empty */ }
        Add("videos", $"🎬 All finished videos ({finished.Count})", "Every video in “My videos” that is not being made right now – the video files, subtitles and pictures. This cannot be undone after an hour.",
            (videoFiles, videoBytes));
        var work = IdleWork(jobs, paths).Select(d => Size(d)).ToList();
        Add("work", "🧰 Left-over working files", "Frames, voice files and plans of videos that are finished, failed or were stopped. Finished videos stay.",
            (work.Sum(w => w.Files), work.Sum(w => w.Bytes)));
        Add("cache", "⚡ Drawing cache", "Painted places kept to draw the next video faster. They are painted again when needed.", Size(Data(root, "cache")));
        Add("scenes", "🏞 Scenes kept in the gallery", "The scenes the studio added to the Asset Library after videos (their entries and small pictures).",
            Size(Data(root, "previews", "scenes")));
        Add("pictures", "📎 Pictures attached to lines", "Every picture you attached to a dialogue line, with its cartoon drawing and reading. Lines that still name one are shown without it.",
            Size(Data(root, "linepics")));
        Add("tests", "🧪 Comparison and test files", "Side-by-side comparisons, voice samples and other test output (App_Data/compare).", Size(Data(root, "compare")));
        // 💾 the bigger things that were not on this list before (2026-11-21: App_Data had grown past 7 GB and the
        // largest folders could not be removed from the portal)
        var backups = Backups(root).Select(d => Size(d)).ToList();
        Add("backups", $"🗄 Old safety copies ({backups.Count})", "Copies of your characters, assets and the drawing cache that the studio made before an earlier big clean-up (App_Data/backup-…). " +
            "Only needed if you want to go back to how things were then. ⚠ Cannot be brought back once deleted.", (backups.Sum(b => b.Files), backups.Sum(b => b.Bytes)));
        Add("references", "🌐 Reference pictures from the internet", "The free-licence pictures looked at for places (never shown in a video). They are fetched again when a story needs them.",
            Size(Data(root, "references")));
        var exports = Exports(jobs, paths).Select(d => Size(d)).ToList();
        Add("exports", "📦 Layer exports for editing", "The separate layers and packages made for the Editing Studio / DaVinci Resolve (…​.render, .resolve) and the videos' recycle bin. The finished videos stay; an export can be made again.",
            (exports.Sum(x => x.Files), exports.Sum(x => x.Bytes)));
        Add("previews", "🖼 Preview pictures", "Small preview pictures of scenes and places you tried. They are drawn again when you preview. (The scenes kept in the gallery are a kind of their own above.)",
            Size(Data(root, "previews"), f => InFolder(f, Data(root, "previews", "scenes"))));
        Add("models", "🎧 Listening models", "The speech models downloaded for “Video → script”, “Copy a video” and dictation, and the background-removal models of the Editing Studio. " +
            "They are downloaded again (internet needed) the next time one of those is used.",
            Plus(Size(Data(root, "whisper-models")), Size(Data(root, "matting-models"))));
        return list.OrderByDescending(k => k.Bytes).ToList();
    }

    private static (int Files, long Bytes) Plus((int Files, long Bytes) a, (int Files, long Bytes) b) => (a.Files + b.Files, a.Bytes + b.Bytes);

    private static bool InFolder(string file, string dir) =>
        Path.GetFullPath(file).StartsWith(Path.GetFullPath(dir).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase);

    private static IEnumerable<string> Backups(string root) =>
        Directory.Exists(Data(root)) ? Directory.EnumerateDirectories(Data(root), "backup-*") : Enumerable.Empty<string>();

    // the export folders beside the finished videos (not those of a video being made)
    private static IEnumerable<string> Exports(JobStore jobs, StudioPaths paths) =>
        !Directory.Exists(paths.OutputDir) ? Enumerable.Empty<string>()
            : Directory.EnumerateDirectories(paths.OutputDir).Where(d => Path.GetExtension(d) is ".render" or ".resolve" or ".trash"
                                                                         && !Busy(jobs, Path.GetFileNameWithoutExtension(d)));

    private static bool AnyBusy(JobStore jobs) => jobs.All().Any(j => j.Status is JobStatus.Running or JobStatus.Queued);

    private static int DeleteFolders(IEnumerable<string> dirs)
    {
        int n = 0;
        foreach (var d in dirs.ToList())
            try { Directory.Delete(d, true); n++; } catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { /* in use: stays */ }
        return n;
    }

    private static int Empty(string dir, Func<string, bool>? keep = null)
    {
        int n = 0;
        if (!Directory.Exists(dir)) return 0;
        foreach (var f in Directory.EnumerateFiles(dir, "*", SearchOption.AllDirectories).ToList())
        {
            if (keep is not null && keep(f)) continue;
            try { File.Delete(f); n++; } catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { /* in use: stays */ }
        }
        foreach (var d in Directory.EnumerateDirectories(dir, "*", SearchOption.AllDirectories).OrderByDescending(d => d.Length).ToList())
            try { if (!Directory.EnumerateFileSystemEntries(d).Any()) Directory.Delete(d); } catch (Exception) { /* stays */ }
        return n;
    }

    /// <summary>Deletes one kind; returns what was done in words (null = unknown kind).</summary>
    public static string? Run(string what, string root, JobStore jobs, StudioPaths paths, AssetLibrary lib, CharacterStore chars)
    {
        switch (what)
        {
            case "logs":
                return $"📄 {Empty(Data(root, "logs"))} log file(s) deleted.";
            case "videos":
            {
                int n = 0;
                foreach (var j in jobs.All().Where(j => j.Status is not (JobStatus.Running or JobStatus.Queued)).Select(j => j.Id).ToList())
                    if (jobs.Delete(j)) n++;
                return $"🎬 {n} video(s) deleted (a video being made right now was left alone).";
            }
            case "work":
            {
                int n = 0;
                foreach (var d in IdleWork(jobs, paths).ToList())
                    try { Directory.Delete(d, true); n++; } catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { /* in use */ }
                return $"🧰 Working files of {n} video(s) deleted.";
            }
            case "cache":
                // (a video being drawn reads its painted places from here)
                if (AnyBusy(jobs)) return "⚡ The drawing cache was left alone: a video is being made right now. Clean it when the video is ready.";
                return $"⚡ {Empty(Data(root, "cache"))} cached file(s) deleted.";
            case "backups":
            {
                int n = DeleteFolders(Backups(root)), left = Backups(root).Count();
                return $"🗄 {n} old safety cop{(n == 1 ? "y" : "ies")} deleted." + (left > 0 ? $" {left} could not be removed (a file in it is in use)." : "");
            }
            case "references":
                if (AnyBusy(jobs)) return "🌐 The reference pictures were left alone: a video is being made right now.";
                return $"🌐 {Empty(Data(root, "references"))} reference picture file(s) deleted.";
            case "exports":
                return $"📦 {DeleteFolders(Exports(jobs, paths))} export folder(s) deleted.";
            case "previews":
                return $"🖼 {Empty(Data(root, "previews"), f => InFolder(f, Data(root, "previews", "scenes")))} preview file(s) deleted.";
            case "models":
                if (AnyBusy(jobs)) return "🎧 The listening models were left alone: something is being made right now.";
                return $"🎧 {Empty(Data(root, "whisper-models")) + Empty(Data(root, "matting-models"))} model file(s) deleted.";
            case "scenes":
            {
                int n = lib.ArchiveSource("scene");
                Empty(Data(root, "previews", "scenes"));
                return $"🏞 {n} kept scene(s) taken out of the gallery.";
            }
            case "pictures":
                return $"📎 {Empty(Data(root, "linepics"))} attached-picture file(s) deleted.";
            case "tests":
                return $"🧪 {Empty(Data(root, "compare"))} comparison / test file(s) deleted.";
            case "builtins":
            {
                int n = chars.BringBackBuiltins();
                lib.SyncCharacters(chars);
                int m = lib.RestoreBuiltins();
                return $"↺ {n} built-in character(s) and {m} built-in gallery entr{(m == 1 ? "y" : "ies")} are back.";
            }
            default:
                return null;
        }
    }

}
