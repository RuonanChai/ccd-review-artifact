"""Fig. 1: architecture of post-admission scheduling with FCD (revision 14 redesign).

Drawn to match the frozen implementation (audit/SOURCE_FORMULA_AUDIT.md):
- the admitted object set is fixed; the frontier is the lowest unissued layer
  of each tile (example grid: dark = issued, blue outline = frontier);
- FCD ranks frontier objects by layer weight x viewport utility / bytes;
- at most K = 48 objects hold a slot of the local issue window; a slot is
  freed when the local writer.close() resolves (no client acknowledgment);
- an issued object's stream gets a sendOrder that falls with issue order;
- an open that finds no stream credit returns the object to the queue
  head and retries after 2 to 50 ms;
- stream credit is granted by the client inside QUIC, separately from the
  local slot release; the camera pose (about 10 Hz) is not a delivery ACK.
Only the FCD logic uses the FCD color; the window, transport, and client are gray/black.
revision 20: compact layout, about 98 pt tall at full text width.
"""
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle, FancyArrowPatch, Polygon

import plot_style as ps

BLUE = ps.COLOR_V0["FCD"]  # revision 21: frozen original color
GRAY = "#7A7A7A"
LIGHT = "#D9D9D9"
T = ps.TEXT
FS = ps.FS
DASH = (0, (3, 2))

W, H = ps.TEXT_W, 1.36
fig = plt.figure(figsize=(W, H))
ax = fig.add_axes([0, 0, 1, 1])
ax.set_xlim(0, W)
ax.set_ylim(0, 1.40)  # drawing coordinates in inches, near 1:1 aspect
ax.axis("off")


def arrow(x0, y0, x1, y1, color=T, ls="-", lw=1.0):
    ax.add_patch(FancyArrowPatch((x0, y0), (x1, y1), arrowstyle="-|>,head_length=0.35,head_width=0.18",
                                 color=color, lw=lw, ls=ls, shrinkA=0, shrinkB=0, mutation_scale=10))


def line(xs, ys, color=T, ls="-", lw=1.0):
    ax.plot(xs, ys, color=color, ls=ls, lw=lw, solid_capstyle="butt")


def text(x, y, s, **kw):
    kw.setdefault("fontsize", FS)
    kw.setdefault("color", T)
    kw.setdefault("ha", "center")
    kw.setdefault("va", "center")
    ax.text(x, y, s, **kw)


Y = 0.72  # main data path

for x in (3.7, 5.08):
    line([x, x], [0.30, 1.24], color=LIGHT, ls=(0, (2, 2)), lw=0.8)
text(1.75, 1.33, "Server", fontweight="bold")
text(4.39, 1.33, "QUIC session", fontweight="bold")
text(6.1, 1.33, "Browser", fontweight="bold")

# Admitted objects: 6 tiles x 4 layers; dark = issued, blue = frontier.
s, g = 0.095, 0.022
gx, gy = 0.33, Y - 2 * (0.095 + 0.022) + 0.011
issued = {0: 2, 1: 1, 2: 3, 3: 0, 4: 2, 5: 1}
for c in range(6):
    for r in range(4):
        x, y = gx + c * (s + g), gy + (3 - r) * (s + g)
        if r < issued[c]:
            ax.add_patch(Rectangle((x, y), s, s, fc="#333333", ec="#333333", lw=0.6))
        elif r == issued[c]:
            ax.add_patch(Rectangle((x, y), s, s, fc="white", ec=BLUE, lw=1.4))
        else:
            ax.add_patch(Rectangle((x, y), s, s, fc="white", ec=GRAY, lw=0.6))
for r in range(4):
    text(gx - 0.09, gy + (3 - r) * (s + g) + s / 2, f"{r + 1}")
text(gx - 0.24, Y, "layer", rotation=90)
gw = 6 * (s + g) - g
text(gx + gw / 2, gy - 0.07, "tiles", va="top")
ly = 1.12
ax.add_patch(Rectangle((0.1, ly - 0.05), 0.1, 0.1, fc="#333333", ec="#333333", lw=0.6))
text(0.25, ly, "issued", ha="left")
ax.add_patch(Rectangle((0.8, ly - 0.05), 0.1, 0.1, fc="white", ec=BLUE, lw=1.4))
text(0.95, ly, "eligible", ha="left", color=BLUE)

# FCD ranking.
rx = 1.85
arrow(gx + gw + 0.05, Y, rx - 0.5, Y, color=BLUE)
text(rx, Y + 0.15, "rank by weight", color=BLUE)
text(rx, Y - 0.02, "× utility ÷ bytes", color=BLUE)

# Local issue window.
px, sw = 2.67, 0.1
arrow(rx + 0.58, Y, px - 0.03, Y, color=BLUE)
for i in range(8):
    ax.add_patch(Rectangle((px + i * sw, Y - 0.07), sw - 0.02, 0.14, fc=GRAY if i < 6 else "white", ec=GRAY, lw=0.6))
wx = px + 4 * sw - 0.01
text(wx, Y + 0.2, "K = 48 local slots")

# Streams converge into one bottleneck.
sx0, sx1 = 3.78, 4.66
arrow(px + 8 * sw, Y, sx0 - 0.02, Y)
for k, o in enumerate([0.12, 0.06, 0.0, -0.06, -0.12]):
    line([sx0, sx1 - 0.1], [Y + o, Y + o * 0.3], color=GRAY, lw=1.5 - 0.2 * k)
ax.add_patch(Polygon([[sx1 - 0.1, Y + 0.11], [sx1 + 0.14, Y + 0.06], [sx1 + 0.14, Y - 0.06], [sx1 - 0.1, Y - 0.11]],
                     closed=True, fc=LIGHT, ec=GRAY, lw=0.6))
text(4.25, Y + 0.32, "sendOrder falls", color=BLUE)
text(4.25, Y + 0.2, "with issue order", color=BLUE)

# Client: receive, add to scene, render.
cx = 5.55
arrow(sx1 + 0.14, Y, cx - 0.33, Y)
text(cx, Y, "receive")
arrow(cx + 0.33, Y, cx + 0.52, Y)
text(6.36, Y, "render")
text(6.36, Y - 0.17, "(merge layers)", color=GRAY)

# Pose feedback (application control, not an acknowledgment).
yp = 1.12
line([cx, cx], [Y + 0.12, yp], color=BLUE, ls=DASH)
line([cx, rx], [yp, yp], color=BLUE, ls=DASH)
arrow(rx, yp, rx, Y + 0.25, color=BLUE, ls=DASH)
text(2.9, yp + 0.035, "camera pose, about 10 Hz", color=BLUE, va="bottom")

# Local slot release: close() resolves inside the server.
yc = 0.30
line([sx0 + 0.06, sx0 + 0.06], [Y - 0.16, yc], ls=DASH)
line([sx0 + 0.06, wx], [yc, yc], ls=DASH)
arrow(wx, yc, wx, Y - 0.1, ls=DASH)
text(wx - 0.08, 0.44, "local close()\nfrees a slot", ha="right")

# Stream credit: granted by the client inside QUIC, separate from the slot.
yk = 0.32
line([cx, cx], [Y - 0.12, yk], color=GRAY, ls=DASH)
arrow(cx, yk, sx1 + 0.02, yk, color=GRAY, ls=DASH)
line([sx1 + 0.02, sx1 + 0.02], [yk, Y - 0.12], color=GRAY, ls=DASH)
text(5.08, yk - 0.04, "stream credit", color=GRAY, va="top")

# Failed open: requeue at the head, retry after 2 to 50 ms.
yr = 0.07
line([sx0 + 0.2, sx0 + 0.2], [Y - 0.14, yr], ls=DASH)
line([sx0 + 0.2, rx], [yr, yr], ls=DASH)
arrow(rx, yr, rx, Y - 0.12, ls=DASH)
text(rx + 0.08, 0.15, "open fails: requeue, retry in 2–50 ms", ha="left")

ps.save(fig, "fig01_architecture")
