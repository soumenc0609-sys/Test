namespace AnimatedVideoStudio.Models;

/// <summary>Settings from the "Studio" section of appsettings.json.</summary>
public sealed class StudioOptions
{
    // Tool paths. "" = find automatically (C:\Tools, Program Files, PATH). RhubarbPath "off" = don't use Rhubarb.
    public string EdgeTtsPath { get; set; } = "";
    public string BlenderPath { get; set; } = "";
    public string RhubarbPath { get; set; } = "";
    public string FfmpegPath { get; set; } = "";
    /// <summary>Where install-tools.ps1 puts Blender, ffmpeg and Rhubarb.</summary>
    public string ToolsFolder { get; set; } = @"C:\Tools";
    /// <summary>
    /// Blender extensions folder with MPFB + the MakeHuman asset packs ("Realistic people" type).
    /// "" = ToolsFolder\BlenderExtensions. Every Blender run gets it as BLENDER_USER_EXTENSIONS, so the
    /// desktop user and the IIS app pool use the same copy.
    /// </summary>
    public string BlenderExtensionsFolder { get; set; } = "";
    /// <summary>Start install-tools.ps1 when the website starts on the desktop and a required tool is missing.</summary>
    public bool AutoInstallMissingTools { get; set; } = true;
    public string GoogleTtsApiKey { get; set; } = "";
    /// <summary>Google AI Studio (Gemini) key: only kept (⚙ Settings on the page) - no feature uses it.</summary>
    public string GoogleAiStudioKey { get; set; } = "";
    /// <summary>🤖 Optional: Claude (Anthropic) API key - used only when chosen and switched on in ⚙ Settings.</summary>
    public string AnthropicApiKey { get; set; } = "";
    /// <summary>Microsoft Azure AI Speech key (free F0 tier: 500 000 characters a month). The same natural Microsoft
    /// neural voices as Edge / Clipchamp, through Microsoft's own service for commercial use.</summary>
    public string AzureSpeechKey { get; set; } = "";
    /// <summary>The Azure region the Speech resource was made in, e.g. "centralindia", "eastus".</summary>
    public string AzureSpeechRegion { get; set; } = "centralindia";
    /// <summary>🤗 Hugging Face access token (free account) - only for the "Indic Parler" natural voice engine, whose
    /// model is "gated": accept its terms once at huggingface.co/ai4bharat/indic-parler-tts, then put a Read token here.</summary>
    public string HuggingFaceToken { get; set; } = "";
    public string WorkFolder { get; set; } = "App_Data/jobs";
    public string OutputFolder { get; set; } = "App_Data/videos";
    /// <summary>auto (EEVEE, then Cycles if EEVEE fails), eevee, or cycles.</summary>
    public string RenderEngine { get; set; } = "auto";
    public bool KeepWorkFiles { get; set; }
    /// <summary>SQL Server connection string of the database Animation_DB (asset library, versions, projects, QC reports),
    /// e.g. "Server=RISHAN_PC\SQLEXPRESS;Database=Animation_DB;Integrated Security=True;TrustServerCertificate=True".
    /// Empty (or not reachable) = the SQLite file in DatabasePath is used instead.</summary>
    public string DatabaseConnection { get; set; } = "";
    /// <summary>The SQLite fallback file. Relative = inside the website folder.</summary>
    public string DatabasePath { get; set; } = "App_Data/Animation_DB.db";
    public int MaxScriptCharacters { get; set; } = 6000;
    public int BlenderTimeoutMinutes { get; set; } = 240;
    /// <summary>
    /// How many Blender processes share one video on the graphics card: 0 = automatic (for videos of 10 s or more up
    /// to Full HD: 3 for the flat cartoon types, 2 for the 3D movie / clay looks and realistic people – one process
    /// leaves a Radeon RX 550 idle while it prepares each frame), 1 = always one, 2–4 = that many.
    /// </summary>
    public int BlenderProcesses { get; set; } = 0;
}

/// <summary>What the user asked for in the form.</summary>
public sealed class VideoRequest
{
    /// <summary>🤖 This plan is for a video being made (not the page's check while typing): the optional AI story
    /// reader may be asked. It is used only when switched on in ⚙ Settings with a provider and its key.</summary>
    public bool AiDirector { get; set; }
    public string Title { get; set; } = "My cartoon";
    public string Language { get; set; } = "hi-IN";
    public string TtsEngine { get; set; } = "edge";
    public string Voice { get; set; } = "auto";
    /// <summary>Voice of "Narrator:" lines.</summary>
    public string NarratorVoice { get; set; } = "female";
    public string Character { get; set; } = "auto";
    public string Background { get; set; } = "auto";
    public string Action { get; set; } = "auto";
    public string BgColor { get; set; } = "#8ecae6";
    public string Aspect { get; set; } = "landscape";
    public string Quality { get; set; } = "fullhd";
    /// <summary>Frames per second: 24 (film / cartoon, the default), 25 (PAL TV), 30 (web / NTSC) or 60 (smooth;
    /// draws 2.5× the frames of 24).</summary>
    public int Fps { get; set; } = 24;
    /// <summary>🎞 How often the characters get a new drawing (measured on the reference videos):
    /// "auto" = like the reference of the chosen type (comic2d: every 2nd frame = 12 drawings a second, like the
    /// hand-drawn king's-court cartoons reference4 / reference6; bangla2d and folktale2d: every frame, like
    /// reference / reference1 / reference3 / reference5), "ones" = every frame, "twos" = every 2nd frame.
    /// The camera always moves on every frame.</summary>
    public string AnimationStep { get; set; } = "auto";
    /// <summary>⚠ The black warning card at the start ("সংবিধিবদ্ধ সতর্কীকরণ" + "all characters are imaginary …"),
    /// as in the night-story references (0:00-0:20): "auto" = only for horror / ghost stories, "on", "off".</summary>
    public string Disclaimer { get; set; } = "auto";
    /// <summary>Your own text for the warning card (empty = the studio's text in the video's language).</summary>
    public string DisclaimerText { get; set; } = "";
    /// <summary>🌅 The ending, as in the night-story references (30:21 / 20:21): a sunset with pylons and the
    /// channel card. "auto" = for horror / ghost stories, "on", "off".</summary>
    public string Outro { get; set; } = "auto";
    /// <summary>🏷 Your channel's own logo (PNG with a see-through background), drawn small in one corner of every
    /// frame like every reference video. Saved once in App_Data/channel/ and used again for the next videos.</summary>
    public string? ChannelLogoPath { get; set; }
    /// <summary>Your channel's name (shown on the ending card; also as the corner mark when there is no logo).</summary>
    public string ChannelName { get; set; } = "";
    /// <summary>Corner of the logo: auto (top-left for the night stories, top-right for the bright ones - as in the
    /// references), top-left, top-right, bottom-left, bottom-right, or off.</summary>
    public string LogoCorner { get; set; } = "auto";
    /// <summary>h264 = one MP4 that plays everywhere; h265 = also an H.265 / HEVC copy (about half the file size at the
    /// same quality; not every browser plays it, so the website keeps showing the H.264 one).</summary>
    public string Codec { get; set; } = "h264";
    /// <summary>Cartoon type: toon, comic, storybook, soft3d, clay.</summary>
    public string Style { get; set; } = "bangla2d";
    public string Explanation { get; set; } = "";
    /// <summary>📌 A story from the story library (Services/StoryLibrary.cs): where it was collected from, its licence
    /// and who wrote it – written into the video's log and its credits file. Empty for your own story.</summary>
    public string StorySource { get; set; } = "";
    /// <summary>⏱ "No gaps": only a breath between two lines (0.12 s) and two scenes (0.3 s) instead of 0.3 s / 0.6 s.</summary>
    public bool TightPauses { get; set; }
    public string Script { get; set; } = "";
    public string? BackgroundImagePath { get; set; }
    /// <summary>Uploaded song (saved in the job folder).</summary>
    public string? MusicPath { get; set; }
    /// <summary>dance = the song plays in [music] scenes; background = quietly under the whole video (and loud in [music] scenes).</summary>
    public string MusicMode { get; set; } = "dance";
    /// <summary>Start the song at this second.</summary>
    public double MusicStart { get; set; }
    public int MusicVolume { get; set; } = 80;
    /// <summary>✨ Finishing touch while the MP4 is made (the DaVinci Resolve-style finish: colour, crispness, clear
    /// voices, YouTube loudness, higher-quality encode) – in the same pass, so nothing is encoded twice.</summary>
    public bool Polish { get; set; } = true;
    /// <summary>🔊 Cartoon sound effects (boing, bonk, whoosh, punch …) on the movements, mixed under the voices.</summary>
    public bool SoundEffects { get; set; } = true;
    /// <summary>🔊 The kinds of sound effect switched off by hand: steps | moves | fight | scary | sleep (SfxService.Groups).</summary>
    public List<string> SfxOff { get; set; } = new();
    /// <summary>🎶 Rhymes: "auto" = a scene whose lines rhyme gets the studio's rhyme tune; "on" = the whole video is
    /// a rhyme; "off" = never.</summary>
    public string RhymeMusic { get; set; } = "auto";
    /// <summary>🎭 Emotion in the voices: a line's tone (sad, angry, whisper …) changes its speed, pitch and loudness.</summary>
    public bool VoiceEmotion { get; set; } = true;
    /// <summary>🎙 A line you recorded yourself (⏺) is turned into the character's kind of voice (man → girl, woman → old
    /// man …) by shifting pitch and voice size - plain signal processing, the real recording stays the source.</summary>
    public bool FitRecordings { get; set; } = true;
    /// <summary>🎼 The studio's own background score under the story (composed by Renderer2D/score.py by each scene's
    /// mood - no AI, no recordings), quiet and dipping under the voices like the reference's music.</summary>
    public bool Score { get; set; } = true;
    /// <summary>🎵 The studio's music for the whole video: auto (each scene by its story), or one mood you chose - playful,
    /// happy, royal, chase, sneaky, day, evening, night, sad, tense - or off.</summary>
    public string ScoreMood { get; set; } = "auto";
    /// <summary>🎚 How loud the studio's music is, in % of its normal level (0 = none, 100 = normal, up to 250).</summary>
    public int ScoreVolume { get; set; } = 100;
    /// <summary>🎬 Separate layers for DaVinci Resolve (2D types): the background and the characters on a see-through
    /// layer as their own videos in the editing package, besides the finished picture. Needs more disk space.</summary>
    public bool Layers { get; set; }
    /// <summary>🌊 Moving water (2D types): rivers and the sea move. The wave movement is made once in Blender (3D) and
    /// drawn in the painter's own colours, so the place still matches the characters. Off: still painted water.</summary>
    public bool MovingWater { get; set; } = true;
    /// <summary>🎥 After the video: a copy with Blender depth (2.5D camera parallax) and lighting (2D types).</summary>
    public bool BlenderDepth { get; set; }
    /// <summary>Wanted length of the whole video in seconds (0 = as long as the script needs). Extra time is
    /// spread over the scenes: a calm lead-in before the first line and the characters acting after the last.</summary>
    public double TargetSeconds { get; set; }
    /// <summary>Character identity pinning (re-render "with the same characters"): character id → the exact library
    /// version this video used. These looks are drawn even if the character was changed since.</summary>
    public Dictionary<string, PinnedCharacter> PinnedCharacters { get; set; } = new(StringComparer.OrdinalIgnoreCase);
    /// <summary>The video this one re-renders (null = a new video).</summary>
    public string? RerenderOf { get; set; }
    /// <summary>🎞 The "Type of cartoon" card that was chosen, when its own sample video made the studio draw the
    /// video with the 2D engine instead (Style is then the 2D look; the colours follow this card's sample).</summary>
    public string? SampleOf { get; set; }
    /// <summary>Only one scene of <see cref="RerenderOf"/> is drawn again (with these changes); the rest of the video,
    /// the voices and the lip-sync are kept.</summary>
    public SceneChange? SceneChange { get; set; }
    /// <summary>Characters of a pasted story that are not in the library yet → their body ("Ramu" → man, "Ox" → cow).</summary>
    public Dictionary<string, string> StandIns { get; set; } = new(StringComparer.OrdinalIgnoreCase);
    /// <summary>Changes for this video only (the saved character stays as it is), by character name.</summary>
    public Dictionary<string, LookOverride> Looks { get; set; } = new(StringComparer.OrdinalIgnoreCase);
    /// <summary>Your imported places / objects / music by name, at the version current when the video was made
    /// ([bg=My farm], [props=Red cart:left]).</summary>
    public Dictionary<string, ImportedAsset> Imports { get; set; } = new(StringComparer.OrdinalIgnoreCase);
    /// <summary>The song comes from the asset library (asset id; MusicPath is then its file).</summary>
    public string? MusicAsset { get; set; }
}

/// <summary>A character's look for one video: null / empty = keep what the saved character has.</summary>
public sealed class LookOverride
{
    public string? Hair { get; set; }
    public string? HairColor { get; set; }
    public string? Outfit { get; set; }
    public string? Top { get; set; }
    public string? Bottom { get; set; }
    public string? Accent { get; set; }
    public List<string>? Extras { get; set; }
    public double? Size { get; set; }

    public bool IsEmpty => string.IsNullOrEmpty(Hair) && string.IsNullOrEmpty(HairColor) && string.IsNullOrEmpty(Outfit)
                           && string.IsNullOrEmpty(Top) && string.IsNullOrEmpty(Bottom) && string.IsNullOrEmpty(Accent)
                           && Extras is null && Size is null;
}

/// <summary>One paragraph of the script = one scene. A scene has a cast (several characters), objects and dialogue lines.</summary>
public sealed class Scene
{
    public int Index { get; set; }
    public string Background { get; set; } = "sky";
    /// <summary>Background "image": a place you imported into the asset library (its picture file and asset id).</summary>
    public string? BackgroundImage { get; set; }
    public string? BackgroundAsset { get; set; }
    /// <summary>day, evening or night</summary>
    public string Time { get; set; } = "day";
    public List<CastMember> Cast { get; set; } = new();
    public List<PropRef> Props { get; set; } = new();
    public List<Line> Lines { get; set; } = new();
    /// <summary>Minimum length of the scene in seconds (0 = as long as the dialogue). Longer = pause with movement.</summary>
    public double MinDuration { get; set; }
    /// <summary>🖼 The user's own description of this scene's picture ([show=…]); never spoken.</summary>
    public string Picture { get; set; } = "";
    /// <summary>📐 A picture attached as a reference: the drawn scene takes its time of day, light and colours from it.</summary>
    public string? ReferenceImage { get; set; }
    /// <summary>👥 "circle" = the people of the scene stand round in a ring, talking / murmuring among themselves.</summary>
    public string Formation { get; set; } = "";
    public bool AutoFormation { get; set; }
    /// <summary>🎬 Storyboard ("[stand=Name:left, Other:30]"): where a character stands, by hand - character id →
    /// -100 (far left) … 0 (middle) … 100 (far right). The others are placed by the computer.</summary>
    public Dictionary<string, double> Stand { get; set; } = new();
    /// <summary>The characters dance to the uploaded song in this scene.</summary>
    public bool Music { get; set; }
    /// <summary>🎼 "[score=sad]": the background music of THIS scene, chosen by hand on the scene card
    /// (VideoPipeline.ScoreMoods; "" = the choice for the whole video).</summary>
    public string Score { get; set; } = "";
    /// <summary>✨ What the planner chose by itself from the words of the scene (shown on the scene card).</summary>
    public bool AutoBg { get; set; }
    public bool AutoTime { get; set; }
    public List<string> AutoCast { get; set; } = new();
    public List<string> AutoProps { get; set; } = new();
    /// <summary>Beat times (video seconds) for dancing – filled in by the pipeline.</summary>
    public List<double> Beats { get; set; } = new();
    /// <summary>🎶 The scene is a rhyme / verse: it gets the studio's rhyme tune (Services/SoundDirector.cs).</summary>
    public bool Rhyme { get; set; }
    /// <summary>🌐 Reference pictures found on the internet for the sentences of this scene, redrawn as cartoon
    /// drawings: each is the place behind the characters from its moment on (Services/ReferenceFinder.cs).</summary>
    public List<RefShot> Shots { get; set; } = new();

    /// <summary>All spoken text of the scene (for logs).</summary>
    public string Text => string.Join(" ", Lines.Select(l => l.Text));

    // Filled in by the pipeline (seconds): where the scene's sound starts / ends, and the scene borders
    public double SpeechStart { get; set; }
    public double SpeechEnd { get; set; }
    public double Start { get; set; }
    public double End { get; set; }
}

/// <summary>🌐 One reference picture of a scene. Line = the spoken line whose word names it, From = where in that line
/// the word stands (0..1): the picture comes when the word is said. Line -1 = asked for by the picture box only: it
/// fills time that no spoken word claims. File = the cartoon drawing; the rest says what was searched and whose it is.</summary>
public sealed class RefShot
{
    public int Line { get; set; } = -1;
    public double From { get; set; }
    /// <summary>What the word names, in the studio's own terms: an object ("canal") or a place ("river") - the 2D
    /// drawing brings it in when the word is spoken.</summary>
    public string Thing { get; set; } = "";
    public string Place { get; set; } = "";
    public string File { get; set; } = "";
    public string Query { get; set; } = "";
    public string Text { get; set; } = "";
    public string Title { get; set; } = "";
    public string Author { get; set; } = "";
    public string Licence { get; set; } = "";
    public string Page { get; set; } = "";
    public string Source { get; set; } = "";
}

public sealed class CastMember
{
    public string Id { get; set; } = "";
    public string Action { get; set; } = "idle";
    /// <summary>👣 When this character comes into the scene: the spoken line that first names them or that they first
    /// speak (index into the scene's lines; -1 = there from the first frame - named in the picture box, or chosen
    /// by hand and never named) and where in that line the word stands (0..1; 0 for their own line).</summary>
    public int AppearLine { get; set; } = -1;
    public double AppearFrom { get; set; }
    /// <summary>🚪 Where they come into the picture from (and leave to): "home" = through the door of the house that
    /// stands in the place; null = from the side of the picture (Services/Entrances.cs).</summary>
    public string? Via { get; set; }
}

public sealed class PropRef
{
    public string Name { get; set; } = "";
    /// <summary>auto, left, right, center, front, back, far</summary>
    public string Pos { get; set; } = "auto";
    public int Count { get; set; } = 1;
    /// <summary>An object you imported (Name = "image"): its picture file, asset id and name.</summary>
    public string? Image { get; set; }
    public string? AssetId { get; set; }
    public string? Label { get; set; }
}

/// <summary>One of your imported assets as a video uses it: the exact version's file (saved with the video, so a
/// re-render draws the same picture even after a newer version was imported).</summary>
public sealed record ImportedAsset(string Id, string Type, string Name, int Version, string Path)
{
    /// <summary>🏷 The words that mean this asset: written in a scene's words they bring it in (its name and its 🔖
    /// code always do).</summary>
    public IReadOnlyList<string> Tags { get; init; } = Array.Empty<string>();
    /// <summary>🔖 Its own short code (AssetLibrary.CodeOf).</summary>
    public string Code { get; init; } = "";
}

/// <summary>🎬 What one character does during somebody else's line (storyboard).</summary>
public sealed class LineAct
{
    public string Id { get; set; } = "";
    public string Action { get; set; } = "";
    /// <summary>⏱ Where in the line's text the sentence that tells of this movement begins (characters from the start
    /// of <see cref="Line.Text"/>); -1 = not known, the movement belongs to the whole line (as before 2026-11-29).</summary>
    public int At { get; set; } = -1;
    /// <summary>⏱ Video seconds from which / up to which the movement is played, worked out from <see cref="At"/> once
    /// the voices are made (VideoPipeline.TimeActs). Null = the whole line, from its first word to its last.</summary>
    public double? Start { get; set; }
    public double? End { get; set; }
}

/// <summary>One spoken line. SpeakerId null = the narrator (nobody's mouth moves).</summary>
public sealed class Line
{
    public string? SpeakerId { get; set; }
    public string SpeakerName { get; set; } = "Narrator";
    public string Text { get; set; } = "";
    /// <summary>What the speaker does while saying this line ("" = keep the scene action).</summary>
    public string Action { get; set; } = "";
    public string Voice { get; set; } = "female";
    public int Pitch { get; set; }
    public int Rate { get; set; }
    /// <summary>🎭 how the line is said: angry, shout, excited, happy, scared, sad, calm, whisper ("" = plain).</summary>
    public string Tone { get; set; } = "";
    /// <summary>⏺ your own recorded voice for this line (id in App_Data/recordings), used instead of the made voice.</summary>
    public string? Recording { get; set; }
    /// <summary>📎 Pictures attached to this line ("{img:…}"): shown, animated, while it is spoken.</summary>
    public List<string> Images { get; set; } = new();
    /// <summary>🎥 How the camera shows the attached pictures: auto (angles), whole, in, out, left, right.</summary>
    public string ImageCamera { get; set; } = "redraw";
    /// <summary>🎬 Storyboard ("{shot:close@Name}"): the camera of this line chosen by hand - wide, full, medium, close,
    /// ecu, ots ("" = the computer chooses) - and whom it looks at (null = the speaker).</summary>
    public string Shot { get; set; } = "";
    public string? ShotTarget { get; set; }
    /// <summary>🎬 "{pause:1.5}": seconds of silence after this line (the picture holds, the people keep acting).</summary>
    public double PauseAfter { get; set; }
    /// <summary>🔔 "{snd:clap}": the sound played right after this line is spoken, chosen by hand on the line
    /// (SfxService.LineSounds; "" = none). The pause after the line is made long enough for it to be heard.</summary>
    public string SoundAfter { get; set; } = "";
    /// <summary>📝 "{sfx:walking from "আমি" to "যাই"; rest laughing}": the sounds of this line written in your own
    /// words - which sound from which word to which word (SfxService.PlanEvents reads it). "" = none.</summary>
    public string SoundPlan { get; set; } = "";
    /// <summary>🎬 "{do:Name=wave; Other=bow}": what the others do while this line is spoken.</summary>
    public List<LineAct> Acts { get; set; } = new();
    /// <summary>🔊 "{say:…}": the spelling the voice reads for this line instead of the written words ("" = as written).
    /// The subtitle keeps the line as written; the lip-sync follows what is read.</summary>
    public string Say { get; set; } = "";
    /// <summary>👄 "{lip:-0.08}": the mouth of this line by hand - seconds earlier (-) or later (+) than the computer found.</summary>
    public double LipShift { get; set; }

    // Filled in by the pipeline (seconds)
    public double Start { get; set; }
    public double End { get; set; }
    /// <summary>Head nods on the stressed syllables (video seconds).</summary>
    public List<double> Nods { get; set; } = new();
    /// <summary>🗣 When each word of the line is spoken: (place of the word in Text, video seconds), in order. Empty =
    /// not known (a voice that does not say) - then a word's moment is estimated from its place in the line.</summary>
    public List<WordTime> Words { get; set; } = new();

    /// <summary>The moment (video seconds) the part of the line at <paramref name="from"/> (0 = its start … 1 = its end) is spoken.</summary>
    public double TimeAtPart(double from)
    {
        from = Math.Clamp(from, 0, 1);
        return Words.Count == 0 || string.IsNullOrEmpty(Text) ? Start + from * (End - Start) : TimeAt((int)Math.Round(from * Text.Length));
    }

    /// <summary>The moment (video seconds) the letter at <paramref name="at"/> of Text is spoken.</summary>
    public double TimeAt(int at)
    {
        int len = Math.Max(1, (Text ?? "").Length);
        double Linear(int a) => Start + Math.Clamp(a / (double)len, 0, 1) * (End - Start);
        if (Words.Count == 0) return Linear(at);
        WordTime? before = null, after = null;
        foreach (var w in Words)
        {
            if (w.At <= at) before = w;
            else { after = w; break; }
        }
        if (before is null) return Math.Min(Words[0].T, Linear(at));
        if (after is null || after.At == before.At) return before.T;
        return before.T + (at - before.At) / (double)(after.At - before.At) * (after.T - before.T);
    }
}

/// <summary>A word of a line: where it stands in the line's text and when it is spoken (video seconds).</summary>
public sealed record WordTime(int At, double T);

/// <summary>
/// A named character from the character library. The same profile is used in every video, so the
/// character always looks and sounds the same.
/// </summary>
public sealed class CharacterProfile
{
    public string Id { get; set; } = "";
    public string Name { get; set; } = "";
    /// <summary>Body / species: boy, girl, man, woman, oldman, oldwoman, fatman, ..., dog, cow, tiger, ..., crow, parrot, ...</summary>
    public string Base { get; set; } = "boy";
    /// <summary>female, male, girl, boy, oldwoman, oldman</summary>
    public string Voice { get; set; } = "auto";
    /// <summary>Voice pitch change in Hz (-40..40) so two characters with the same voice sound different.</summary>
    public int Pitch { get; set; }
    /// <summary>Speaking speed change in % (-30..30).</summary>
    public int Rate { get; set; }
    public string Skin { get; set; } = "";
    public string Top { get; set; } = "";
    public string Bottom { get; set; } = "";
    public string Accent { get; set; } = "";
    public string HairColor { get; set; } = "";
    public string Outfit { get; set; } = "";
    public string Hair { get; set; } = "";
    public List<string> Extras { get; set; } = new();
    public double Size { get; set; } = 1.0;
    /// <summary>cartoon (big head) or realistic (normal head)</summary>
    public string Proportion { get; set; } = "cartoon";
    public string Description { get; set; } = "";
    /// <summary>Usual face: neutral, happy, sad, angry, serious, scared (realistic people keep this expression).</summary>
    public string Mood { get; set; } = "";
    /// <summary>
    /// Use the whole person from the (whole-body) photo – their own body, clothes and face – instead of a drawn body.
    /// Needs Photo; used by the 2D story-cartoon style.
    /// </summary>
    public bool BodyPhoto { get; set; }
    /// <summary>Set when the photo has a whole-body cut-out (read only, for the page).</summary>
    public string? BodyUrl { get; set; }
    /// <summary>Uploaded face photo (id of a PNG in App_Data/charphotos) – shown as the face. "" = cartoon face.</summary>
    public string Photo { get; set; } = "";
    /// <summary>Your own 3D model (a .glb / .gltf / .fbx in App_Data/charmodels, e.g. rigged in Mixamo): used instead of
    /// the drawn body in the 3D types. "" = the drawn character.</summary>
    public string Model { get; set; } = "";
    public string? PhotoUrl { get; set; }
    /// <summary>Comes with the website (can be edited; "reset" restores the original).</summary>
    public bool Builtin { get; set; }
    /// <summary>A built-in character that the user changed.</summary>
    public bool Modified { get; set; }
    public string? PreviewUrl { get; set; }

    public CharacterProfile Clone()
    {
        var c = (CharacterProfile)MemberwiseClone();
        c.Extras = Extras.ToList();
        return c;
    }
}

public enum JobStatus { Queued, Running, Completed, Failed, Stopped }

public sealed class VideoJob
{
    private readonly object _lock = new();

    /// <summary>the job whose work is running on this thread (so started tools can be paused / stopped with it)</summary>
    public static readonly AsyncLocal<VideoJob?> Current = new();

    /// <summary>"Stop": cancels the job and ends its running tools</summary>
    [System.Text.Json.Serialization.JsonIgnore]
    public CancellationTokenSource Cancel { get; } = new();

    /// <summary>tools (Blender, ffmpeg, edge-tts, Python) running for this job right now</summary>
    [System.Text.Json.Serialization.JsonIgnore]
    public System.Collections.Concurrent.ConcurrentDictionary<int, System.Diagnostics.Process> Running { get; } = new();

    private TaskCompletionSource _resume = NewGate(true);
    private static TaskCompletionSource NewGate(bool open)
    {
        var t = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        if (open) t.SetResult();
        return t;
    }

    public bool Paused { get; set; }
    public bool StopRequested => Cancel.IsCancellationRequested;

    // ---- time: working time without pauses, and the time-left estimate
    /// <summary>seconds spent making the video (pauses not counted); saved with finished videos</summary>
    public double ActiveSeconds { get; set; }
    private DateTime? _started, _pausedSince;
    private double _pausedTotal;
    private readonly List<(double T, int P)> _samples = new();

    private double ActiveNowUnsafe()
    {
        // finished: the time is fixed (it kept counting up after the video was ready)
        if (_started is null || Status is JobStatus.Completed or JobStatus.Failed or JobStatus.Stopped) return ActiveSeconds;
        var now = DateTime.UtcNow;
        double paused = _pausedTotal + (_pausedSince is { } ps ? (now - ps).TotalSeconds : 0);
        return Math.Max(0, (now - _started.Value).TotalSeconds - paused);
    }

    /// <summary>
    /// Seconds left. Before the drawing starts the earlier steps (voices) are much quicker than the drawing, so the
    /// estimate comes from your earlier videos of the same type and quality (<paramref name="secondsPerVideoSecond"/>);
    /// while drawing it comes from how fast this video really goes (last 3 minutes), blended in smoothly.
    /// </summary>
    private double? EtaUnsafe(double? secondsPerVideoSecond)
    {
        if (Status != JobStatus.Running || _started is null) return null;
        double t = ActiveNowUnsafe();
        int p = Progress;
        const int drawFrom = 28;

        double? fromHistory = secondsPerVideoSecond is > 0 && DurationSeconds > 0
            ? Math.Max(5, secondsPerVideoSecond.Value * DurationSeconds - t) : null;

        double? fromSpeed = null;
        if (p >= drawFrom && p < 100)
        {
            (double T, int P)? from = null;
            foreach (var s in _samples)
                if (s.T >= t - 180 && s.P < p) { from = s; break; }
            if (from is null || p - from.Value.P < 2)
                foreach (var s in _samples)
                    if (s.P >= drawFrom && s.P < p) { from = s; break; }
            if (from is { } f && t - f.T >= 15)
            {
                double rate = (p - f.P) / (t - f.T);
                if (rate > 0) fromSpeed = (100 - p) / rate;
            }
        }

        if (fromSpeed is null) return fromHistory;
        if (fromHistory is null) return fromSpeed;
        double w = Math.Clamp((p - drawFrom) / 25.0, 0, 1);
        double blended = w * fromSpeed.Value + (1 - w) * fromHistory.Value;
        // joining into MP4 runs at another speed than the drawing: earlier videos know better how long it takes
        return p >= 92 ? Math.Max(blended, fromHistory.Value) : blended;
    }

    /// <summary>Freezes the running tools (they use no processor / graphics card while paused).</summary>
    public bool Pause()
    {
        lock (_lock)
        {
            if (Paused || Status is not (JobStatus.Running or JobStatus.Queued) || StopRequested) return false;
            Paused = true;
            if (_started != null) _pausedSince = DateTime.UtcNow;   // a pause before the start is not working time
            _resume = NewGate(false);
            AddLogUnsafe("⏸ Paused by you.");
        }
        foreach (var p in Running.Values) Services.ProcessControl.SuspendTree(p);
        return true;
    }

    public bool Resume()
    {
        TaskCompletionSource gate;
        lock (_lock)
        {
            if (!Paused) return false;
            Paused = false;
            if (_pausedSince is { } ps) _pausedTotal += (DateTime.UtcNow - ps).TotalSeconds;
            _pausedSince = null;
            gate = _resume;
            AddLogUnsafe("▶ Continued.");
        }
        foreach (var p in Running.Values) Services.ProcessControl.ResumeTree(p);
        gate.TrySetResult();
        return true;
    }

    public bool Stop()
    {
        lock (_lock)
        {
            if (Status is not (JobStatus.Running or JobStatus.Queued) || StopRequested) return false;
            AddLogUnsafe("⏹ Stop requested by you.");
        }
        if (Paused) Resume();   // let the frozen tools end properly
        Cancel.Cancel();
        return true;
    }

    /// <summary>waits here while the job is paused</summary>
    public Task WaitIfPausedAsync(CancellationToken ct)
    {
        Task t;
        lock (_lock) t = _resume.Task;
        return t.IsCompleted ? Task.CompletedTask : t.WaitAsync(ct);
    }

    public void MarkStopped()
    {
        lock (_lock)
        {
            ActiveSeconds = ActiveNowUnsafe();
            Status = JobStatus.Stopped;
            Paused = false;
            Step = "Stopped";
            Detail = "";
            FinishedUtc = DateTime.UtcNow;
            AddLogUnsafe("Stopped – the video was not finished.");
        }
    }

    public string Id { get; set; } = "";
    public string Title { get; set; } = "";
    public DateTime CreatedUtc { get; set; }
    public DateTime? FinishedUtc { get; set; }
    public JobStatus Status { get; set; }
    public int Progress { get; set; }
    public string Step { get; set; } = "Waiting in queue";
    public string Detail { get; set; } = "";
    public List<string> Log { get; set; } = new();
    public string? VideoUrl { get; set; }
    public string? SubtitleUrl { get; set; }
    public string? ThumbnailUrl { get; set; }
    public string? Error { get; set; }
    public double DurationSeconds { get; set; }
    public int SceneCount { get; set; }
    public string? EngineUsed { get; set; }
    /// <summary>Quality report result (Phase 8): pass | warn | fail, and its one-line summary.</summary>
    public string? QcOverall { get; set; }
    public string? QcSummary { get; set; }
    /// <summary>The H.265 / HEVC copy (when asked for).</summary>
    public string? HevcUrl { get; set; }
    /// <summary>How often this video was picked up again after the website restarted while making it.</summary>
    public int Recoveries { get; set; }
    public VideoRequest Request { get; set; } = new();

    /// <summary>The website is shutting down while this video is made: it waits in the queue again and continues
    /// when the website starts (its work folder - voices, drawn frames - is kept).</summary>
    public void MarkInterrupted()
    {
        lock (_lock)
        {
            ActiveSeconds = ActiveNowUnsafe();
            Status = JobStatus.Queued;
            Paused = false;
            Step = "Waiting – continues when the website starts again";
            Detail = "";
            AddLogUnsafe("The website stopped while this video was being made – it continues when the website starts again.");
        }
    }

    /// <summary>Picked up again after a restart (see <see cref="MarkInterrupted"/>).</summary>
    public void MarkRecovered()
    {
        lock (_lock)
        {
            Recoveries++;
            Status = JobStatus.Queued;
            Paused = false;
            Progress = 0;
            Step = "Waiting in queue (continues after the restart)";
            Detail = "";
            AddLogUnsafe("↻ The website restarted – this video is made again; the voices and the frames drawn so far are reused where possible.");
        }
    }

    public void Update(int progress, string step, string detail = "")
    {
        lock (_lock)
        {
            if (Status is JobStatus.Stopped) return;
            Status = JobStatus.Running;
            if (_started is null)
            {
                _started = DateTime.UtcNow;
                if (Paused) _pausedSince = _started;   // paused while it was waiting in the queue
            }
            int newP = Math.Clamp(progress, 0, 100);
            if (_samples.Count == 0 || _samples[^1].P != newP)
            {
                _samples.Add((ActiveNowUnsafe(), newP));
                if (_samples.Count > 300) _samples.RemoveAt(0);
            }
            Progress = newP;
            Detail = detail;
            if (Step != step)
            {
                Step = step;
                AddLogUnsafe(step);
            }
        }
    }

    public void AddLog(string line)
    {
        lock (_lock) AddLogUnsafe(line);
    }

    public void Fail(string error)
    {
        lock (_lock)
        {
            ActiveSeconds = ActiveNowUnsafe();
            Status = JobStatus.Failed;
            Paused = false;
            Error = error;
            Step = "Failed";
            Detail = "";
            FinishedUtc = DateTime.UtcNow;
            AddLogUnsafe("ERROR: " + error);
        }
    }

    public void Complete()
    {
        lock (_lock)
        {
            ActiveSeconds = ActiveNowUnsafe();
            Status = JobStatus.Completed;
            Progress = 100;
            Step = "Finished";
            Detail = "";
            FinishedUtc = DateTime.UtcNow;
            AddLogUnsafe("Video ready.");
        }
    }

    /// <param name="secondsPerVideoSecond">from your earlier videos of the same kind (for the time-left estimate)</param>
    public JobView ToView(bool fullLog, double? secondsPerVideoSecond = null)
    {
        lock (_lock)
        {
            double? eta = EtaUnsafe(secondsPerVideoSecond);
            return new JobView(Id, Title, CreatedUtc, FinishedUtc, Status.ToString(), Progress, Step, Detail,
                fullLog ? Log.ToList() : Log.TakeLast(6).ToList(),
                VideoUrl, SubtitleUrl, ThumbnailUrl, Error, Math.Round(DurationSeconds, 1), SceneCount,
                EngineUsed, Request.Language, Request.Quality, Request.Aspect, Paused, StopRequested,
                Math.Round(ActiveNowUnsafe()), eta is { } e ? Math.Round(e) : null, QcOverall, QcSummary,
                HevcUrl, Request.Fps, Recoveries);
        }
    }

    private void AddLogUnsafe(string line)
    {
        Log.Add($"{DateTime.Now:HH:mm:ss}  {line}");
        if (Log.Count > 400) Log.RemoveAt(0);
        // 📄 … and into the video's log file, which stays when the video is deleted (App_Data/logs/generation)
        AnimatedVideoStudio.Services.GenerationLog.Line(Id, line);
    }
}

public sealed record JobView(
    string Id, string Title, DateTime CreatedUtc, DateTime? FinishedUtc, string Status, int Progress,
    string Step, string Detail, List<string> Log, string? VideoUrl, string? SubtitleUrl, string? ThumbnailUrl,
    string? Error, double DurationSeconds, int SceneCount, string? EngineUsed,
    string Language, string Quality, string Aspect, bool Paused, bool Stopping,
    double ElapsedSeconds, double? RemainingSeconds, string? QcOverall = null, string? QcSummary = null,
    string? HevcUrl = null, int Fps = 24, int Recoveries = 0);

public sealed record Opt(string Id, string Label);

/// <summary>POST /api/story/retell: a script ("Name: line" per line) and its language (bn-IN / hi-IN / en-…)</summary>
public sealed record RetellRequest(string? Script, string? Language);
/// <summary>⏳ something the website is working on (shown in the header tray, found again after a refresh)</summary>
public sealed record RunningTask(string Kind, string Id, string Title, int Percent, string Message, string Tab);
public sealed record VoiceUpdate(string? Name, string? Kind);
public sealed record VoiceTry(string? Text, string? As, string? Language);

/// <summary>One character's identity frozen at a library version (spec = the saved look + voice of that version).</summary>
public sealed record PinnedCharacter(int Version, string SpecJson);

/// <summary>POST /api/jobs/{id}/rerender: "same" = the exact character versions the video used, "latest" = today's looks.</summary>
public sealed record RerenderRequest(string? Characters);

/// <summary>POST /api/jobs/{id}/assist/apply: the findings whose fixes go into the new copy.</summary>
public sealed record AssistApplyRequest(List<string>? Ids);

/// <summary>POST /api/jobs/{id}/resolve-open: the colour preset to put on every clip (null = none).</summary>
public sealed record ResolveOpenRequest(string? Preset);

/// <summary>POST /api/assets/archive: take an imported file out of the library (or bring it back).</summary>
public sealed record AssetArchiveRequest(string? Id, bool Archived = true);

/// <summary>POST /api/assets/rename: give a character or one of your imported files another name.</summary>
public sealed record AssetRenameRequest(string? Id, string? Name);

/// <summary>POST /api/jobs/{id}/compare: a reference name ("reference3") or "style:folktale2d"; empty = the
/// references of the video's own cartoon type.</summary>
public sealed record CompareStart(string? Reference);

/// <summary>POST /api/story/draft: a story written as prose → a storyboard.</summary>
public sealed record StoryDraftRequest(string? Text, string? Language, bool Narrator = false);

/// <summary>
/// POST /api/jobs/{id}/scenes/{n}/rerender: what to change in one scene (null / empty = keep). The dialogue, its timing
/// and the character versions stay the same (a new line would change the length of the whole video).
/// </summary>
public sealed class SceneChange
{
    /// <summary>0-based scene index.</summary>
    public int Scene { get; set; }
    public string? Background { get; set; }
    public string? Time { get; set; }
    /// <summary>character id → its movement in this scene (walk, run, dance, sit …)</summary>
    public Dictionary<string, string>? Actions { get; set; }
    /// <summary>The scene's objects in the script's [props=…] form ("tree*2:left, well"); "-" = no objects.</summary>
    public string? Props { get; set; }
    /// <summary>👄 The mouth shapes of this scene set by hand (Services/MouthEdit.cs): every shape from the scene's start
    /// to its end, times in seconds from the start of the video. null = the mouth timing stays as it is.</summary>
    public List<AnimatedVideoStudio.Services.MouthCue>? Mouth { get; set; }
}

/// <summary>POST /api/assets/lock: lock (approve) or unlock an asset's identity.</summary>
public sealed record AssetLockRequest(string? Id, bool Locked);

/// <summary>DaVinci Resolve Studio automation: action open | render, optional LUT name, .drx grade file, render preset</summary>
public sealed record ResolveStudioRequest(string? Action, string? Lut, string? Drx, string? Preset);
