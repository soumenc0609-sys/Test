# Deploying Animated Video Studio

How to put the website on IIS – on this PC or on another Windows PC – how to update it, go back to the previous
version, back up your work, and what to check when something is wrong.

Everything runs on the PC itself: no cloud service, no subscription. Internet is only needed to download the
tools once and for the Microsoft voices (edge-tts).

## What you need

| | |
|---|---|
| Windows | 10 / 11 Pro or Windows Server (IIS is part of Windows) |
| Rights | an **Administrator** PowerShell for installing |
| Disk | ~2 GB for the tools + 1–3 GB per hour of finished video; frames of a video being made need up to a few GB temporarily |
| Processor | 4+ cores; the 2D renderer uses all of them (one Full HD frame ≈ 1 s on 6 cores) |
| SQL Server | optional – SQL Server Express is enough. Without it the library lives in a SQLite file in `App_Data` |

The installer brings everything else: the .NET 10 Hosting Bundle, Python 3.12, edge-tts, Pillow, ffmpeg, Blender
(3D types) and Rhubarb (optional).

## 1. Make the package (on the PC with the source code)

```
powershell -ExecutionPolicy Bypass -File .\make-package.ps1
powershell -ExecutionPolicy Bypass -File .\make-package.ps1 -WithReferences   # + reference videos for 📊 Compare (~380 MB)
```

No Administrator rights needed. It publishes the website (Release), adds the installer scripts and this guide, and
**checks the package**: all required files are there, no videos / databases / settings of this PC are inside,
and the published website really starts and answers with the right version (in a temporary folder, with its own
SQLite database – nothing is written to your videos or to Animation_DB). Result:
`dist\AnimatedVideoStudio-<version>.zip` (version = date and time, e.g. `2026.11.15.1830`).

Package contents:

```
app\                      the website (copied to the IIS folder)
install-on-iis.ps1        installs / updates / rolls back
backup-studio.ps1         backs up videos, characters and the database
install-tools.ps1         installs the tools (called by install-on-iis.ps1)
enable-phone-mic.ps1      https address for the microphone on phones / tabs
README-DEPLOYMENT.md      this guide
references\               (only with -WithReferences)
package.json              version
```

## 2. Install (on the target PC)

Unzip, open an **Administrator PowerShell** in the folder, then:

```
powershell -ExecutionPolicy Bypass -File .\install-on-iis.ps1
```

| Option | Default | |
|---|---|---|
| `-Port` | 8085 | http port of the site |
| `-Target` | `C:\inetpub\AnimatedVideoStudio` | IIS folder |
| `-SqlServer` / `-Database` | `.\SQLEXPRESS` / `Animation_DB` | the library database (created when missing) |
| `-UseSqlite` | | no SQL Server: the library is a file in `App_Data` |
| `-AppPoolUser` / `-AppPoolPassword` | `IIS AppPool\AnimatedVideoStudio` | run as a Windows account (e.g. so Blender may use the graphics card) |
| `-OpenFirewall` | | other PCs / phones at home may open the site |
| `-SkipTools` | | don't run the tool installer |
| `-NoHttps`, `-HttpsPort` | https on 8443 | https address for the phone microphone |

What it does, in order:

1. turns on IIS (+ Application Initialization) if needed and installs the tools (`install-tools.ps1 -WithIis`);
2. stops the site – a video being made **waits and continues after the update** (Phase 7: its voices and drawn frames are kept) –
   and keeps the running version in `<Target>.previous`;
3. copies the new version. **`App_Data` (videos, characters, stories, library) and `appsettings.Production.json`
   are never overwritten or deleted**;
4. writes this PC's settings into `appsettings.Production.json` – made once, kept on every update
   (the package's own `appsettings.json` has no database server in it);
5. app pool: no idle stop, no timed recycling, **no overlapping recycling** (two copies of the site would draw the
   same video twice), 2 minutes to stop cleanly, *AlwaysRunning* + *preload* – after a reboot, videos that were
   waiting continue without anybody opening the page;
6. gives the app pool write access to `App_Data` and a login with `db_owner` on the database;
7. copies `references\*.mp4` to `App_Data\references`;
8. starts the site and **checks it**: the page loads, the new version answers (`/api/about`), `App_Data` is
   writable, and the database really is the SQL Server one – not the SQLite fallback the site uses when the app
   pool can't log in. Any problem is printed and the script ends with exit code 1.

Then open **http://localhost:8085**. The status bar at the top shows whether every tool is found.

On **this** PC you can do steps 1 + 2 in one go:

```
powershell -ExecutionPolicy Bypass -File .\publish-to-iis.ps1 -SqlServer "RISHAN_PC\SQLEXPRESS"
```

## 3. Update

Make a new package and run `install-on-iis.ps1` from it again – same command. Settings, videos and characters
stay. A video that was being made continues after the update.

## 4. Roll back

```
powershell -ExecutionPolicy Bypass -File .\install-on-iis.ps1 -Rollback
```

puts the version from before the last update back (from `<Target>.previous`). Your data is not touched.

## 5. Back up and restore

```
powershell -ExecutionPolicy Bypass -File .\backup-studio.ps1                       # site in C:\inetpub\AnimatedVideoStudio
powershell -ExecutionPolicy Bypass -File .\backup-studio.ps1 -Site "D:\Sites\VideoStudio" -Out "F:\Backups\Studio"
```

* **Files** → `<Out>\files`: the site's `App_Data` (videos, subtitles, DaVinci packages, scene kits, characters,
  pictures, stories, quality reports, the SQLite library if used). Only new / changed files are copied after the
  first time. Left out: temporary job folders, the recycle bin, and downloaded programs / speech models.
* **Database** → `<Out>\db\Animation_DB-<date>.bak`: a full SQL Server backup (copy-only, checked after writing);
  the newest 10 are kept (`-Keep`).

Run it now and then (or as a scheduled task). **Restore:** stop the site (`Stop-WebAppPool AnimatedVideoStudio`),
copy `<Out>\files` back into `<Target>\App_Data`, in SQL Server Management Studio run
`RESTORE DATABASE [Animation_DB] FROM DISK = N'<the .bak>' WITH REPLACE`, start the site.

## 6. Remove

IIS Manager → delete the site and the app pool *AnimatedVideoStudio*; delete `<Target>` and `<Target>.previous`
(back up `App_Data` first). The tools in `C:\Tools` and the database stay until you remove them.

## Troubleshooting

| Problem | Fix |
|---|---|
| The installer says the site does not answer | Event Viewer → Windows Logs → Application (source *IIS AspNetCore Module V2*). For details set `stdoutLogEnabled="true"` in `<Target>\web.config` and look in `<Target>\logs`. |
| HTTP 500.19 / 500.30 | The .NET 10 Hosting Bundle is missing: `install-tools.ps1 -WithIis`, then `iisreset`. |
| "uses the SQLite file instead" | The app pool may not log in to SQL Server. Run the installer again as a Windows user who is SQL Server administrator, or run the three SQL lines it prints. |
| Wrong version after an update | An old worker process still ran: `iisreset`, then check http://localhost:8085/api/about (from the server itself). |
| Videos don't continue after a reboot | *Application Initialization* (Windows feature) is off – the installer turns it on; run it again. |
| Phone can't open the site | `-OpenFirewall`, and use the PC's address (`http://192.168.x.x:8085`). The microphone needs the https address (8443). |
| 📊 Compare finds no references | Put the MP4s in `<Target>\App_Data\references` (or make the package with `-WithReferences`). |
| Blender very slow under IIS | IIS can't use the graphics card as a service user; the site falls back to the processor. Use `-AppPoolUser` with your own Windows account, or the 2D types (they don't need the graphics card). |

`/api/about` (only from the server itself) shows the running version, the folder, the app pool user, the database in
use, whether `App_Data` is writable, the number of reference videos and the waiting / running videos.
