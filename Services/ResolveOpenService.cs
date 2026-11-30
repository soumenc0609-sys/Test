using System.Diagnostics;
using System.Text;
using System.Text.RegularExpressions;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// "OPEN PROJECT IN DAVINCI RESOLVE": checks, prepares and opens - and says honestly what is done and what you still
/// do yourself. Steps: Resolve installed (which edition) → the editing package is there → every file the timelines
/// use exists (missing ones are named) → the colour preset LUTs are in place (and the chosen one is written for the
/// import script) → "Send to Resolve" + the import script installed → DaVinci Resolve started. The free edition can't
/// be controlled from outside, so the import is one click inside Resolve (Workspace › Scripts › Utility › Animated
/// Video Studio - import), and only Resolve itself can confirm that the project opened - the website never says so
/// before it does. Studio + the website on your desktop: the import runs automatically and is confirmed.
/// </summary>
public sealed class ResolveOpenService
{
    private readonly ResolveExportService _rx;
    private readonly EnhanceService _enhance;
    private readonly ILogger<ResolveOpenService> _log;

    public ResolveOpenService(ResolveExportService rx, EnhanceService enhance, ILogger<ResolveOpenService> log)
    {
        _rx = rx;
        _enhance = enhance;
        _log = log;
    }

    public sealed record Step(string Text, string Status);   // done | manual | failed | info

    public sealed record OpenResult(bool Ready, bool Confirmed, string? Edition, string? Version, List<Step> Steps, List<string> Missing);

    /// <summary>the media files a timeline uses (its file:// sources)</summary>
    public static List<string> MediaOf(string fcpxml)
    {
        var text = File.ReadAllText(fcpxml);
        return Regex.Matches(text, "src=\"(file:[^\"]+)\"").Select(m =>
        {
            var uri = System.Net.WebUtility.HtmlDecode(m.Groups[1].Value);
            try { return new Uri(uri).LocalPath; } catch (UriFormatException) { return uri; }
        }).Distinct(StringComparer.OrdinalIgnoreCase).ToList();
    }

    /// <summary>the files of the job's timelines that are missing (a deleted video, a moved package)</summary>
    public List<string> MissingMedia(string jobId)
    {
        var missing = new List<string>();
        foreach (var t in new[] { _rx.MainTimeline(jobId), _rx.SceneTimeline(jobId) })
            if (t is not null)
                missing.AddRange(MediaOf(t).Where(f => !File.Exists(f)));
        return missing.Distinct(StringComparer.OrdinalIgnoreCase).ToList();
    }

    /// <summary>writes the preset LUTs for ✨ Improve (App_Data/luts) and into Resolve's LUT list (when allowed)</summary>
    public (int Count, string? ResolveDir, string? Error) InstallLuts()
    {
        int n = ColorPresets.WriteAll(_enhance.LutDir);
        if (ResolveStudioService.InstallDir() is null) return (n, null, "DaVinci Resolve is not installed.");
        try
        {
            ColorPresets.WriteAll(ColorPresets.ResolveLutDir());
            return (n, ColorPresets.ResolveLutDir(), null);
        }
        catch (Exception ex) when (ex is UnauthorizedAccessException or IOException)
        {
            return (n, null, "Resolve's LUT folder may not be written by this user (" + ex.Message + ").");
        }
    }

    public OpenResult Prepare(string jobId, string? presetId)
    {
        var steps = new List<Step>();
        var (version, studio, _) = ResolveStudioService.Edition();
        var installDir = ResolveStudioService.InstallDir();
        string? edition = installDir is null ? null : studio ? "Studio" : "Free";
        bool iis = InstallerService.UnderIis;

        // 1. Resolve
        if (installDir is null)
        {
            steps.Add(new("DaVinci Resolve is not installed on this PC – install it first (🎬 DaVinci Resolve → Install).", "failed"));
            return new(false, false, null, null, steps, new());
        }
        steps.Add(new($"DaVinci Resolve {version} ({edition} edition) found.", "done"));

        // 2. the package
        if (!_rx.HasPackage(jobId))
        {
            steps.Add(new("This video has no editing package (it was made before packages existed) – re-render it once.", "failed"));
            return new(false, false, edition, version, steps, new());
        }
        var main = _rx.MainTimeline(jobId)!;
        var scenes = _rx.SceneTimeline(jobId);
        steps.Add(new($"Editing package ready: {Path.GetFileName(main)}" + (scenes is not null ? $" and {Path.GetFileName(scenes)}" : "") + ".", "done"));

        // 3. every file there
        var missing = MissingMedia(jobId);
        if (missing.Count > 0)
        {
            steps.Add(new($"{missing.Count} file(s) the timeline uses are missing: " + string.Join(", ", missing.Select(Path.GetFileName)) +
                          ". Re-render the video, or use Resolve's Relink Media.", "failed"));
            return new(false, false, edition, version, steps, missing);
        }
        steps.Add(new("Every file the timelines use is there (picture, layers, voices, music, sound effects).", "done"));

        // 4. colour preset
        var grade = Path.Combine(_rx.PackageDir(jobId), "grade.txt");
        var preset = ColorPresets.Find(presetId);
        if (preset is not null)
        {
            var (_, resolveDir, err) = InstallLuts();
            var lut = Path.Combine(resolveDir ?? _enhance.LutDir, ColorPresets.FileName(preset));
            File.WriteAllText(grade, lut, new UTF8Encoding(false));
            steps.Add(new($"Colour preset “{preset.Name}” ready" + (resolveDir is not null ? " (also in Resolve's LUT list › Animated Video Studio)" : $" – {err}") +
                          "; the import script puts it on every clip.", "done"));
        }
        else if (File.Exists(grade)) File.Delete(grade);

        // 5. send + import script
        _rx.MarkLatest(jobId);
        if (iis)
        {
            steps.Add(new("The website runs under IIS (a Windows service): it can't install the import script or start Resolve on your desktop. " +
                          "Download the import script on the 🎬 DaVinci Resolve tab once and copy it into Resolve's Scripts\\Utility folder; " +
                          "then in Resolve: File › Import › Timeline… and choose the .fcpxml in " + _rx.PackageDir(jobId) + ".", "manual"));
            return new(true, false, edition, version, steps, missing);
        }
        try
        {
            var script = _rx.InstallScript();
            steps.Add(new("Import script installed / updated in Resolve: " + script, "done"));
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or InvalidOperationException)
        {
            steps.Add(new("The import script could not be installed: " + ex.Message, "failed"));
        }

        // 6. start Resolve
        bool running = Process.GetProcessesByName("Resolve").Length > 0;
        if (!running)
        {
            try
            {
                Process.Start(new ProcessStartInfo(Path.Combine(installDir, "Resolve.exe")) { UseShellExecute = true, WorkingDirectory = installDir });
                steps.Add(new("DaVinci Resolve is starting (it takes a little while).", "done"));
            }
            catch (Exception ex) when (ex is System.ComponentModel.Win32Exception or InvalidOperationException)
            {
                steps.Add(new("DaVinci Resolve could not be started: " + ex.Message + " – start it yourself.", "manual"));
            }
        }
        else steps.Add(new("DaVinci Resolve is already open.", "done"));

        // 7. what is left - said plainly
        if (studio)
            steps.Add(new("Studio: use “Open in Resolve (Studio, automatic)” to import and confirm it without clicking in Resolve.", "info"));
        steps.Add(new("In DaVinci Resolve: open or create a project, then Workspace › Scripts › Utility › Animated Video Studio - import. " +
                      "The script puts the timelines into a bin of their own, sorts the clips, adds the scene markers" +
                      (preset is not null ? ", applies the colour preset" : "") + " and prints what it did in the Console (Workspace › Console).", "manual"));
        steps.Add(new(studio ? "Not confirmed yet – the website confirms it after the automatic import."
                             : "The free DaVinci Resolve can't tell the website that the project opened – check it in Resolve (the Edit page shows the timeline).", "info"));
        return new(true, false, edition, version, steps, missing);
    }
}
