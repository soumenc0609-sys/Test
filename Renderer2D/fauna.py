"""
🐎 Natural four-legged animals, version 3 (2026-11-22). The user: "the animal characters … not natural … current
animal style looks very bad, horse looking deer kind of … generate the realistic things".

Why the old ones looked wrong: every animal was a box body, a stuck-on head and four straight sticks that swung
from the hip like a toy. Here every animal is drawn the way an illustrator draws one, from its anatomy:

  * ONE outline round the whole animal - body, neck, head and the near legs are filled as one shape, so there is
    no seam where a leg or the neck joins the body (all outlines are drawn first, then all fills on top);
  * a real torso silhouette for each animal: the withers, the dip of the back, the croup and the tail-set, the deep
    chest and the belly line that rises to the flank, the buttock and the back of the thigh;
  * legs with real joints: shoulder - elbow - knee - fetlock - hoof in front, hip - stifle - HOCK (bending
    backwards) - fetlock - hoof behind; cats and dogs stand on their toes with a paw;
  * walking with a real gait: the four feet move one after another (left hind, left fore, right hind, right fore),
    a planted foot stays on the ground while the body moves over it, a lifted leg folds at the knee and the hock;
    the body dips and rises with the steps; running is a gallop;
  * each kind its own head: the long horse head with deep jaw and arched neck, the broad cow head with horns and
    dewlap, the goat's narrow head with beard, the dog's muzzle with pricked ears, the cat's round face, …
  * lying down (sleep / sit) folds the legs under the body; dogs and cats sit up on their haunches.

All drawn by code from simple curves - no picture copied. Called from animals2d.Animal (kind "fauna").
Coordinates: the animal faces +x, y is down, the ground is y = 0; numbers in the tables are in units of H, the
height at the withers (shoulders).
"""
import math
import zlib

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from draw import INK, Canvas, catmull, light, mix, rgba, shade

OW = 2.4            # the outline width (stage units)

# ------------------------------------------------------------------------------------------------ the animals
# torso: closed outline from the tail-set forward along the back, down the chest, back along the belly
# neck: top base, bottom base;  head: kind, poll (where the head hangs), angle (rad, + = nose down), length
# front / hind: rest points of the leg from the top (inside the body) to the foot, and the widths there
SPEC = {
    "horse": dict(
        H=520, col=(150, 88, 50), feet="hoof",
        torso=[(-0.56, -0.95), (-0.40, -1.00), (-0.20, -0.97), (0.05, -0.94), (0.24, -0.97), (0.36, -1.02), (0.50, -0.94),
               (0.60, -0.80), (0.58, -0.66), (0.48, -0.58), (0.30, -0.53), (0.0, -0.51), (-0.24, -0.53), (-0.40, -0.58),
               (-0.55, -0.66), (-0.63, -0.80)],
        neck_top=(0.30, -1.00), neck_bot=(0.59, -0.76), neck_in=(0.36, -0.80), arch=0.07, under=-0.02,
        head="horse", poll=(0.76, -1.50), ang=1.10, hl=0.60,
        front=[(0.46, -0.84), (0.40, -0.56), (0.43, -0.30), (0.43, -0.10), (0.46, -0.075)], fw=[0.24, 0.13, 0.085, 0.068, 0.07],
        hind=[(-0.42, -0.86), (-0.27, -0.58), (-0.46, -0.33), (-0.42, -0.10), (-0.39, -0.075)], hw=[0.32, 0.21, 0.09, 0.068, 0.07],
        tail="horse", tail_at=(-0.57, -0.93)),
    # the zebu of the Indian village (Ongole / Hariana kind): a round hump right over the shoulders, a long narrow
    # head carried forward, a deep dewlap, a level back to high hip bones, a barrel that hangs lowest behind the middle
    "cow": dict(
        H=420, col=(236, 232, 222), feet="cloven",
        torso=[(-0.64, -0.95), (-0.48, -1.01), (-0.18, -0.96), (0.10, -0.97), (0.24, -1.02), (0.33, -1.13), (0.43, -1.16),
               (0.53, -1.08), (0.62, -0.97), (0.70, -0.78), (0.66, -0.56), (0.52, -0.46), (0.25, -0.42), (-0.05, -0.39),
               (-0.32, -0.43), (-0.50, -0.53), (-0.68, -0.68), (-0.71, -0.86)],
        neck_top=(0.58, -1.02), neck_bot=(0.68, -0.64), neck_in=(0.52, -0.80), arch=0.01, under=0.05, dewlap=True,
        head="cow", poll=(0.93, -1.13), ang=0.98, hl=0.50,
        front=[(0.50, -0.82), (0.45, -0.50), (0.48, -0.27), (0.48, -0.09), (0.51, -0.07)], fw=[0.27, 0.155, 0.10, 0.078, 0.08],
        hind=[(-0.50, -0.88), (-0.37, -0.54), (-0.56, -0.31), (-0.53, -0.09), (-0.50, -0.07)], hw=[0.38, 0.25, 0.115, 0.08, 0.08],
        tail="switch", tail_at=(-0.67, -0.94)),
    "buffalo": dict(
        H=420, col=(58, 58, 64), feet="cloven",
        torso=[(-0.66, -0.94), (-0.48, -1.0), (-0.20, -0.98), (0.10, -1.00), (0.34, -1.06), (0.52, -1.0), (0.64, -0.90),
               (0.68, -0.74), (0.62, -0.56), (0.46, -0.48), (0.20, -0.44), (-0.10, -0.43), (-0.36, -0.46), (-0.56, -0.54),
               (-0.70, -0.70), (-0.72, -0.86)],
        neck_top=(0.52, -1.02), neck_bot=(0.66, -0.70), neck_in=(0.48, -0.82), arch=0.0, under=0.02,
        head="buffalo", poll=(0.86, -1.00), ang=0.80, hl=0.52,
        front=[(0.48, -0.82), (0.44, -0.50), (0.47, -0.26), (0.47, -0.09), (0.50, -0.07)], fw=[0.28, 0.15, 0.11, 0.09, 0.085],
        hind=[(-0.50, -0.86), (-0.36, -0.52), (-0.54, -0.29), (-0.51, -0.09), (-0.48, -0.07)], hw=[0.34, 0.24, 0.11, 0.09, 0.085],
        tail="switch", tail_at=(-0.68, -0.93)),
    "goat": dict(
        H=250, col=(46, 44, 46), feet="cloven",
        torso=[(-0.56, -1.02), (-0.42, -1.02), (-0.15, -0.97), (0.15, -0.96), (0.36, -1.00), (0.52, -0.92), (0.60, -0.76),
               (0.56, -0.60), (0.40, -0.52), (0.10, -0.50), (-0.20, -0.52), (-0.40, -0.58), (-0.56, -0.70), (-0.62, -0.88)],
        neck_top=(0.36, -1.00), neck_bot=(0.58, -0.74), neck_in=(0.36, -0.80), arch=0.03, under=0.0, beard=True,
        head="goat", poll=(0.74, -1.40), ang=0.95, hl=0.50,
        front=[(0.42, -0.80), (0.38, -0.52), (0.41, -0.28), (0.41, -0.09), (0.44, -0.07)], fw=[0.20, 0.10, 0.07, 0.055, 0.06],
        hind=[(-0.40, -0.88), (-0.28, -0.56), (-0.45, -0.31), (-0.42, -0.09), (-0.39, -0.07)], hw=[0.26, 0.16, 0.07, 0.055, 0.06],
        tail="flick", tail_at=(-0.56, -1.0)),
    "sheep": dict(
        H=240, col=(238, 232, 216), feet="cloven", wool=True, legcol=(60, 52, 48),
        torso=[(-0.60, -0.98), (-0.40, -1.06), (-0.10, -1.08), (0.20, -1.06), (0.44, -1.02), (0.60, -0.90), (0.66, -0.70),
               (0.58, -0.52), (0.30, -0.44), (0.0, -0.42), (-0.30, -0.44), (-0.56, -0.54), (-0.68, -0.76)],
        neck_top=(0.46, -1.0), neck_bot=(0.62, -0.72), neck_in=(0.42, -0.80), arch=0.0, under=0.0,
        head="sheep", poll=(0.76, -1.16), ang=1.0, hl=0.46,
        front=[(0.42, -0.70), (0.40, -0.46), (0.42, -0.26), (0.42, -0.09), (0.45, -0.07)], fw=[0.16, 0.09, 0.07, 0.055, 0.06],
        hind=[(-0.42, -0.74), (-0.32, -0.50), (-0.46, -0.30), (-0.43, -0.09), (-0.40, -0.07)], hw=[0.20, 0.13, 0.07, 0.055, 0.06],
        tail="sheep", tail_at=(-0.62, -0.94)),
    "deer": dict(
        H=330, col=(196, 118, 58), feet="cloven", spots=True,
        torso=[(-0.52, -1.00), (-0.40, -1.02), (-0.15, -0.97), (0.12, -0.96), (0.32, -1.00), (0.46, -0.92), (0.54, -0.76),
               (0.50, -0.62), (0.36, -0.56), (0.10, -0.55), (-0.18, -0.58), (-0.38, -0.64), (-0.52, -0.74), (-0.58, -0.88)],
        neck_top=(0.32, -1.0), neck_bot=(0.52, -0.76), neck_in=(0.32, -0.82), arch=0.02, under=0.0,
        head="deer", poll=(0.66, -1.52), ang=0.95, hl=0.42,
        front=[(0.38, -0.80), (0.34, -0.58), (0.37, -0.32), (0.37, -0.09), (0.40, -0.07)], fw=[0.18, 0.085, 0.055, 0.045, 0.05],
        hind=[(-0.38, -0.90), (-0.26, -0.60), (-0.44, -0.34), (-0.41, -0.09), (-0.38, -0.07)], hw=[0.25, 0.15, 0.06, 0.045, 0.05],
        tail="deer", tail_at=(-0.54, -0.98)),
    "dog": dict(
        H=250, col=(196, 140, 82), feet="paw", bib=True,
        torso=[(-0.50, -0.96), (-0.40, -0.98), (-0.15, -0.95), (0.12, -0.97), (0.30, -1.00), (0.44, -0.92), (0.54, -0.78),
               (0.52, -0.62), (0.40, -0.52), (0.22, -0.50), (0.0, -0.58), (-0.22, -0.66), (-0.40, -0.66), (-0.54, -0.74),
               (-0.58, -0.88)],
        neck_top=(0.28, -1.0), neck_bot=(0.52, -0.76), neck_in=(0.30, -0.82), arch=0.03, under=0.0,
        head="dog", poll=(0.60, -1.36), ang=0.30, hl=0.56,
        front=[(0.40, -0.80), (0.36, -0.52), (0.40, -0.13), (0.42, -0.05), (0.50, -0.035)], fw=[0.21, 0.11, 0.075, 0.075, 0.07],
        hind=[(-0.38, -0.86), (-0.24, -0.56), (-0.46, -0.28), (-0.42, -0.05), (-0.34, -0.035)], hw=[0.29, 0.18, 0.075, 0.07, 0.07],
        tail="curl", tail_at=(-0.52, -0.95)),
    "fox": dict(
        H=170, col=(196, 104, 46), feet="paw", bib=True, socks=(48, 34, 30),
        torso=[(-0.56, -0.94), (-0.40, -0.98), (-0.10, -0.95), (0.20, -0.96), (0.38, -0.98), (0.52, -0.88), (0.58, -0.72),
               (0.52, -0.58), (0.30, -0.52), (0.0, -0.56), (-0.28, -0.60), (-0.50, -0.68), (-0.62, -0.84)],
        neck_top=(0.34, -0.98), neck_bot=(0.54, -0.72), neck_in=(0.34, -0.80), arch=0.02, under=0.0,
        head="fox", poll=(0.66, -1.26), ang=0.28, hl=0.60,
        front=[(0.42, -0.78), (0.38, -0.50), (0.42, -0.13), (0.44, -0.05), (0.52, -0.035)], fw=[0.20, 0.10, 0.065, 0.065, 0.065],
        hind=[(-0.42, -0.84), (-0.28, -0.56), (-0.50, -0.28), (-0.46, -0.05), (-0.38, -0.035)], hw=[0.28, 0.17, 0.065, 0.065, 0.065],
        tail="brush", tail_at=(-0.56, -0.92)),
    "jackal": dict(
        H=200, col=(194, 156, 104), feet="paw", bib=True, saddle=(70, 62, 56),
        torso=[(-0.52, -0.95), (-0.40, -0.98), (-0.12, -0.95), (0.16, -0.97), (0.34, -1.0), (0.48, -0.90), (0.56, -0.76),
               (0.52, -0.60), (0.36, -0.52), (0.10, -0.54), (-0.20, -0.62), (-0.42, -0.66), (-0.56, -0.76), (-0.60, -0.88)],
        neck_top=(0.32, -1.0), neck_bot=(0.54, -0.74), neck_in=(0.32, -0.82), arch=0.02, under=0.0,
        head="fox", poll=(0.64, -1.32), ang=0.30, hl=0.56,
        front=[(0.40, -0.80), (0.36, -0.52), (0.40, -0.13), (0.42, -0.05), (0.50, -0.035)], fw=[0.20, 0.10, 0.07, 0.07, 0.068],
        hind=[(-0.40, -0.86), (-0.26, -0.56), (-0.48, -0.28), (-0.44, -0.05), (-0.36, -0.035)], hw=[0.28, 0.17, 0.07, 0.068, 0.068],
        tail="hang", tail_at=(-0.54, -0.94)),
    "wolf": dict(
        H=290, col=(128, 126, 128), feet="paw", bib=True, saddle=(64, 62, 66),
        torso=[(-0.52, -0.95), (-0.40, -0.98), (-0.12, -0.96), (0.16, -1.0), (0.34, -1.04), (0.50, -0.94), (0.58, -0.78),
               (0.54, -0.60), (0.38, -0.52), (0.10, -0.54), (-0.20, -0.62), (-0.42, -0.66), (-0.56, -0.76), (-0.60, -0.88)],
        neck_top=(0.32, -1.02), neck_bot=(0.56, -0.74), neck_in=(0.32, -0.82), arch=0.02, under=0.0,
        head="wolf", poll=(0.64, -1.30), ang=0.32, hl=0.56,
        front=[(0.40, -0.80), (0.36, -0.52), (0.40, -0.13), (0.42, -0.05), (0.50, -0.035)], fw=[0.22, 0.115, 0.08, 0.08, 0.075],
        hind=[(-0.40, -0.86), (-0.26, -0.56), (-0.48, -0.28), (-0.44, -0.05), (-0.36, -0.035)], hw=[0.30, 0.19, 0.08, 0.075, 0.075],
        tail="brush", tail_at=(-0.54, -0.94)),
    "cat": dict(
        H=150, col=(132, 128, 122), feet="paw", feline=True,
        torso=[(-0.56, -1.00), (-0.42, -1.04), (-0.15, -1.00), (0.12, -0.96), (0.30, -0.97), (0.44, -0.88), (0.52, -0.72),
               (0.48, -0.56), (0.30, -0.48), (0.0, -0.46), (-0.28, -0.50), (-0.50, -0.60), (-0.62, -0.80)],
        neck_top=(0.30, -0.96), neck_bot=(0.50, -0.70), neck_in=(0.30, -0.78), arch=0.02, under=0.0,
        head="cat", poll=(0.56, -1.20), ang=0.10, hl=0.52,
        front=[(0.38, -0.76), (0.34, -0.48), (0.37, -0.12), (0.39, -0.045), (0.46, -0.035)], fw=[0.22, 0.12, 0.08, 0.08, 0.075],
        hind=[(-0.42, -0.90), (-0.28, -0.58), (-0.50, -0.30), (-0.46, -0.05), (-0.38, -0.035)], hw=[0.32, 0.20, 0.08, 0.075, 0.075],
        tail="cat", tail_at=(-0.56, -0.98)),
    # the Bengal tiger: a long heavy body carried level, the shoulder blades standing above the back, a deep chest,
    # thick forelegs with broad paws, a big round head held low at the height of the back
    "tiger": dict(
        H=360, col=(226, 126, 38), feet="paw", feline=True, belly=(246, 240, 226),
        torso=[(-0.70, -0.92), (-0.56, -0.99), (-0.25, -0.96), (0.05, -0.95), (0.28, -1.02), (0.44, -0.97), (0.58, -0.84),
               (0.60, -0.62), (0.48, -0.47), (0.15, -0.42), (-0.25, -0.45), (-0.50, -0.52), (-0.70, -0.66), (-0.76, -0.82)],
        neck_top=(0.36, -1.0), neck_bot=(0.60, -0.64), neck_in=(0.40, -0.80), arch=0.02, under=0.03,
        head="tiger", poll=(0.71, -1.09), ang=0.14, hl=0.54,
        front=[(0.44, -0.78), (0.40, -0.48), (0.43, -0.12), (0.44, -0.05), (0.50, -0.035)], fw=[0.31, 0.20, 0.13, 0.12, 0.11],
        hind=[(-0.50, -0.86), (-0.36, -0.54), (-0.58, -0.28), (-0.55, -0.05), (-0.49, -0.035)], hw=[0.42, 0.27, 0.12, 0.11, 0.11],
        tail="tiger", tail_at=(-0.70, -0.90)),
    # the lion of Gir: the same build with a belly tucked up to the flank, the mane over neck, chest and shoulders
    "lion": dict(
        H=370, col=(206, 164, 100), feet="paw", feline=True, belly=(228, 202, 158),
        torso=[(-0.68, -0.92), (-0.54, -0.99), (-0.25, -0.96), (0.05, -0.96), (0.28, -1.03), (0.44, -0.98), (0.58, -0.84),
               (0.60, -0.62), (0.48, -0.46), (0.15, -0.45), (-0.25, -0.52), (-0.48, -0.58), (-0.68, -0.68), (-0.74, -0.82)],
        neck_top=(0.34, -1.02), neck_bot=(0.60, -0.64), neck_in=(0.40, -0.80), arch=0.02, under=0.03,
        head="lion", poll=(0.71, -1.15), ang=0.16, hl=0.56,
        front=[(0.44, -0.78), (0.40, -0.48), (0.43, -0.12), (0.44, -0.05), (0.50, -0.035)], fw=[0.30, 0.19, 0.125, 0.115, 0.11],
        hind=[(-0.48, -0.86), (-0.34, -0.56), (-0.56, -0.29), (-0.53, -0.05), (-0.47, -0.035)], hw=[0.38, 0.25, 0.115, 0.105, 0.105],
        tail="lion", tail_at=(-0.68, -0.90)),
    "bear": dict(
        H=320, col=(34, 30, 30), feet="paw", shaggy=True,
        torso=[(-0.60, -0.90), (-0.40, -1.0), (-0.10, -1.02), (0.18, -1.08), (0.36, -1.04), (0.52, -0.92), (0.62, -0.74),
               (0.60, -0.52), (0.40, -0.40), (0.0, -0.38), (-0.36, -0.40), (-0.58, -0.52), (-0.68, -0.72)],
        neck_top=(0.36, -1.02), neck_bot=(0.60, -0.66), neck_in=(0.36, -0.76), arch=0.0, under=0.02,
        head="bear", poll=(0.70, -0.98), ang=0.45, hl=0.50,
        front=[(0.42, -0.70), (0.40, -0.40), (0.42, -0.12), (0.44, -0.05), (0.52, -0.035)], fw=[0.30, 0.20, 0.15, 0.14, 0.12],
        hind=[(-0.44, -0.78), (-0.34, -0.46), (-0.46, -0.22), (-0.44, -0.05), (-0.36, -0.035)], hw=[0.34, 0.24, 0.15, 0.14, 0.12],
        tail="none", tail_at=(-0.64, -0.86)),
    "pig": dict(
        H=200, col=(92, 84, 82), feet="cloven",        # (the dark grey village pig of India - it was a pink farm pig)
        torso=[(-0.62, -0.92), (-0.46, -1.02), (-0.10, -1.06), (0.22, -1.04), (0.46, -0.98), (0.64, -0.84), (0.70, -0.64),
               (0.60, -0.46), (0.30, -0.36), (0.0, -0.34), (-0.34, -0.36), (-0.58, -0.48), (-0.70, -0.70)],
        neck_top=(0.56, -0.96), neck_bot=(0.70, -0.62), neck_in=(0.50, -0.76), arch=0.0, under=0.0,
        head="pig", poll=(0.80, -0.94), ang=0.55, hl=0.50,
        front=[(0.44, -0.60), (0.42, -0.36), (0.44, -0.20), (0.44, -0.08), (0.47, -0.06)], fw=[0.22, 0.13, 0.10, 0.08, 0.08],
        hind=[(-0.46, -0.64), (-0.38, -0.40), (-0.48, -0.22), (-0.46, -0.08), (-0.43, -0.06)], hw=[0.26, 0.16, 0.10, 0.08, 0.08],
        tail="pig", tail_at=(-0.66, -0.90)),
    # the Indian elephant: an arched back highest in the middle, a domed head carried high, small ears, legs like
    # pillars (the hind knee bends forward, like a man's), the trunk hanging to the ground
    "elephant": dict(
        H=660, col=(124, 118, 118), feet="pad", wide=2.5, amble=True,
        torso=[(-0.54, -0.88), (-0.44, -0.99), (-0.12, -1.07), (0.18, -1.05), (0.40, -1.00), (0.54, -0.94), (0.60, -0.72),
               (0.50, -0.50), (0.15, -0.43), (-0.20, -0.45), (-0.42, -0.52), (-0.58, -0.66), (-0.61, -0.80)],
        neck_top=(0.40, -1.01), neck_bot=(0.58, -0.60), neck_in=(0.44, -0.80), arch=0.0, under=0.0,
        head="elephant", poll=(0.64, -1.17), ang=1.32, hl=0.62,
        front=[(0.38, -0.74), (0.36, -0.50), (0.37, -0.17), (0.37, -0.07), (0.38, -0.05)], fw=[0.27, 0.22, 0.175, 0.18, 0.19],
        hind=[(-0.38, -0.78), (-0.31, -0.45), (-0.37, -0.16), (-0.37, -0.07), (-0.36, -0.05)], hw=[0.32, 0.23, 0.17, 0.175, 0.185],
        tail="switch", tail_at=(-0.56, -0.86)),
    # the one-humped camel: long thin legs, a short body under the hump, a long neck that dips and rises
    "camel": dict(
        H=560, col=(198, 160, 110), feet="pad", wide=2.3,
        torso=[(-0.50, -0.97), (-0.40, -1.03), (-0.24, -1.07), (-0.02, -1.27), (0.20, -1.09), (0.34, -1.00), (0.47, -0.92),
               (0.52, -0.76), (0.42, -0.61), (0.10, -0.60), (-0.25, -0.68), (-0.42, -0.74), (-0.54, -0.84)],
        neck_top=(0.36, -0.98), neck_bot=(0.52, -0.72), neck_in=(0.40, -0.84), arch=-0.11, under=0.09,
        head="camel", poll=(0.80, -1.46), ang=0.30, hl=0.38,
        front=[(0.36, -0.80), (0.34, -0.60), (0.36, -0.32), (0.36, -0.08), (0.39, -0.05)], fw=[0.21, 0.115, 0.085, 0.06, 0.07],
        hind=[(-0.36, -0.86), (-0.28, -0.62), (-0.42, -0.34), (-0.40, -0.08), (-0.37, -0.05)], hw=[0.27, 0.15, 0.075, 0.06, 0.07],
        tail="switch", tail_at=(-0.52, -0.95)),
    # the rabbit: crouched, the back a round arch, big folded hind legs with long feet, short forelegs, long ears
    "rabbit": dict(
        H=100, col=(236, 232, 226), feet="paw", wide=2.6, hop=True,
        torso=[(-0.64, -0.60), (-0.58, -0.98), (-0.18, -1.27), (0.24, -1.15), (0.50, -0.96), (0.62, -0.74), (0.60, -0.46),
               (0.22, -0.24), (-0.30, -0.20), (-0.62, -0.32)],
        neck_top=(0.42, -1.04), neck_bot=(0.60, -0.50), neck_in=(0.44, -0.74), arch=0.0, under=0.0,
        head="rabbit", poll=(0.60, -1.22), ang=0.22, hl=0.64,
        front=[(0.46, -0.56), (0.42, -0.36), (0.48, -0.13), (0.50, -0.05), (0.60, -0.035)], fw=[0.24, 0.15, 0.11, 0.10, 0.10],
        hind=[(-0.30, -0.76), (0.0, -0.42), (-0.50, -0.11), (-0.22, -0.05), (0.0, -0.035)], hw=[0.52, 0.34, 0.16, 0.13, 0.11],
        tail="puff", tail_at=(-0.64, -0.62)),
    # the mugger (marsh crocodile): long and low, a broad flat head, legs sprawled out, a heavy tail with a keel
    "crocodile": dict(
        H=120, col=(108, 114, 76), feet="paw", wide=8.0, belly=(206, 200, 150), amble=True,
        torso=[(-1.60, -0.74), (-1.05, -0.96), (-0.30, -1.00), (0.50, -0.96), (1.05, -0.86), (1.28, -0.62), (1.05, -0.30),
               (0.20, -0.20), (-0.70, -0.22), (-1.40, -0.30), (-1.64, -0.46)],
        neck_top=(1.00, -0.88), neck_bot=(1.08, -0.30), neck_in=(0.96, -0.60), arch=0.0, under=0.0,
        head="croc", poll=(1.34, -0.80), ang=0.07, hl=1.30,
        front=[(0.84, -0.50), (0.74, -0.32), (0.94, -0.11), (0.98, -0.05), (1.12, -0.035)], fw=[0.28, 0.22, 0.15, 0.13, 0.13],
        hind=[(-1.05, -0.52), (-0.84, -0.32), (-1.12, -0.11), (-1.06, -0.05), (-0.90, -0.035)], hw=[0.36, 0.27, 0.17, 0.14, 0.14],
        tail="croc", tail_at=(-1.58, -0.60)),
}
ALIASES = {"bull": "cow", "ox": "cow", "calf": "cow", "dog2": "dog", "puppy": "dog", "kitten": "cat", "pony": "horse",
           "donkey": "horse", "lamb": "sheep", "stag": "deer", "fawn": "deer"}

CAT_COATS = [((132, 128, 122), True, True), ((222, 146, 74), True, True), ((44, 42, 44), True, False), ((236, 230, 220), False, False)]


def handles(base):
    return base in SPEC or base in ALIASES


def _seed(a):
    return zlib.crc32(str(a.spec.get("name") or a.spec.get("id") or a.base).encode("utf-8"))


def _hex(top, default):
    try:
        t = top.lstrip("#")
        return tuple(int(t[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return default


def setup(a):
    """prepare animal a (an animals2d.Animal): its look and the sizes the stage asks of it"""
    kind = a.base if a.base in SPEC else ALIASES[a.base]
    sp = SPEC[kind]
    a.fk = kind
    a.fs = sp
    H = sp["H"] * (0.62 if a.base in ("calf", "puppy", "kitten", "lamb", "fawn") else 1.0) * (0.85 if a.base == "donkey" else 1.0)
    a.H = H
    top = a.spec.get("top") or ""
    a.col = _hex(top, sp["col"]) if top else sp["col"]
    a.white, a.tabby = bool(sp.get("bib")), False
    if kind == "cat" and not top:
        a.col, a.white, a.tabby = CAT_COATS[_seed(a) % len(CAT_COATS)]
    if a.base == "donkey" and not top:
        a.col = (138, 128, 120)
    # what the stage reads of every animal
    a.L = H * 0.55
    a.bl = H * 0.55
    a.body_y = -H * 0.75
    head_top = min(sp["poll"][1] - 0.25, min(y for _, y in sp["torso"]))
    a.height = -head_top * H
    a.width = H * sp.get("wide", 2.0)
    a.size = H / 300.0
    a.antlers = kind == "deer" and not any(w in str(a.spec.get("name") or "").lower() for w in ("doe", "hind", "harini", "হরিণী", "हिरनी"))
    a._fcache = {}


# ------------------------------------------------------------------------------------------------ geometry
def _rot(p, c, g):
    x, y = p[0] - c[0], p[1] - c[1]
    cg, sg = math.cos(g), math.sin(g)
    return (c[0] + x * cg - y * sg, c[1] + x * sg + y * cg)


def _stroke(pts, widths, closed=True):
    """the outline of a limb round its joint points: the bones stay straight and only the joints are rounded (one
    smooth curve through the five joints made every leg a rubber hose). closed=False: the same line left open at
    the top - down one side, round the foot and up the other."""
    P, Wd = [], []
    for i in range(len(pts) - 1):
        for f in (0.0, 0.3, 0.7):
            P.append((pts[i][0] + (pts[i + 1][0] - pts[i][0]) * f, pts[i][1] + (pts[i + 1][1] - pts[i][1]) * f))
            Wd.append(widths[i] + (widths[i + 1] - widths[i]) * f)
    P.append(pts[-1])
    Wd.append(widths[-1])
    n = len(P)
    left, right = [], []
    for i in range(n):
        a = P[max(0, i - 1)]
        b = P[min(n - 1, i + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        d = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / d, dx / d
        w = Wd[i] / 2
        left.append((P[i][0] + nx * w, P[i][1] + ny * w))
        right.append((P[i][0] - nx * w, P[i][1] - ny * w))
    # round end at the foot
    e, f = P[-1], P[-2]
    dx, dy = e[0] - f[0], e[1] - f[1]
    d = math.hypot(dx, dy) or 1.0
    tip = (e[0] + dx / d * Wd[-1] * 0.35, e[1] + dy / d * Wd[-1] * 0.35)
    return catmull(left + [tip] + right[::-1], closed, 3)


def _fk_abs(rest, root, angs, H):
    """the leg with its segments at the given angles (0 = straight down, + = forward)"""
    pts = [root]
    for i in range(len(rest) - 1):
        ln = math.hypot(rest[i + 1][0] - rest[i][0], rest[i + 1][1] - rest[i][1]) * H
        x, y = pts[-1]
        pts.append((x + ln * math.sin(angs[i]), y + ln * math.cos(angs[i])))
    return pts


def _fk(rest, root, alpha, bends, H):
    """the leg's joints: rest points (H units, body frame) turned at the top by alpha and bent at the joints"""
    pts = [root]
    cum = alpha
    for i in range(len(rest) - 1):
        vx, vy = rest[i + 1][0] - rest[i][0], rest[i + 1][1] - rest[i][1]
        ln = math.hypot(vx, vy) * H
        th = math.atan2(vx, vy)
        if i >= 1:
            cum += bends[i - 1]
        th2 = th + cum
        x, y = pts[-1]
        pts.append((x + ln * math.sin(th2), y + ln * math.cos(th2)))
    return pts


# ------------------------------------------------------------------------------------------------ the pose
def _gait(u, duty, A):
    """leg swing angle and how much it is folded, for a leg at phase u (0..1)"""
    u %= 1.0
    if u < duty:
        v = u / duty
        return A * (1 - 2 * v), 0.0
    v = (u - duty) / (1 - duty)
    return -A + 2 * A * (0.5 - 0.5 * math.cos(math.pi * v)), math.sin(math.pi * v)


FRONT_BEND = (0.18, -1.35, -0.35)        # elbow, knee, fetlock when the leg is lifted
HIND_BEND = (-0.45, 1.05, -0.55)         # stifle, hock, fetlock
PAW_FRONT_BEND = (0.25, -1.25, -0.5)
PAW_HIND_BEND = (-0.5, 1.1, -0.6)
BENDS = {   # animals whose legs fold their own way
    "elephant": ((0.22, -0.85, -0.2), (-0.75, 0.40, 0.0)),      # the hind knee bends forward, like a man's
    "crocodile": ((0.2, -0.5, -0.2), (-0.3, 0.5, -0.2)),
    "rabbit": ((0.2, -0.6, -0.3), (-0.25, 0.35, -0.3)),
    "camel": ((0.2, -1.45, -0.3), (-0.45, 1.1, -0.5)),
}


def _gait_of(a, run):
    """(share of the cycle a foot is on the ground, swing of the leg, when each foot starts its step)"""
    sp = a.fs
    if sp.get("hop"):
        # the rabbit hops: both hind feet push off together, the forefeet land together
        return (0.42, 0.42 if run else 0.30, {"hf": 0.0, "hn": 0.04, "ff": 0.48, "fn": 0.52})
    if sp.get("amble"):
        # the elephant never gallops, the crocodile neither: the walk only gets faster
        A = {"elephant": 0.20, "crocodile": 0.30}.get(a.fk, 0.25)
        return ((0.54, A * 1.4) if run else (0.64, A)) + ({"hf": 0.0, "ff": 0.25, "hn": 0.50, "fn": 0.75},)
    if run:
        return 0.38, 0.50, {"hf": 0.0, "hn": 0.08, "ff": 0.50, "fn": 0.58}
    return 0.62, 0.30, {"hf": 0.0, "ff": 0.25, "hn": 0.50, "fn": 0.75}


def _reach(root, lens, plan):
    """a folded leg, joint by joint: each bone goes from where the last ended to the height h above the ground,
    forward (+1) or back (-1)"""
    pts = [root]
    for ln, (h, sgn) in zip(lens, plan):
        x, y = pts[-1]
        c = max(-1.0, min(1.0, (-h - y) / ln))
        g = sgn * math.acos(c)
        pts.append((x + ln * math.sin(g), y + ln * math.cos(g)))
    return pts


def _lens(rest, H):
    return [math.hypot(rest[i + 1][0] - rest[i][0], rest[i + 1][1] - rest[i][1]) * H for i in range(len(rest) - 1)]


def _pose(a, mode, u, tt):
    """everything that moves: body offset and tilt, the four legs, the neck turn, the tail swing"""
    sp, H = a.fs, a.H
    paw = sp["feet"] == "paw"
    fb, hb = BENDS.get(a.fk, (PAW_FRONT_BEND, PAW_HIND_BEND) if paw else (FRONT_BEND, HIND_BEND))
    P = {}
    body_dy, tilt, neck_g, bob = 0.0, 0.0, 0.0, 0.0
    legs = {}
    if mode in ("walk", "run"):
        run = mode == "run"
        duty, A, ph = _gait_of(a, run)
        gallop = run and not sp.get("amble")
        feet = []
        for key in ("hf", "ff", "hn", "fn"):
            hind = key[0] == "h"
            rest = sp["hind"] if hind else sp["front"]
            al, f = _gait(u + ph[key], duty, A * (1.1 if hind else 1.0))
            bends = [b * f for b in (hb if hind else fb)]
            if not gallop and f == 0.0:
                bends = [0.0, 0.0, 0.0]
            root = (rest[0][0] * H, rest[0][1] * H)
            pts = _fk(rest, root, al, bends, H)
            legs[key] = (pts, f == 0.0, al)
            if f == 0.0:
                feet.append(pts[-1][1] - rest[-1][1] * H)
        bob = -min(feet) if feet else 0.10 * H
        if sp.get("hop"):
            tilt = (0.16 if run else 0.10) * math.sin(2 * math.pi * u)
            neck_g = -tilt * 0.8
        elif gallop:
            tilt = 0.10 * math.sin(2 * math.pi * u)
            neck_g = 0.12 * math.sin(2 * math.pi * u + 1.0) - 0.15
        else:
            neck_g = 0.06 * math.sin(4 * math.pi * u)
        body_dy = bob
        # every leg hangs from the moved body
        for key, (pts, planted, al) in list(legs.items()):
            pts = [_rot((x, y + body_dy), (0, -0.8 * H + body_dy), tilt) if i == 0 else (x, y + body_dy) for i, (x, y) in enumerate(pts)]
            legs[key] = (pts, planted, al)
    elif mode in ("lie", "sleep"):
        # down on the ground, on the chest: the belly rests on the grass and the legs are folded the way this kind
        # of animal folds them. Cattle, goats, horses, deer and the camel kneel: the knee forward on the ground with
        # the cannon tucked back under it, the hock out behind with the hind foot forward along the belly. Dogs,
        # cats, the tiger, the bear lie like the sphinx: forelegs stretched out in front, the hind foot forward
        # beside the belly. The elephant stretches its forelegs out in front and kneels behind.
        low = max(y for _, y in sp["torso"])
        body_dy = -low * H - 0.045 * H
        breath = 0.012 * H * math.sin(tt * 2 * math.pi)
        sphinx = paw or a.fk == "elephant"
        for key in ("hf", "ff", "hn", "fn"):
            hind = key[0] == "h"
            rest = sp["hind"] if hind else sp["front"]
            root = (rest[0][0] * H, rest[0][1] * H + body_dy)
            ln = _lens(rest, H)
            if hind:
                if a.fk == "elephant":
                    plan = [(0.10, 1), (0.085, -1), (0.085, -1), (0.085, -1)]
                elif paw:
                    plan = [(0.17, 1), (0.05, -1), (0.04, 1), (0.035, 1)]
                else:
                    plan = [(0.14, 1), (0.055, -1), (0.05, 1), (0.05, 1)]
            else:
                eh = max(0.08, -(rest[1][1] * H + body_dy) / H)
                back = -1 if rest[1][0] <= rest[0][0] else 1
                if sphinx:
                    lowh = 0.085 if a.fk == "elephant" else 0.05
                    plan = [(eh, back), (lowh, 1), (lowh * 0.9, 1), (lowh * 0.8, 1)]
                else:
                    plan = [(eh, back), (0.06, 1), (0.055, -1), (0.055, -1)]
            pts = _reach(root, ln, [(h * H, sg) for h, sg in plan])
            if key in ("hf", "ff"):
                pts = [(x + (0.07 * H if hind else 0.06 * H), y) for x, y in pts]
            legs[key] = (pts, True, 0.0)
        body_dy += breath * 0.3
        neck_g = 0.9 if mode == "sleep" else 0.05 * math.sin(tt * 2 * math.pi)
    elif mode == "sit":
        # a dog, a cat, a tiger sits up on its haunches: the rump on the ground, the body rising to the shoulders,
        # the forelegs straight under them, the hind foot flat on the ground beside the belly
        fr, hr = sp["front"], sp["hind"]
        hip_h = 0.22 * H
        hip = (hr[0][0] * H, -hip_h)
        Dx, e = (fr[0][0] - hr[0][0]) * H, (fr[0][1] - hr[0][1]) * H
        Rr = math.hypot(Dx, e)
        Lfull = -fr[0][1] * H * 0.97
        tilt = max(-0.74, math.asin(max(-0.95, min(0.0, -(Lfull - hip_h) / Rr))) - math.atan2(e, Dx))
        body_dy = hip[1] - hr[0][1] * H
        for key in ("hf", "ff", "hn", "fn"):
            hind = key[0] == "h"
            rest = hr if hind else fr
            root0 = (rest[0][0] * H, rest[0][1] * H + body_dy)
            root = _rot(root0, (hip[0], hip[1]), tilt)
            if hind:
                pts = _reach(root, _lens(rest, H), [(0.30 * H, 1), (0.05 * H, -1), (0.04 * H, 1), (0.035 * H, 1)])
            else:
                pts = _fk(rest, root, 0.0, [0.0, 0.0, 0.0], H)
                drop = -pts[-1][1] + rest[-1][1] * H
                pts = [(x, y + drop * (i / (len(pts) - 1))) for i, (x, y) in enumerate(pts)]
            if key in ("hf", "ff"):
                pts = [(x + 0.06 * H, y) for x, y in pts]
            legs[key] = (pts, True, 0.0)
        P["pivot"] = hip
        neck_g = -tilt * 0.9
    else:
        # standing: weight shifts a little, breathing, the head looks about
        for key in ("hf", "ff", "hn", "fn"):
            hind = key[0] == "h"
            rest = sp["hind"] if hind else sp["front"]
            spread = {"hf": -0.06, "ff": 0.05, "hn": 0.05, "fn": -0.04}[key]
            if sp.get("hop") or a.fk in ("elephant", "crocodile"):
                spread *= 0.5
            root = (rest[0][0] * H, rest[0][1] * H)
            pts = _fk(rest, root, spread, [0.0, 0.0, 0.0], H)
            drop = rest[-1][1] * H - pts[-1][1]
            pts = [(x, y + drop * (i / (len(pts) - 1))) for i, (x, y) in enumerate(pts)]
            legs[key] = (pts, True, 0.0)
        neck_g = 0.05 * math.sin(tt * 2 * math.pi) + (0.10 if mode == "doze" else 0.0)
    P.setdefault("pivot", (0.0, -0.8 * H + body_dy))
    P.update(dy=body_dy, tilt=tilt, neck_g=neck_g, legs=legs, mode=mode, tt=tt)
    return P


# ------------------------------------------------------------------------------------------------ heads
# each head: outline points (u along the head from the poll to the nose, v across: - the forehead side, + the jaw
# side), in units of the head length; "jaw" = how many of the last points form the lower jaw (they drop when the
# mouth opens); the eye, the nostril, the mouth corner
HEADS = {
    "horse": dict(pts=[(-0.04, -0.06), (0.18, -0.12), (0.55, -0.11), (0.86, -0.09), (0.99, -0.02), (1.02, 0.10), (0.97, 0.19),
                       (0.95, 0.24), (0.86, 0.27), (0.66, 0.26), (0.42, 0.38), (0.20, 0.50), (0.02, 0.46), (-0.06, 0.30)],
                  jaw=6, hinge=(0.80, 0.20), eye=(0.26, 0.05), er=0.055, nostril=(0.93, 0.07), mouth=(0.93, 0.21), muzzle=(0.80, 0.0)),
    "cow": dict(pts=[(-0.04, -0.10), (0.18, -0.15), (0.60, -0.12), (0.92, -0.12), (1.03, -0.02), (1.04, 0.14), (0.95, 0.24),
                     (0.98, 0.28), (0.86, 0.32), (0.60, 0.30), (0.32, 0.42), (0.10, 0.48), (-0.04, 0.36)],
                jaw=6, hinge=(0.82, 0.24), eye=(0.26, 0.05), er=0.06, nostril=(0.96, 0.06), mouth=(0.94, 0.25), muzzle=(0.82, -0.05)),
    "buffalo": dict(pts=[(-0.04, -0.12), (0.20, -0.16), (0.60, -0.10), (0.92, -0.08), (1.03, 0.02), (1.02, 0.18), (0.93, 0.26),
                         (0.96, 0.30), (0.84, 0.34), (0.58, 0.30), (0.30, 0.42), (0.08, 0.46), (-0.04, 0.34)],
                    jaw=6, hinge=(0.82, 0.26), eye=(0.28, 0.06), er=0.055, nostril=(0.96, 0.08), mouth=(0.93, 0.27), muzzle=(0.80, -0.04)),
    "goat": dict(pts=[(-0.04, -0.10), (0.20, -0.18), (0.55, -0.12), (0.90, -0.04), (1.02, 0.05), (0.97, 0.15), (0.98, 0.20),
                      (0.88, 0.24), (0.60, 0.25), (0.32, 0.34), (0.08, 0.38), (-0.04, 0.28)],
                 jaw=6, hinge=(0.82, 0.16), eye=(0.30, 0.0), er=0.06, nostril=(0.95, 0.05), mouth=(0.95, 0.17), muzzle=(0.78, -0.04)),
    "sheep": dict(pts=[(-0.06, -0.10), (0.20, -0.18), (0.55, -0.14), (0.88, -0.06), (1.0, 0.06), (0.96, 0.18), (0.96, 0.22),
                       (0.86, 0.28), (0.58, 0.28), (0.30, 0.36), (0.06, 0.38), (-0.06, 0.28)],
                  jaw=6, hinge=(0.80, 0.18), eye=(0.32, 0.02), er=0.06, nostril=(0.94, 0.06), mouth=(0.94, 0.19), muzzle=(0.80, -0.04)),
    "deer": dict(pts=[(-0.04, -0.12), (0.22, -0.20), (0.50, -0.13), (0.86, -0.04), (1.02, 0.05), (0.98, 0.15), (0.98, 0.20),
                      (0.88, 0.24), (0.60, 0.24), (0.32, 0.34), (0.08, 0.40), (-0.04, 0.30)],
                 jaw=6, hinge=(0.82, 0.16), eye=(0.34, 0.0), er=0.075, nostril=(0.96, 0.05), mouth=(0.95, 0.17), muzzle=(0.80, -0.04)),
    "dog": dict(pts=[(-0.04, -0.14), (0.20, -0.22), (0.42, -0.17), (0.56, -0.10), (0.84, -0.06), (1.0, -0.02), (1.02, 0.08),
                     (0.92, 0.14), (0.96, 0.18), (0.86, 0.24), (0.60, 0.28), (0.30, 0.36), (0.04, 0.38), (-0.06, 0.24)],
                jaw=6, hinge=(0.60, 0.16), eye=(0.42, -0.06), er=0.06, nostril=(0.99, 0.02), mouth=(0.62, 0.17), muzzle=(0.80, 0.0),
                nose=True),
    "fox": dict(pts=[(-0.04, -0.12), (0.18, -0.20), (0.40, -0.15), (0.56, -0.09), (0.86, -0.04), (1.0, 0.0), (1.01, 0.07),
                     (0.92, 0.11), (0.94, 0.14), (0.84, 0.19), (0.60, 0.24), (0.30, 0.32), (0.04, 0.34), (-0.06, 0.22)],
                jaw=6, hinge=(0.60, 0.13), eye=(0.42, -0.06), er=0.055, nostril=(0.99, 0.02), mouth=(0.62, 0.14), muzzle=(0.80, 0.0),
                nose=True),
    "wolf": dict(pts=[(-0.04, -0.15), (0.20, -0.23), (0.42, -0.17), (0.56, -0.10), (0.84, -0.06), (1.0, -0.02), (1.02, 0.08),
                      (0.92, 0.14), (0.96, 0.18), (0.86, 0.24), (0.60, 0.29), (0.30, 0.38), (0.04, 0.40), (-0.06, 0.26)],
                 jaw=6, hinge=(0.60, 0.16), eye=(0.42, -0.07), er=0.05, nostril=(0.99, 0.02), mouth=(0.62, 0.17), muzzle=(0.80, 0.0),
                 nose=True),
    "cat": dict(pts=[(-0.04, -0.22), (0.20, -0.36), (0.50, -0.34), (0.70, -0.20), (0.84, -0.10), (0.92, 0.0), (0.92, 0.08),
                     (0.82, 0.16), (0.86, 0.20), (0.74, 0.28), (0.50, 0.38), (0.22, 0.42), (0.0, 0.36), (-0.08, 0.16)],
                jaw=6, hinge=(0.70, 0.16), eye=(0.58, -0.12), er=0.10, nostril=(0.91, 0.03), mouth=(0.74, 0.18), muzzle=(0.80, 0.08),
                nose=True, slit=True),
    # (the big cats: a deep round skull, a short deep muzzle, a heavy chin, the ruff of the cheek below the ear)
    "tiger": dict(pts=[(-0.05, -0.22), (0.16, -0.38), (0.44, -0.38), (0.62, -0.28), (0.82, -0.22), (0.97, -0.14), (1.01, 0.0),
                       (0.97, 0.10), (0.97, 0.15), (0.90, 0.30), (0.68, 0.38), (0.40, 0.47), (0.12, 0.50), (-0.08, 0.22)],
                  jaw=6, hinge=(0.72, 0.14), eye=(0.52, -0.17), er=0.06, nostril=(0.99, -0.06), mouth=(0.80, 0.16), muzzle=(0.84, 0.10),
                  nose=True),
    "lion": dict(pts=[(-0.05, -0.22), (0.16, -0.36), (0.44, -0.36), (0.62, -0.27), (0.84, -0.22), (0.99, -0.14), (1.03, 0.0),
                      (0.99, 0.10), (0.99, 0.15), (0.92, 0.31), (0.70, 0.38), (0.40, 0.46), (0.12, 0.48), (-0.08, 0.22)],
                 jaw=6, hinge=(0.72, 0.14), eye=(0.52, -0.16), er=0.055, nostril=(1.01, -0.06), mouth=(0.80, 0.16), muzzle=(0.84, 0.10),
                 nose=True),
    "bear": dict(pts=[(-0.04, -0.24), (0.24, -0.32), (0.48, -0.20), (0.70, -0.10), (0.94, -0.06), (1.02, 0.04), (0.98, 0.14),
                      (0.88, 0.18), (0.90, 0.22), (0.76, 0.28), (0.50, 0.34), (0.22, 0.44), (0.0, 0.42), (-0.08, 0.20)],
                 jaw=6, hinge=(0.66, 0.18), eye=(0.44, -0.10), er=0.05, nostril=(0.99, 0.03), mouth=(0.70, 0.19), muzzle=(0.82, 0.02),
                 nose=True),
    "pig": dict(pts=[(-0.04, -0.20), (0.24, -0.26), (0.60, -0.16), (0.92, -0.10), (1.0, -0.06), (1.02, 0.12), (0.92, 0.16),
                     (0.92, 0.20), (0.80, 0.26), (0.56, 0.32), (0.28, 0.42), (0.04, 0.42), (-0.06, 0.26)],
                jaw=6, hinge=(0.80, 0.16), eye=(0.40, -0.06), er=0.045, nostril=(1.0, 0.03), mouth=(0.86, 0.17), muzzle=(0.86, 0.0)),
    # (the elephant's head hangs: "along" is down from the crown to the mouth, the forehead side is the front)
    "elephant": dict(pts=[(-0.06, -0.04), (0.04, -0.30), (0.28, -0.42), (0.58, -0.38), (0.84, -0.32), (1.0, -0.16), (1.02, 0.02),
                          (0.96, 0.10), (0.84, 0.22), (0.60, 0.34), (0.30, 0.42), (0.06, 0.38), (-0.08, 0.16)],
                     jaw=6, hinge=(0.86, 0.10), eye=(0.50, -0.17), er=0.036, nostril=(0.9, 0.0), mouth=(0.97, 0.06), muzzle=(0.8, 0.0)),
    "camel": dict(pts=[(-0.06, -0.16), (0.16, -0.27), (0.42, -0.20), (0.72, -0.17), (0.94, -0.15), (1.03, -0.03), (1.0, 0.10),
                       (0.98, 0.14), (0.90, 0.25), (0.62, 0.26), (0.34, 0.32), (0.10, 0.34), (-0.06, 0.20)],
                  jaw=6, hinge=(0.74, 0.12), eye=(0.30, -0.09), er=0.075, nostril=(0.93, -0.07), mouth=(0.93, 0.13), muzzle=(0.80, 0.0)),
    "rabbit": dict(pts=[(-0.06, -0.20), (0.18, -0.36), (0.48, -0.36), (0.74, -0.24), (0.94, -0.08), (1.0, 0.04), (0.94, 0.14),
                        (0.92, 0.18), (0.74, 0.30), (0.46, 0.38), (0.16, 0.36), (-0.08, 0.14)],
                   jaw=5, hinge=(0.74, 0.14), eye=(0.50, -0.10), er=0.10, nostril=(0.98, 0.0), mouth=(0.82, 0.18), muzzle=(0.84, 0.06),
                   nose=True),
    "croc": dict(pts=[(-0.04, -0.12), (0.10, -0.20), (0.20, -0.14), (0.45, -0.09), (0.80, -0.075), (0.94, -0.11), (1.01, -0.05),
                      (1.0, 0.02), (0.97, 0.07), (0.60, 0.10), (0.30, 0.15), (0.08, 0.22), (-0.05, 0.12)],
                 jaw=5, hinge=(0.32, 0.03), eye=(0.11, -0.125), er=0.032, nostril=(0.95, -0.085), mouth=(0.98, 0.03), muzzle=(0.8, 0.0)),
}


class _Head:
    """the frame of the head: poll, direction, size"""

    def __init__(self, poll, ang, hl):
        self.p, self.hl = poll, hl
        self.d = (math.cos(ang), math.sin(ang))
        self.n = (-math.sin(ang), math.cos(ang))
        self.ang = ang

    def __call__(self, u, v):
        return (self.p[0] + (u * self.d[0] + v * self.n[0]) * self.hl, self.p[1] + (u * self.d[1] + v * self.n[1]) * self.hl)


def _head_outline(hd, kind, open_k):
    h = HEADS[kind]
    pts = list(h["pts"])
    j = h["jaw"]
    if open_k:
        hx, hy = h["hinge"]
        g = 0.22 * open_k
        for i in range(len(pts) - j, len(pts)):
            u, v = pts[i]
            if u > hx - 0.25:
                pts[i] = _rot((u, v), (hx - 0.25, hy), g * min(1.0, (u - hx + 0.25) / 0.3))
    return [hd(u, v) for u, v in pts], pts


# ------------------------------------------------------------------------------------------------ drawing
def _poly(c, pts, fill):
    c.d.polygon(c.P(pts), fill=rgba(fill) if len(fill) == 3 else fill)


def _ink(c, pts):
    """the outline pass: the shape fattened by the outline width, in ink"""
    pp = c.P(pts)
    c.d.polygon(pp, fill=INK)
    c.d.line(pp + [pp[0]], fill=INK, width=c.W(OW * 2), joint="curve")


def _group(c, shapes, extra_fn=None, soft_fn=None, soft_r=0.0):
    """shapes [(points, colour)] drawn with one outline round all of them; soft_fn(layer) is the shading (blurred,
    so light and shade melt into each other), extra_fn(layer) the markings - both kept inside the shapes"""
    for pts, _ in shapes:
        _ink(c, pts)
    for pts, col in shapes:
        _poly(c, pts, col)
    if extra_fn is None and soft_fn is None:
        return
    mask = Image.new("L", (c.w, c.h), 0)
    md = ImageDraw.Draw(mask)
    for pts, _ in shapes:
        md.polygon(c.P(pts), fill=255)
    for fn, blur in ((soft_fn, soft_r), (extra_fn, 0.0)):
        if fn is None:
            continue
        layer = Canvas((c.x0, c.y0, c.x1, c.y1), c.ppu, c.ss)
        fn(layer)
        img = layer.img
        if blur > 0:
            img = img.filter(ImageFilter.GaussianBlur(blur * c.k))
        img.putalpha(ImageChops.multiply(img.getchannel("A"), mask))
        c.img.alpha_composite(img)


def _foot(a, pts, col, dark):
    """the hoof or the paw at the end of a leg: returns (outline points, colour)"""
    H = a.H
    x3, y3 = pts[-2]
    x4, y4 = pts[-1]
    ang = math.atan2(x4 - x3, y4 - y3)          # 0 = straight down
    rest = a.fs["front"]
    g = ang - math.atan2(rest[-1][0] - rest[-2][0], rest[-1][1] - rest[-2][1])

    def Rt(u, v):
        return _rot((x4 + u * H, y4 + v * H), (x4, y4), g)
    if a.fs["feet"] == "pad":
        if a.fk == "elephant":
            # the round foot of a pillar leg, a little wider at the sole
            return [Rt(-0.095, -0.03), Rt(0.095, -0.03), Rt(0.112, 0.045), Rt(-0.10, 0.045)], col
        # the camel's broad soft foot
        return catmull([Rt(-0.045, -0.02), Rt(0.04, -0.03), Rt(0.11, 0.02), Rt(0.11, 0.05), Rt(-0.06, 0.05)], True, 4), shade(col, 0.86)
    if a.fs["feet"] == "paw":
        big = 1.05 if a.fk in ("tiger", "lion", "bear") else 1.6 if a.fk == "crocodile" else 0.9
        sh = [Rt(-0.05 * big, -0.02), Rt(0.0, -0.045 * big), Rt(0.07 * big, -0.03 * big), Rt(0.095 * big, 0.01), Rt(0.08 * big, 0.035),
              Rt(-0.04 * big, 0.035), Rt(-0.065 * big, 0.01)]
        return catmull(sh, True, 5), col
    hs = 1.15 if a.fk in ("cow", "buffalo") else 1.0
    sh = [Rt(-0.045 * hs, -0.005), Rt(0.040 * hs, -0.008), Rt(0.075 * hs, 0.074), Rt(-0.055 * hs, 0.074)]
    return sh, dark


def _leg_shapes(a, pts, widths, col):
    H = a.H
    w = [x * H for x in widths]
    if a.fs["feet"] == "paw":
        leg = _stroke(pts[:-1] + [pts[-1]], w[:-1] + [w[-1] * 0.9])
    else:
        leg = _stroke(pts, w)
    hoofc = (50, 42, 38) if a.fk not in ("pig",) else shade(col, 0.7)
    foot, fcol = _foot(a, pts, col, hoofc)
    return leg, foot, fcol


def _torso(a, P):
    sp, H = a.fs, a.H
    pts = [(x * H, y * H + P["dy"]) for x, y in sp["torso"]]
    if P["tilt"]:
        pts = [_rot(p, P["pivot"], P["tilt"]) for p in pts]
    if sp.get("shaggy") or sp.get("wool"):
        # round tufts of wool (sheep) or of long hair (bear) all round the outline
        sm = catmull(pts, True, 10)
        out = []
        cx = sum(x for x, _ in sm) / len(sm)
        cy = sum(y for _, y in sm) / len(sm)
        per = len(sm) / (30 if sp.get("wool") else 40)
        for i, (x, y) in enumerate(sm):
            dx, dy = x - cx, y - cy
            d = math.hypot(dx, dy) or 1.0
            k = (0.045 if sp.get("wool") else 0.03) * H * abs(math.sin(math.pi * i / per))
            if sp.get("shaggy"):
                k *= 1.0 if dy > 0 else 0.5
            out.append((x + dx / d * k, y + dy / d * k))
        return out
    return catmull(pts, True, 8)


def _body_pt(a, P, x, y):
    p = (x * a.H, y * a.H + P["dy"])
    return _rot(p, P["pivot"], P["tilt"]) if P["tilt"] else p


def _neck_and_head(a, P, open_k):
    if P["mode"] == "sleep" and "sleep_g" not in P:
        # asleep the head sinks until the chin rests on the ground (or on the forelegs) - no further: it used to go
        # on down into the earth
        ng = P["neck_g"]
        while ng > 0.0:
            P["neck_g"] = ng
            P["sleep_g"] = ng
            if max(y for _, y in _neck_and_head(a, P, 0)[1]) <= -0.015 * a.H:
                break
            ng -= 0.06
        P["neck_g"] = P["sleep_g"] = max(0.0, ng)
    sp, H = a.fs, a.H
    base = _body_pt(a, P, *sp["neck_in"])
    g = P["neck_g"] + P["tilt"]
    nt = _rot(_body_pt(a, P, *sp["neck_top"]), base, P["neck_g"] * 0.3)
    nb = _rot(_body_pt(a, P, *sp["neck_bot"]), base, P["neck_g"] * 0.3)
    poll = _rot(_body_pt(a, P, *sp["poll"]), base, P["neck_g"])
    hd = _Head(poll, sp["ang"] + g * 0.6, sp["hl"] * H)
    head, local = _head_outline(hd, sp["head"], open_k)
    h = HEADS[sp["head"]]
    if sp["head"] in ("elephant", "rabbit", "camel", "tiger", "lion"):
        head = catmull(head, True, 5)
    throat = hd(*h["pts"][-2])
    mid_t = ((nt[0] + poll[0]) / 2, (nt[1] + poll[1]) / 2)
    dx, dy = poll[0] - nt[0], poll[1] - nt[1]
    d = math.hypot(dx, dy) or 1.0
    crest = (mid_t[0] + dy / d * sp["arch"] * H, mid_t[1] - dx / d * sp["arch"] * H)
    mid_b = ((nb[0] + throat[0]) / 2, (nb[1] + throat[1]) / 2)
    dx, dy = throat[0] - nb[0], throat[1] - nb[1]
    d = math.hypot(dx, dy) or 1.0
    underp = (mid_b[0] - dy / d * sp["under"] * H, mid_b[1] + dx / d * sp["under"] * H)
    neck = catmull([nt, crest, poll, hd(0.12, 0.10), throat, underp, nb, base], True, 8)
    return neck, head, hd, (nt, crest, poll, throat, underp, nb)


# ---- tails
def _tail(a, P, tt, moving):
    sp, H, col = a.fs, a.H, a.col
    kind = sp["tail"]
    r = _body_pt(a, P, *sp["tail_at"])
    sw = math.sin(tt * 2 * math.pi) * (1.0 if moving else 0.6)
    shapes, lines = [], []
    lying = P["mode"] in ("lie", "sleep", "sit")
    if kind == "puff":
        shapes.append((catmull([(r[0] + 0.10 * H, r[1] - 0.12 * H), (r[0] - 0.06 * H, r[1] - 0.20 * H), (r[0] - 0.18 * H, r[1] - 0.06 * H),
                                (r[0] - 0.10 * H, r[1] + 0.10 * H), (r[0] + 0.06 * H, r[1] + 0.10 * H)], True, 6), light(col, 0.5)))
    if kind == "horse":
        hair = (34, 26, 24) if a.col != (236, 230, 222) else (240, 236, 228)
        pts = [r, (r[0] - 0.10 * H, r[1] + 0.02 * H), (r[0] - 0.20 * H + sw * 0.02 * H, r[1] + 0.25 * H),
               (r[0] - 0.22 * H + sw * 0.05 * H, r[1] + 0.55 * H), (r[0] - 0.16 * H + sw * 0.07 * H, r[1] + 0.70 * H),
               (r[0] - 0.08 * H + sw * 0.06 * H, r[1] + 0.60 * H), (r[0] - 0.05 * H + sw * 0.03 * H, r[1] + 0.30 * H), (r[0] + 0.02 * H, r[1] + 0.06 * H)]
        shapes.append((catmull(pts, True, 8), hair))
        for k in range(5):
            f = 0.2 + k * 0.15
            lines.append(([(r[0] - 0.06 * H - k * 0.025 * H, r[1] + 0.10 * H), (r[0] - 0.13 * H - k * 0.02 * H + sw * 0.03 * H, r[1] + 0.40 * H),
                           (r[0] - 0.10 * H - k * 0.025 * H + sw * 0.06 * H, r[1] + (0.5 + f * 0.3) * H)], rgba(light(hair, 0.18), 150)))
    elif kind == "switch":
        tl = {"elephant": 0.60, "camel": 0.55}.get(a.fk, 1.0)
        pts = [r, (r[0] - 0.05 * H, r[1] + 0.2 * H * tl), (r[0] - 0.04 * H + sw * 0.04 * H, r[1] + 0.55 * H * tl),
               (r[0] - 0.02 * H + sw * 0.06 * H, r[1] + 0.75 * H * tl)]
        shapes.append((_stroke(pts, [0.06 * H, 0.04 * H, 0.03 * H, 0.03 * H]), col))
        e = pts[-1]
        tuft = (40, 36, 34) if col[0] > 120 else (24, 22, 22)
        tk = 0.5 if a.fk in ("elephant", "camel") else 1.0
        shapes.append((catmull([(e[0] - 0.035 * H * tk, e[1] - 0.04 * H * tk), (e[0] + 0.035 * H * tk, e[1] - 0.04 * H * tk),
                                (e[0] + 0.04 * H * tk, e[1] + 0.08 * H * tk), (e[0], e[1] + 0.14 * H * tk), (e[0] - 0.04 * H * tk, e[1] + 0.08 * H * tk)],
                               True, 5), tuft))
    elif kind == "curl":
        pts = [r, (r[0] - 0.12 * H, r[1] - 0.10 * H), (r[0] - 0.10 * H, r[1] - 0.30 * H + sw * 0.02 * H), (r[0] + 0.02 * H, r[1] - 0.34 * H),
               (r[0] + 0.08 * H, r[1] - 0.24 * H)]
        shapes.append((_stroke(pts, [0.09 * H, 0.09 * H, 0.08 * H, 0.06 * H, 0.03 * H]), col))
    elif kind in ("brush", "hang"):
        drop = 0.62 if kind == "hang" else 0.50
        pts = [r, (r[0] - 0.14 * H, r[1] + 0.12 * H), (r[0] - 0.24 * H + sw * 0.03 * H, r[1] + drop * 0.6 * H),
               (r[0] - 0.26 * H + sw * 0.06 * H, r[1] + drop * H)]
        wk = 1.25 if kind == "brush" else 0.9
        shapes.append((_stroke(pts, [0.10 * H * wk, 0.17 * H * wk, 0.17 * H * wk, 0.06 * H]), col))
        tip = pts[-1]
        tipc = (246, 242, 236) if a.fk == "fox" else (40, 36, 34)
        lines.append(("tip", tip, tipc))
    elif kind in ("cat", "tiger", "lion"):
        if kind == "cat":
            pts = [r, (r[0] - 0.22 * H, r[1] + 0.10 * H), (r[0] - 0.36 * H, r[1] - 0.10 * H + sw * 0.04 * H),
                   (r[0] - 0.34 * H + sw * 0.06 * H, r[1] - 0.45 * H), (r[0] - 0.24 * H + sw * 0.08 * H, r[1] - 0.58 * H)]
            w = [0.09, 0.08, 0.075, 0.07, 0.06]
        else:
            pts = [r, (r[0] - 0.18 * H, r[1] + 0.14 * H), (r[0] - 0.26 * H, r[1] + 0.45 * H + sw * 0.02 * H),
                   (r[0] - 0.36 * H + sw * 0.05 * H, r[1] + 0.70 * H), (r[0] - 0.50 * H + sw * 0.08 * H, r[1] + 0.64 * H)]
            w = [0.09, 0.075, 0.065, 0.06, 0.055]
        shapes.append((_stroke(pts, [x * H for x in w]), col))
        if kind == "lion":
            e = pts[-1]
            shapes.append((catmull([(e[0] + 0.03 * H, e[1] - 0.03 * H), (e[0] - 0.06 * H, e[1] - 0.06 * H), (e[0] - 0.12 * H, e[1] + 0.02 * H),
                                    (e[0] - 0.04 * H, e[1] + 0.06 * H)], True, 5), (96, 62, 34)))
        lines.append(("rings" if kind == "tiger" else "none", pts, None))
    elif kind == "flick":
        pts = [r, (r[0] - 0.04 * H, r[1] - 0.10 * H + sw * 0.02 * H), (r[0] - 0.02 * H, r[1] - 0.16 * H)]
        shapes.append((_stroke(pts, [0.06 * H, 0.05 * H, 0.03 * H]), col))
    elif kind == "deer":
        pts = [r, (r[0] - 0.08 * H, r[1] + 0.04 * H + sw * 0.01 * H), (r[0] - 0.10 * H, r[1] + 0.14 * H)]
        shapes.append((_stroke(pts, [0.07 * H, 0.07 * H, 0.04 * H]), col))
    elif kind == "sheep":
        pts = [r, (r[0] - 0.06 * H, r[1] + 0.10 * H), (r[0] - 0.06 * H, r[1] + 0.22 * H)]
        shapes.append((_stroke(pts, [0.09 * H, 0.08 * H, 0.06 * H]), col))
    elif kind == "pig":
        pts = [r, (r[0] - 0.08 * H, r[1] - 0.02 * H), (r[0] - 0.12 * H, r[1] + 0.06 * H), (r[0] - 0.07 * H, r[1] + 0.09 * H),
               (r[0] - 0.08 * H, r[1] + 0.02 * H)]
        shapes.append((_stroke(pts, [0.03 * H] * 5), col))
    if lying and kind in ("horse", "switch", "hang", "brush", "tiger", "lion") and a.fk not in ("elephant", "camel"):
        # lying or sitting, a hanging tail lies along the ground behind
        allp = [_rot(p, r, 1.15) for pts, _ in shapes for p in pts]
        over = max(y for _, y in allp) - r[1]
        fk = min(1.0, (-0.02 * H - r[1]) / over) if over > 1e-6 else 1.0

        def lay(p):
            q = _rot(p, r, 1.15)
            return (q[0], r[1] + (q[1] - r[1]) * fk if q[1] > r[1] else q[1])
        shapes = [([lay(p) for p in pts], cc) for pts, cc in shapes]
        new = []
        for item in lines:
            if item[0] == "tip":
                new.append(("tip", lay(item[1]), item[2]))
            elif item[0] in ("rings", "none"):
                new.append((item[0], [lay(p) for p in item[1]], item[2]))
            else:
                new.append(([lay(p) for p in item[0]], item[1]))
        lines = new
    return shapes, lines


def _render(a, mode, u, tt, open_k, blink):
    sp, H = a.fs, a.H
    col = a.col
    P = _pose(a, mode, u, tt)
    legs = P["legs"]
    far_col = shade(col, 0.70)
    legcol = sp.get("legcol")
    # what each part looks like
    torso = _torso(a, P)
    neck, head, hd, nk = _neck_and_head(a, P, open_k)
    tail_shapes, tail_lines = _tail(a, P, tt, mode in ("walk", "run"))
    extra = _extras(a, P, hd, mode in ("walk", "run"))
    allpts = torso + neck + head + [p for s, _ in tail_shapes for p in s] + [p for key in legs for p in legs[key][0]] \
        + [p for s, _ in extra for p in s]
    x0 = min(x for x, _ in allpts) - 0.3 * H
    x1 = max(x for x, _ in allpts) + 0.3 * H
    y0 = min(y for _, y in allpts) - 0.45 * H
    c = Canvas((x0, y0, x1, 0.12 * H), a.ppu, 2)

    def leg_set(keys, lc):
        out = []
        for key in keys:
            pts = legs[key][0]
            hind = key[0] == "h"
            leg, foot, fcol = _leg_shapes(a, pts, sp["hw"] if hind else sp["fw"], lc)
            out.append((key, pts, leg, foot, fcol))
        return out
    far = leg_set(("hf", "ff"), far_col)
    near = leg_set(("hn", "fn"), col)

    # 1. the far legs, darker, behind the body
    def far_marks(l):
        for key, pts, leg, foot, fcol in far:
            _leg_marks(a, l, key, pts, 0.75)
    _group(c, [(leg, far_col) for _, _, leg, _, _ in far] + [(foot, fcol) for _, _, _, foot, fcol in far], far_marks)

    # 2. the far ear / horn
    _head_back(a, c, hd, P)
    # 3. the tail (on the far side of the near thigh)
    if tail_shapes:
        def tail_marks(l):
            for item in tail_lines:
                if item[0] == "tip":
                    _, tip, tipc = item
                    l.circle(tip[0], tip[1], 0.09 * H, tipc, None, 0)
                elif item[0] == "rings":
                    for i in range(1, 5):
                        p = item[1][min(len(item[1]) - 1, i)]
                        l.circle(p[0], p[1], 0.05 * H, (28, 20, 16), None, 0)
                elif item[0] == "none":
                    pass
                else:
                    pts, lc = item
                    l.line(catmull(pts, False, 6), rgba(lc), max(1.0, 0.012 * H))
        _group(c, tail_shapes, tail_marks)

    # 4. body, neck, head and the near legs: one outline round them all. (Lying or sitting, the folded near legs get
    # their own line from the elbow / the stifle down, drawn over the body: a folded leg lies in FRONT of the belly
    # and must show against it - without it the legs vanished into the body and the animal was a loaf with two
    # hooves sticking out.)
    down = mode in ("lie", "sleep", "sit")
    shapes = [(torso, col), (neck, col), (head, col)] + extra
    for key, pts, leg, foot, fcol in near:
        shapes.append((leg, col))
    for key, pts, leg, foot, fcol in near:
        shapes.append((foot, fcol))
    if sp.get("dewlap"):
        nt, crest, poll, throat, underp, nb = nk
        dl = catmull([nb, (nb[0] + 0.02 * H, nb[1] + 0.12 * H), ((nb[0] + throat[0]) / 2 + 0.04 * H, (nb[1] + throat[1]) / 2 + 0.16 * H),
                      (throat[0] + 0.02 * H, throat[1] + 0.06 * H), throat, underp], True, 8)
        shapes.insert(1, (dl, col))

    def soft(l):
        _shading(a, l, P, torso, [] if down else near)

    def marks(l):
        if not down:
            _muscles(a, l, P, near)
        else:
            for key, pts, leg, foot, fcol in near:
                _leg_marks(a, l, key, pts, 1.0)
        _coat(a, l, P, torso, neck, head, hd, near)
    _group(c, shapes, marks, soft, 0.06 * H)
    if down:
        for key, pts, leg, foot, fcol in near:
            wd = [x * H for x in (sp["hw"] if key[0] == "h" else sp["fw"])]
            c.line(_stroke(pts[1:], wd[1:], False), INK, OW)
            if sp["feet"] != "paw":
                c.poly(foot, fcol, INK, OW)
            if key == "hn":
                # the round of the haunch above the folded leg
                h0, s1 = pts[0], pts[1]
                c.line(catmull([(h0[0] - 0.20 * H, h0[1] + 0.10 * H), (h0[0] - 0.06 * H, h0[1] - 0.10 * H), (h0[0] + 0.16 * H, h0[1] - 0.06 * H),
                                (s1[0] + 0.02 * H, s1[1] - wd[1] * 0.5)], False, 8), rgba(mix(col, (20, 14, 12), 0.5), 200), max(1.2, 0.012 * H))
    _after(a, c, P, hd, extra)
    # 5. the head's features, the near ear, horns, mane
    _head_front(a, c, hd, P, open_k, blink, nk)
    img = c.result()
    return img, c.origin_px(0, 0), c.ppu


def _extras(a, P, hd, moving):
    """parts that grow out of the body and share its outline: the elephant's trunk, the crocodile's tail"""
    H, col = a.H, a.col
    tt = P.get("tt", 0.0)
    out = []
    if a.fk == "elephant":
        p0 = hd(0.80, -0.20)
        room = max(0.12 * H, -0.03 * H - p0[1])            # how far it can hang before the ground
        k = min(1.0, room / (0.70 * H))
        sw = math.sin(tt * 2 * math.pi) * 0.03 * H
        fwd = (1.0 - k) * 0.5 * H                          # (lying down: what does not hang lies forward on the ground)
        cl = [p0, (p0[0] + 0.09 * H + fwd * 0.2, p0[1] + 0.22 * H * k), (p0[0] + 0.10 * H + fwd * 0.5 + sw, p0[1] + 0.46 * H * k),
              (p0[0] + 0.07 * H + fwd * 0.8 + sw * 1.6, p0[1] + 0.63 * H * k), (p0[0] + 0.13 * H + fwd + sw * 2, p0[1] + 0.70 * H * k),
              (p0[0] + 0.20 * H + fwd + sw * 2, p0[1] + 0.66 * H * k)]
        P["trunk"] = cl
        out.append((_stroke(cl, [0.25 * H, 0.21 * H, 0.16 * H, 0.12 * H, 0.09 * H, 0.07 * H]), col))
    elif a.fk == "crocodile":
        r = _body_pt(a, P, *a.fs["tail_at"])
        w = math.sin(tt * 2 * math.pi) * (0.05 if moving else 0.02) * H
        cl = [(r[0] + 0.3 * H, r[1]), r, (r[0] - 0.9 * H, min(-0.16 * H, r[1] + 0.22 * H) + w), (r[0] - 1.8 * H, -0.13 * H - w),
              (r[0] - 2.6 * H, -0.09 * H + w), (r[0] - 3.2 * H, -0.06 * H)]
        P["ctail"] = cl
        out.append((_stroke(cl, [0.52 * H, 0.50 * H, 0.36 * H, 0.24 * H, 0.13 * H, 0.04 * H]), col))
    return out


def _after(a, c, P, hd, extra):
    """drawn over the finished body: the crocodile's keeled scutes, the elephant's tusk and ear"""
    H, col = a.H, a.col
    if a.fk == "crocodile":
        dk = shade(col, 0.78)
        pts = [(x * H, y * H) for x, y in a.fs["torso"][:5]]
        line = catmull([_body_pt(a, P, x / H, y / H) for x, y in pts], False, 8)
        for i in range(2, len(line) - 3, 3):
            x, y = line[i]
            c.poly([(x - 0.09 * H, y + 0.02 * H), (x - 0.01 * H, y - 0.10 * H), (x + 0.08 * H, y + 0.02 * H)], dk, INK, OW * 0.7)
        tl = catmull(P["ctail"][1:], False, 8)
        n = len(tl)
        for i in range(1, n - 2, 2):
            f = i / n
            x, y = tl[i]
            wd = (0.50 - 0.46 * f) * H / 2
            c.poly([(x - 0.08 * H, y - wd + 0.02 * H), (x - 0.01 * H, y - wd - (0.13 - 0.07 * f) * H), (x + 0.07 * H, y - wd + 0.02 * H)], dk, INK, OW * 0.7)
    if a.fk == "elephant":
        tr = catmull(P["trunk"], False, 6)
        for i in range(3, len(tr) - 2, 2):
            x, y = tr[i]
            dx, dy = tr[i + 1][0] - tr[i - 1][0], tr[i + 1][1] - tr[i - 1][1]
            d = math.hypot(dx, dy) or 1.0
            w = (0.11 - 0.075 * i / len(tr)) * H
            c.line(catmull([(x - dy / d * w, y + dx / d * w), (x + dx / d * 0.012 * H, y + dy / d * 0.012 * H), (x + dy / d * w * 0.2, y - dx / d * w * 0.2)], False, 4),
                   rgba(shade(col, 0.68), 130), max(1.0, 0.007 * H))
        # the tusk: from the lip beside the root of the trunk, forward and down, the tip turning up
        t0 = hd(0.90, -0.10)
        tk = [t0, (t0[0] + 0.10 * H, t0[1] + 0.13 * H), (t0[0] + 0.22 * H, t0[1] + 0.20 * H), (t0[0] + 0.32 * H, t0[1] + 0.17 * H)]
        c.brush(catmull(tk, False, 8), 0.075 * H, 0.02 * H, color=INK)
        c.brush(catmull(tk, False, 8), 0.058 * H, 0.008 * H, color=(244, 236, 214))
        # the lip of skin the tusk grows out of
        c.poly(catmull([hd(0.80, -0.18), hd(0.96, -0.14), hd(0.98, -0.02), hd(0.84, -0.03)], True, 5), col, None, 0)
        c.line(catmull([hd(0.96, -0.14), hd(0.99, -0.07), hd(0.97, -0.01)], False, 4), INK, max(1.2, 0.010 * H))
        # the ear: a small rounded flap, its lower corner turned forward, hanging against the neck
        e = catmull([hd(0.06, 0.10), hd(-0.03, 0.40), hd(0.16, 0.64), hd(0.48, 0.68), hd(0.74, 0.50), hd(0.64, 0.28), hd(0.40, 0.17),
                     hd(0.20, 0.10)], True, 8)
        c.poly(e, shade(col, 0.93), INK, OW)
        c.line(catmull([hd(0.14, 0.18), hd(0.12, 0.40), hd(0.28, 0.56)], False, 5), rgba(shade(col, 0.72), 180), max(1.0, 0.010 * H))
        c.line(catmull([hd(0.30, 0.22), hd(0.40, 0.40), hd(0.56, 0.52)], False, 5), rgba(shade(col, 0.72), 120), max(1.0, 0.008 * H))
        for u, v in ((0.62, 0.50), (0.56, 0.58), (0.68, 0.44), (0.50, 0.62)):
            c.circle(*hd(u, v), 0.012 * H, rgba((196, 156, 150), 150), None, 0)       # the pale freckles at the ear's edge


def _lower(a, key, pts, start):
    """the leg from a point part-way down (start = joint index + fraction) to the foot, for stockings and socks"""
    H = a.H
    sp = a.fs
    wd = [x * H * 1.15 for x in (sp["hw"] if key[0] == "h" else sp["fw"])]
    i = int(start)
    f = start - i
    p0 = (pts[i][0] + (pts[i + 1][0] - pts[i][0]) * f, pts[i][1] + (pts[i + 1][1] - pts[i][1]) * f)
    w0 = wd[i] + (wd[i + 1] - wd[i]) * f
    return _stroke([p0] + pts[i + 1:], [w0] + wd[i + 1:])


def _leg_marks(a, l, key, pts, k):
    H = a.H
    sp = a.fs
    if sp.get("legcol"):
        l.poly(_lower(a, key, pts, 1.15), shade(sp["legcol"], k), None, 0)
    if a.fk == "horse":
        # dark "points": the legs black below the knee and hock
        l.poly(_lower(a, key, pts, 2.05), shade((40, 30, 26), k), None, 0)
        if key == "hn" and sp.get("sock", True):
            l.poly(_lower(a, key, pts, 3.0), shade((240, 236, 228), k), None, 0)
    if a.fk == "elephant":
        x4, y4 = pts[-1]
        for dx in (-0.02, 0.035, 0.085):
            l.ellipse(x4 + dx * H, y4 + 0.030 * H, 0.020 * H, 0.014 * H, shade((232, 222, 200), k), None, 0)
        for f in (0.35, 0.5, 0.65):
            p0, p1 = pts[2], pts[3]
            x, y = pts[1][0] + (p0[0] - pts[1][0]) * f, pts[1][1] + (p0[1] - pts[1][1]) * f
            l.line(catmull([(x - 0.09 * H, y), (x, y + 0.012 * H), (x + 0.09 * H, y)], False, 4), rgba(shade(a.col, 0.7), 110), max(1.0, 0.006 * H))
    if a.fk == "tiger":
        for i in range(1, 3):
            p0, p1 = pts[i], pts[i + 1]
            for f in (0.3, 0.7):
                x, y = p0[0] + (p1[0] - p0[0]) * f, p0[1] + (p1[1] - p0[1]) * f
                l.brush([(x - 0.08 * H, y - 0.02 * H), (x, y + 0.01 * H), (x + 0.07 * H, y - 0.01 * H)], 0.035 * H, 0.004 * H, color=(26, 18, 14))
    if a.fk == "fox" or sp.get("socks"):
        l.poly(_lower(a, key, pts, 1.7), shade(sp.get("socks", (48, 34, 30)), k), None, 0)
    if a.fk in ("dog", "cat") and a.white and key[1] == "n":
        l.poly(_lower(a, key, pts, 2.6), shade((246, 242, 236), k), None, 0)


def _shading(a, l, P, torso, near):
    """light from above: the back lit, the belly and the inside of the legs in shade; the muscles of the shoulder
    and the haunch as soft lines"""
    H, col = a.H, a.col
    dy = P["dy"]
    dark = shade(col, 0.72)
    ys = [y for _, y in torso]
    top, bot = min(ys), max(ys)
    mid = top + (bot - top) * 0.62
    l.poly([(-3 * H, mid), (3 * H, mid), (3 * H, 0.3 * H), (-3 * H, 0.3 * H)], rgba(dark, 110), None, 0)
    l.poly([(-3 * H, bot - 0.04 * H), (3 * H, bot - 0.04 * H), (3 * H, 0.3 * H), (-3 * H, 0.3 * H)], rgba(dark, 60), None, 0)
    l.ellipse(-0.05 * H, top + (bot - top) * 0.20, 0.50 * H, 0.07 * H, rgba(light(col, 0.30), 120), None, 0)
    sp = a.fs
    if sp.get("belly"):
        l.poly(catmull([(-0.45 * H, bot + 0.02 * H), (-0.30 * H, bot - 0.12 * H), (0.30 * H, bot - 0.12 * H), (0.50 * H, bot - 0.05 * H),
                        (0.50 * H, bot + 0.1 * H), (-0.45 * H, bot + 0.1 * H)], True, 6), sp["belly"], None, 0)
    # inside of the near legs a little darker below the body
    for key, pts, leg, foot, fcol in near:
        if a.fs.get("legcol"):
            continue
        b = pts[1]
        l.poly([(b[0] - 0.4 * H, bot + 0.02 * H), (b[0] + 0.4 * H, bot + 0.02 * H), (b[0] + 0.4 * H, bot + 0.10 * H), (b[0] - 0.4 * H, bot + 0.10 * H)],
               rgba(dark, 40), None, 0)


def _muscles(a, l, P, near):
    H, col = a.H, a.col
    lc = rgba(mix(col, (20, 14, 12), 0.45), 170)
    lw = max(1.0, 0.011 * H)
    for key, pts, leg, foot, fcol in near:
        if key == "hn":
            # the stifle: the front edge of the thigh rising into the flank, the haunch round above it
            s = pts[1]
            l.line(catmull([(s[0] + 0.05 * H, s[1] + 0.02 * H), (s[0] + 0.07 * H, s[1] - 0.14 * H), (s[0] + 0.0 * H, s[1] - 0.28 * H)], False, 6), lc, lw)
            l.line(catmull([(pts[0][0] - 0.16 * H, pts[0][1] - 0.02 * H), (pts[0][0] - 0.02 * H, pts[0][1] - 0.08 * H), (pts[0][0] + 0.12 * H, pts[0][1] + 0.04 * H)], False, 6),
                   rgba(mix(col, (20, 14, 12), 0.35), 110), lw)
        else:
            e = pts[1]
            # the elbow and the line of the shoulder blade up to the withers
            l.line(catmull([(e[0] - 0.06 * H, e[1] + 0.02 * H), (e[0] - 0.07 * H, e[1] - 0.10 * H), (e[0] - 0.02 * H, e[1] - 0.18 * H)], False, 6), lc, lw)
            sh = pts[0]
            l.line(catmull([(sh[0] + 0.10 * H, sh[1] + 0.06 * H), (sh[0] + 0.02 * H, sh[1] - 0.06 * H), (sh[0] - 0.08 * H, sh[1] - 0.18 * H)], False, 6),
                   rgba(mix(col, (20, 14, 12), 0.35), 110), lw)
        _leg_marks(a, l, key, pts, 1.0)


def _coat(a, l, P, torso, neck, head, hd, near):
    """the coat pattern"""
    H, sp, col = a.H, a.fs, a.col
    ys = [y for _, y in torso]
    top, bot = min(ys), max(ys)
    rng = __import__("random").Random(7)
    if a.fk == "tiger":
        xs = [x for x, _ in torso]
        for i in range(12):
            x = min(xs) + 0.10 * H + i * (max(xs) - min(xs) - 0.2 * H) / 11
            l.brush(catmull([(x - 0.02 * H, top - 0.02 * H), (x + 0.05 * H, top + 0.14 * H), (x - 0.01 * H, top + 0.28 * H + (i % 3) * 0.04 * H)], False, 5),
                    0.05 * H, 0.004 * H, color=(26, 18, 14))
            l.brush(catmull([(x + 0.03 * H, bot + 0.02 * H), (x, bot - 0.10 * H), (x + 0.04 * H, bot - 0.20 * H)], False, 5), 0.04 * H, 0.004 * H,
                    color=(26, 18, 14))
        nt, crest, poll, throat, underp, nb = None, None, None, None, None, None
    if sp.get("spots"):
        for row, (y0, n) in enumerate(((top + 0.12 * H, 9), (top + 0.24 * H, 10), (top + 0.36 * H, 8))):
            for i in range(n):
                x = -0.46 * H + i * 0.88 * H / n + (0.04 * H if row % 2 else 0)
                l.ellipse(x, y0 + rng.uniform(-0.02, 0.02) * H, 0.022 * H, 0.017 * H, (250, 246, 236), None, 0)
        l.poly(catmull([(-0.40 * H, bot + 0.04 * H), (-0.30 * H, bot - 0.08 * H), (0.30 * H, bot - 0.08 * H), (0.42 * H, bot), (0.42 * H, bot + 0.2 * H),
                        (-0.40 * H, bot + 0.2 * H)], True, 6), (246, 240, 228), None, 0)
    if sp.get("saddle"):
        l.poly(catmull([(-0.50 * H, top + 0.06 * H), (-0.20 * H, top - 0.02 * H), (0.30 * H, top), (0.36 * H, top + 0.10 * H), (0.0, top + 0.18 * H),
                        (-0.46 * H, top + 0.16 * H)], True, 8), rgba(sp["saddle"], 150), None, 0)
    if a.tabby:
        for i in range(8):
            x = -0.46 * H + i * 0.11 * H
            l.brush(catmull([(x, top - 0.02 * H), (x + 0.03 * H, top + 0.12 * H), (x, top + 0.22 * H)], False, 5), 0.03 * H, 0.003 * H,
                    color=rgba(shade(col, 0.6), 200))
    if a.white and a.fk in ("dog", "cat", "fox", "jackal", "wolf"):
        # the white or pale bib on the chest and throat
        nt, crest, poll, throat, underp, nb = _neck_and_head(a, P, 0)[3]
        pale = (246, 242, 236) if a.fk in ("dog", "cat", "fox") else light(col, 0.5)
        l.poly(catmull([throat, underp, nb, (nb[0] - 0.12 * H, nb[1] + 0.10 * H), (nb[0] - 0.14 * H, nb[1] - 0.10 * H), (throat[0] - 0.06 * H, throat[1])],
                       True, 6), pale, None, 0)
    if a.fk in ("tiger", "lion") or (a.fk == "cat" and a.white) or a.fk in ("dog", "fox", "wolf", "jackal"):
        # a pale muzzle and cheeks
        pale = (246, 242, 234) if a.fk != "lion" else (236, 214, 176)
        l.poly(catmull([hd(0.55, 0.06), hd(0.80, 0.0), hd(1.02, 0.10), hd(0.90, 0.30), hd(0.55, 0.40), hd(0.30, 0.36), hd(0.38, 0.16)], True, 6), pale, None, 0)
    if a.fk == "tiger":
        for u, v in ((0.30, -0.24), (0.40, -0.26), (0.20, -0.18)):
            l.brush([hd(u - 0.02, v - 0.02), hd(u + 0.02, v + 0.08)], 0.02 * H, 0.003 * H, color=(26, 18, 14))
        for v in (0.12, 0.24):
            l.brush([hd(0.10, v), hd(0.30, v + 0.04)], 0.025 * H, 0.003 * H, color=(26, 18, 14))
    if a.fk == "horse":
        # the white blaze down the face
        l.poly(catmull([hd(0.16, -0.10), hd(0.50, -0.11), hd(0.90, -0.06), hd(1.0, 0.04), hd(0.92, 0.0), hd(0.50, -0.05), hd(0.20, -0.04)], True, 6),
               (246, 242, 234), None, 0)
        l.poly(catmull([hd(0.80, -0.04), hd(1.02, 0.02), hd(1.02, 0.16), hd(0.96, 0.25), hd(0.84, 0.26), hd(0.78, 0.14)], True, 6),
               rgba((60, 44, 38), 160), None, 0)
    if a.fk in ("cow", "buffalo", "goat", "sheep", "deer"):
        mz = (70, 66, 70) if a.fk in ("cow",) else (40, 36, 38)
        if a.fk == "cow":
            mz = (90, 84, 88)
        l.poly(catmull([hd(0.82, -0.08), hd(1.04, -0.02), hd(1.05, 0.16), hd(0.97, 0.28), hd(0.84, 0.30), hd(0.78, 0.10)], True, 6),
               rgba(mz, 200 if a.fk == "cow" else 110), None, 0)
    if sp.get("wool"):
        # the face and legs of the sheep are dark, the fleece round the body
        l.poly(head, sp["legcol"], None, 0)
        for i in range(40):
            x = rng.uniform(-0.6, 0.6) * H
            y = rng.uniform(top + 0.04 * H, bot - 0.02 * H)
            l.circle(x, y, 0.035 * H, rgba(shade(col, 0.88), 120), None, 0)
    if a.fk == "bear":
        l.poly(catmull([hd(0.50, -0.06), hd(0.80, -0.08), hd(1.04, 0.02), hd(0.95, 0.22), hd(0.60, 0.30), hd(0.44, 0.14)], True, 6), (196, 170, 140), None, 0)
        nt, crest, poll, throat, underp, nb = _neck_and_head(a, P, 0)[3]
        v0 = (nb[0] - 0.04 * H, nb[1] - 0.02 * H)
        l.poly([(v0[0] - 0.10 * H, v0[1] - 0.16 * H), (v0[0] - 0.05 * H, v0[1] - 0.16 * H), (v0[0] - 0.02 * H, v0[1] + 0.04 * H),
                (v0[0] + 0.02 * H, v0[1] - 0.18 * H), (v0[0] + 0.07 * H, v0[1] - 0.18 * H), (v0[0], v0[1] + 0.12 * H)], (226, 208, 170), None, 0)
    if a.fk == "deer":
        l.poly(catmull([hd(0.55, 0.18), hd(0.90, 0.22), hd(0.60, 0.30), hd(0.30, 0.34)], True, 5), (246, 240, 228), None, 0)


def _head_back(a, c, hd, P):
    """the far ear and horn, behind the head"""
    H, sp, col = a.H, a.fs, a.col
    k = a.fk
    dark = shade(col, 0.75)
    if k in ("cow", "goat", "buffalo", "deer", "sheep"):
        _horn(a, c, hd, far=True)
    if k == "horse":
        _ear(c, [hd(0.06, -0.06), hd(-0.04, -0.34), hd(-0.10, -0.08)], dark)
    elif k in ("dog", "wolf", "fox", "jackal"):
        _ear(c, [hd(0.08, -0.14), hd(-0.02, -0.52), hd(-0.08, -0.12)], dark)
    elif k == "cat":
        _ear(c, [hd(0.14, -0.30), hd(0.04, -0.58), hd(-0.06, -0.20)], dark)
    elif k in ("tiger", "lion"):
        _round_ear(c, hd(0.20, -0.34), hd(0.10, -0.52), hd(0.02, -0.29), dark)
    elif k == "rabbit":
        _ear(c, [hd(0.28, -0.32), hd(0.06, -1.30), hd(0.10, -0.26)], dark, shade((236, 176, 176), 0.85))
    elif k == "camel":
        _ear(c, [hd(0.10, -0.20), hd(0.0, -0.42), hd(-0.04, -0.16)], dark)


def _round_ear(c, b0, tip, b1, col, inner=None):
    """the short round ear of a tiger, a lion, a bear"""
    m = ((b0[0] + b1[0]) / 2, (b0[1] + b1[1]) / 2)
    bx, by = b1[0] - b0[0], b1[1] - b0[1]
    tx, ty = tip[0] - m[0], tip[1] - m[1]
    pts = [b0, (b0[0] + tx * 0.6 - bx * 0.10, b0[1] + ty * 0.6 - by * 0.10), (tip[0] - bx * 0.28, tip[1] - by * 0.28),
           (tip[0] + bx * 0.28, tip[1] + by * 0.28), (b1[0] + tx * 0.6 + bx * 0.10, b1[1] + ty * 0.6 + by * 0.10), b1]
    c.poly(catmull(pts, True, 6), col, INK, OW)
    if inner is not None:
        c.poly(catmull([(m[0] + (x - m[0]) * 0.62, m[1] + (y - m[1]) * 0.62) for x, y in pts], True, 5), inner, None, 0)


def _ear(c, tri, col, inner=None):
    pts = catmull([tri[0], ((tri[0][0] + tri[1][0]) / 2 + (tri[0][1] - tri[1][1]) * 0.12, (tri[0][1] + tri[1][1]) / 2), tri[1],
                   ((tri[1][0] + tri[2][0]) / 2, (tri[1][1] + tri[2][1]) / 2), tri[2]], True, 5)
    c.poly(pts, col, INK, OW)
    if inner is not None:
        m = ((tri[0][0] + tri[2][0]) / 2, (tri[0][1] + tri[2][1]) / 2)
        ip = [(m[0] + (p[0] - m[0]) * 0.6, m[1] + (p[1] - m[1]) * 0.6) for p in tri]
        c.poly(catmull(ip, True, 4), inner, None, 0)


def _horn(a, c, hd, far):
    H, k = a.H, a.fk
    hc = (232, 220, 190) if k in ("cow", "goat") else (48, 44, 44) if k == "buffalo" else (150, 120, 84)
    if far:
        hc = shade(hc, 0.8)
    off = -0.03 if far else 0.0
    if k == "cow":
        pts = [hd(0.06 + off, -0.10), hd(-0.02 + off, -0.30), hd(0.06 + off, -0.42)]
        c.brush(catmull(pts, False, 6), 0.06 * H, 0.012 * H, color=INK)
        c.brush(catmull(pts, False, 6), 0.045 * H, 0.004 * H, color=hc)
    elif k == "buffalo":
        bx, by = hd(0.06, -0.10)
        o = -0.04 * H if far else 0.0
        pts = [(bx + o, by), (bx - 0.20 * H + o, by + 0.04 * H), (bx - 0.40 * H + o, by + 0.01 * H), (bx - 0.52 * H + o, by - 0.14 * H)]
        c.brush(catmull(pts, False, 8), 0.10 * H, 0.016 * H, color=INK)
        c.brush(catmull(pts, False, 8), 0.085 * H, 0.006 * H, color=hc)
        if not far:
            for i in range(1, 7):
                p = catmull(pts, False, 8)[i * 3]
                c.circle(p[0], p[1], 0.008 * H, rgba(shade(hc, 1.5)), None, 0)
    elif k == "goat":
        pts = [hd(0.10 + off, -0.14), hd(-0.06 + off, -0.42), hd(-0.30 + off, -0.50), hd(-0.40 + off, -0.40)]
        c.brush(catmull(pts, False, 8), 0.065 * H, 0.012 * H, color=INK)
        c.brush(catmull(pts, False, 8), 0.05 * H, 0.004 * H, color=hc)
        for i in range(2, 7):
            p = catmull(pts, False, 8)[i * 3]
            c.circle(p[0], p[1], 0.006 * H, rgba(shade(hc, 0.7)), None, 0)
    elif k == "deer" and a.antlers:
        main = [hd(0.14 + off, -0.16), hd(0.02 + off, -0.60), hd(-0.20 + off, -1.0), hd(-0.16 + off, -1.25)]
        tine1 = [hd(0.06 + off, -0.40), hd(0.30 + off, -0.62)]
        tine2 = [hd(-0.16 + off, -0.96), hd(0.04 + off, -1.16)]
        for seg in (main, tine1, tine2):
            c.brush(catmull(seg, False, 6), 0.05 * H, 0.012 * H, color=INK)
            c.brush(catmull(seg, False, 6), 0.035 * H, 0.004 * H, color=hc)


def _head_front(a, c, hd, P, open_k, blink, nk):
    H, sp, col = a.H, a.fs, a.col
    k = a.fk
    h = HEADS[sp["head"]]
    lw = max(1.0, 0.011 * H)
    # mane (horse, lion)
    if k == "horse":
        nt, crest, poll, throat, underp, nb = nk
        hair = (34, 26, 24)
        ln = catmull([nt, crest, poll], False, 12)
        band_top = [(x, y - 0.03 * H) for x, y in ln]
        band_bot = []
        for i, (x, y) in enumerate(ln):
            f = i / (len(ln) - 1)
            band_bot.append((x + 0.06 * H * (1 - f), y + (0.07 + 0.05 * math.sin(i * 1.7)) * H))
        c.poly(catmull(band_top + band_bot[::-1], True, 3), hair, INK, OW)
        for i in range(2, len(ln) - 1, 2):
            x, y = band_bot[i]
            c.brush([(x - 0.02 * H, y - 0.05 * H), (x + 0.01 * H, y + 0.03 * H)], 0.03 * H, 0.004 * H, color=hair)
        # the forelock falling over the forehead
        c.poly(catmull([hd(0.0, -0.10), hd(0.12, -0.16), hd(0.26, -0.06), hd(0.16, -0.02), hd(0.05, -0.0)], True, 5), hair, INK, 1.4)
        for i in range(3):
            c.line(catmull([hd(0.02 + i * 0.05, -0.10), hd(0.10 + i * 0.05, -0.06)], False, 3), rgba(light(hair, 0.3)), lw)
    if k == "lion":
        nt, crest, poll, throat, underp, nb = nk
        mane = (132, 82, 40)
        cx, cy = hd(0.28, 0.08)
        core = catmull([(cx + 0.10 * H, cy - 0.34 * H), (nt[0] - 0.02 * H, nt[1] - 0.04 * H), (nt[0] - 0.10 * H, nt[1] + 0.20 * H),
                        (nb[0] - 0.06 * H, nb[1] + 0.10 * H), (cx + 0.12 * H, cy + 0.34 * H), (cx + 0.24 * H, cy + 0.10 * H)], True, 10)
        mx = sum(x for x, _ in core) / len(core)
        my = sum(y for _, y in core) / len(core)
        ring = []
        for i, (x, y) in enumerate(core):
            dx, dy = x - mx, y - my
            d = math.hypot(dx, dy) or 1.0
            kk = 0.035 * H * abs(math.sin(math.pi * i / 5.0))
            ring.append((x + dx / d * kk, y + dy / d * kk))
        c.poly(ring, mane, INK, OW)
        for i in range(0, len(core), 4):
            x, y = core[i]
            c.line([(x, y), (x + (x - mx) * 0.15, y + (y - my) * 0.15)], rgba(shade(mane, 0.7), 200), max(1.0, 0.012 * H))
        # the face over the mane again
        head, _ = _head_outline(hd, "lion", open_k)
        c.poly(head, col, INK, OW)
        c.poly(catmull([hd(0.55, 0.06), hd(0.80, 0.02), hd(1.0, 0.12), hd(0.90, 0.32), hd(0.55, 0.40), hd(0.36, 0.20)], True, 6), (236, 214, 176), None, 0)
    # the near ear
    if k == "horse":
        _ear(c, [hd(0.10, -0.08), hd(0.02, -0.38), hd(-0.06, -0.10)], col, shade(col, 0.6))
    elif k in ("dog", "wolf", "fox", "jackal"):
        big = 1.25 if k == "fox" else 1.0
        _ear(c, [hd(0.18, -0.16), hd(0.08, -0.16 - 0.40 * big), hd(-0.04, -0.14)], col, (60, 40, 34))
    elif k == "cat":
        _ear(c, [hd(0.26, -0.32), hd(0.14, -0.62), hd(0.02, -0.26)], col, (230, 170, 160))
    elif k == "tiger":
        _round_ear(c, hd(0.30, -0.36), hd(0.19, -0.56), hd(0.10, -0.31), (30, 24, 22), (244, 232, 210))
    elif k == "lion":
        _round_ear(c, hd(0.30, -0.34), hd(0.18, -0.54), hd(0.08, -0.28), col, (90, 60, 40))
    elif k == "rabbit":
        _ear(c, [hd(0.16, -0.30), hd(-0.22, -1.24), hd(-0.04, -0.22)], col, (236, 176, 176))
    elif k == "camel":
        _ear(c, [hd(0.06, -0.20), hd(-0.08, -0.42), hd(-0.10, -0.14)], col, shade(col, 0.7))
    elif k == "bear":
        c.circle(*hd(0.10, -0.24), 0.07 * H, col, INK, OW)
    elif k == "pig":
        _ear(c, [hd(0.24, -0.20), hd(0.30, -0.50), hd(0.06, -0.24)], col, shade(col, 0.85))
    elif k in ("cow", "buffalo"):
        # the ear sticks out sideways - seen from the side it points back, level, below the horn
        bx, by = hd(0.02, -0.04)
        dn = 0.06 if k == "cow" else 0.14
        e = [(bx + 0.02 * H, by - 0.03 * H), (bx - 0.14 * H, by - 0.05 * H + dn * 0.3 * H), (bx - 0.24 * H, by + dn * H),
             (bx - 0.16 * H, by + (dn + 0.06) * H), (bx + 0.0 * H, by + 0.04 * H)]
        c.poly(catmull(e, True, 6), col, INK, OW)
        c.poly(catmull([(bx - 0.02 * H, by - 0.01 * H), (bx - 0.18 * H, by + dn * 0.8 * H), (bx - 0.04 * H, by + 0.02 * H)], True, 4),
               (226, 176, 166) if k == "cow" else (36, 32, 36), None, 0)
    elif k in ("goat", "sheep"):
        e = [hd(0.14, 0.0), hd(-0.06, 0.20), hd(-0.14, 0.40), hd(-0.06, 0.42), hd(0.12, 0.12)]
        c.poly(catmull(e, True, 6), sp.get("legcol", col), INK, OW)
    elif k == "deer":
        e = [hd(0.14, -0.10), hd(-0.06, -0.40), hd(-0.24, -0.46), hd(-0.16, -0.24), hd(0.06, -0.04)]
        c.poly(catmull(e, True, 6), col, INK, OW)
        c.poly(catmull([hd(0.08, -0.10), hd(-0.08, -0.34), hd(-0.16, -0.30), hd(0.02, -0.08)], True, 4), (236, 214, 200), None, 0)
    # horns in front
    if k in ("cow", "goat", "buffalo", "deer"):
        _horn(a, c, hd, far=False)
    if k == "cow":
        # the forehead tuft between the horns
        pass
    # eye
    ex, ey = hd(*h["eye"])
    er = h["er"] * a.fs["hl"] * H
    if blink:
        c.line([(ex - er, ey), (ex + er, ey + er * 0.1)], INK, max(1.2, 0.012 * H))
    else:
        iris = {"cat": (150, 190, 60), "tiger": (220, 170, 40), "lion": (196, 140, 40), "wolf": (210, 170, 60), "fox": (190, 120, 40),
                "jackal": (160, 110, 50), "goat": (210, 170, 60), "sheep": (160, 130, 60), "crocodile": (196, 190, 70)}.get(k, (50, 32, 24))
        c.ellipse(ex, ey, er, er * 0.82, (250, 248, 240) if iris != (50, 32, 24) else (40, 26, 20), INK, max(1.2, 0.011 * H), rot=hd.ang * 0.3)
        c.ellipse(ex, ey, er * 0.88, er * 0.72, iris, None, 0, rot=hd.ang * 0.3)
        if h.get("slit") or k == "crocodile":
            c.ellipse(ex + er * 0.05, ey, er * 0.18, er * 0.66, (16, 12, 10), None, 0)
        elif k in ("goat", "sheep"):
            c.ellipse(ex, ey, er * 0.62, er * 0.22, (16, 12, 10), None, 0)
        elif iris != (50, 32, 24):
            c.circle(ex + er * 0.05, ey, er * 0.42, (16, 12, 10), None, 0)
        c.circle(ex + er * 0.30, ey - er * 0.30, er * 0.24, (255, 255, 255), None, 0)
        # the upper lid line and brow
        c.line(catmull([hd(h["eye"][0] - 0.07, h["eye"][1] - 0.02), hd(h["eye"][0], h["eye"][1] - 0.08), hd(h["eye"][0] + 0.08, h["eye"][1] - 0.03)], False, 5),
               INK, max(1.2, 0.012 * H))
    if k == "elephant":
        return
    if k == "crocodile":
        # the nostril on its bump, the long toothed mouth
        c.circle(*hd(0.955, -0.10), 0.012 * H, (24, 20, 16), None, 0)
        if open_k:
            jaw = _head_outline(hd, sp["head"], open_k)[1]
            c.poly([hd(0.14, 0.05), hd(0.60, 0.025), hd(0.99, 0.015), hd(*jaw[len(jaw) - h["jaw"]]), hd(*jaw[len(jaw) - h["jaw"] + 1])],
                   (150, 60, 60), INK, 1.2)
        c.line(catmull([hd(0.12, 0.06), hd(0.40, 0.035), hd(0.70, 0.02), hd(0.99, 0.015)], False, 5), INK, max(1.2, 0.012 * H))
        for i in range(10):
            u = 0.28 + i * 0.07
            c.poly([hd(u, 0.022), hd(u + 0.032, 0.02), hd(u + 0.016, 0.062)], (248, 244, 230), INK, 0.6)
        return
    # nose and nostril
    nx, ny = hd(*h["nostril"])
    if h.get("nose"):
        nc = (40, 32, 30) if k not in ("cat", "rabbit") else (220, 140, 140)
        if k in ("tiger", "lion"):
            nc = (190, 110, 100)
        c.poly(catmull([hd(h["nostril"][0] - 0.10, h["nostril"][1] - 0.04), hd(h["nostril"][0] + 0.03, h["nostril"][1] - 0.05),
                        hd(h["nostril"][0] + 0.03, h["nostril"][1] + 0.05), hd(h["nostril"][0] - 0.06, h["nostril"][1] + 0.06)], True, 5), nc, INK, 1.2)
    elif k == "pig":
        c.ellipse(nx, ny, 0.06 * H, 0.09 * H, shade(col, 0.88), INK, OW, rot=hd.ang)
        c.circle(nx - 0.01 * H, ny - 0.03 * H, 0.012 * H, (90, 50, 50), None, 0)
        c.circle(nx - 0.01 * H, ny + 0.03 * H, 0.012 * H, (90, 50, 50), None, 0)
    else:
        c.ellipse(nx, ny, 0.022 * H, 0.014 * H, (30, 22, 20), None, 0, rot=hd.ang + 0.6)
        c.line(catmull([hd(h["nostril"][0] - 0.06, h["nostril"][1] - 0.04), hd(h["nostril"][0] - 0.02, h["nostril"][1] - 0.06),
                        hd(h["nostril"][0] + 0.02, h["nostril"][1] - 0.04)], False, 4), INK, lw)
    # the mouth
    mx, my = hd(*h["mouth"])
    if open_k:
        jaw = _head_outline(hd, sp["head"], open_k)[1]
        lip = hd(*jaw[len(jaw) - h["jaw"]])
        c.poly([hd(h["hinge"][0] - 0.2, h["hinge"][1]), (mx, my), lip], (110, 40, 44), INK, 1.2)
        if k in ("dog", "wolf", "fox", "jackal", "tiger", "lion", "cat"):
            c.poly([hd(h["mouth"][0] + 0.12, h["mouth"][1] - 0.02), hd(h["mouth"][0] + 0.16, h["mouth"][1] + 0.06),
                    hd(h["mouth"][0] + 0.10, h["mouth"][1] - 0.01)], (250, 248, 240), None, 0)
    else:
        c.line(catmull([hd(h["hinge"][0] - 0.18, h["hinge"][1] - 0.01), (mx, my), hd(h["mouth"][0] + 0.06, h["mouth"][1] - 0.02)], False, 4), INK, lw)
    # the jaw line (cheek) for horses and cattle
    if k in ("horse", "buffalo", "goat", "deer"):
        c.line(catmull([hd(0.18, 0.10), hd(0.26, 0.32), hd(0.46, 0.30), hd(0.56, 0.20)], False, 6), rgba(mix(col, (20, 14, 12), 0.45), 170), lw)
    if k in ("cat", "tiger", "lion", "rabbit"):
        for dv in (-0.04, 0.02, 0.08):
            x0, y0 = hd(0.86, 0.14 + dv)
            x1, y1 = hd(1.30, 0.10 + dv * 2.2)
            c.line([(x0, y0), (x1, y1)], rgba((250, 248, 244), 220), max(1.0, 0.006 * H))
    if sp.get("beard"):
        c.poly(catmull([hd(0.76, 0.24), hd(0.88, 0.26), hd(0.86, 0.46), hd(0.80, 0.56), hd(0.74, 0.40)], True, 5), shade(col, 0.9), INK, 1.2)


# ------------------------------------------------------------------------------------------------ the stage's call
def frame(a, t, moving, talking, mouth, dist, action):
    """the animal's picture at time t: (image, origin pixel of the ground point under its middle, ppu); pictures are
    kept, so a walk cycle is drawn once"""
    action = action or "idle"
    run = action in ("run", "chase", "flee", "escape") or (moving and action in ("hunt", "attack"))
    if moving:
        mode = "run" if run else "walk"
        sp, H = a.fs, a.H
        duty, A, _ = _gait_of(a, run)
        legl = -sp["front"][0][1] * H
        cyc = max(40.0, 2 * legl * math.sin(A) / duty * (0.55 if run and not sp.get("amble") else 0.85))
        if dist is not None:
            u = (dist / cyc) % 1.0
        else:
            u = (t / (0.45 if run else 1.0)) % 1.0
        steps = 16
        ui = int(u * steps) % steps
        key = (mode, ui)
        u, tt = ui / steps, ui / steps
    elif action == "sleep" and a.fk == "elephant":
        # (an elephant sleeps on its feet for most of the night: the head sinks, the eyes shut, the trunk hangs)
        mode = "doze"
        ui = int((t / 4.0) % 1.0 * 8)
        key, u, tt = (mode, ui), 0.0, ui / 8
    elif action in ("sleep", "lie", "rest", "dead", "die"):
        mode = "sleep" if action in ("sleep", "dead", "die") else "lie"
        ui = int((t / 4.0) % 1.0 * 8)
        key, u, tt = (mode, ui), 0.0, ui / 8
    elif action == "sit":
        mode = "sit" if a.fk in ("dog", "cat", "fox", "jackal", "wolf", "tiger", "lion", "bear") else "lie"
        ui = int((t / 4.0) % 1.0 * 8)
        key, u, tt = (mode, ui), 0.0, ui / 8
    else:
        mode = "stand"
        ui = int((t / 4.0) % 1.0 * 12)
        key, u, tt = (mode, ui), 0.0, ui / 12
    open_k = 1.0 if talking and mouth not in ("X", "A") and int(t * 8) % 2 == 0 else 0.0
    blink = mode != "sleep" and ((t + 1.3) % 3.7) < 0.12
    if mode in ("sleep", "doze"):
        blink = True
    key = key + (open_k, blink)
    got = a._fcache.get(key)
    if got is None:
        if len(a._fcache) > 160:
            a._fcache.clear()
        got = _render(a, mode, u, tt, open_k, blink)
        a._fcache[key] = got
    return got
