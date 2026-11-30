using System.Text.Json;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// 🏷 The channel's own brand: its logo (drawn small in a corner of every frame, as every reference video carries its
/// channel's mark) and its name (on the ending card). Uploaded once with a video and kept in App_Data/channel/, so the
/// next videos use it again without a new upload. Only your own logo is used - the studio never draws another
/// channel's mark.
/// </summary>
public static class ChannelBrand
{
    private static string _dir = "";
    private static readonly object Gate = new();
    private static readonly string[] Exts = { ".png", ".jpg", ".jpeg", ".webp" };

    public static void Init(string contentRoot)
    {
        _dir = Path.Combine(contentRoot, "App_Data", "channel");
        Directory.CreateDirectory(_dir);
    }

    private static string InfoPath => Path.Combine(_dir, "channel.json");

    /// <summary>The saved logo file, or null.</summary>
    public static string? LogoPath
    {
        get
        {
            if (string.IsNullOrEmpty(_dir)) return null;
            return Exts.Select(e => Path.Combine(_dir, "logo" + e)).FirstOrDefault(File.Exists);
        }
    }

    /// <summary>The saved channel name ("" when none).</summary>
    public static string Name
    {
        get
        {
            try
            {
                if (!File.Exists(InfoPath)) return "";
                using var doc = JsonDocument.Parse(File.ReadAllText(InfoPath));
                return doc.RootElement.TryGetProperty("name", out var n) ? n.GetString() ?? "" : "";
            }
            catch { return ""; }
        }
    }

    public static void SaveName(string name)
    {
        if (string.IsNullOrEmpty(_dir)) return;
        lock (Gate) File.WriteAllText(InfoPath, JsonSerializer.Serialize(new { name = name.Trim() }));
    }

    /// <summary>Saves an uploaded logo (PNG / JPG / WEBP, up to 5 MB) in place of the old one. Returns an error text or null.</summary>
    public static async Task<string?> SaveLogoAsync(IFormFile file, CancellationToken ct = default)
    {
        var ext = Path.GetExtension(file.FileName).ToLowerInvariant();
        if (!Exts.Contains(ext)) return "The channel logo must be a PNG, JPG or WEBP picture (PNG with a see-through background looks best).";
        if (file.Length > 5 * 1024 * 1024) return "The channel logo is larger than 5 MB.";
        lock (Gate)
            foreach (var e in Exts)
            {
                var old = Path.Combine(_dir, "logo" + e);
                if (File.Exists(old)) File.Delete(old);
            }
        await using var fs = File.Create(Path.Combine(_dir, "logo" + ext));
        await file.CopyToAsync(fs, ct);
        return null;
    }

    public static void DeleteLogo()
    {
        lock (Gate)
            foreach (var e in Exts)
            {
                var old = Path.Combine(_dir, "logo" + e);
                if (File.Exists(old)) File.Delete(old);
            }
    }

    /// <summary>GET /api/channel, POST /api/channel (name and / or logo), DELETE /api/channel/logo.</summary>
    public static void Map(WebApplication app)
    {
        app.MapGet("/api/channel", () => Results.Ok(new { hasLogo = LogoPath is not null, name = Name }));
        app.MapPost("/api/channel", async (HttpRequest http) =>
        {
            if (!http.HasFormContentType) return Results.BadRequest(new { error = "Expected form data." });
            var form = await http.ReadFormAsync();
            if (form.ContainsKey("channelName"))
            {
                var n = form["channelName"].ToString().Trim();
                SaveName(n.Length > 60 ? n[..60] : n);
            }
            if (form.Files["channelLogo"] is { Length: > 0 } f && await SaveLogoAsync(f) is { } err)
                return Results.BadRequest(new { error = err });
            return Results.Ok(new { hasLogo = LogoPath is not null, name = Name });
        });
        app.MapDelete("/api/channel/logo", () => { DeleteLogo(); return Results.Ok(new { hasLogo = false, name = Name }); });
    }

    /// <summary>The corner the logo goes in: the night stories carry their mark top-left (reference, reference1),
    /// the bright folk tales and the comic cartoons top-right (reference3, reference5).</summary>
    public static string CornerFor(string corner, string style) => corner switch
    {
        "auto" => style == "bangla2d" ? "top-left" : "top-right",
        _ => corner,
    };
}
