#!/usr/bin/env python3
"""ASCII snowy night for the terminal (truecolor, no dependencies).

Run:       python3 snowy_night.py [--snow light|steady|blizzard]
Snapshot:  python3 snowy_night.py --at 20 [--snow MODE]   (one plain-text frame)

Keys:  W snow (light / steady / blizzard) · B call the bus · Space pause · R restart · Q/Esc quit
Mouse: click the cat and it walks off, leaving paw prints, then comes back; click a lamp to switch it off or on.
Tip:   shrink the terminal font (Cmd -) for more detail; the street scales to fit.

The simulation is a line-for-line port of the SIM-START ... SIM-END block in the three.js page
(ThreeJSASCIISnowyNight/index.html). Keep the two in step. The view is WORLD_H units tall with y up from the
bottom edge; x runs across and the layout scales with the view's width.
"""
import argparse
import math
import os
import re
import select
import shutil
import sys
import time

try:
    import termios
    import tty
except ImportError:  # non-POSIX: run without keyboard or mouse controls
    termios = tty = None

# ---------- simulation (port of the page's SIM block) ----------
TAU = math.tau
SNOW_MODES = ["light", "steady", "blizzard"]
SNOW = {"light": (260, 0.5, 0.15), "steady": (600, 1.6, 0.4), "blizzard": (1200, 10, 1)}   # flakes, wind (units/s), haze
WORLD_H = 60
ROAD_Y0, ROAD_Y1 = 21.8, 27      # the far street runs between these heights; the buildings stand behind it
MAX_FLAKES = 1200
LAMP_REACH = 3                   # a click this close to a lamp post (scaled with the lamp) switches it
CAT_SPEED, CAT_SIZE, CAT_HIT, PRINT_EVERY, PRINT_LIFE, MAX_PRINTS = 4, 2.8, 4.5, 0.9, 40, 160
BUS_IN, BUS_WAIT, BUS_OUT, BUS_L, BUS_H, BUS_Y = 7, 6, 6, 22, 7.2, 22.6
BUS_GAP, BUS_FIRST = (45, 60), (18, 28)
HAZE = (0.1, 0.16, 0.22)
M32 = 0xFFFFFFFF


def imul(a, b):
    return (a * b) & M32


class Rng:
    """mulberry32, bit for bit the same as the page's rng()."""

    def __init__(self, seed):
        self.a = seed & M32

    def __call__(self):
        self.a = (self.a + 0x6D2B79F5) & M32
        t = self.a
        t = imul(t ^ (t >> 15), t | 1)
        t ^= (t + imul(t ^ (t >> 7), t | 61)) & M32
        return ((t ^ (t >> 14)) & M32) / 4294967296

    def uniform(self, lo, hi):
        return lo + (hi - lo) * self()


def hash2(x, y):
    h = (imul(x & M32, 374761393) + imul(y & M32, 668265263)) & M32
    h = imul(h ^ (h >> 13), 1274126177)
    return ((h ^ (h >> 16)) & M32) / 4294967296


def vnoise(x, y):
    xi, yi = math.floor(x), math.floor(y)
    xf, yf = x - xi, y - yi
    u, v = xf * xf * (3 - 2 * xf), yf * yf * (3 - 2 * yf)
    a, b, c, d = hash2(xi, yi), hash2(xi + 1, yi), hash2(xi, yi + 1), hash2(xi + 1, yi + 1)
    return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v


def clamp(x, lo, hi):
    return min(hi, max(lo, x))


def ss(a, b, x):
    t = clamp((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def hz(c, k):
    """Fade a colour toward the snow haze."""
    return (c[0] + (HAZE[0] - c[0]) * k, c[1] + (HAZE[1] - c[1]) * k, c[2] + (HAZE[2] - c[2]) * k)


def depth(y):
    """Perspective scale on the ground: 1 at the bottom edge, smaller toward the street."""
    return clamp(1 - y / 40, 0.3, 1)


# ---- the street: everything stands at a fraction of the view's width W
def path_x(y, W):
    """The footpath's centre line: up from the bottom, past the near lamp, on toward the far ones."""
    return W * (0.47 + 0.1 * ss(0, 9, y) - 0.12 * ss(9, ROAD_Y0, y)) + 1.5 * math.sin(y * 0.3 + 1)


def path_w(y):
    return 1.6 + 6.5 * (1 - y / ROAD_Y0)


class Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def layout(W):
    return Obj(
        W=W,
        lamps=[(0.6 * W, 9, 24), (0.54 * W, 16.5, 13), (0.49 * W, 20.6, 7.5)],   # x, base y, height (near to far)
        shelter=(0.25 * W, 19.2, 13, 9),                                         # centre x, base y, width, height
        buildings=[(a * W, b * W, top, k) for a, b, top, k in
                   ((0.1, 0.33, 45, 1), (0.37, 0.52, 40, 0.8), (0.6, 0.7, 37, 0.65), (0.74, 0.97, 43, 0.95))],
        rail=(0.7 * W, 13.5, W + 3, -1),                                         # far end x, y, near end x, y
        route=[(0.6 * W - 4.2, 9.3), (0.535 * W, 12.6), (0.47 * W, 17.2), (0.4 * W, 21.2)],   # the cat's walk
        stopX=0.25 * W + 15,                                                     # where the bus's front stops
    )


def trunk_x(y, pts):
    for i in range(len(pts) - 1):
        if y <= pts[i + 1][1]:
            return pts[i][0] + (pts[i + 1][0] - pts[i][0]) * (y - pts[i][1]) / (pts[i + 1][1] - pts[i][1])
    return pts[-1][0]


def grow_tree(sim):
    """The bare tree: a bending trunk and seven long limbs reaching across the sky that branch twice. Segments are (x0, y0, x1, y1, width)."""
    r, W, segs = sim.r, sim.Wu, []

    def limb(x, y, a, ln, w, level):
        x1, y1 = x + math.cos(a) * ln, y + math.sin(a) * ln
        segs.append((x, y, x1, y1, w))
        if level == 0:
            return
        n = 2 + math.floor(r() * 2)
        for k in range(n):
            t = 0.5 + 0.5 * r()
            da = (r() - 0.5) * 0.7 + (0.45 if k % 2 else -0.3)
            lf = 0.5 + 0.2 * r()
            limb(x + (x1 - x) * t, y + (y1 - y) * t, a + da, ln * lf, max(0.3, w * 0.6), level - 1)

    trunk = [(0.02 * W, -4), (0.035 * W, 14), (0.05 * W, 30), (0.06 * W, 44), (0.07 * W, 62)]
    tw = (3.6, 3.0, 2.4, 1.8)
    for i in range(4):
        segs.append((trunk[i][0], trunk[i][1], trunk[i + 1][0], trunk[i + 1][1], tw[i]))
    limbs = ((34, 0.6, 18, 1.2), (39, 0.3, 28, 1.1), (44, 0.5, 24, 1.0), (49, 0.2, 30, 0.9), (53, 0.6, 18, 0.8),
             (57, 0.1, 24, 0.7), (40, 2.6, 8, 0.7))
    for y, a, ln, w in limbs:
        da = (r() - 0.5) * 0.2
        limb(trunk_x(y, trunk), y, a + da, ln, w, 2)
    return segs


def make_sim(aspect, seed=1, snow="steady"):
    Wu = WORLD_H * aspect
    sim = Obj(seed=seed, snow=snow, Wu=Wu, Hu=WORLD_H, t=0.0, r=Rng(seed * 977 + 13), L=layout(Wu),
              wind=SNOW[snow][1], haze=SNOW[snow][2], windows=[], lamps=[], flakes=[], prints=[], cat=None,
              bus=None, tree=[], nextFlick=0.0)
    r = sim.r
    for x0, x1, top, _ in sim.L.buildings:
        n, m = math.floor((x1 - x0 - 2) / 2.6), math.floor((top - ROAD_Y1 - 4) / 3.4)
        left = x0 + (x1 - x0 - n * 2.6) / 2 + 0.65
        for j in range(m):
            for i in range(n):
                lit = r() < 0.45
                timer = r.uniform(6, 50)
                sim.windows.append(Obj(x=left + i * 2.6, y=ROAD_Y1 + 3 + j * 3.4, lit=lit, level=1.0 if lit else 0.0,
                                       timer=timer, kind=r()))
    sim.lamps = [Obj(x=x, y=y, h=h, on=True, level=1.0, flick=0.0) for x, y, h in sim.L.lamps]
    sim.nextFlick = r.uniform(6, 16)
    for _ in range(MAX_FLAKES):
        x, y, z = r() * Wu, r() * WORLD_H, r()
        sim.flakes.append(Obj(x=x, y=y, z=z, ph=r() * TAU))
    cx, cy = sim.L.route[0]
    sim.cat = Obj(state="sit", x=cx, y=cy, seg=0, dir=-1, hx=-1, hy=0, walk=0.0, timer=0.0, since=0.0, side=1)
    sim.bus = Obj(state="gone", x=-1000, p=0.0, timer=r.uniform(BUS_FIRST[0], BUS_FIRST[1]))
    sim.tree = grow_tree(sim)
    return sim


def set_snow(sim, mode):
    if mode in SNOW_MODES:
        sim.snow = mode


def step_flakes(sim, dt):
    n, r = SNOW[sim.snow][0], sim.r
    for i in range(n):
        f = sim.flakes[i]
        f.x += (sim.wind * (0.35 + 0.65 * f.z) + 0.7 * math.sin(sim.t * (0.6 + 0.8 * f.z) + f.ph)) * dt
        f.y -= (1.3 + 5.2 * f.z) * (1 + 0.04 * sim.wind) * dt
        if f.y < -1:
            f.y += sim.Hu + 2
            f.x = r() * sim.Wu
        if f.x > sim.Wu + 3:
            f.x -= sim.Wu + 6
        elif f.x < -3:
            f.x += sim.Wu + 6


def step_windows(sim, dt):
    r = sim.r
    for w in sim.windows:
        w.timer -= dt
        if w.timer <= 0:
            w.lit = not w.lit
            w.timer = r.uniform(8, 60)
        w.level += ((1 if w.lit else 0) - w.level) * min(1, dt * 2.5)


def step_lamps(sim, dt):
    sim.nextFlick -= dt
    if sim.nextFlick <= 0:                      # now and then a lamp flickers on its own
        k = math.floor(sim.r() * 3)
        if sim.lamps[k].on:
            sim.lamps[k].flick = sim.r.uniform(0.8, 2.2)
        sim.nextFlick = sim.r.uniform(10, 26)
    for k, l in enumerate(sim.lamps):
        l.flick = max(0, l.flick - dt)
        target = 1 if l.on else 0
        if l.flick > 0:
            target = (1 if l.on else 0.5) * (1 if hash2(math.floor(sim.t * 14), k * 7 + 3) > 0.45 else 0.12)
        l.level += (target - l.level) * min(1, dt * 20)


def toggle_lamp(sim, k):
    l = sim.lamps[k]
    l.on = not l.on
    l.flick = 0.45
    return "lamp %d switched %s" % (k + 1, "on" if l.on else "off")


def step_cat(sim, dt):
    c, route = sim.cat, sim.L.route
    if c.state == "sit":
        return
    if c.state == "away":
        c.timer -= dt
        if c.timer <= 0:
            c.state = "back"
            c.seg = len(route) - 1
        return
    # Walk along the route: 'out' toward its far end, 'back' toward the lamp. Slower further away (perspective).
    move = CAT_SPEED * depth(c.y) * dt
    while move > 0:
        tgt = route[c.seg + 1] if c.state == "out" else route[c.seg - 1]
        dx, dy = tgt[0] - c.x, tgt[1] - c.y
        d = math.hypot(dx, dy)
        if d > 1e-9:
            c.hx, c.hy = dx / d, dy / d
            c.dir = -1 if dx < 0 else 1
        if d <= move:
            c.x, c.y = tgt[0], tgt[1]
            move -= d
            c.since += d
            c.walk += d * 2.4
            c.seg += 1 if c.state == "out" else -1
            if c.state == "out" and c.seg == len(route) - 1:
                c.state = "away"
                c.timer = sim.r.uniform(10, 18)
                break
            if c.state == "back" and c.seg == 0:
                c.state = "sit"
                c.dir = -1
                break
        else:
            c.x += c.hx * move
            c.y += c.hy * move
            c.since += move
            c.walk += move * 2.4
            move = 0
    s = depth(c.y)
    if c.state != "away" and c.since >= PRINT_EVERY * s:   # a paw print, left and right in turn
        c.since = 0
        c.side = -c.side
        sim.prints.append(Obj(x=c.x - c.hy * c.side * 0.35 * s, y=c.y + c.hx * c.side * 0.35 * s, age=0.0, s=s))
        if len(sim.prints) > MAX_PRINTS:
            sim.prints.pop(0)


def step_prints(sim, dt):
    for p in sim.prints:
        p.age += dt
    sim.prints = [p for p in sim.prints if p.age < PRINT_LIFE]


def step_bus(sim, dt):
    b, stop = sim.bus, sim.L.stopX
    if b.state == "gone":
        b.timer -= dt
        if b.timer <= 0:
            b.state = "arrive"
            b.p = 0
    elif b.state == "arrive":
        b.p = min(1, b.p + dt / BUS_IN)
        if b.p >= 1:
            b.state = "wait"
            b.timer = BUS_WAIT
    elif b.state == "wait":
        b.timer -= dt
        if b.timer <= 0:
            b.state = "leave"
            b.p = 0
    else:
        b.p = min(1, b.p + dt / BUS_OUT)
        if b.p >= 1:
            b.state = "gone"
            b.timer = sim.r.uniform(BUS_GAP[0], BUS_GAP[1])
    # The front of the bus eases in from off the left edge, stops at the shelter, then pulls away to the right.
    if b.state == "arrive":
        b.x = stop - (stop + BUS_L + 10) * (1 - b.p) * (1 - b.p)
    elif b.state == "wait":
        b.x = stop
    elif b.state == "leave":
        b.x = stop + (sim.Wu - stop + BUS_L + 10) * b.p * b.p
    else:
        b.x = -1000


def call_bus(sim):
    if sim.bus.state != "gone":
        return "the bus is already here"
    sim.bus.timer = 0
    return "bus called"


def step_sim(sim, dt):
    sim.t += dt
    gust = 1 + 0.35 * math.sin(sim.t * 0.45) + 0.15 * math.sin(sim.t * 1.7) if sim.snow == "blizzard" else 1
    sim.wind += (SNOW[sim.snow][1] * gust - sim.wind) * min(1, dt * 0.8)
    sim.haze += (SNOW[sim.snow][2] - sim.haze) * min(1, dt * 0.6)
    step_flakes(sim, dt)
    step_windows(sim, dt)
    step_lamps(sim, dt)
    step_cat(sim, dt)
    step_prints(sim, dt)
    step_bus(sim, dt)


def poke(sim, x, y):
    """A click at (x, y): the sitting cat walks off, or the lamp under the click switches off or on."""
    c = sim.cat
    if c.state == "sit" and math.hypot(x - c.x, y - c.y - 1.5 * depth(c.y) * CAT_SIZE) < CAT_HIT:
        c.state, c.seg, c.since = "out", 0, 0
        return "the cat walks off"
    for k, l in enumerate(sim.lamps):
        s = l.h / 24
        if abs(x - l.x) < LAMP_REACH * s + 0.8 and l.y - 1 < y < l.y + l.h + 2.5 * s:
            return toggle_lamp(sim, k)
    return "click the cat or a lamp" if c.state == "sit" else "click a lamp"


def lamp_light(sim, x, y):
    """Warm light from the lanterns at (x, y), used to light the snowflakes near them."""
    total = 0
    for l in sim.lamps:
        s = l.h / 24
        rr, dx, dy = 7 * s * (1 + 0.3 * sim.haze), x - l.x, y - (l.y + l.h - 0.5 * s)
        total += l.level * math.exp(-(dx * dx + dy * dy) / (rr * rr))
    return total


CAT_NAMES = {"sit": "sitting", "out": "walking off", "away": "away", "back": "coming back"}


def lamps_on(sim):
    return sum(1 for l in sim.lamps if l.on)


def windows_lit(sim):
    return sum(1 for w in sim.windows if w.lit)


def bus_text(sim):
    b = sim.bus
    if b.state == "gone":
        return "next bus in %d s" % math.ceil(b.timer)
    return "bus arriving" if b.state == "arrive" else "bus at the stop" if b.state == "wait" else "bus leaving"


def status_text(sim):
    return "snowy night · %s snow · lamps %d/%d on · windows %d/%d lit · cat %s · %s" % (
        sim.snow, lamps_on(sim), len(sim.lamps), windows_lit(sim), len(sim.windows), CAT_NAMES[sim.cat.state],
        bus_text(sim))


# ---- drawing as points: push(x, y, r, g, b, size, layer). Layers, back to front: 0 windows and bus, 1 shelter and
# lamp posts (static), 2 paw prints, lanterns and cat, 3 railing and tree (static), 4 snowflakes, 5 soft additive glow.
FRAME, SNOWC = (0.03, 0.035, 0.045), (0.62, 0.7, 0.82)


def fill(push, x0, x1, y0, y1, step, col, size, layer):
    y = y0 + step / 2
    while y < y1:
        x = x0 + step / 2
        while x < x1:
            push(x, y, col[0], col[1], col[2], size, layer)
            x += step
        y += step


def emit_shelter(sim, push):
    cx, base, w, h = sim.L.shelter
    x0, x1, top = cx - w / 2, cx + w / 2, base + h
    WOOD = (0.42, 0.26, 0.12)
    fill(push, x0, x1, base + 0.6, base + 4.2, 0.3, (0.07, 0.08, 0.1), 0.34, 1)   # the dim lower half; the bus shows through the glass above
    y = base + 0.9
    while y < top - 0.8:                                           # glass: thin diagonal reflections across the panes
        x = x0 + 0.5
        while x < x1 - 0.3:
            if (x * 0.55 + y) % 2.6 < 0.4:
                push(x, y, 0.22, 0.3, 0.38, 0.32, 1)
            x += 0.3
        y += 0.3
    fill(push, x0 + 2.2, x1 - 3, base + 2.0, base + 2.45, 0.3, WOOD, 0.34, 1)   # bench seat and back
    fill(push, x0 + 2.2, x1 - 3, base + 3.1, base + 3.5, 0.3, WOOD, 0.34, 1)
    for lx in (x0 + 2.8, x1 - 3.6):
        fill(push, lx, lx + 0.3, base, base + 2.0, 0.3, FRAME, 0.32, 1)
    fill(push, x1 - 2.4, x1 - 0.5, base + 1.3, base + 6.6, 0.3, (0.45, 0.5, 0.52), 0.34, 1)   # advert panel, lit from behind
    for px in (x0, x0 + w * 0.5, x1 - 0.3):
        fill(push, px, px + 0.35, base, top, 0.3, FRAME, 0.36, 1)
    fill(push, x0 - 0.6, x1 + 0.6, top - 0.7, top, 0.3, FRAME, 0.36, 1)        # roof
    fill(push, cx - 3.5, cx + 3.5, top - 1.1, top - 0.7, 0.3, (1.0, 0.86, 0.58), 0.34, 1)   # the strip light under it
    x = x0 - 0.6
    while x < x1 + 0.6:                                                       # snow heaped on the roof
        hh = 0.7 + 0.6 * vnoise(x * 0.7, 3.3)
        y = top
        while y < top + hh:
            push(x, y, SNOWC[0], SNOWC[1], SNOWC[2], 0.34, 1)
            y += 0.3
        x += 0.3
    sx = x0 - 1.6                                                             # bus stop sign
    fill(push, sx, sx + 0.3, base, top + 2.2, 0.3, FRAME, 0.32, 1)
    y = top + 1.8
    while y < top + 3.8:
        x = sx - 0.85
        while x < sx + 1.15:
            if math.hypot(x - sx - 0.15, y - top - 2.8) < 0.95:
                band = abs(y - top - 2.8) < 0.22
                push(x, y, 0.85 if band else 0.15, 0.88 if band else 0.38, 0.9 if band else 0.72, 0.28, 1)
            x += 0.25
        y += 0.25
    bx = x1 + 1.9                                                             # the bin, with a snow cap
    fill(push, bx - 0.7, bx + 0.7, base, base + 2.2, 0.3, (0.09, 0.11, 0.13), 0.34, 1)
    fill(push, bx - 0.8, bx + 0.8, base + 2.2, base + 2.6, 0.3, SNOWC, 0.34, 1)


def emit_posts(sim, push):
    for l in sim.lamps:
        s = l.h / 24
        top = l.y + l.h - 1.2 * s
        y = l.y
        while y < top:
            w = 0.9 * s if y < l.y + 1.4 * s else 0.45 * s
            x = l.x - w / 2
            while x < l.x + w / 2 + 1e-9:
                f = ((y - l.y) / l.h) ** 2                            # a dull sheen toward the lantern
                push(x, y, 0.03 + 0.2 * f, 0.035 + 0.14 * f, 0.04 + 0.08 * f, 0.34 * s, 1)
                x += 0.3 * s
            y += 0.3 * s


def emit_rail(sim, push):
    fx, fy, nx, ny = sim.L.rail
    IRON = (0.06, 0.08, 0.1)

    def at(t):
        return nx + (fx - nx) * t, ny + (fy - ny) * t, 1 - 0.55 * t

    for k in range(10):
        px, py, s = at(k / 9)
        h = 5.2 * s
        y = py
        while y < py + h:
            push(px, y, IRON[0], IRON[1], IRON[2], 0.5 * s, 3)
            y += 0.3
        push(px, py + h + 0.2 * s, SNOWC[0], SNOWC[1], SNOWC[2], 0.6 * s, 3)
    t = 0
    while t <= 1:
        px, py, s = at(t)
        h = 5.2 * s
        push(px, py + h, IRON[0], IRON[1], IRON[2], 0.4 * s, 3)
        push(px, py + h * 0.5, IRON[0], IRON[1], IRON[2], 0.32 * s, 3)
        if hash2(math.floor(t * 250), 11) > 0.15:
            push(px, py + h + 0.3 * s, SNOWC[0], SNOWC[1], SNOWC[2], 0.42 * s, 3)
        if hash2(math.floor(t * 125), 12) > 0.3:                     # a drift along the top rail
            push(px, py + h + 0.65 * s, SNOWC[0], SNOWC[1], SNOWC[2], 0.4 * s, 3)
        t += 0.004


def emit_tree(sim, push):
    BARK = (0.015, 0.02, 0.03)
    for i, (x0, y0, x1, y1, w) in enumerate(sim.tree):
        ln = math.hypot(x1 - x0, y1 - y0)
        n, m = max(1, math.ceil(ln / 0.3 - 1e-9)), max(1, math.ceil(w / 0.35 - 1e-9))   # the 1e-9 keeps both ports on the same count
        nx, ny, flat = -(y1 - y0) / ln, (x1 - x0) / ln, abs(x1 - x0) / ln > 0.3
        for a in range(n + 1):
            t = a / n
            x, y = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
            for b in range(m):
                o = (0 if m == 1 else b / (m - 1) - 0.5) * w
                push(x + nx * o, y + ny * o, BARK[0], BARK[1], BARK[2], max(0.32, w / m * 1.2), 3)
            if flat and hash2(i, math.floor(a / 4)) > 0.45:              # snow resting on the limb
                push(x, y + w / 2 + 0.22, 0.42, 0.48, 0.58, 0.4, 3)


def emit_static(sim, push):
    """The parts that never move, drawn once per layout."""
    emit_shelter(sim, push)
    emit_posts(sim, push)
    emit_rail(sim, push)
    emit_tree(sim, push)


WIN, WIN_DARK = ((1.0, 0.6, 0.22), (1.0, 0.8, 0.42), (0.5, 0.65, 0.95)), (0.05, 0.085, 0.12)


def emit_windows(sim, push):
    for i, w in enumerate(sim.windows):
        kind = 0 if w.kind < 0.5 else 1 if w.kind < 0.85 else 2 if w.kind < 0.95 else 0
        k = w.level
        if kind == 2:
            k *= 0.6 + 0.4 * vnoise(sim.t * 2.5, i * 1.7)                           # a television
        elif w.kind >= 0.95:
            k *= 1 if hash2(math.floor(sim.t * 10), i) > 0.3 else 0.2               # a failing bulb
        c = WIN[kind]
        col = hz((WIN_DARK[0] + (c[0] - WIN_DARK[0]) * k, WIN_DARK[1] + (c[1] - WIN_DARK[1]) * k,
                  WIN_DARK[2] + (c[2] - WIN_DARK[2]) * k), 0.15 + sim.haze * 0.4)
        for a in range(2):
            for b in range(3):
                push(w.x + 0.33 + a * 0.65, w.y + 0.3 + b * 0.6, col[0], col[1], col[2], 0.66, 0)


def emit_bus(sim, push):
    b = sim.bus
    if b.state == "gone":
        return
    x0, k = b.x - BUS_L, sim.haze * 0.3
    BODY, STRIPE, WINDOW = hz((0.5, 0.1, 0.07), k), hz((0.75, 0.68, 0.5), k), hz((1.0, 0.84, 0.52), k * 0.5)
    GLASSF, WHEEL = hz((0.45, 0.6, 0.7), k), (0.02, 0.02, 0.025)
    ROOF = hz(SNOWC, k)
    y = BUS_Y + 0.15
    while y < BUS_Y + BUS_H:
        x = x0 + 0.2
        while x < b.x:
            fx, ry = b.x - x, y - BUS_Y
            col = None
            if ry < 1.1:
                if abs(x - (x0 + 3.8)) < 1.3 or abs(x - (b.x - 4.6)) < 1.3:
                    col = WHEEL
                elif ry >= 0.6:
                    col = BODY
            elif ry > BUS_H - 0.45:
                col = ROOF
            elif fx < 0.5 and 1.0 < ry < 2.0:
                col = (1.0, 0.95, 0.72)                                               # headlight
            elif x - x0 < 0.5 and 1.0 < ry < 2.0:
                col = (1.0, 0.12, 0.06)                                               # tail light
            elif fx < 2.0 and 3.4 < ry < 6.2:
                col = GLASSF                                                          # windscreen
            elif 1.2 < fx < 5 and ry > 6.2:
                col = (1.0, 0.7, 0.2)                                                 # destination sign
            elif 3.5 < ry < 6.0:
                col = BODY if (x - x0) % 2.6 < 0.45 or fx < 2.4 else WINDOW
            elif 2.5 < ry < 2.95:
                col = STRIPE
            else:
                col = BODY
            if col is not None:
                push(x, y, col[0], col[1], col[2], 0.44, 0)
            x += 0.4
        y += 0.4
    push(b.x + 0.5, BUS_Y + 1.5, 0.7, 0.62, 0.42, 7, 5)
    push(x0 - 0.3, BUS_Y + 1.5, 0.45, 0.04, 0.02, 3.5, 5)
    push(b.x - BUS_L / 2, BUS_Y + 4.8, 0.12, 0.09, 0.05, 16, 5)


def emit_lanterns(sim, push):
    for l in sim.lamps:
        s, hy, k = l.h / 24, l.y + l.h, l.level
        glass = (0.12 + 0.88 * k, 0.11 + 0.71 * k, 0.1 + 0.38 * k)
        y = hy - 1.6 * s
        while y < hy + 1.2 * s:
            x = l.x - 1.0 * s
            while x < l.x + 1.0 * s + 1e-9:
                edge = abs(x - l.x) > 0.78 * s or y < hy - 1.35 * s
                if edge:
                    push(x, y, 0.06, 0.07, 0.08, 0.28 * s, 2)
                else:
                    push(x, y, glass[0], glass[1], glass[2], 0.28 * s, 2)
                x += 0.25 * s
            y += 0.25 * s
        y = hy + 1.2 * s
        while y < hy + 1.9 * s:                                                       # the cap
            w = 1.3 * s * (1 - (y - hy - 1.2 * s) / (0.9 * s))
            x = l.x - w
            while x < l.x + w:
                push(x, y, 0.05, 0.06, 0.07, 0.28 * s, 2)
                x += 0.25 * s
            y += 0.25 * s
        x = l.x - 0.8 * s
        while x < l.x + 0.8 * s:
            push(x, hy + 1.95 * s, SNOWC[0], SNOWC[1], SNOWC[2], 0.3 * s, 2)
            x += 0.25 * s
        if k > 0.02:
            push(l.x, hy, 0.85 * k, 0.55 * k, 0.22 * k, (11 + 6 * sim.haze) * s * 1.5, 5)
            push(l.x, hy, 0.9 * k, 0.72 * k, 0.42 * k, 4 * s, 5)


def emit_cat(sim, push):
    c = sim.cat
    if c.state == "away":
        return
    s = depth(c.y) * CAT_SIZE
    st, lamp = 0.22 * s, sim.lamps[0].level
    FUR, RIM = (0.025, 0.03, 0.04), (0.03 + 0.32 * lamp, 0.03 + 0.18 * lamp, 0.04 + 0.08 * lamp)

    def dot(x, y, col):
        push(x, y, col[0], col[1], col[2], 0.3 * s, 2)

    if c.state == "sit":                                       # sitting with its back to us, facing the lamp
        flick = 0.5 * max(0, math.sin(sim.t * 0.9 + 1.7)) ** 8 + 0.1 * math.sin(sim.t * 2.3)
        gy = 0
        while gy < 3.0 * s:
            gx = -1.0 * s
            while gx < 1.0 * s:
                bx, by = gx / (0.75 * s), (gy - 0.9 * s) / (0.95 * s)
                hx, hy = (gx - 0.05 * s) / (0.5 * s), (gy - 2.05 * s) / (0.5 * s)
                ear = 2.3 * s < gy < 2.9 * s and (abs(gx - 0.32 * s) < (2.9 * s - gy) * 0.55 or
                                                  abs(gx + 0.25 * s) < (2.9 * s - gy) * 0.55)
                if bx * bx + by * by < 1:
                    dot(c.x + gx, c.y + gy, RIM if bx > 0.6 else FUR)
                elif hx * hx + hy * hy < 1 or ear:
                    dot(c.x + gx, c.y + gy, RIM if hx > 0.55 else FUR)
                gx += st
            gy += st
        u = 0
        while u <= 1:
            dot(c.x + (0.6 + 1.0 * u) * s, c.y + (0.15 + 0.9 * u * u * (1 + flick)) * s, FUR)
            u += 0.05
        return
    d = c.dir                                                  # walking, seen from the side
    gy = 0.6 * s
    while gy < 2.3 * s:
        gx = -1.3 * s
        while gx < 1.7 * s:
            bx, by = gx / (1.1 * s), (gy - 1.05 * s) / (0.45 * s)
            hx, hy = (gx - 1.15 * s) / (0.42 * s), (gy - 1.55 * s) / (0.42 * s)
            ear = 1.8 * s < gy < 2.25 * s and (abs(gx - 1.0 * s) < (2.25 * s - gy) * 0.5 or
                                               abs(gx - 1.35 * s) < (2.25 * s - gy) * 0.5)
            if bx * bx + by * by < 1 or hx * hx + hy * hy < 1 or ear:
                dot(c.x + d * gx, c.y + gy, FUR)
            gx += st
        gy += st
    for ox, ph in ((0.75, 0), (0.45, math.pi), (-0.55, math.pi), (-0.85, 0)):
        sw = 0.25 * math.sin(c.walk + ph)
        gy = 0
        while gy < 0.75 * s:
            dot(c.x + d * (ox + sw * (1 - gy / (0.75 * s))) * s, c.y + gy, FUR)
            gy += st
    u = 0
    while u <= 1:
        dot(c.x - d * (1.0 + 0.5 * u) * s, c.y + (1.2 + 1.1 * u) * s, FUR)
        u += 0.06


def emit_prints(sim, push):
    for p in sim.prints:
        k = min(1, (1 - p.age / PRINT_LIFE) * 1.5)              # fresh prints are dark hollows, old ones fill in
        push(p.x, p.y, 0.38 + (0.04 - 0.38) * k, 0.48 + (0.06 - 0.48) * k, 0.62 + (0.12 - 0.62) * k, 0.62 * p.s, 2)


def emit_flakes(sim, push):
    n = SNOW[sim.snow][0]
    for i in range(n):
        f = sim.flakes[i]
        k, lt, size = 0.25 + 0.75 * f.z, lamp_light(sim, f.x, f.y), 0.2 + 0.55 * f.z
        r, g, b = min(1.2, 0.72 * k + 0.9 * lt), min(1.2, 0.8 * k + 0.62 * lt), min(1.2, 0.92 * k + 0.3 * lt)
        push(f.x, f.y, r, g, b, size, 4)
        if sim.wind > 4 and f.z > 0.6:                          # blizzard streak
            push(f.x - 0.05 * sim.wind * f.z, f.y + 0.25, r * 0.6, g * 0.6, b * 0.6, size * 0.8, 4)


def emit_dynamic(sim, push):
    """The parts that move or change, every frame."""
    emit_windows(sim, push)
    emit_bus(sim, push)
    emit_prints(sim, push)
    emit_lanterns(sim, push)
    emit_cat(sim, push)
    emit_flakes(sim, push)
    cx, base, w, h = sim.L.shelter
    y = base + 0.9
    while y < base + h - 0.8:                                   # the glass panes catch a little light
        x = cx - w / 2 + 0.6
        while x < cx + w / 2 - 0.4:
            push(x, y, 0.05, 0.075, 0.1, 1.3, 5)
            x += 0.6
        y += 0.6
    push(cx, base + h - 1.4, 0.42, 0.3, 0.16, 11, 5)


# ---------- terminal rendering (ports the page's street shader; static cells are cached) ----------
RAMP = " .,:-~=+*vxo%#&W@"
BG = (4, 6, 14)
SEED = 1
FPS = 24
MIN_W, MIN_H = 40, 16
WARM, WARMK = (1.0, 0.72, 0.42), (1.2, 0.6, -0.05)
MOUSE_ON, MOUSE_OFF = "\x1b[?1000h\x1b[?1006h", "\x1b[?1000l\x1b[?1006l"   # SGR click reports
MOUSE_RE = re.compile(r"\x1b\[<(\d+);(\d+);(\d+)([Mm])")
ESC_PREFIX_RE = re.compile(r"\x1b[\[O](<[\d;]*)?")


def mix3(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


def drift(u, v):
    return 0.6 * vnoise(u * 0.5, v * 0.5) + 0.3 * vnoise(u * 1.1 + 5, v * 1.1) + 0.1 * vnoise(u * 2.7, v * 2.7 + 9)


def street(sim, x, y):
    """The page's street shader at one point, without the parts that change: (colour, albedo, haze weight, ground)."""
    W, alb = sim.Wu, None
    if y >= ROAD_Y1:                                                       # sky, apartment blocks, trees along the street
        t = (y - ROAD_Y1) / (sim.Hu - ROAD_Y1)
        n = 0.02 * (vnoise(x * 0.05 + 3, y * 0.11) - 0.5)
        col = mix3((0.05, 0.12, 0.15), (0.02, 0.06, 0.09), t ** 0.7)
        col = (col[0] + n, col[1] + n, col[2] + n)
        h = 0.6 + 0.4 * (1 - t)
        for bx0, bx1, top, k in sim.L.buildings:
            if bx0 <= x < bx1 and y < top:
                c = 0.025 * k, 0.05 * k, 0.08 * k
                f = (y - ROAD_Y1) / 3.4
                if f - math.floor(f) < 0.08:
                    c = tuple(v * 1.3 for v in c)                          # floor slabs
                if x < bx0 + 1.4:
                    c = tuple(v * 0.7 for v in c)                          # side wall
                if y > top - 0.7:
                    c = tuple(v * (0.85 + 0.15 * k) for v in (0.15, 0.19, 0.25))   # snow on the roof
                col, h = c, 0.8
        tl = ROAD_Y1 + 1 + 2.6 * vnoise(x * 0.42, 1.3) + 0.8 * vnoise(x * 1.7, 4)
        if y < tl:
            col, h = ((0.12, 0.16, 0.21) if y > tl - 0.45 else (0.02, 0.04, 0.055)), 0.8
        return col, None, h
    if y >= ROAD_Y0:                                                       # the far street, with tyre tracks
        n = vnoise(x * 0.5, y * 2)
        alb = tuple(v * (0.9 + 0.2 * n) for v in (0.08, 0.11, 0.16))
        if abs(y - 23.4) < 0.25 or abs(y - 25.0) < 0.25:
            alb = tuple(v * 0.7 for v in alb)
        if y < ROAD_Y0 + 0.7:
            alb = tuple(v * (0.9 + 0.2 * n) for v in (0.14, 0.18, 0.24))
        if y > ROAD_Y1 - 0.5:
            alb = (0.12, 0.15, 0.2)
        return alb, alb, 0.7
    s = depth(y)                                                           # deep snow drifts and the footpath
    u, v, e = x / (8 * s), y / (2.6 * s), 0.2
    gx, gy = drift(u + e, v) - drift(u - e, v), drift(u, v + e) - drift(u, v - e)
    light = ss(0.3, 0.7, 0.5 + 4 * (-0.5 * gx + 0.9 * gy) + 0.8 * (drift(u, v) - 0.5))   # lit tops, shadowed sides
    dp, pw = abs(x - path_x(y, W)), path_w(y) * 0.5
    alb = mix3((0.015, 0.03, 0.07), (0.12, 0.15, 0.2), light)
    alb = tuple(c * (1 - 0.2 * y / ROAD_Y0) for c in alb)
    if pw <= dp < pw + 1.2:                                                # the banks either side
        f = 1 - (dp - pw) / 1.2
        alb = (alb[0] + 0.05 * f, alb[1] + 0.06 * f, alb[2] + 0.07 * f)
    if dp < pw:
        alb = mix3(alb, (0.2, 0.24, 0.3), 0.8)                           # packed snow on the path
        D = -40 * math.log(1 - y / 40)
        k0 = math.floor(D / 1.3 + 0.5)
        for j in (-1, 0, 1):                                               # old footprints along the path
            k = k0 + j
            if k < 0:
                continue
            yk = 40 * (1 - math.exp(-1.3 * k / 40))
            sk = depth(yk)
            xk = path_x(yk, W) + (0.8 if k % 2 == 1 else -0.8) * sk
            qx, qy = (x - xk) / (0.42 * sk), (y - yk) / (0.3 * sk)
            if qx * qx + qy * qy < 1 and hash2(k, 7) < 0.85:
                alb = tuple(c * 0.45 for c in alb)
    if hash2(math.floor(x * 3), math.floor(y * 3)) > 0.996:
        alb = (0.4, 0.47, 0.6)                                             # glints
    return alb, alb, 0.15 + 0.35 * y / ROAD_Y0


class Canvas:
    """Everything that never moves, worked out once per terminal size: the street shader's colour, haze weight and
    lamp-pool terms for every cell, and the shelter, lamp posts, railing and tree stamped into cells."""

    def __init__(self, W, rows, sim):
        self.W, self.rows = W, rows
        self.cu, self.ru = sim.Wu / W, WORLD_H / rows
        self.base, self.hz, self.alb, self.pools = [], [], [], []
        sh_x, sh_y, sh_w, _ = sim.L.shelter
        for r in range(rows):
            y = (rows - 1 - r + 0.5) * self.ru
            brow, hrow, arow, prow = [], [], [], []
            for c in range(W):
                x = (c + 0.5) * self.cu
                col, alb, h = street(sim, x, y)
                pools = []
                if alb is not None:                                        # ground: the shelter's pool never changes
                    term = (alb[0] * WARMK[0] * 1.5 + WARM[0] * 0.5, alb[1] * WARMK[1] * 1.5 + WARM[1] * 0.5,
                            alb[2] * WARMK[2] * 1.5 + WARM[2] * 0.5)
                    dx, dy = (x - sh_x) / (sh_w * 0.5), (y - sh_y + 0.3) / 2.2
                    f = 0.35 * math.exp(-(dx * dx + dy * dy))
                    col = (col[0] + f * term[0], col[1] + f * term[1], col[2] + f * term[2])
                    for k, (lx, ly, lh) in enumerate(sim.L.lamps):
                        s = lh / 24
                        dx, dy = (x - lx) / (11 * s), (y - ly - 1.0 * s) / (5.5 * s)
                        wt = s * math.exp(-(dx * dx + dy * dy) * 1.2)   # farther lamps, smaller and dimmer pools
                        if wt > 0.004:
                            pools.append((k, wt * term[0], wt * term[1], wt * term[2]))
                brow.append(col)
                hrow.append(h)
                arow.append(alb is not None)
                prow.append(pools)
            self.base.append(brow)
            self.hz.append(hrow)
            self.alb.append(arow)
            self.pools.append(prow)
        self.stamps = ({}, {})                                             # layer 1, layer 3: cell -> colour
        pick = {1: self.stamps[0], 3: self.stamps[1]}

        def push(x, y, r, g, b, size, layer):
            c, rr = self.cell(x, y)
            if 0 <= c < W and 0 <= rr < rows:
                pick[layer][(rr, c)] = (r, g, b)

        emit_static(sim, push)

    def cell(self, x, y):
        return math.floor(x / self.cu), self.rows - 1 - math.floor(y / self.ru)


def render(sim, cv):
    W, rows, cu, ru = cv.W, cv.rows, cv.cu, cv.ru
    levels = [l.level for l in sim.lamps]
    hk = sim.haze * 0.55
    col = []
    bus_on = sim.bus.state != "gone"
    bx = sim.bus.x
    for r in range(rows):
        y = (rows - 1 - r + 0.5) * ru
        brow, hrow, prow, arow = cv.base[r], cv.hz[r], cv.pools[r], cv.alb[r]
        row = []
        for c in range(W):
            cr, cg, cb = brow[c]
            for k, pr, pg, pb in prow[c]:
                lv = levels[k]
                cr += lv * pr
                cg += lv * pg
                cb += lv * pb
            if bus_on and arow[c]:                                         # the bus's headlights on the street
                d = (c + 0.5) * cu - bx
                if 0 < d < 26:
                    q = (y - 23.6) / (1.2 + 0.08 * d)
                    f = 0.75 * (1 - d / 26) ** 2 * math.exp(-q * q)
                    cr += f
                    cg += f * 0.9
                    cb += f * 0.65
            t = hk * hrow[c]
            row.append([cr + (HAZE[0] - cr) * t, cg + (HAZE[1] - cg) * t, cb + (HAZE[2] - cb) * t])
        col.append(row)

    layers = ([], [], [], [], [], [])
    emit_dynamic(sim, lambda x, y, r, g, b, size, layer: layers[layer].append((x, y, r, g, b, size)))

    def put(pts):
        for x, y, r, g, b, _ in pts:
            c, rr = cv.cell(x, y)
            if 0 <= c < W and 0 <= rr < rows:
                col[rr][c] = [r, g, b]

    def stamp(st):
        for (rr, c), rgb in st.items():
            col[rr][c] = list(rgb)

    put(layers[0])
    stamp(cv.stamps[0])
    put(layers[2])
    stamp(cv.stamps[1])
    for x, y, r, g, b, size in layers[4]:                                 # snowflakes, blended by the share of the cell they cover
        c, rr = cv.cell(x, y)
        if 0 <= c < W and 0 <= rr < rows:
            a = min(1.0, size * size / (cu * ru))
            cell = col[rr][c]
            cell[0] += (r - cell[0]) * a
            cell[1] += (g - cell[1]) * a
            cell[2] += (b - cell[2]) * a
    for x, y, r, g, b, size in layers[5]:                                 # soft additive glow
        rad = size / 2
        ca0, rb = cv.cell(x - rad, y - rad)
        ca1, ra = cv.cell(x + rad, y + rad)
        for rr in range(max(0, ra), min(rows, rb + 1)):
            cy = (rows - 1 - rr + 0.5) * ru
            for c in range(max(0, ca0), min(W, ca1 + 1)):
                d = math.hypot((c + 0.5) * cu - x, cy - y) / rad
                if d < 1:
                    f = (1 - d) ** 2
                    cell = col[rr][c]
                    cell[0] += r * f
                    cell[1] += g * f
                    cell[2] += b * f

    chars, colours = [], []
    n = len(RAMP)
    for row in col:
        crow, ccol = [], []
        for rr, gg, bb in row:
            lum = max(rr, gg, bb)
            idx = int(min(0.999, max(0.0, lum ** 0.75 * 1.1 if lum > 0 else 0.0)) * n)
            crow.append(RAMP[idx])
            k = (0.45 + 0.75 * lum) / max(lum, 1e-3)
            ccol.append((min(255, max(0, int(rr * k * 255))), min(255, max(0, int(gg * k * 255))),
                         min(255, max(0, int(bb * k * 255)))))
        chars.append(crow)
        colours.append(ccol)
    return chars, colours


def status(sim, paused, W, last_click):
    line = " " + status_text(sim) + (" · paused" if paused else "") + (" · " + last_click if last_click else "")
    line += " · W B click Space R Q"
    return line[:W].ljust(W)


def to_ansi(ch, co, line):
    out = ["\x1b[H", "\x1b[48;2;%d;%d;%dm" % BG]
    last = None
    for crow, ccol in zip(ch, co):
        for s, rgb in zip(crow, ccol):
            if rgb != last:
                out.append("\x1b[38;2;%d;%d;%dm" % rgb)
                last = rgb
            out.append(s)
        out.append("\r\n")
    out.append("\x1b[38;2;125;130;153m" + line)
    return "".join(out)


_pending = ""   # unfinished escape sequence carried over to the next read


def read_keys(fd):
    """Return keys pressed since the last frame: names, plus ("mouse", b, x, y, down) for SGR mouse events."""
    global _pending
    fresh = ""
    while select.select([fd], [], [], 0)[0]:
        chunk = os.read(fd, 64)
        if not chunk:
            break
        fresh += chunk.decode(errors="ignore")
    data, _pending = _pending + fresh, ""
    keys, i = [], 0
    while i < len(data):
        if data[i] == "\x1b":
            if data[i + 1:i + 2] in ("[", "O") and data[i + 2:i + 3] in ("A", "B", "C", "D"):
                i += 3                                   # arrow keys do nothing here
                continue
            m = MOUSE_RE.match(data, i)
            if m:
                keys.append(("mouse", int(m[1]), int(m[2]), int(m[3]), m[4] == "M"))
                i = m.end()
                continue
            if fresh and ESC_PREFIX_RE.fullmatch(data, i):   # split mid-sequence: finish it next frame
                _pending = data[i:]
                break
            if data.startswith("\x1b[<", i):   # malformed mouse report: skip it, never treat it as Esc
                i += 3
                continue
            keys.append("esc")
        else:
            keys.append(data[i].lower())
        i += 1
    return keys


def parse_args(argv):
    ap = argparse.ArgumentParser(description="ASCII snowy night for the terminal.")
    ap.add_argument("--at", type=float, metavar="T", help="print one plain-text frame at T seconds and exit")
    ap.add_argument("--snow", choices=SNOW_MODES, default="steady", help="light, steady or blizzard (default steady)")
    return ap.parse_args(argv)


def view_size():
    W, H = shutil.get_terminal_size((100, 40))
    return W, H - 1                      # the last row is the status line


def main():
    args = parse_args(sys.argv[1:])
    snow = args.snow

    def new_sim(W, rows):
        return make_sim(W / (rows * 2), SEED, snow)   # a terminal cell is about twice as tall as it is wide

    if args.at is not None:
        W, rows = view_size()
        if W < MIN_W or rows < MIN_H - 1:
            print("Make the terminal at least %dx%d." % (MIN_W, MIN_H))
            return
        sim = new_sim(W, rows)
        while sim.t + 1e-9 < args.at:
            step_sim(sim, min(1 / 30, args.at - sim.t))
        ch, _ = render(sim, Canvas(W, rows, sim))
        print("\n".join("".join(r).rstrip() for r in ch))
        print(status(sim, False, W, "").rstrip())
        return

    out = sys.stdout
    fd = sys.stdin.fileno()
    old = None
    if termios and sys.stdin.isatty():
        old = termios.tcgetattr(fd)
        tty.setcbreak(fd)
    out.write("\x1b[?1049h\x1b[?25l\x1b[48;2;%d;%d;%dm\x1b[2J" % BG + (MOUSE_ON if old else ""))
    sim, cv, size, paused, last_click = None, None, None, False, ""
    last = time.monotonic()
    try:
        while True:
            now = time.monotonic()
            dt, last = min(0.1, now - last), now
            W, rows = view_size()
            if (W, rows) != size:
                size = (W, rows)
                out.write("\x1b[2J")
                if W >= MIN_W and rows >= MIN_H - 1:
                    sim = new_sim(W, rows)
                    cv = Canvas(W, rows, sim)
                    last = time.monotonic()        # building the view is not night time
                else:
                    sim = cv = None
            for k in read_keys(fd) if old else []:
                if isinstance(k, tuple):
                    _, b, x, y, down = k
                    if down and not b & 64 and not b & 3 and sim:   # left button press; wheel ignored
                        last_click = poke(sim, (x - 0.5) * cv.cu, (rows - (y - 0.5)) * cv.ru)
                    continue
                if k in ("q", "esc"):
                    return
                if not sim:
                    continue
                if k == " ":
                    paused = not paused
                elif k == "r":
                    sim, last_click = new_sim(W, rows), ""
                elif k == "w":
                    snow = SNOW_MODES[(SNOW_MODES.index(snow) + 1) % len(SNOW_MODES)]
                    set_snow(sim, snow)
                elif k == "b":
                    last_click = call_bus(sim)
            if not sim:
                out.write("\x1b[H\x1b[38;2;255;255;255mMake the terminal at least %dx%d." % (MIN_W, MIN_H))
                out.flush()
                time.sleep(0.3)
                continue
            if not paused:
                step_sim(sim, dt)
            ch, co = render(sim, cv)
            out.write(to_ansi(ch, co, status(sim, paused, W, last_click)))
            out.flush()
            time.sleep(max(0.0, 1 / FPS - (time.monotonic() - now)))
    except KeyboardInterrupt:
        pass
    finally:
        if old:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
        out.write((MOUSE_OFF if old else "") + "\x1b[0m\x1b[2J\x1b[?25h\x1b[?1049l")
        out.flush()


if __name__ == "__main__":
    main()
