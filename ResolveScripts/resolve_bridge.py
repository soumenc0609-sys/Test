"""Drives DaVinci Resolve STUDIO from the website (Blackmagic's external scripting API).

The free DaVinci Resolve does not allow external scripting – there the website only makes the editing package
and the import script (Workspace > Scripts). Studio must be OPEN on this PC with
Preferences > System > General > "External scripting using" = Local.

usage:
  python resolve_bridge.py probe
  python resolve_bridge.py open   <timeline.fcpxml> <project name>
  python resolve_bridge.py render <timeline.fcpxml> <project name> <out dir> <out name>
                                  [--lut file.cube] [--drx grade.drx] [--preset "render preset"]
  python resolve_bridge.py stop     (stops the render running in Resolve – the website's ✕ Cancel)
  python resolve_bridge.py remove <project name> <timeline name>   (✕ Cancel of "open": removes that timeline)
  open / render take --name "<timeline name>" (chosen by the website, so Cancel can remove it again)
progress lines:  RESOLVE: <percent> <message>
last line:       RESULT: {json}
"""
import json
import os
import sys
import time


def say(pct, msg):
    print("RESOLVE: %d %s" % (pct, msg), flush=True)


def result(**kw):
    print("RESULT: " + json.dumps(kw), flush=True)


def connect():
    api = os.environ.get("RESOLVE_SCRIPT_API", "")
    if api:
        sys.path.append(os.path.join(api, "Modules"))
    try:
        import DaVinciResolveScript as dvr  # noqa: N813 (Blackmagic's module name)
    except ImportError as e:
        return None, "The DaVinci Resolve scripting module was not found (%s). Is DaVinci Resolve installed?" % e
    try:
        resolve = dvr.scriptapp("Resolve")
    except Exception as e:  # the module raises different errors per version
        return None, "DaVinci Resolve did not answer (%s)." % e
    if resolve is None:
        return None, ("DaVinci Resolve did not answer. This needs DaVinci Resolve STUDIO, open on this PC, with "
                      "Preferences > System > General > External scripting using = Local. (The free version does "
                      "not allow it.)")
    return resolve, None


def open_project(resolve, project_name):
    pm = resolve.GetProjectManager()
    current = pm.GetCurrentProject()
    if current is not None and current.GetName() == project_name:
        return current
    project = pm.LoadProject(project_name) or pm.CreateProject(project_name)
    if project is None:
        project = pm.GetCurrentProject()
    if project is None:
        raise RuntimeError("could not open or create the project \"%s\"" % project_name)
    return project


def open_timeline(resolve, fcpxml, project_name, name=None):
    project = open_project(resolve, project_name)
    mp = project.GetMediaPool()
    # the website chooses the name, so "✕ Cancel" can find and remove exactly this timeline again
    name = name or (os.path.splitext(os.path.basename(fcpxml))[0] + time.strftime(" %H%M%S"))
    timeline = mp.ImportTimelineFromFile(fcpxml, {"timelineName": name, "importSourceClips": True})
    if not timeline:
        raise RuntimeError("Resolve could not import the timeline " + fcpxml)
    project.SetCurrentTimeline(timeline)
    srt = os.path.join(os.path.dirname(fcpxml), "subtitles.srt")
    if os.path.isfile(srt):
        try:
            mp.ImportMedia([srt])
        except Exception:
            pass
    return project, timeline


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    cmd = sys.argv[1]
    resolve, err = connect()
    if resolve is None:
        result(ok=False, error=err)
        return 1
    if cmd == "probe":
        result(ok=True, product=resolve.GetProductName(), version=resolve.GetVersionString())
        return 0
    if cmd == "stop":
        # ✕ Cancel in the website: stop the render that is running in Resolve
        project = resolve.GetProjectManager().GetCurrentProject()
        was = bool(project and project.IsRenderingInProgress())
        if was:
            project.StopRendering()
        result(ok=True, stopped=was)
        return 0
    if cmd == "remove":
        # ✕ Cancel of "Open in Resolve": remove the timeline the website had asked Resolve to import
        # usage: remove <project name> <timeline name>
        if len(sys.argv) < 4:
            result(ok=False, error="usage: remove <project> <timeline>")
            return 2
        project = resolve.GetProjectManager().GetCurrentProject()
        if project is None or project.GetName() != sys.argv[2]:
            result(ok=True, removed=False)
            return 0
        removed = False
        for i in range(1, (project.GetTimelineCount() or 0) + 1):
            tl = project.GetTimelineByIndex(i)
            if tl and tl.GetName() == sys.argv[3]:
                removed = bool(project.GetMediaPool().DeleteTimelines([tl]))
                break
        result(ok=True, removed=removed)
        return 0
    args = sys.argv[2:]
    opts = {}
    pos = []
    i = 0
    while i < len(args):
        if args[i].startswith("--") and i + 1 < len(args):
            opts[args[i][2:]] = args[i + 1]
            i += 2
        else:
            pos.append(args[i])
            i += 1
    try:
        say(5, "importing the timeline into DaVinci Resolve")
        project, timeline = open_timeline(resolve, pos[0], pos[1], opts.get("name"))
        if cmd == "open":
            resolve.OpenPage("edit")
            result(ok=True, project=pos[1], timeline=timeline.GetName())
            return 0
        if cmd != "render":
            result(ok=False, error="unknown command " + cmd)
            return 2
        out_dir, out_name = pos[2], pos[3]
        items = timeline.GetItemListInTrack("video", 1) or []
        if opts.get("lut"):
            say(12, "applying the LUT")
            for it in items:
                it.SetLUT(1, opts["lut"])
        if opts.get("drx"):
            say(15, "applying the grade (.drx)")
            timeline.ApplyGradeFromDRX(opts["drx"], 0, items)
        resolve.OpenPage("deliver")
        if opts.get("preset"):
            if not project.LoadRenderPreset(opts["preset"]):
                say(18, "render preset \"%s\" not found – using H.264 MP4" % opts["preset"])
        project.SetCurrentRenderFormatAndCodec("mp4", "H264")
        project.SetRenderSettings({"TargetDir": out_dir, "CustomName": out_name, "SelectAllFrames": True})
        job = project.AddRenderJob()
        if not job:
            raise RuntimeError("Resolve did not accept the render job")
        project.StartRendering(job)
        last = -1
        while project.IsRenderingInProgress():
            st = project.GetRenderJobStatus(job) or {}
            pct = int(st.get("CompletionPercentage", 0))
            if pct != last:
                say(20 + int(pct * 0.78), "rendering in DaVinci Resolve %d%%" % pct)
                last = pct
            time.sleep(1)
        st = project.GetRenderJobStatus(job) or {}
        if st.get("JobStatus") not in ("Complete", "Completed"):
            raise RuntimeError("render ended: %s %s" % (st.get("JobStatus"), st.get("Error", "")))
        out = os.path.join(out_dir, out_name + ".mp4")
        result(ok=True, file=out)
        return 0
    except Exception as e:
        result(ok=False, error=str(e))
        return 1


if __name__ == "__main__":
    sys.exit(main())
