"""Generate docs/architecture.svg: a hand-drawn diagram of how the system works.

Edit NODES and EDGES below, then rerun this script. Needs fonttools (`pip install fonttools`).
Text is drawn as outlines in Virgil, Excalidraw's handwriting font (SIL OFL, scripts/fonts/), so the
SVG looks the same everywhere. Strokes are jittered with a fixed seed, so reruns match.
"""

import math
import random
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont

TITLE = "Backstory: how a memory is kept, used and forgotten"
THEME = {"bg": "#0d1117", "ink": "#eef1f4", "muted": "#aab3bd", "accent": "#63e6be"}
W, H = 1060, 640
FOOTER = "Models propose, code decides. A hard delete leaves a tombstone, so the fact is not learned again."

NODES = [
    {"kind": "group", "x": 40, "y": 110, "w": 300, "h": 450, "title": "Learning", "sub": ["after a conversation ends"]},
    {"kind": "box", "x": 60, "y": 190, "w": 260, "h": 96, "title": "Extract", "sub": ["a model proposes facts,", "each with a quote"], "dash": True},
    {"kind": "box", "x": 60, "y": 306, "w": 260, "h": 96, "title": "Risk check", "sub": ["a second model,", "veto only"], "dash": True},
    {"kind": "box", "x": 60, "y": 422, "w": 260, "h": 112, "title": "Admission policy", "sub": ["code decides: store,", "replace or reject"], "accent": True},
    {"kind": "group", "x": 420, "y": 150, "w": 220, "h": 380, "title": "SQLite", "sub": ["every query scoped", "to one user"], "solid": True},
    {"kind": "box", "x": 432, "y": 270, "w": 196, "h": 52, "title": "memories"},
    {"kind": "box", "x": 432, "y": 340, "w": 196, "h": 52, "title": "FTS5 + vectors"},
    {"kind": "box", "x": 432, "y": 410, "w": 196, "h": 52, "title": "tombstones"},
    {"kind": "group", "x": 720, "y": 110, "w": 300, "h": 450, "title": "Each user turn", "sub": ["on the reply path"]},
    {"kind": "box", "x": 740, "y": 190, "w": 260, "h": 96, "title": "Forget check", "sub": ["code; asks first if", "the target is unclear"], "accent": True},
    {"kind": "box", "x": 740, "y": 306, "w": 260, "h": 96, "title": "Retrieval", "sub": ["BM25 + embeddings,", "fused by rank"]},
    {"kind": "box", "x": 740, "y": 422, "w": 260, "h": 112, "title": "Reply prompt", "sub": ["top 3 memories,", "or nothing"]},
]

EDGES = [
    {"points": [(190, 286), (190, 306)]},
    {"points": [(190, 402), (190, 422)]},
    {"points": [(320, 478), (420, 478)], "label": "admit", "at": (370, 470), "accent": True},
    {"points": [(740, 238), (640, 238)], "label": "delete", "at": (680, 230), "accent": True},
    {"points": [(640, 354), (740, 354)], "label": "this user", "at": (680, 346)},
    {"points": [(870, 402), (870, 422)]},
]


FONT = Path(__file__).resolve().parent / "fonts" / "Virgil.ttf"  # SIL OFL 1.1, see fonts/OFL.txt


class Hand:
    """Virgil text drawn as outlines: each glyph defined once, reused with <use>."""

    def __init__(self) -> None:
        font = TTFont(FONT)
        self.glyphs = font.getGlyphSet()
        self.cmap = font.getBestCmap()
        self.hmtx = font["hmtx"]
        self.upm = font["head"].unitsPerEm
        self.used: dict[str, str] = {}

    def width(self, text: str, size: float) -> float:
        return sum(self.hmtx[self.cmap[ord(c)]][0] for c in text) * size / self.upm

    def text(self, text: str, x: float, y: float, size: float, fill: str, anchor: str = "middle") -> str:
        missing = [c for c in text if ord(c) not in self.cmap]
        assert not missing, f"Virgil has no glyph for {missing!r} in {text!r}"
        x -= {"start": 0, "middle": 0.5, "end": 1}[anchor] * self.width(text, size)
        s = size / self.upm
        uses, adv = [], 0
        for c in text:
            name = self.cmap[ord(c)]
            if c != " ":
                uses.append(f'<use href="#{self.used.setdefault(name, f"g{len(self.used)}")}" x="{adv}"/>')
            adv += self.hmtx[name][0]
        return f'<g fill="{fill}" transform="translate({x:.1f} {y:.1f}) scale({s:.5f} {-s:.5f})">{"".join(uses)}</g>'

    def defs(self) -> str:
        out = []
        for name, gid in self.used.items():
            pen = SVGPathPen(self.glyphs, ntos=lambda v: str(round(v)))
            self.glyphs[name].draw(pen)
            out.append(f'<path id="{gid}" d="{pen.getCommands()}"/>')
        return f"<defs>{''.join(out)}</defs>"


def _stroke(x1: float, y1: float, x2: float, y2: float, rnd: random.Random, rough: float = 1.0) -> str:
    """A rough.js-style stroke: a cubic that bows slightly off the straight line."""
    length = math.hypot(x2 - x1, y2 - y1)
    off = min(1.4, length / 40) * rough
    bow = rough * min(length, 300) / 200

    def j() -> float:
        return rnd.uniform(-off, off)

    mx, my = bow * (y2 - y1) / max(length, 1) * 3, bow * (x1 - x2) / max(length, 1) * 3
    d = rnd.uniform(0.2, 0.4)
    return (f"M{x1 + j():.1f} {y1 + j():.1f}C{x1 + (x2 - x1) * d + mx + j():.1f} {y1 + (y2 - y1) * d + my + j():.1f} "
            f"{x1 + (x2 - x1) * 2 * d + mx + j():.1f} {y1 + (y2 - y1) * 2 * d + my + j():.1f} {x2 + j():.1f} {y2 + j():.1f}")


def _path(d: str, color: str, width: float, dash: bool) -> str:
    da = ' stroke-dasharray="6 6"' if dash else ""
    return (f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}" stroke-linecap="round" '
            f'stroke-linejoin="round"{da}/>')


def rough_line(x1: float, y1: float, x2: float, y2: float, rnd: random.Random, color: str, width: float = 1.5,
               dash: bool = False) -> str:
    passes = 1 if dash else 2  # Excalidraw draws solid strokes twice
    return _path("".join(_stroke(x1, y1, x2, y2, rnd, 1 - 0.4 * i) for i in range(passes)), color, width, dash)


def rough_rect(x: float, y: float, w: float, h: float, rnd: random.Random, color: str, width: float = 1.8,
               dash: bool = False, r: float = 10) -> str:
    """Rounded rectangle drawn by hand: jittered corners, two passes unless dashed."""
    out = []
    for i in range(1 if dash else 2):
        j = lambda: rnd.uniform(-1.3, 1.3)  # noqa: E731
        out.append(f"M{x + r + j():.1f} {y + j():.1f}L{x + w - r + j():.1f} {y + j():.1f}"
                   f"Q{x + w + j():.1f} {y + j():.1f} {x + w + j():.1f} {y + r + j():.1f}"
                   f"L{x + w + j():.1f} {y + h - r + j():.1f}Q{x + w + j():.1f} {y + h + j():.1f} {x + w - r + j():.1f} {y + h + j():.1f}"
                   f"L{x + r + j():.1f} {y + h + j():.1f}Q{x + j():.1f} {y + h + j():.1f} {x + j():.1f} {y + h - r + j():.1f}"
                   f"L{x + j():.1f} {y + r + j():.1f}Q{x + j():.1f} {y + j():.1f} {x + r + j() + i * 3:.1f} {y + j():.1f}")
    return _path("".join(out), color, width, dash)


def svg() -> str:
    rnd = random.Random(11)
    hand = Hand()
    bg, ink, muted, accent = THEME["bg"], THEME["ink"], THEME["muted"], THEME["accent"]
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" '
           f'aria-label="{TITLE}">', f'<rect width="{W}" height="{H}" fill="{bg}"/>']
    out.append(hand.text(TITLE, 40, 62, 32, ink, "start"))
    tw = hand.width(TITLE, 32)
    out.append(rough_line(36, 80, 40 + tw + 70, 79, rnd, ink, 1.6))
    for n in NODES:
        kind, x, y, w, h = n["kind"], n["x"], n["y"], n["w"], n["h"]
        color = accent if n.get("accent") else ink
        title, sub = n.get("title", ""), n.get("sub", [])
        if kind in ("box", "group"):
            out.append(rough_rect(x, y, w, h, rnd, color, 1.8, (kind == "group" and not n.get("solid")) or n.get("dash", False)))
            size, top = (24, y + 40) if kind == "group" else (21, y + h / 2 - 7 * len(sub) + (4 if sub else 7))
            for line in [title] + sub:
                assert hand.width(line, size) <= w - 16, f"too wide for its box: {line!r}"
                out.append(hand.text(line, x + w / 2, top, size, color if line == title else muted))
                top, size = top + (26 if line == title else 20), 15
        elif kind == "text":  # free lines, centred
            for i, line in enumerate(sub):
                out.append(hand.text(line, x + w / 2, y + i * 24, 16, muted))
    for e in EDGES:
        color = accent if e.get("accent") else ink
        pts = e["points"]
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            out.append(rough_line(ax, ay, bx, by, rnd, color, 1.5, e.get("dash", False)))
        ends = [(pts[-2], pts[-1])] + ([(pts[1], pts[0])] if e.get("both") else [])
        for (ax, ay), (bx, by) in ends:
            ang = math.atan2(by - ay, bx - ax)
            for turn in (2.7, -2.7):
                out.append(rough_line(bx, by, bx + 10 * math.cos(ang + turn), by + 10 * math.sin(ang + turn), rnd, color, 1.5))
        if e.get("label"):
            lx, ly = e["at"]
            anchor = e.get("anchor", "middle")
            wl = hand.width(e["label"], 15)
            left = lx - {"start": 0, "middle": 0.5, "end": 1}[anchor] * wl
            out.append(f'<rect x="{left - 4:.1f}" y="{ly - 13}" width="{wl + 8:.1f}" height="18" fill="{bg}"/>')
            out.append(hand.text(e["label"], lx, ly, 15, muted, anchor))
    if FOOTER:
        assert hand.width(FOOTER, 15) <= W - 60, "footer too wide"
        out.append(hand.text(FOOTER, W / 2, H - 26, 15, muted))
    out.append(hand.defs())
    out.append("</svg>")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    Path(__file__).resolve().parent.parent.joinpath("docs/architecture.svg").write_text(svg())
