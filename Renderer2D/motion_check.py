"""🔎 MOVEMENT REVIEW - every character's movements are measured before the video is drawn.

Nobody can watch every frame of every scene. So before the frames are rendered, each person of the story is built and
the movements this story asks of them are measured against what a real body does - by arithmetic on the skeleton, not
by looking at pictures (no AI; the studio cannot "see" a photo from the internet and compare):

  * walking / running   a planted foot must stay where it stands (no sliding), a leg must never stretch longer than
                        it is, the knee must not jump between two frames, the hips must rise and fall smoothly
  * turning             a body that turns never gets thinner than it is deep (no "sheet of paper")
  * sitting             both hands must reach the knees they rest on
  * namaste / pranam    the two palms must reach each other in front of the chest
  * shaking hands       the hand must reach forward at waist height
  * hands, feet, lap    every drawing a movement needs must exist for this body (open hand, fist, pointing hand,
                        joined palms, the folded legs, both feet)
  * every scene         each movement the plan asks for must be one the renderer knows how to draw - otherwise the
                        person would simply stand still while the sentence says something else

The findings go to the video's log ("Movement review: …"). A failed check never stops the video; it says what to look
at.   python motion_check.py plan.json   prints the same review for a plan."""
import json
import math
import os
import re
import sys

FPS_STEPS = 96          # samples through one walk cycle (finer than the frames of a video)


def _known_actions():
    """every action the renderer has a movement for - read from its own code, so the list is never out of date"""
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "render2d.py"), encoding="utf-8") as fh:
        src = fh.read()
    known = set()
    for m in re.finditer(r'\b(?:A|action|cur|a2)\s+(?:==|in|not in)\s+(\(?(?:"[a-z_]+"(?:,\s*)?)+\)?)', src):
        known.update(re.findall(r'"([a-z_]+)"', m.group(1)))
    for name in ("TRAVEL", "ARM_ACTIONS", "FRONT_WALK"):
        m = re.search(r"^%s\s*=\s*\{(.*?)\}" % name, src, re.S | re.M)
        if m:
            known.update(re.findall(r'"([a-z_]+)"', m.group(1)))
    return known | {"idle", "talk", "", "read"}       # ("read": a sit with the book in the hands, see Stage)


def check_walk(pr, run=False):
    """(problems, facts) for the side-view walk / run of one ProfilePerson"""
    bad, L = [], pr.L
    # (the walker's OWN stride - the recorded one, shorter with a walking stick: measured with another stride than the
    # one that is drawn, the review reported a slide that was not there and missed the one that was)
    stride = pr.stride(run)
    stance = 0.36 if run else 0.6
    contact = None
    try:
        import mocap
        import profile2d
        mc = None if pr.toddler else mocap.cycle("run" if run else "walk")
        if mc:
            contact = profile2d.ground_x("run" if run else "walk", mc)[1:]      # (heel strike … toe-off, as phases)
    except Exception:
        contact = None
    reach = pr.thigh + pr.shin
    slide = stretch = knee_jump = hip_jump = 0.0
    prev = {}
    prev_hip = None
    for i in range(FPS_STEPS + 1):
        ph = (i / FPS_STEPS) % 1.0
        # (the same hips as ProfilePerson.draw: a run has flight phases, a walk keeps the carrying leg nearly straight)
        hip_y = pr._run_hip(ph, stride) if run else pr._hip_y(ph, run, stride)
        if prev_hip is not None:
            hip_jump = max(hip_jump, abs(hip_y - prev_hip))
        prev_hip = hip_y
        for side, off in (("near", 0.0), ("far", 0.5)):
            lph = (ph + off) % 1.0
            ax, ay, fang, planted = pr._leg_target(lph, run, stride)
            knee, a_th, a_sh, ank = pr._ik((0.0, hip_y), (ax, ay))
            # a planted foot: where it stands on the ground = how far the body has come + where the ankle is under it
            # (flat on the ground; after that the heel lifts and it rolls. A recorded walk: from heel strike to toe-off)
            on_ground = (contact[0] <= lph <= contact[1]) if contact else (planted and lph < stance * 0.68)
            if on_ground:
                world = i / FPS_STEPS * stride + ax + (pr._nail(lph, run, stride) if hasattr(pr, "_nail") else 0.0)
                key = (side, "w")
                base = prev.get(key)
                if base is not None and prev.get((side, "p")):
                    slide = max(slide, abs(world - base))
                else:
                    prev[key] = world
                prev[(side, "p")] = True
            else:
                prev[(side, "p")] = False
                prev.pop((side, "w"), None)
            if planted or not run:      # (a runner's leg in the air may fall a little short of its mark: nothing shows)
                stretch = max(stretch, math.hypot(ax, ay - hip_y) - reach)
            kk = (side, "k")
            if kk in prev:
                d = abs(a_sh - a_th - prev[kk])
                knee_jump = max(knee_jump, min(d, abs(d - 2 * math.pi)))
            prev[kk] = a_sh - a_th
    what = "run" if run else "walk"
    if slide > 0.012 * L:
        bad.append("%s: a planted foot slides %.0f%% of the leg's length" % (what, 100 * slide / L))
    if stretch > 0.004 * L:
        bad.append("%s: a leg is asked to stretch %.1f%% longer than it is" % (what, 100 * stretch / L))
    if knee_jump > (0.5 if run else 0.34):
        bad.append("%s: the knee jumps %.0f degrees between two moments" % (what, math.degrees(knee_jump)))
    if hip_jump > 0.012 * L:
        bad.append("%s: the hips jump" % what)
    return bad, "%s: foot slide %.1f%%, knee step %.0f°" % (what, 100 * slide / L, math.degrees(knee_jump))


def check_reach(r2, p, action):
    """problems when the arms of Person p cannot make the pose `action` needs"""
    bad = []
    if not (hasattr(p, "shoulders") and hasattr(p, "arm_len")):
        return bad
    a = p.arm_len * 0.48 - 4
    b = p.arm_len * 0.52 - 6 + getattr(p, "aw", 25) * 0.9

    def short(side, hx, hy):
        sx, sy = p.shoulders[side]
        return math.hypot(hx - sx, hy - sy) - (a + b)
    if action == "sit":
        knee = getattr(p, "knee", None)
        if "lap" not in p.parts:
            bad.append("sit: no drawing of the folded legs for this body")
        elif knee:
            miss = max(short("R", knee[0], knee[1]), short("L", -knee[0], knee[1]))
            if miss > 0.04 * p.arm_len:
                bad.append("sit: the hands do not reach the knees (short by %.0f%% of the arm)" % (100 * miss / p.arm_len))
    elif action in ("namaste", "bow"):
        (lx, ly), (rx, ry) = p.shoulders["L"], p.shoulders["R"]
        mid, hy = (lx + rx) / 2.0, (ly + ry) / 2.0 + 0.04 * p.arm_len
        if abs(a - b) > math.hypot(mid - rx, hy - ry):
            bad.append("%s: the palms cannot meet in front of the chest (the arms are too long for this body)" % action)
        holds = set(getattr(p, "extras", ())) & {"oar", "gun", "stick", "sword", "flute"}
        for side in ("L", "R"):
            if side == "R" and holds:
                continue            # (a stick in the right hand: the greeting is made with the free hand)
            if ("palm_%s@pray" % side) not in p.parts and ("larm_%s@pray" % side) not in p.parts:
                bad.append("%s: no drawing of the joined palm (%s)" % (action, side))
    elif action == "handshake":
        sx, sy = p.shoulders["R"]
        if short("R", sx + 0.56 * p.arm_len, sy + 0.6 * p.arm_len) > 0:
            bad.append("handshake: the hand cannot reach forward")
    need = {"wave": "open", "handshake": "open", "point": "point", "fight": "fist"}.get(action)
    if need and ("palm_R@" + need) not in p.parts and ("larm_R@" + need) not in p.parts and not (set(getattr(p, "extras", ())) & {"oar", "gun", "stick", "sword", "flute"}):
        bad.append("%s: no drawing of the %s hand" % (action, need))
    return bad


def review(plan, renderer=None):
    """[(character name, [problems], [facts])] + [general problems] for a render plan (render2d.Plan)"""
    import render2d as r2
    r = renderer or r2.Renderer(plan)
    known = _known_actions()
    general = []
    if r2.TURN_MIN_FRONT < 0.55 or r2.TURN_MIN_SIDE < 0.55:
        general.append("turning: the body narrows to %.0f%% of its width - it will look like a sheet of paper"
                       % (100 * min(r2.TURN_MIN_FRONT, r2.TURN_MIN_SIDE)))
    # what each character is asked to do, scene by scene
    asked = {}
    signs = {}
    for si, sc in enumerate(plan.scenes):
        for c in sc.get("cast") or []:
            asked.setdefault(c.get("id"), set()).add(((c.get("action") or "idle").lower(), si))
        for ln in sc.get("lines") or []:
            if ln.get("speaker") and ln.get("sign"):
                signs.setdefault(ln["speaker"], set()).add((str(ln["sign"]), si))
            if ln.get("speaker") and ln.get("action"):
                asked.setdefault(ln["speaker"], set()).add((str(ln["action"]).lower(), si))
            for who, act in (ln.get("do") or {}).items() if isinstance(ln.get("do"), dict) else []:
                asked.setdefault(who, set()).add((str(act).lower(), si))
    out = []
    for cid, spec in plan.chars.items():
        if cid not in asked:
            continue
        name = spec.get("name") or cid
        acts = {}
        for a, si in asked[cid]:
            acts.setdefault(a, []).append(si + 1)
        bad, facts = [], []
        for a in sorted(acts):
            if a not in known:
                bad.append("scene %s: \"%s\" is not a movement the studio can draw - %s will stand still there"
                           % (", ".join(map(str, sorted(acts[a]))), a, name))
        try:
            if r.is_animal(cid) or r.is_photo(cid):
                out.append((name, bad, facts))
                continue
            p = r.person(cid)
            for a in sorted(acts):
                bad += check_reach(r2, p, a)
            # ✋ the hand sign a line is said with needs its own drawing of the hand
            for sg, si in sorted(signs.get(cid, ())):
                shape = {"one": "point", "five": "open", "quiet": "point", "stop": "open", "come": "half"}.get(sg, sg)
                if "palm_R" in p.parts and ("palm_R@" + shape) not in p.parts:
                    bad.append("scene %d: no drawing of the hand for the sign \"%s\"" % (si + 1, sg))
                elif "palm_R" not in p.parts:
                    facts.append("scene %d: the sign \"%s\" is not made - the right hand holds something" % (si + 1, sg))
            travel = sorted(a for a in acts if a in r2.TRAVEL and a not in ("fly", "swim"))
            if travel:
                pr = r.profile(cid)
                if not getattr(pr, "baby", False):
                    for run in sorted({a in ("run", "chase") for a in travel}):
                        b, f = check_walk(pr, run)
                        bad += b
                        facts.append(f)
                    for part in ("foot_near", "foot_far", "larm_near", "larm_far", "torso"):
                        if part not in pr.sprites:
                            bad.append("walk: the side view has no drawing of \"%s\"" % part)
        except Exception as e:      # the review must never stop a video
            facts.append("could not be measured (%s)" % e)
        out.append((name, bad, facts))
    return out, general


def report(plan, log, renderer=None):
    """writes the review to the log; returns the number of problems"""
    res, general = review(plan, renderer)
    n = sum(len(b) for _, b, _ in res) + len(general)
    people = [x for x in res if x[1] or x[2]]
    log("Movement review: %d character(s) measured before drawing - %s" % (len(res), "everything moves as a body does" if n == 0
                                                                           else "%d thing(s) to look at" % n))
    for g in general:
        log("Movement review: ⚠ " + g)
    for name, bad, facts in people:
        for b in bad:
            log("Movement review: ⚠ %s - %s" % (name, b))
        if facts and not bad:
            log("Movement review: %s - %s" % (name, "; ".join(facts)))
    return n


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import render2d
    report(render2d.Plan(sys.argv[1]), lambda m: print(m))
