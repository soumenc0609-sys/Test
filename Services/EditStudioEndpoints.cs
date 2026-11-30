using System.Text.Json.Nodes;

namespace AnimatedVideoStudio.Services;

public sealed record EditCreateRequest(string? Name, int? Width, int? Height, double? Fps, string? FromJob);
public sealed record EditSaveRequest(JsonObject? Project, string? Label, bool? Snapshot);
public sealed record EditStillRequest(JsonObject? Project, double? T, int? W, string? Mode);
public sealed record EditRenderRequest(JsonObject? Project, string? Mode, int? Short, double? Fps, string? Codec, string? Quality, string? Name,
    double? Loudness = null, string? Frame = null, string? Profile = null, string? Encoder = null);
public sealed record EditImportJobRequest(string? JobId, double? At);
public sealed record EditLibraryRequest(string? AssetId);
public sealed record EditCopyRequest(string? JobId, int N);
public sealed record EditCharacterRequest(string? CharacterId, string? Body, string? Action, double? Seconds, bool? Talk, string? Style);
public sealed record EditTrackRequest(double T0, double T1, double X, double Y, double W, double H);
public sealed record EditMatteRequest(double T0, double T1, string? Model);
public sealed record EditAssistRequest(JsonObject? Project, string? Text, string? ClipId, double? Playhead);
public sealed record EditRenameRequest(string? Name);

/// <summary>/api/edit/… – the 🎞 Editing Studio (see <see cref="EditStudioService"/>).</summary>
public static class EditStudioEndpoints
{
    public static void MapEditStudio(this WebApplication app)
    {
        var g = app.MapGroup("/api/edit");
        static IResult Bad(string msg) => Results.BadRequest(new { error = msg });
        static IResult NoProject() => Results.NotFound(new { error = "No such editing project." });

        g.MapGet("/catalog", (EditStudioService s) => Results.Ok(EditCatalog.View(s)));

        // ⚡ which graphics-card encoders work here (?fresh=1 tests again, e.g. after a new graphics driver)
        g.MapGet("/gpu", async (bool? fresh, EditStudioService s, CancellationToken ct) =>
        {
            try { return Results.Ok(await s.GpuInfoAsync(fresh == true, ct)); }
            catch (Exception ex) when (ex is InvalidOperationException or ToolMissingException or IOException) { return Bad(ex.Message); }
        });

        g.MapGet("/projects", (EditStudioService s) => Results.Ok(s.List()));

        g.MapPost("/projects", async (EditCreateRequest body, EditStudioService s, JobStore jobs, CancellationToken ct) =>
        {
            int w = body.Width ?? 1920, h = body.Height ?? 1080;
            double fps = body.Fps ?? 30;
            string? name = body.Name;
            if (!string.IsNullOrEmpty(body.FromJob))
            {
                if (!jobs.TryGet(body.FromJob, out var job)) return Bad("No such video.");
                name ??= job.Title;
            }
            var pid = await s.CreateAsync(name, w, h, fps);
            if (string.IsNullOrEmpty(body.FromJob)) return Results.Ok(new { id = pid, project = s.Load(pid), media = s.MediaView(pid) });
            try
            {
                // a project made from a generated video: its size, frame rate and every separate part
                var imp = await s.ImportJobAsync(pid, body.FromJob, false, 0, ct);
                var p = s.Load(pid)!;
                p["settings"]!["width"] = imp["settings"]!["width"]!.DeepClone();
                p["settings"]!["height"] = imp["settings"]!["height"]!.DeepClone();
                p["settings"]!["fps"] = imp["settings"]!["fps"]!.DeepClone();
                var tracks = (JsonArray)p["tracks"]!;
                // the imported picture tracks go under the standard ones, the sound tracks replace the empty ones
                var keep = tracks.OfType<JsonObject>().Where(t => (string?)t["role"] is "overlay" or "effects" or "text").Select(t => t.DeepClone()).ToList();
                tracks.Clear();
                foreach (var t in imp["tracks"]!.AsArray().OfType<JsonObject>().Where(t => (string?)t["kind"] == "video" && (string?)t["role"] != "subtitle"))
                    tracks.Add(t.DeepClone());
                foreach (var t in keep) tracks.Add(t);
                foreach (var t in imp["tracks"]!.AsArray().OfType<JsonObject>().Where(t => (string?)t["role"] == "subtitle")) tracks.Add(t.DeepClone());
                foreach (var t in imp["tracks"]!.AsArray().OfType<JsonObject>().Where(t => (string?)t["kind"] == "audio")) tracks.Add(t.DeepClone());
                if (!tracks.OfType<JsonObject>().Any(t => (string?)t["kind"] == "audio" && (string?)t["role"] == "music"))
                    tracks.Add(EditStudioService.Track("a_music", "audio", "music", "Music", duck: true));
                if (!tracks.OfType<JsonObject>().Any(t => (string?)t["kind"] == "audio" && (string?)t["role"] == "sfx"))
                    tracks.Add(EditStudioService.Track("a_sfx", "audio", "sfx", "Sound effects"));
                p["clips"] = imp["clips"]!.DeepClone();
                p["markers"] = imp["markers"]!.DeepClone();
                await s.SaveAsync(pid, p, "Opened " + name, snapshot: true);
                return Results.Ok(new { id = pid, project = p, media = s.MediaView(pid), note = (string?)imp["note"] });
            }
            catch (Exception ex) when (ex is ArgumentException or FileNotFoundException or InvalidOperationException)
            {
                return Results.Ok(new { id = pid, project = s.Load(pid), media = s.MediaView(pid), note = "The video could not be opened: " + ex.Message });
            }
        });

        g.MapGet("/projects/{pid}", (string pid, EditStudioService s) =>
            s.Exists(pid) ? Results.Ok(new { id = pid, project = s.Load(pid), media = s.MediaView(pid), renders = s.Renders(pid) }) : NoProject());

        g.MapPut("/projects/{pid}", async (string pid, EditSaveRequest body, EditStudioService s) =>
        {
            if (!s.Exists(pid)) return NoProject();
            if (body.Project is null) return Bad("No project sent.");
            try
            {
                var n = await s.SaveAsync(pid, body.Project, body.Label, body.Snapshot ?? false);
                return Results.Ok(new { saved = DateTime.UtcNow, version = n });
            }
            catch (ArgumentException ex) { return Bad(ex.Message); }
        });

        g.MapPost("/projects/{pid}/rename", async (string pid, EditRenameRequest body, EditStudioService s) =>
            s.Exists(pid) ? Results.Ok(new { name = await s.RenameAsync(pid, body.Name ?? "") }) : NoProject());

        g.MapDelete("/projects/{pid}", (string pid, EditStudioService s) =>
        {
            if (!s.Exists(pid)) return NoProject();
            s.Delete(pid);
            return Results.Ok(new { deleted = pid });
        });

        // ---- project safety: 📦 backup, ⬆ restore, 🔗 relink
        g.MapPost("/projects/{pid}/backup", (string pid, EditStudioService s) =>
        {
            try { return Results.Ok(s.Backup(pid).View()); }
            catch (FileNotFoundException) { return NoProject(); }
        });
        g.MapGet("/projects/{pid}/backups", (string pid, EditStudioService s) => s.Exists(pid) ? Results.Ok(s.Backups(pid)) : NoProject());
        g.MapPost("/projects/restore", async (HttpRequest http, EditStudioService s, CancellationToken ct) =>
        {
            if (!http.HasFormContentType) return Bad("Send the backup file as a form upload.");
            var form = await http.ReadFormAsync(ct);
            var f = form.Files.FirstOrDefault();
            if (f is null) return Bad("No file was sent.");
            try
            {
                await using var st = f.OpenReadStream();
                var pid = await s.RestoreAsync(st, ct);
                return Results.Ok(new { id = pid, project = s.Load(pid), media = s.MediaView(pid) });
            }
            catch (ArgumentException ex) { return Bad(ex.Message); }
        }).DisableAntiforgery();
        g.MapPost("/projects/{pid}/media/{mid}/relink", async (string pid, string mid, HttpRequest http, EditStudioService s, CancellationToken ct) =>
        {
            if (!s.Exists(pid)) return NoProject();
            if (!http.HasFormContentType) return Bad("Send the file as a form upload.");
            var f = (await http.ReadFormAsync(ct)).Files.FirstOrDefault();
            if (f is null) return Bad("No file was sent.");
            try
            {
                await using var st = f.OpenReadStream();
                return Results.Ok((await s.RelinkAsync(pid, mid, f.FileName, st, ct)).View(s.UrlFor));
            }
            catch (Exception ex) when (ex is ArgumentException or FileNotFoundException or InvalidOperationException) { return Bad(ex.Message); }
        }).DisableAntiforgery();

        g.MapGet("/projects/{pid}/history", (string pid, EditStudioService s) => s.Exists(pid) ? Results.Ok(s.History(pid)) : NoProject());
        g.MapGet("/projects/{pid}/history/{n:int}", (string pid, int n, EditStudioService s) =>
            s.HistoryVersion(pid, n) is { } p ? Results.Ok(p) : Results.NotFound(new { error = "No such version." }));

        // ---- media
        g.MapPost("/projects/{pid}/media", async (string pid, HttpRequest http, EditStudioService s, CancellationToken ct) =>
        {
            if (!s.Exists(pid)) return NoProject();
            if (!http.HasFormContentType) return Bad("Send the file as a form upload.");
            var form = await http.ReadFormAsync(ct);
            var added = new List<object>();
            var errors = new List<string>();
            foreach (var f in form.Files)
            {
                if (f.Length > EditStudioService.MaxUploadBytes) { errors.Add($"{f.FileName}: larger than 1 GB."); continue; }
                try
                {
                    await using var st = f.OpenReadStream();
                    var m = await s.UploadAsync(pid, f.FileName, st, ct, form["source"] == "recording" ? "recording" : "upload");
                    added.Add(m.View(s.UrlFor));
                }
                catch (Exception ex) when (ex is ArgumentException or ToolMissingException or InvalidOperationException)
                {
                    errors.Add($"{f.FileName}: {ex.Message}");
                }
            }
            if (added.Count == 0) return Bad(errors.Count > 0 ? string.Join(" ", errors) : "No file was sent.");
            return Results.Ok(new { media = added, errors });
        }).DisableAntiforgery();

        g.MapPost("/projects/{pid}/import-job", async (string pid, EditImportJobRequest body, EditStudioService s, CancellationToken ct) =>
        {
            if (!s.Exists(pid)) return NoProject();
            try { return Results.Ok(await s.ImportJobAsync(pid, body.JobId ?? "", true, body.At ?? 0, ct)); }
            catch (Exception ex) when (ex is ArgumentException or FileNotFoundException or InvalidOperationException) { return Bad(ex.Message); }
        });

        g.MapPost("/projects/{pid}/copy", async (string pid, EditCopyRequest body, EditStudioService s, CancellationToken ct) =>
        {
            if (!s.Exists(pid)) return NoProject();
            try { return Results.Ok((await s.AddCopyAsync(pid, body.JobId ?? "", body.N, ct)).View(s.UrlFor)); }
            catch (Exception ex) when (ex is ArgumentException or FileNotFoundException or InvalidOperationException) { return Bad(ex.Message); }
        });

        g.MapPost("/projects/{pid}/library", async (string pid, EditLibraryRequest body, EditStudioService s, CancellationToken ct) =>
        {
            if (!s.Exists(pid)) return NoProject();
            try { return Results.Ok((await s.AddLibraryAsync(pid, body.AssetId ?? "", ct)).View(s.UrlFor)); }
            catch (Exception ex) when (ex is ArgumentException or FileNotFoundException or InvalidOperationException) { return Bad(ex.Message); }
        });

        g.MapPost("/projects/{pid}/character", (string pid, EditCharacterRequest body, EditStudioService s) =>
        {
            if (!s.Exists(pid)) return NoProject();
            try
            {
                return Results.Ok(s.DrawCharacter(pid, body.CharacterId, body.Body, body.Action ?? "idle", body.Seconds ?? 4, body.Talk ?? false, body.Style).View());
            }
            catch (Exception ex) when (ex is ArgumentException or FileNotFoundException) { return Bad(ex.Message); }
        });

        g.MapDelete("/projects/{pid}/media/{mid}", (string pid, string mid, EditStudioService s) =>
            s.Exists(pid) && s.RemoveMedia(pid, mid) ? Results.Ok(new { removed = mid }) : Results.NotFound(new { error = "No such media." }));

        g.MapGet("/projects/{pid}/media/{mid}/peaks", async (string pid, string mid, EditStudioService s, CancellationToken ct) =>
            s.Exists(pid) && await s.PeaksAsync(pid, mid, ct) is { } peaks ? Results.Ok(peaks) : Results.NotFound(new { error = "No sound." }));

        // ✂ a see-through copy of a picture; ?model=people|object|detail|both = 🪄 with the AI models
        g.MapPost("/projects/{pid}/media/{mid}/removebg", (string pid, string mid, string? model, EditStudioService s) =>
        {
            if (!s.Exists(pid)) return NoProject();
            try { return Results.Ok(s.RemoveBackground(pid, mid, string.IsNullOrEmpty(model) ? null : model).View()); }
            catch (Exception ex) when (ex is ArgumentException or FileNotFoundException) { return Bad(ex.Message); }
        });

        // 🪄 the AI cut-out of a video's part (made once, then any clip of it can use it)
        g.MapPost("/projects/{pid}/media/{mid}/matte", (string pid, string mid, EditMatteRequest body, EditStudioService s) =>
        {
            if (!s.Exists(pid)) return NoProject();
            try { return Results.Ok(s.MakeMatte(pid, mid, body.T0, body.T1, body.Model ?? "people").View()); }
            catch (Exception ex) when (ex is ArgumentException or FileNotFoundException) { return Bad(ex.Message); }
        });
        g.MapGet("/projects/{pid}/mattes", (string pid, EditStudioService s) => s.Exists(pid) ? Results.Ok(s.Mattes(pid)) : NoProject());

        g.MapPost("/projects/{pid}/media/{mid}/track", (string pid, string mid, EditTrackRequest body, EditStudioService s) =>
        {
            if (!s.Exists(pid)) return NoProject();
            try { return Results.Ok(s.TrackMotion(pid, mid, body.T0, body.T1, body.X, body.Y, body.W, body.H).View()); }
            catch (Exception ex) when (ex is ArgumentException or FileNotFoundException) { return Bad(ex.Message); }
        });

        // ---- preview & render
        g.MapPost("/projects/{pid}/still", async (string pid, EditStillRequest body, EditStudioService s, CancellationToken ct) =>
        {
            if (!s.Exists(pid)) return NoProject();
            var p = body.Project ?? s.Load(pid)!;
            try
            {
                var jpg = await s.StillAsync(pid, p, Math.Max(0, body.T ?? 0), body.W ?? 960, body.Mode ?? "edited", ct);
                return Results.File(jpg, "image/jpeg");
            }
            catch (Exception ex) when (ex is InvalidOperationException or ToolMissingException or IOException) { return Bad(ex.Message); }
        });

        g.MapPost("/projects/{pid}/render", (string pid, EditRenderRequest body, EditStudioService s) =>
        {
            if (!s.Exists(pid)) return NoProject();
            try
            {
                var t = s.Render(pid, body.Project ?? s.Load(pid)!, new EditStudioService.RenderOptions(body.Mode, body.Short, body.Fps, body.Codec, body.Quality, body.Name, body.Loudness, body.Frame, body.Profile, body.Encoder));
                return Results.Ok(t.View());
            }
            catch (ArgumentException ex) { return Bad(ex.Message); }
        });

        g.MapGet("/projects/{pid}/renders", (string pid, EditStudioService s) => s.Exists(pid) ? Results.Ok(s.Renders(pid)) : NoProject());
        g.MapDelete("/projects/{pid}/renders/{file}", (string pid, string file, EditStudioService s) =>
            s.DeleteRender(pid, file) ? Results.Ok(new { deleted = file }) : Results.NotFound(new { error = "No such file." }));

        g.MapGet("/projects/{pid}/tasks", (string pid, EditStudioService s) => Results.Ok(s.Tasks(pid).Select(t => t.View())));
        g.MapGet("/tasks/{tid}", (string tid, EditStudioService s) => s.GetTask(tid) is { } t ? Results.Ok(t.View()) : Results.NotFound(new { error = "No such task." }));
        g.MapPost("/tasks/{tid}/cancel", (string tid, EditStudioService s) => Results.Ok(new { cancelled = s.Cancel(tid) }));

        // ---- assistant
        g.MapPost("/assist", (EditAssistRequest body) =>
        {
            if (body.Project is null || string.IsNullOrWhiteSpace(body.Text)) return Bad("Type what you would like to change.");
            var r = EditAssistant.Interpret(body.Text, body.Project, body.ClipId, body.Playhead ?? 0);
            return Results.Ok(new { project = r.Project, done = r.Done, notes = r.Notes, understood = r.Understood });
        });
    }
}
