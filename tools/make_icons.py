"""Generate extra map icons in the style of the existing set in mapicons/ (32x37 marker).

The marker background is taken from an existing icon of the wanted colour, its
pictogram area is cleared, and a new white pictogram is rendered (supersampled)
with a 1px darker outline (base colour - 30), just like the originals.

Pure Python (no Pillow needed). Add a new icon by adding an entry to GLYPHS.

Usage (from anywhere):
    python3 tools/make_icons.py                  # write all new icons, skip existing ones
    python3 tools/make_icons.py tent axe         # only these icons
    python3 tools/make_icons.py --force tent     # overwrite an existing icon
    python3 tools/make_icons.py --preview /tmp/sheet.png tent   # only write a 4x preview sheet
    python3 tools/make_icons.py --list           # list defined icons

After writing icons the ICONS list in mapicons.html is updated automatically.
"""
import argparse, math, os, re, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pngio as png

REPO = os.path.dirname(HERE)
ICON_DIR = os.path.join(REPO, 'mapicons')
HTML = os.path.join(REPO, 'mapicons.html')

TEMPLATES = {            # colour name -> existing icon with that marker colour
    'green': 'cabin-2.png',            # tourism / lodging   (102,197,71)
    'darkgreen': 'apple.png',          # nature              (18,142,77)
    'orange': 'beachvolleyball.png',   # sports              (255,138,34)
    'red': 'aed-2.png',                # warnings / safety   (243,70,72)
    'brown': 'airport.png',            # transport           (157,112,80)
    'blue': 'aircraftcarrier.png',     # military / official (38,92,178)
    'purple': 'art-museum-2.png',      # culture / museums   (194,89,181)
}

# ---------------------------------------------------------------- shapes ----
def circle(cx, cy, r):
    return lambda x, y: (x - cx) ** 2 + (y - cy) ** 2 <= r * r

def ellipse(cx, cy, rx, ry):
    return lambda x, y: ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1

def rect(x0, y0, x1, y1):
    return lambda x, y: x0 <= x <= x1 and y0 <= y <= y1

def rrect(x0, y0, x1, y1, r):
    def f(x, y):
        if not (x0 <= x <= x1 and y0 <= y <= y1):
            return False
        cx = min(max(x, x0 + r), x1 - r); cy = min(max(y, y0 + r), y1 - r)
        return (x - cx) ** 2 + (y - cy) ** 2 <= r * r
    return f

def poly(*pts):
    def f(x, y):
        inside = False; n = len(pts)
        for i in range(n):
            (x1, y1), (x2, y2) = pts[i], pts[(i + 1) % n]
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                inside = not inside
        return inside
    return f

def line(x0, y0, x1, y1, w, cap=True):
    dx, dy = x1 - x0, y1 - y0; L2 = dx * dx + dy * dy
    def f(x, y):
        t = ((x - x0) * dx + (y - y0) * dy) / L2
        if not cap and (t < 0 or t > 1):
            return False
        t = min(max(t, 0), 1)
        px, py = x0 + t * dx, y0 + t * dy
        return (x - px) ** 2 + (y - py) ** 2 <= (w / 2) ** 2
    return f

def ring(cx, cy, r, w, a0=0, a1=360):
    """Circular arc stroke; angles in degrees, 0 = right, 90 = down."""
    def f(x, y):
        d = math.hypot(x - cx, y - cy)
        if abs(d - r) > w / 2:
            return False
        a = math.degrees(math.atan2(y - cy, x - cx)) % 360
        lo, hi = a0 % 360, a1 % 360
        return True if a1 - a0 >= 360 else (lo <= a <= hi if lo <= hi else a >= lo or a <= hi)
    return f

def rot(shape, deg, cx=16, cy=16):
    a = math.radians(-deg); c, sn = math.cos(a), math.sin(a)
    return lambda x, y: shape(cx + (x - cx) * c - (y - cy) * sn, cy + (x - cx) * sn + (y - cy) * c)

def star(cx, cy, r_out, r_in, n=5, rot=-90):
    pts = []
    for i in range(2 * n):
        r = r_out if i % 2 == 0 else r_in
        a = math.radians(rot + i * 180 / n)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return poly(*pts)

def flame(cx, cy, r, h):
    """Teardrop: circle of radius r centred at (cx,cy), point h above centre."""
    c = circle(cx, cy, r)
    # tangent points of the cone on the circle
    s = r / h; a = math.asin(min(s, 1)); tx = r * math.cos(a); ty = r * math.sin(a)
    p = poly((cx - tx, cy - ty), (cx, cy - h), (cx + tx, cy - ty), (cx, cy))
    return lambda x, y: c(x, y) or p(x, y)

# ---------------------------------------------------------------- glyphs ----
# Each glyph: (colour, [(op, shape), ...]) with op '+' (add) or '-' (cut).
# Coordinates are pixel coordinates in the 32x37 marker; keep within ~x7..25, y7..25.
def axe_head():
    hx, hy = 19.6, 10.2                       # where the head sits on the handle
    d = (0.59, -0.81)                         # handle direction (up)
    p = (-0.81, -0.59)                        # perpendicular, towards the blade
    P = lambda a, b: (hx + a * d[0] + b * p[0], hy + a * d[1] + b * p[1])
    return poly(P(1.6, -2.0), P(1.6, 2.5), P(3.6, 6.2), P(-3.6, 6.2), P(-1.6, 2.5), P(-1.6, -2.0))

def hammock_band():
    top, bot = [], []
    for i in range(25):
        x = 10 + i * 0.5
        t = (x - 16) / 6
        y = 14.5 + 5 * (1 - t * t)
        top.append((x, y)); bot.append((x, y + 1.0 + 1.4 * (1 - t * t)))
    return poly(*(top + bot[::-1]))

def paddle_blade():
    cx, cy, rx, ry, ang = 20.8, 21.6, 1.6, 3.0, math.radians(-31)
    pts = []
    for i in range(24):
        t = 2 * math.pi * i / 24
        x, y = rx * math.cos(t), ry * math.sin(t)
        pts.append((cx + x * math.cos(ang) - y * math.sin(ang), cy + x * math.sin(ang) + y * math.cos(ang)))
    return poly(*pts)

def canoe_hull():
    top, bot = [], []
    for i in range(37):
        x = 7 + i * 0.5
        t = (x - 16) / 9
        top.append((x, 14.2 - 2.2 * t ** 4))
        bot.append((x, 14.2 - 2.2 * t ** 4 + 4.4 * max(0, 1 - t ** 4) ** 0.6))
    return poly(*(top + bot[::-1]))


# --- aviation helpers --------------------------------------------------------
def _xf(cx, cy, s, ang):
    a = math.radians(ang); c, sn = math.cos(a), math.sin(a)
    return lambda pts: [(cx + s * (u * c - v * sn), cy + s * (u * sn + v * c)) for u, v in pts]

def plane(cx, cy, s=1.0, ang=0):
    """Airliner seen from above, nose up at ang=0 (clockwise degrees); ~17*s long."""
    T = _xf(cx, cy, s, ang)
    mirror = lambda pts: [(-u, v) for u, v in pts]
    fus = [(0, -8.5), (0.9, -7.5), (1.15, -5), (1.15, 5), (0.6, 8), (-0.6, 8), (-1.15, 5), (-1.15, -5), (-0.9, -7.5)]
    wing = [(0.9, -1.5), (8.5, 2.6), (8.5, 4.1), (0.9, 1.9)]
    tail = [(0.7, 5.2), (3.8, 7.5), (3.8, 8.6), (0.5, 7.7)]
    return [('+', poly(*T(p))) for p in (fus, wing, mirror(wing), tail, mirror(tail))]

def wave(x0, x1, y, amp=0.7, period=4.0, w=1.3):
    """Wavy horizontal band (water)."""
    k = 2 * math.pi / period
    return lambda x, yy: x0 <= x <= x1 and abs(yy - (y + amp * math.sin(k * (x - x0)))) <= w / 2

def drone(cx, cy, d, rr, rw=1.1, arm=1.3, body=2.6):
    ops = [('+', rrect(cx - body, cy - body, cx + body, cy + body, 1.0))]
    for sx in (-1, 1):
        for sy in (-1, 1):
            ops.append(('+', line(cx, cy, cx + sx * d, cy + sy * d, arm)))
            ops.append(('+', ring(cx + sx * d, cy + sy * d, rr, rw)))
    return ops

def regular(cx, cy, r, n, rot=0):
    return [(cx + r * math.cos(math.radians(rot + i * 360 / n)), cy + r * math.sin(math.radians(rot + i * 360 / n))) for i in range(n)]

GLYPHS = {
    'tent': ('green', [
        ('+', poly((16, 8.2), (25, 23.5), (7, 23.5))),
        ('-', poly((16, 14), (20, 23.6), (12, 23.6))),
        ('+', rect(6.5, 23.5, 25.5, 25)),
        ('+', line(16, 7.2, 16, 9, 1.2)),
    ]),
    'tipi': ('green', [
        ('+', poly((16, 9.5), (23.5, 24.5), (8.5, 24.5))),
        ('+', line(13.4, 7, 16.6, 11, 1.3)),
        ('+', line(18.6, 7, 15.4, 11, 1.3)),
        ('-', poly((16, 17.5), (19, 24.6), (13, 24.6))),
        ('-', rect(11, 14, 21, 14.9)),
    ]),
    'shelter': ('green', [
        ('+', line(7.4, 14.6, 16, 8, 2.4)),
        ('+', line(16, 8, 24.6, 14.6, 2.4)),
        ('+', line(10, 14, 10, 24.5, 1.8)),
        ('+', line(22, 14, 22, 24.5, 1.8)),
        ('+', rect(12.6, 18.6, 19.4, 20)),
        ('+', line(13.6, 20, 13.6, 24.5, 1.2)),
        ('+', line(18.4, 20, 18.4, 24.5, 1.2)),
    ]),
    'wildcamping': ('green', [
        ('+', poly((18, 12.5), (25.5, 23.5), (10.5, 23.5))),
        ('-', poly((18, 16.5), (21, 23.6), (15, 23.6))),
        ('+', rect(9, 23.5, 26, 25)),
        ('+', circle(10.5, 10.5, 3.6)),
        ('-', circle(12.3, 9.3, 3.1)),
        ('+', star(21.5, 8.6, 2.4, 1.0)),
    ]),
    'hammock': ('green', [
        ('+', line(9.2, 11, 9.2, 25, 2)),
        ('+', line(22.8, 11, 22.8, 25, 2)),
        ('+', circle(9.2, 9.8, 2.3)),
        ('+', circle(22.8, 9.8, 2.3)),
        ('+', line(9.2, 13.2, 10.6, 15.2, 1.1)),
        ('+', line(22.8, 13.2, 21.4, 15.2, 1.1)),
        ('+', hammock_band()),
    ]),
    'lantern': ('green', [
        ('+', ring(16, 10, 2.8, 1.3, 180, 360)),
        ('+', poly((12.5, 10.5), (19.5, 10.5), (21, 13), (11, 13))),
        ('+', rect(12, 13, 20, 21)),
        ('-', rect(13.5, 14, 18.5, 20)),
        ('+', flame(16, 18.2, 1.7, 4.2)),
        ('+', poly((11, 21), (21, 21), (20, 24), (12, 24))),
    ]),
    'backpack': ('green', [
        ('+', ring(16, 9.6, 2.4, 1.3, 180, 360)),
        ('+', rrect(10, 9.5, 22, 24.5, 3.2)),
        ('-', rect(10, 13.3, 22, 14.3)),
        ('-', rrect(12.5, 16.5, 19.5, 22.5, 1.5)),
        ('+', rrect(13.5, 17.5, 18.5, 21.5, 0.8)),
    ]),
    'campingstove': ('green', [
        ('+', flame(16, 12.3, 2.7, 6)),
        ('-', flame(16, 13.2, 1.1, 2.8)),
        ('+', rect(9, 16, 23, 17.4)),
        ('+', rrect(10.5, 18.4, 21.5, 22.4, 1.2)),
        ('+', line(11.5, 22, 9.5, 25, 1.4)),
        ('+', line(20.5, 22, 22.5, 25, 1.4)),
    ]),
    'firewood': ('green', [
        *[op for (cx, cy) in [(10.5, 21.6), (16, 21.6), (21.5, 21.6), (13.25, 16.8), (18.75, 16.8), (16, 12)]
          for op in (('+', circle(cx, cy, 2.45)), ('-', circle(cx, cy, 0.75)))],
    ]),
    'axe': ('green', [
        ('+', rot(rect(15.2, 11.3, 17.0, 26.2), 32, 16, 17.8)),
        ('+', rot(rect(15, 9.8, 18.2, 14.4), 32, 16, 17.8)),
        ('+', rot(poly((15.2, 10.3), (10, 8.2), (8.4, 12.1), (10, 16.2), (15.2, 13.8)), 32, 16, 17.8)),
    ]),
    'electric-hookup': ('green', [
        ('+', rect(13, 7, 14.6, 12)),
        ('+', rect(17.4, 7, 19, 12)),
        ('+', rrect(10.5, 11.5, 21.5, 19, 1.8)),
        ('-', poly((17.6, 12.3), (13.1, 16.1), (15.7, 16.1), (14.4, 18.4), (18.9, 14.4), (16.3, 14.4))),
        ('+', poly((13, 19), (19, 19), (17.6, 21.5), (14.4, 21.5))),
        ('+', line(16, 21, 16, 25.2, 1.8, cap=False)),
    ]),
    'lookout-tower': ('green', [
        ('+', poly((8.5, 10.2), (16, 6), (23.5, 10.2))),
        ('+', rect(11, 10, 21, 14.5)),
        ('-', rect(12.5, 11.2, 19.5, 13.3)),
        ('+', rect(9.5, 14.5, 22.5, 16)),
        ('+', line(12, 16, 9.6, 25, 1.7)),
        ('+', line(20, 16, 22.4, 25, 1.7)),
        ('+', line(11.4, 18.2, 21.3, 23.8, 1.1)),
        ('+', line(20.6, 18.2, 10.7, 23.8, 1.1)),
    ]),
    'ranger': ('green', [
        ('+', ellipse(16, 19.6, 9.3, 1.9)),
        ('+', poly((12.2, 19.4), (13, 13), (15, 8.8), (16, 10.2), (17, 8.8), (19, 13), (19.8, 19.4))),
        ('-', poly((12.45, 16.3), (19.55, 16.3), (19.7, 17.5), (12.3, 17.5))),
    ]),
    'canoe': ('orange', [
        ('+', canoe_hull()),
        ('-', line(12.4, 7.8, 20.2, 20.6, 3.4)),
        ('+', line(12.4, 7.8, 20.2, 20.6, 1.3)),
        ('+', line(11.1, 8.6, 13.7, 7, 1.3)),
        ('+', paddle_blade()),
    ]),
    'nofire': ('red', [
        ('+', flame(16, 18.2, 3.4, 9)),
        ('-', line(9.6, 9.6, 22.4, 22.4, 3.8)),
        ('+', ring(16, 16, 8.4, 1.9)),
        ('+', line(10.1, 10.1, 21.9, 21.9, 1.9)),
    ]),
    'pinetree': ('darkgreen', [
        ('+', poly((16, 6.5), (20.5, 12.5), (11.5, 12.5))),
        ('+', poly((16, 9.5), (22.5, 17.5), (9.5, 17.5))),
        ('+', poly((16, 13), (24.5, 22.2), (7.5, 22.2))),
        ('+', rect(14.7, 22, 17.3, 25.2)),
    ]),
    # ------------------------------------------------------------ aviation --
    'departures': ('brown', [
        *plane(16, 14.6, 0.84, 45),
        ('+', rect(7, 23.6, 25, 25)),
    ]),
    'arrivals': ('brown', [
        *plane(16, 14.2, 0.84, 135),
        ('+', rect(7, 23.6, 25, 25)),
    ]),
    'controltower': ('brown', [
        ('+', line(16, 6.6, 16, 8.2, 0.9)),
        ('+', rect(11, 7.8, 21, 9.1)),
        ('+', poly((9.8, 9.6), (22.2, 9.6), (20.6, 13.6), (11.4, 13.6))),
        ('-', poly((10.9, 10.6), (21.1, 10.6), (20.6, 12), (11.4, 12))),
        ('+', rect(13.1, 10.4, 14.1, 12.2)),
        ('+', rect(17.9, 10.4, 18.9, 12.2)),
        ('+', rect(12.2, 14.1, 19.8, 15.3)),
        ('+', poly((14.4, 15.3), (17.6, 15.3), (18.2, 23.6), (13.8, 23.6))),
        ('+', rect(9, 23.6, 23, 25)),
    ]),
    'windsock': ('brown', [
        ('+', line(9, 7, 9, 24.5, 1.6)),
        ('+', rect(7, 23.8, 12.5, 25.2)),
        ('+', poly((9.8, 8), (24.5, 10.6), (24.5, 14.2), (9.8, 15.4))),
        ('-', rect(13.6, 6, 14.8, 17)),
        ('-', rect(18.6, 6, 19.8, 17)),
    ]),
    'hangar': ('brown', [
        ('+', lambda x, y: y <= 22.2 and ellipse(16, 22.2, 9.2, 11)(x, y)),
        ('-', rect(10.6, 15.8, 21.4, 23)),
        ('+', rect(13.0, 16.8, 13.9, 22.2)),
        ('+', rect(15.55, 16.8, 16.45, 22.2)),
        ('+', rect(18.1, 16.8, 19.0, 22.2)),
        ('+', rect(6.5, 23.3, 25.5, 24.8)),
    ]),
    'airstrip': ('brown', [
        ('+', poly((13.6, 7), (18.4, 7), (24.4, 25), (7.6, 25))),
        ('-', rect(15.6, 8.6, 16.4, 10.6)),
        ('-', rect(15.5, 12.4, 16.5, 15)),
        ('-', rect(15.4, 17.2, 16.6, 20.6)),
        ('-', poly((9.8, 22.8), (22.2, 22.8), (22.6, 23.6), (9.4, 23.6))),
    ]),
    'seaplane': ('brown', [
        ('+', poly((7, 13.4), (8.6, 11.8), (20, 12), (22.6, 7.6), (24.8, 7.6), (24.6, 13.4), (20, 14.4), (8.8, 14.8), (7, 14.2))),
        ('+', rect(9.6, 10.2, 17.6, 11.4)),
        ('+', line(11.4, 14.6, 10.8, 18.6, 0.9)),
        ('+', line(16.2, 14.6, 16.8, 18.6, 0.9)),
        ('+', poly((7.2, 18.4), (19.6, 18.4), (20.4, 19.4), (19.6, 20.6), (8.2, 20.6))),
        ('+', wave(6.5, 25.5, 23.6, 0.7, 4.5, 1.3)),
    ]),
    'glider': ('brown', [
        ('+', ellipse(16, 15.6, 1.1, 8.2)),
        ('+', poly((16, 11.6), (25.3, 12.6), (25.3, 13.8), (16, 14.6), (6.7, 13.8), (6.7, 12.6))),
        ('+', rect(12.6, 21.6, 19.4, 22.8)),
    ]),
    'avfuel': ('brown', [
        *plane(21.4, 10, 0.44, 0),
        ('+', rrect(8, 12.2, 16.6, 25, 1)),
        ('-', rect(9.8, 14.2, 14.8, 17.8)),
        ('+', line(16.6, 16.4, 20.4, 17.8, 1.1)),
        ('+', line(20.4, 17.8, 20.4, 21.6, 1.1)),
        ('+', rect(19.4, 21.4, 22.4, 23.2)),
    ]),
    'baggageclaim': ('brown', [
        ('+', ring(16, 10.4, 1.9, 1.1, 180, 360)),
        ('+', rrect(10.2, 10.4, 21.8, 19.6, 1.2)),
        ('-', rect(12.8, 11.6, 13.7, 18.4)),
        ('-', rect(18.3, 11.6, 19.2, 18.4)),
        ('+', rrect(6.8, 21.4, 25.2, 24.8, 1.7)),
        *[('-', circle(x, 23.1, 0.65)) for x in (9.2, 12.8, 16.4, 20, 23)],
    ]),
    'checkin': ('brown', [
        ('+', circle(20, 9.6, 2.2)),
        ('+', lambda x, y: y <= 13.3 and ellipse(20, 14.6, 3.8, 2.9)(x, y)),
        ('+', rect(14.2, 14.3, 25.6, 15.7)),
        ('+', rect(15.2, 15.7, 24.6, 25)),
        ('-', rect(16.6, 17.4, 23.2, 18.2)),
        ('+', ring(10.2, 15.6, 1.5, 1.0, 180, 360)),
        ('+', rrect(7, 15.6, 13.4, 24.4, 1)),
        ('-', rect(9.7, 16.8, 10.7, 23.2)),
        ('+', rect(6.5, 24, 13.6, 25)),
    ]),
    'flightschool': ('brown', [
        ('+', poly((16, 6.5), (24, 9.3), (16, 12.1), (8, 9.3))),
        ('+', poly((11.5, 10.6), (20.5, 10.6), (20.5, 13), (16, 14.3), (11.5, 13))),
        ('+', line(22.6, 9.6, 22.6, 13.6, 0.9)),
        ('+', circle(22.6, 14, 0.8)),
        *plane(16, 20.6, 0.54, 0),
    ]),
    'gyrocopter': ('brown', [
        ('+', line(7.2, 10.6, 24.8, 8.8, 1.3)),
        ('+', line(14.2, 10, 14.2, 15.4, 1.2)),
        ('+', ellipse(13.6, 18, 5.2, 3.1)),
        ('-', poly((9.2, 16.6), (13.6, 15.8), (13.6, 17.6), (9.6, 17.6))),
        ('+', line(18, 18, 23.6, 17.4, 1.2)),
        ('+', poly((22.4, 17.6), (24.2, 12.8), (25.3, 12.8), (25, 18.4))),
        ('+', line(19.6, 14.6, 19.6, 21.4, 0.9)),
        ('+', line(11, 20.6, 10.6, 22.6, 0.9)),
        ('+', line(16.4, 20.6, 16.8, 22.6, 0.9)),
        ('+', circle(10.6, 23.4, 1.3)),
        ('+', circle(16.8, 23.4, 1.3)),
    ]),
    'beacon': ('brown', [
        ('+', poly(*regular(16, 16, 8.2, 6))),
        ('-', poly(*regular(16, 16, 6.2, 6))),
        ('+', circle(16, 16, 1.8)),
        ('+', line(16, 11.4, 16, 12.8, 0.9)),
        ('+', line(16, 19.2, 16, 20.6, 0.9)),
        ('+', line(11.4, 16, 12.8, 16, 0.9)),
        ('+', line(19.2, 16, 20.6, 16, 0.9)),
    ]),
    'planespotting': ('green', [
        *plane(16.4, 9.6, 0.5, 70),
        ('+', rrect(8.4, 14.6, 15, 24.8, 2.6)),
        ('+', rrect(17, 14.6, 23.6, 24.8, 2.6)),
        ('+', rect(14, 16.4, 18, 19.6)),
        ('-', circle(11.7, 21.4, 1.7)),
        ('-', circle(20.3, 21.4, 1.7)),
    ]),
    'aviationmuseum': ('purple', [
        ('+', poly((7, 11.2), (16, 6.6), (25, 11.2))),
        ('+', rect(7.4, 11.8, 24.6, 13)),
        ('+', rect(7.6, 13, 9.2, 22.6)),
        ('+', rect(22.8, 13, 24.4, 22.6)),
        *plane(16, 18, 0.56, 90),
        ('+', rect(6.8, 23.2, 25.2, 25)),
    ]),
    'skydiving': ('orange', [
        ('+', circle(16, 9.3, 1.9)),
        ('+', ellipse(16, 15.4, 2.2, 4.2)),
        ('+', line(14.6, 12.8, 10.4, 12, 1.5)),
        ('+', line(10.4, 12, 9.2, 8.4, 1.5)),
        ('+', line(17.4, 12.8, 21.6, 12, 1.5)),
        ('+', line(21.6, 12, 22.8, 8.4, 1.5)),
        ('+', line(15, 18.6, 11.6, 21.6, 1.7)),
        ('+', line(11.6, 21.6, 11.2, 24.8, 1.5)),
        ('+', line(17, 18.6, 20.4, 21.6, 1.7)),
        ('+', line(20.4, 21.6, 20.8, 24.8, 1.5)),
    ]),
    'zeppelin': ('brown', [
        ('+', ellipse(15.2, 14.6, 8.6, 4.1)),
        ('+', poly((20.6, 12), (23.4, 9.4), (24.8, 9.4), (24, 12.8))),
        ('+', poly((20.6, 17.2), (23.4, 19.8), (24.8, 19.8), (24, 16.4))),
        ('-', rect(6, 14.15, 26, 14.95)),
        ('+', rrect(12, 19.6, 17.6, 21.8, 0.9)),
    ]),
    'nodrone': ('red', [
        *drone(16, 16, 4.0, 1.9, 1.0, 1.1, 1.8),
        ('-', line(9.6, 9.6, 22.4, 22.4, 3.8)),
        ('+', ring(16, 16, 8.4, 1.9)),
        ('+', line(10.1, 10.1, 21.9, 21.9, 1.9)),
    ]),
    'dronezone': ('blue', [
        *drone(16, 16, 5.4, 2.6, 1.2, 1.4, 2.4),
    ]),
}

# ------------------------------------------------------------- rendering ----
SS = 6  # supersampling per axis

def coverage(ops):
    cov = [[0.0] * 32 for _ in range(37)]
    for py in range(4, 29):
        for px in range(4, 28):
            n = 0
            for sy in range(SS):
                for sx in range(SS):
                    x = px + (sx + 0.5) / SS; y = py + (sy + 0.5) / SS
                    inside = False
                    for op, shape in ops:
                        if op == '+' and not inside and shape(x, y):
                            inside = True
                        elif op == '-' and inside and shape(x, y):
                            inside = False
                    n += inside
            cov[py][px] = n / (SS * SS)
    return cov

def blank(template):
    w, h, px = png.read(os.path.join(ICON_DIR, template))
    assert (w, h) == (32, 37), template
    from collections import Counter
    base = Counter(px[y][x] for y in range(5, 27) for x in range(5, 27)).most_common(1)[0][0]
    for y in range(5, 27):
        for x in range(5, 27):
            px[y][x] = base
    return px, base

def render(name, colour, ops, out_dir):
    px, base = blank(TEMPLATES[colour])
    dark = tuple(max(0, c - 30) for c in base[:3])
    a = coverage(ops)
    for y in range(5, 27):
        for x in range(5, 27):
            o = max(a[yy][xx] for yy in (y - 1, y, y + 1) for xx in (x - 1, x, x + 1))
            al = a[y][x]
            rgb = [b + (d - b) * o for b, d in zip(base[:3], dark)]
            rgb = [round(c + (255 - c) * al) for c in rgb]
            px[y][x] = (*rgb, 255)
    for y in range(37):  # sanity: glyph must stay inside the clean area
        for x in range(32):
            if a[y][x] > 0 and not (6 <= x <= 25 and 6 <= y <= 25):
                print(f'WARNING {name}: glyph touches ({x},{y})')
    out = os.path.join(out_dir, name + '.png')
    png.write(out, 32, 37, px)
    return out

def update_html():
    """Rewrite the ICONS array in mapicons.html from the files in mapicons/."""
    text = open(HTML, encoding='utf-8').read()
    m = re.search(r'(const ICONS = \[\n)(.*?)(\n    \];)', text, re.S)
    files = sorted(f for f in os.listdir(ICON_DIR) if f.endswith('.png'))
    body = ',\n'.join(f'    "{f}"' for f in files)
    if m.group(2) != body:
        open(HTML, 'w', encoding='utf-8').write(text[:m.start(2)] + body + text[m.end(2):])
        print(f'updated {os.path.relpath(HTML, REPO)} ({len(files)} icons)')

def main():
    ap = argparse.ArgumentParser(description='Generate map icons in the mapicons/ style.')
    ap.add_argument('names', nargs='*', help='icons to generate (default: all)')
    ap.add_argument('--force', action='store_true', help='overwrite existing icons')
    ap.add_argument('--preview', metavar='PNG', help='only write a 4x preview sheet to this file')
    ap.add_argument('--list', action='store_true', help='list defined icons')
    a = ap.parse_args()
    if a.list:
        for n, (c, _) in GLYPHS.items():
            print(f'{n:20} {c:10} {"exists" if os.path.exists(os.path.join(ICON_DIR, n + ".png")) else ""}')
        return
    unknown = set(a.names) - set(GLYPHS)
    if unknown:
        sys.exit(f'unknown icon(s): {", ".join(sorted(unknown))}')
    names = a.names or list(GLYPHS)
    if a.preview:
        import icon_sheet
        tmp = tempfile.mkdtemp()
        icon_sheet.sheet(a.preview, [render(n, *GLYPHS[n], tmp) for n in names])
        print('preview', a.preview); return
    wrote = False
    for n in names:
        if os.path.exists(os.path.join(ICON_DIR, n + '.png')) and not a.force:
            print(f'skip {n}: already exists (use --force)'); continue
        print('wrote', os.path.relpath(render(n, *GLYPHS[n], ICON_DIR), REPO)); wrote = True
    if wrote:
        update_html()

if __name__ == '__main__':
    main()
