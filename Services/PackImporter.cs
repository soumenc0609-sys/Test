using System.IO.Compression;
using System.Net;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// 📦 Bring in a copyright-free pack (Asset library). The user gives the link of a pack's page - OpenGameArt, a GitHub
/// repository, a direct .zip / picture link - or the zip they downloaded themselves (itch.io does not let programs read
/// its pages). The studio
///   1. reads the page and looks for the licence: only CC0 / public domain goes in. A licence that asks for credit,
///      share-alike, or forbids passing the files on is refused, and so is a page whose licence cannot be read -
///      unless the user ticks that they checked it themselves (that is written into the asset);
///   2. downloads the files, takes only the pictures out of them (nothing else is unpacked, nothing is run);
///   3. shows the pictures; the ones the user ticks go into the library as places or objects, each with where it came
///      from and its licence in its description - by default redrawn in the studio's own style (✏ Draw our own
///      version), so none of the downloaded pixels is in a video.
/// Characters are not imported: a downloaded figure cannot speak, move its lips or do the studio's movements.
/// Nothing about the user is sent anywhere: the requests carry only the pack's own address.
/// </summary>
public static class PackImporter
{
    public sealed record Member(string Url, string Name);

    public sealed record Info(string Site, string Title, string Author, string Licence, bool LicenceOk, string Why,
        IReadOnlyList<string> Files, IReadOnlyList<Member> Members);

    private static readonly HttpClient Http = MakeClient();
    private static readonly string[] PictureExt = { ".png", ".jpg", ".jpeg", ".webp" };
    private const long MaxDownload = 400L << 20;          // one pack
    private const long MaxPicture = 40L << 20;            // one picture
    private const int MaxPictures = 600;
    private static readonly Regex TokenRx = new("^[a-f0-9]{12}$", RegexOptions.Compiled);

    private static HttpClient MakeClient()
    {
        var c = new HttpClient(new HttpClientHandler { AllowAutoRedirect = true, MaxAutomaticRedirections = 5, AutomaticDecompression = DecompressionMethods.All })
        {
            Timeout = TimeSpan.FromMinutes(10),
        };
        c.DefaultRequestHeaders.UserAgent.ParseAdd("cartoon-studio-pack-import/1.0");
        c.DefaultRequestHeaders.Accept.ParseAdd("text/html,application/json,*/*");
        return c;
    }

    /// <summary>Only public web addresses (not this PC, not the home network).</summary>
    public static Uri? PublicUrl(string? url)
    {
        if (!Uri.TryCreate((url ?? "").Trim(), UriKind.Absolute, out var u) || u.Scheme is not ("http" or "https")) return null;
        if (u.IsLoopback || u.HostNameType != UriHostNameType.Dns || !u.Host.Contains('.') || u.Host.EndsWith(".local", StringComparison.OrdinalIgnoreCase)) return null;
        return u;
    }

    private static string Plain(string html) => WebUtility.HtmlDecode(Regex.Replace(html, "<[^>]+>", " ")).Replace(' ', ' ');
    private static string Squeeze(string s) => Regex.Replace(s, @"\s+", " ").Trim();

    /// <summary>What a licence name means for a video on a monetised channel.</summary>
    public static (bool Ok, string Why) Judge(IReadOnlyCollection<string> licences)
    {
        if (licences.Count == 0) return (false, "The page does not say which licence the pack has.");
        if (licences.Any(l => Regex.IsMatch(l, @"\bCC0\b|public\s+domain|Creative\s+Commons\s+Zero|CC0-1\.0|Unlicense", RegexOptions.IgnoreCase)))
            return (true, "CC0 / public domain: free for any use, no credit needed.");
        return (false, $"Its licence is {string.Join(" / ", licences)} – not CC0. " +
                       (licences.Any(l => Regex.IsMatch(l, "SA|GPL|share", RegexOptions.IgnoreCase))
                           ? "It asks for credit and for everything made with it to carry the same licence."
                           : "It asks for credit or sets its own conditions."));
    }

    /// <summary>The licences an OpenGameArt page shows ("CC0", "CC-BY 3.0", "GPL 2.0" …), from its own licence block.</summary>
    public static List<string> OpenGameArtLicences(string html)
    {
        int at = html.IndexOf("field-name-field-art-licenses", StringComparison.Ordinal);
        if (at < 0) return new();
        var block = html[at..Math.Min(html.Length, at + 4000)];
        int end = block.IndexOf("field-name-collect", StringComparison.Ordinal);
        if (end > 0) block = block[..end];
        return Regex.Matches(block, @"class=['""]license-name['""]>\s*([^<]{2,40})<").Select(m => Squeeze(WebUtility.HtmlDecode(m.Groups[1].Value))).Distinct().ToList();
    }

    /// <summary>The files an OpenGameArt page offers (its own uploads: zips and pictures; not previews or icons).</summary>
    public static List<string> OpenGameArtFiles(string html) =>
        Regex.Matches(html, @"href=""(https?://opengameart\.org/sites/default/files/[^""?#]+\.(?:zip|png|jpe?g|webp))""", RegexOptions.IgnoreCase)
            .Select(m => WebUtility.HtmlDecode(m.Groups[1].Value))
            .Where(u => !u.Contains("/styles/") && !u.Contains("/license_images/")).Distinct().ToList();

    /// <summary>The licence an itch.io page states (its "License" row, or a link to the CC0 deed).</summary>
    public static List<string> ItchLicences(string html)
    {
        var found = new List<string>();
        var row = Regex.Match(html, @"(?is)<td>\s*License\s*</td>\s*<td>(.*?)</td>");
        if (row.Success) found.Add(Squeeze(Plain(row.Groups[1].Value)));
        else
        {
            // no licence row: what the author wrote on the page. Conditions ("do not resell or redistribute", "personal
            // use only") count before a "CC0" somewhere in the text.
            var text = Plain(Regex.Replace(html, @"(?is)<(script|style)\b.*?</\1>", " "));
            if (Regex.IsMatch(text, @"\bnot\s+(?:\w+\s+){0,3}(?:re-?sell\w*|re-?distribut\w*)|no\s+re-?distribution|personal\s+use\s+only|non-?commercial\s+(?:use|only)", RegexOptions.IgnoreCase))
                found.Add("the author's own conditions (no reselling / passing on, or personal use only)");
            else if (Regex.IsMatch(html, @"creativecommons\.org/publicdomain/zero", RegexOptions.IgnoreCase)
                     || Regex.IsMatch(text, @"\bCC0\b|Creative\s+Commons\s+Zero|public\s+domain", RegexOptions.IgnoreCase))
                found.Add("CC0 (as the page's text says)");
        }
        return found.Where(f => f.Length > 0).ToList();
    }

    /// <summary>Reads the pack's page: what it is, its licence, the files it offers.</summary>
    public static async Task<Info> CheckAsync(string url, CancellationToken ct)
    {
        var u = PublicUrl(url) ?? throw new ArgumentException("Paste the web address of the pack's page (it starts with https://).");
        var host = u.Host.ToLowerInvariant();
        var none = Array.Empty<string>();
        var nobody = Array.Empty<Member>();

        // a file itself: nothing on it says its licence
        if (Regex.IsMatch(u.AbsolutePath, @"\.(zip|png|jpe?g|webp)$", RegexOptions.IgnoreCase))
            return new Info(host, Path.GetFileName(u.AbsolutePath), "", "not stated", false,
                "This link is a file, not a page – nothing here says which licence it has.", new[] { u.ToString() }, nobody);

        if (host is "github.com" or "www.github.com")
        {
            var parts = u.AbsolutePath.Trim('/').Split('/');
            if (parts.Length < 2) throw new ArgumentException("Paste the address of the repository (github.com/owner/name).");
            using var res = await Http.GetAsync($"https://api.github.com/repos/{Uri.EscapeDataString(parts[0])}/{Uri.EscapeDataString(parts[1])}", ct);
            if (!res.IsSuccessStatusCode) throw new ArgumentException($"GitHub answered {(int)res.StatusCode} for this repository (is the address right?).");
            using var doc = JsonDocument.Parse(await res.Content.ReadAsStringAsync(ct));
            var r = doc.RootElement;
            string spdx = r.TryGetProperty("license", out var lic) && lic.ValueKind == JsonValueKind.Object && lic.TryGetProperty("spdx_id", out var id) ? id.GetString() ?? "" : "";
            string branch = r.TryGetProperty("default_branch", out var b) ? b.GetString() ?? "main" : "main";
            long kb = r.TryGetProperty("size", out var sz) && sz.TryGetInt64(out var n) ? n : 0;
            var (ok, why) = Judge(spdx.Length > 0 && spdx != "NOASSERTION" ? new[] { spdx } : none);
            if (kb * 1024 > MaxDownload) { ok = false; why = $"The repository is {kb / 1024} MB – too big to bring in whole (limit {MaxDownload >> 20} MB). Download the part you want and choose its zip."; }
            return new Info("GitHub", r.TryGetProperty("full_name", out var fn) ? fn.GetString() ?? parts[1] : parts[1],
                r.TryGetProperty("owner", out var ow) && ow.TryGetProperty("login", out var lg) ? lg.GetString() ?? "" : "",
                spdx.Length > 0 && spdx != "NOASSERTION" ? spdx : "not stated", ok, why,
                new[] { $"https://codeload.github.com/{parts[0]}/{parts[1]}/zip/refs/heads/{Uri.EscapeDataString(branch)}" }, nobody);
        }

        string html;
        HttpStatusCode status;
        using (var res = await Http.GetAsync(u, ct))
        {
            status = res.StatusCode;
            html = res.IsSuccessStatusCode ? await res.Content.ReadAsStringAsync(ct) : "";
        }
        var title = Squeeze(Plain(Regex.Match(html, @"(?is)<title>(.*?)</title>").Groups[1].Value));

        if (host.EndsWith("opengameart.org"))
        {
            if (html.Length == 0) throw new ArgumentException($"OpenGameArt answered {(int)status} for this page.");
            title = Regex.Replace(title, @"\s*\|\s*OpenGameArt\.org\s*$", "");
            var licences = OpenGameArtLicences(html);
            if (licences.Count == 0)
            {
                // a collection: a list of many pieces, each with its own licence - the user picks one of them
                var members = Regex.Matches(html, @"<a href=""(/content/[a-z0-9][a-z0-9-]{2,120})""[^>]*>([^<]{2,100})</a>")
                    .Select(m => new Member("https://opengameart.org" + m.Groups[1].Value, Squeeze(WebUtility.HtmlDecode(m.Groups[2].Value))))
                    .Where(m => !m.Url.TrimEnd('/').Equals(u.ToString().TrimEnd('/'), StringComparison.OrdinalIgnoreCase))
                    .GroupBy(m => m.Url).Select(g => g.First()).Take(400).ToList();
                return new Info("OpenGameArt", title, "", "each piece has its own", false,
                    members.Count > 0 ? $"This page is a collection of {members.Count} pieces, each with its own licence. Choose one of them below." : "No pack was found on this page.",
                    none, members);
            }
            var (ok, why) = Judge(licences);
            var author = Squeeze(Plain(Regex.Match(html, @"(?is)field-name-author-submitter.{0,600}?<a[^>]*>(.*?)</a>").Groups[1].Value));
            var files = OpenGameArtFiles(html);
            if (ok && files.Count == 0) { ok = false; why = "The page is CC0, but no zip or picture to download was found on it."; }
            return new Info("OpenGameArt", title, author, string.Join(" / ", licences), ok, why, files, nobody);
        }

        if (host.EndsWith(".itch.io") || host == "itch.io")
        {
            if (html.Length == 0)
                return new Info("itch.io", u.AbsolutePath.Trim('/'), host.Split('.')[0], "could not be read", false,
                    $"itch.io does not let programs read its pages (it answered {(int)status}). Open the page in your browser, check that it says CC0, download the pack there and choose the zip here.",
                    none, nobody);
            var licences = ItchLicences(html);
            var (ok, why) = Judge(licences);
            return new Info("itch.io", Regex.Replace(title, @"\s+by\s+.*$", ""), host.Split('.')[0], licences.Count > 0 ? string.Join(" / ", licences) : "not stated on the page", false,
                (ok ? "The page says CC0. " : why + " ") + "itch.io gives its files only through its own download button: download the pack in your browser and choose the zip here.",
                none, nobody) with { LicenceOk = ok };
        }

        // a shop page (a price, "add to cart"): what is sold is not copyright-free, whatever the page is called
        if (Regex.IsMatch(html, @"add[-_\s]to[-_\s]cart|woocommerce|class=""price""|buy\s+now", RegexOptions.IgnoreCase))
            return new Info(host, title.Length > 0 ? title : host, "", "a paid licence (a shop page)", false,
                "This is a shop: its items are sold under the seller's licence, they are not copyright-free.", none, nobody);
        return new Info(host, title.Length > 0 ? title : host, "", "could not be read", false,
            html.Length == 0 ? $"The page answered {(int)status}." : "The studio does not know how this site states its licences – read the licence on the page yourself.",
            none, nobody);
    }

    // ------------------------------------------------------------------ files
    private static async Task DownloadAsync(string url, string to, long budget, CancellationToken ct)
    {
        var u = PublicUrl(url) ?? throw new ArgumentException("A file of this pack has an address the studio does not download from.");
        using var res = await Http.GetAsync(u, HttpCompletionOption.ResponseHeadersRead, ct);
        if (!res.IsSuccessStatusCode) throw new ArgumentException($"A file of the pack could not be downloaded ({(int)res.StatusCode}): {Path.GetFileName(u.AbsolutePath)}");
        if (res.Content.Headers.ContentLength is { } len && len > budget) throw new ArgumentException($"The pack is bigger than {MaxDownload >> 20} MB.");
        await using var src = await res.Content.ReadAsStreamAsync(ct);
        await using var dst = File.Create(to);
        var buf = new byte[1 << 16];
        long total = 0;
        int n;
        while ((n = await src.ReadAsync(buf, ct)) > 0)
        {
            total += n;
            if (total > budget) throw new ArgumentException($"The pack is bigger than {MaxDownload >> 20} MB.");
            await dst.WriteAsync(buf.AsMemory(0, n), ct);
        }
    }

    /// <summary>Takes the pictures out of a zip: only .png / .jpg / .webp entries, each written under a new number
    /// (no name or folder of the zip is used on the disk), nothing bigger than the limits. Returns (file, name in the pack).</summary>
    public static List<(string File, string Name)> TakePictures(string zip, string toDir, int startAt, int room)
    {
        var list = new List<(string, string)>();
        using var archive = ZipFile.OpenRead(zip);
        foreach (var e in archive.Entries.OrderBy(e => e.FullName, StringComparer.OrdinalIgnoreCase))
        {
            if (list.Count >= room) break;
            var ext = Path.GetExtension(e.Name).ToLowerInvariant();
            if (e.Name.Length == 0 || !PictureExt.Contains(ext) || e.Length is 0 or > MaxPicture) continue;
            if (e.FullName.Contains("__MACOSX", StringComparison.OrdinalIgnoreCase) || e.Name.StartsWith("._", StringComparison.Ordinal)) continue;
            var target = Path.Combine(toDir, (startAt + list.Count).ToString("0000") + ext);
            using (var src = e.Open())
            using (var dst = File.Create(target))
            {
                // (the size a zip claims is not trusted: the copy itself stops at the limit)
                var buf = new byte[1 << 16];
                long total = 0;
                int n;
                while ((n = src.Read(buf, 0, buf.Length)) > 0)
                {
                    total += n;
                    if (total > MaxPicture) break;
                    dst.Write(buf, 0, n);
                }
                if (total > MaxPicture) { dst.Close(); File.Delete(target); continue; }
            }
            list.Add((target, e.FullName.Replace('\\', '/')));
        }
        return list;
    }

    /// <summary>Width, height and "has see-through parts" of a PNG, from its header (other formats: unknown).</summary>
    public static (int W, int H, bool Alpha) PngInfo(string file)
    {
        try
        {
            using var fs = File.OpenRead(file);
            var h = new byte[26];
            if (fs.Read(h, 0, 26) < 26 || h[0] != 0x89 || h[1] != 0x50) return (0, 0, false);
            int w = (h[16] << 24) | (h[17] << 16) | (h[18] << 8) | h[19], ht = (h[20] << 24) | (h[21] << 16) | (h[22] << 8) | h[23];
            return (w, ht, h[25] is 4 or 6);
        }
        catch (IOException) { return (0, 0, false); }
    }

    private static string NiceName(string entry)
    {
        var n = Path.GetFileNameWithoutExtension(entry);
        n = Regex.Replace(Regex.Replace(n, @"[_\-.]+", " "), @"(?<=[a-z])(?=[A-Z])", " ");
        n = Squeeze(Regex.Replace(n, @"[^\p{L}\p{M}\p{N} ]", " "));
        if (n.Length > 40) n = n[..40].Trim();
        return n.Length >= 2 ? char.ToUpperInvariant(n[0]) + n[1..] : "Picture";
    }

    public sealed record ImportOne(int Index, string? Type, string? Name, bool Redraw);

    public static void Map(WebApplication app)
    {
        string Root(StudioPaths p) => Path.Combine(p.WorkDir, "packs");
        static bool Local(HttpContext http)
        {
            var ip = http.Connection.RemoteIpAddress;
            return ip is null || IPAddress.IsLoopback(ip) || ip.Equals(http.Connection.LocalIpAddress);
        }

        // 1. the page of a pack: what it is, its licence, whether it may come in
        app.MapPost("/api/assets/pack/check", async (Dictionary<string, string> body, HttpContext http, CancellationToken ct) =>
        {
            if (!Local(http)) return Results.StatusCode(403);
            try
            {
                var info = await CheckAsync(body.TryGetValue("url", out var u) ? u : "", ct);
                return Results.Ok(new
                {
                    site = info.Site, title = info.Title, author = info.Author, licence = info.Licence, ok = info.LicenceOk, why = info.Why,
                    files = info.Files.Select(f => Path.GetFileName(new Uri(f).AbsolutePath)), members = info.Members.Select(m => new { url = m.Url, name = m.Name }),
                });
            }
            catch (ArgumentException ex) { return Results.BadRequest(new { error = ex.Message }); }
            catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException) { return Results.BadRequest(new { error = "The page could not be reached: " + ex.Message }); }
        });

        // 2. download (or take the zip the user chose), unpack the pictures, list them
        app.MapPost("/api/assets/pack/open", async (HttpRequest http, StudioPaths paths, CancellationToken ct) =>
        {
            if (!Local(http.HttpContext)) return Results.StatusCode(403);
            if (!http.HasFormContentType) return Results.BadRequest(new { error = "Expected form data." });
            var size = http.HttpContext.Features.Get<Microsoft.AspNetCore.Http.Features.IHttpMaxRequestBodySizeFeature>();
            if (size is { IsReadOnly: false }) size.MaxRequestBodySize = MaxDownload + (1 << 20);
            IFormCollection form;
            try { form = await http.ReadFormAsync(new Microsoft.AspNetCore.Http.Features.FormOptions { MultipartBodyLengthLimit = MaxDownload + (1 << 20) }, ct); }
            catch (Exception ex) when (ex is InvalidDataException or BadHttpRequestException) { return Results.BadRequest(new { error = $"The file is too big ({MaxDownload >> 20} MB at most)." }); }
            var url = form["url"].ToString().Trim();
            var file = form.Files["file"];
            bool checkedByUser = form["confirm"].ToString() is "1" or "true" or "on";
            if (url.Length == 0 && file is not { Length: > 0 }) return Results.BadRequest(new { error = "Paste the link of the pack's page, or choose the zip you downloaded." });

            // (packs nobody finished are cleared away after a day)
            try
            {
                if (Directory.Exists(Root(paths)))
                    foreach (var old in Directory.GetDirectories(Root(paths)).Where(d => Directory.GetCreationTimeUtc(d) < DateTime.UtcNow.AddDays(-1)))
                        try { Directory.Delete(old, true); } catch (IOException) { }
            }
            catch (IOException) { }

            Info? info = null;
            try
            {
                if (url.Length > 0) info = await CheckAsync(url, ct);
            }
            catch (ArgumentException ex) { return Results.BadRequest(new { error = ex.Message }); }
            catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException)
            {
                if (file is not { Length: > 0 }) return Results.BadRequest(new { error = "The page could not be reached: " + ex.Message });
            }
            bool licenceOk = info?.LicenceOk == true;
            // a licence the page states and that is not CC0 is never let in, whatever is ticked
            if (info is not null && !licenceOk && info.Licence is not ("could not be read" or "not stated" or "not stated on the page" or "each piece has its own"))
                return Results.BadRequest(new { error = $"This pack cannot come in. {info.Why}" });
            if (info is { Members.Count: > 0 }) return Results.BadRequest(new { error = info.Why });
            // (a page that only gives its files through its own download button, and no zip chosen here)
            if (file is not { Length: > 0 } && info is { Files.Count: 0 }) return Results.BadRequest(new { error = info.Why, needFile = true });
            if (!licenceOk && !checkedByUser)
                return Results.BadRequest(new
                {
                    error = (info?.Why ?? "Without the page's link the studio cannot read the licence.") +
                            " If you read the licence yourself and it is CC0 / public domain (or the pictures are your own), tick the box and try again.",
                    needConfirm = true,
                });

            var token = Guid.NewGuid().ToString("N")[..12];
            var dir = Path.Combine(Root(paths), token);
            var dl = Path.Combine(dir, "dl");
            var pics = Path.Combine(dir, "pics");
            Directory.CreateDirectory(dl);
            Directory.CreateDirectory(pics);
            try
            {
                var got = new List<(string File, string Name)>();
                if (file is { Length: > 0 })
                {
                    var ext = Path.GetExtension(file.FileName).ToLowerInvariant();
                    if (ext != ".zip" && !PictureExt.Contains(ext)) return Results.BadRequest(new { error = "Choose a .zip of the pack, or a picture (.png, .jpg, .webp)." });
                    var to = Path.Combine(dl, "upload" + ext);
                    await using (var fs = File.Create(to)) await file.CopyToAsync(fs, ct);
                    got.Add((to, Path.GetFileName(file.FileName)));
                }
                else
                {
                    long left = MaxDownload;
                    foreach (var f in info!.Files.Take(12))
                    {
                        var ext = Path.GetExtension(new Uri(f).AbsolutePath).ToLowerInvariant();
                        if (ext.Length == 0) ext = ".zip";            // (a GitHub archive link has no ending)
                        var to = Path.Combine(dl, got.Count.ToString("00") + ext);
                        await DownloadAsync(f, to, left, ct);
                        left -= new FileInfo(to).Length;
                        got.Add((to, Uri.UnescapeDataString(Path.GetFileName(new Uri(f).AbsolutePath))));
                    }
                }
                var items = new List<(string File, string Name)>();
                foreach (var (f, name) in got)
                {
                    if (items.Count >= MaxPictures) break;
                    if (Path.GetExtension(f).Equals(".zip", StringComparison.OrdinalIgnoreCase))
                    {
                        try { items.AddRange(TakePictures(f, pics, items.Count, MaxPictures - items.Count)); }
                        catch (InvalidDataException) { return Results.BadRequest(new { error = "The file is not a zip the studio can open." }); }
                    }
                    else
                    {
                        var to = Path.Combine(pics, items.Count.ToString("0000") + Path.GetExtension(f).ToLowerInvariant());
                        File.Copy(f, to, true);
                        items.Add((to, name));
                    }
                }
                try { Directory.Delete(dl, true); } catch (IOException) { }
                if (items.Count == 0) return Results.BadRequest(new { error = "There are no pictures (.png, .jpg, .webp) in this pack." });
                var licence = licenceOk ? info!.Licence : "CC0 / public domain – checked by you";
                var meta = new
                {
                    url, title = info?.Title is { Length: > 0 } t ? t : Path.GetFileNameWithoutExtension(file?.FileName ?? "Pack"), author = info?.Author ?? "",
                    site = info?.Site ?? "your file", licence,
                    items = items.Select(i => new { file = Path.GetFileName(i.File), name = i.Name }).ToList(),
                };
                await File.WriteAllTextAsync(Path.Combine(dir, "pack.json"), JsonSerializer.Serialize(meta), ct);
                return Results.Ok(new
                {
                    token, meta.title, meta.author, meta.site, licence, checkedByStudio = licenceOk, count = items.Count, more = items.Count >= MaxPictures,
                    items = items.Select((i, n) =>
                    {
                        var (w, h, alpha) = PngInfo(i.File);
                        // a wide picture without see-through parts is a place; a cut-out is an object; a long strip of
                        // equal frames is a sprite sheet (many drawings of one figure in a row) - of no use as one picture
                        bool sheet = w > 0 && h > 0 && alpha && (w >= h * 4 || h >= w * 4);
                        return new
                        {
                            index = n, name = NiceName(i.Name), path = i.Name, url = $"api/assets/pack/{token}/{n}", width = w, height = h,
                            // (a picture in a "backgrounds" folder is a place even when its file allows see-through parts)
                            suggest = sheet ? "skip" : Regex.IsMatch(i.Name, @"back(?:ground|drop)|(?:^|[/_\-])bg|parallax|landscape|scenery|sky", RegexOptions.IgnoreCase) ? "environment"
                                    : alpha ? "prop" : "environment",
                            sheet, small = w > 0 && Math.Max(w, h) < 600,
                        };
                    }),
                });
            }
            catch (ArgumentException ex)
            {
                try { Directory.Delete(dir, true); } catch (IOException) { }
                return Results.BadRequest(new { error = ex.Message });
            }
            catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException or IOException)
            {
                try { Directory.Delete(dir, true); } catch (IOException) { }
                return Results.BadRequest(new { error = "The pack could not be downloaded: " + ex.Message });
            }
        });

        // a picture of the opened pack (for the page to show)
        app.MapGet("/api/assets/pack/{token}/{n:int}", (string token, int n, StudioPaths paths) =>
        {
            if (!TokenRx.IsMatch(token)) return Results.NotFound();
            var f = Directory.Exists(Path.Combine(Root(paths), token, "pics"))
                ? Directory.GetFiles(Path.Combine(Root(paths), token, "pics"), n.ToString("0000") + ".*").FirstOrDefault() : null;
            if (f is null) return Results.NotFound();
            var ext = Path.GetExtension(f).ToLowerInvariant();
            return Results.File(f, ext == ".png" ? "image/png" : ext == ".webp" ? "image/webp" : "image/jpeg");
        });

        // 3. one ticked picture into the library (the page sends them one after the other and shows the progress)
        app.MapPost("/api/assets/pack/{token}/import", async (string token, ImportOne body, HttpContext http, StudioPaths paths, AssetImportService imports, CancellationToken ct) =>
        {
            if (!Local(http)) return Results.StatusCode(403);
            var dir = Path.Combine(Root(paths), token);
            if (!TokenRx.IsMatch(token) || !File.Exists(Path.Combine(dir, "pack.json"))) return Results.BadRequest(new { error = "This pack is not open any more – open it again." });
            using var meta = JsonDocument.Parse(await File.ReadAllTextAsync(Path.Combine(dir, "pack.json"), ct));
            var m = meta.RootElement;
            var list = m.GetProperty("items");
            if (body.Index < 0 || body.Index >= list.GetArrayLength()) return Results.BadRequest(new { error = "No such picture in this pack." });
            var item = list[body.Index];
            var file = Path.Combine(dir, "pics", item.GetProperty("file").GetString()!);
            if (!File.Exists(file)) return Results.BadRequest(new { error = "That picture is not there any more – open the pack again." });
            var type = body.Type == "environment" ? "environment" : "prop";
            var name = Squeeze(body.Name ?? "");
            if (name.Length < 2) name = NiceName(item.GetProperty("name").GetString() ?? "Picture");
            string S(string k) => m.TryGetProperty(k, out var v) ? v.GetString() ?? "" : "";
            var from = $"“{S("title")}”{(S("author").Length > 0 ? " by " + S("author") : "")}{(S("url").Length > 0 ? " (" + S("url") + ")" : "")}";
            var desc = (body.Redraw ? "✏ Drawn by the studio in its own style from a picture of " : "📦 From ") + from + $". Licence: {S("licence")}." +
                       (type == "prop" ? $" Put it in a scene: [props={name}:left]." : $" Use it as a place: [bg={name}].");
            if (desc.Length > 300) desc = desc[..300];
            try
            {
                // (no extra tags: an asset's tags are the words that bring it into a story - its name is enough)
                var r = await imports.ImportAsync(file, Path.GetFileName(file), type, name, desc, Array.Empty<string>(), ct, body.Redraw);
                return Results.Ok(new { id = r.Id, version = r.Version, name, message = r.Message });
            }
            catch (ArgumentException ex) { return Results.BadRequest(new { error = ex.Message }); }
            catch (ToolMissingException ex) { return Results.BadRequest(new { error = ex.Message }); }
        });
    }
}
