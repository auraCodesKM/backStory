"""Generate docs/architecture.svg: the learning path, the store, and the reply path.

Laid out by hand; edit the coordinates below and rerun `python3 scripts/architecture_svg.py`.
Colours follow the reader's light or dark theme through a media query inside the SVG.
"""

from pathlib import Path
from xml.sax.saxutils import escape

W, H = 920, 436
BW, BH = 176, 58

STYLE = """
.box{fill:#ffffff;stroke:#d0d7de}.acc{stroke:#0f766e;stroke-width:1.5}.dash{stroke-dasharray:4 3}
.t{fill:#1f2328;font:600 13px -apple-system,"Segoe UI",Helvetica,Arial,sans-serif}
.s{fill:#59636e;font:11px ui-monospace,"SF Mono",Menlo,Consolas,monospace}
.l{fill:#59636e;font:11.5px -apple-system,"Segoe UI",Helvetica,Arial,sans-serif}
.lane{fill:#8c959f;font:600 10.5px -apple-system,"Segoe UI",Helvetica,Arial,sans-serif;letter-spacing:.06em}
.lane,.l{paint-order:stroke;stroke:#ffffff;stroke-width:5px;stroke-linejoin:round}.rule{stroke:#e5e7eb}.w{fill:none;stroke:#8c959f;stroke-width:1.25}.ah{fill:#8c959f}
.wa{stroke:#0f766e}.aha{fill:#0f766e}
@media (prefers-color-scheme:dark){.box{fill:#161b22;stroke:#3d444d}.acc{stroke:#2dd4bf}
.t{fill:#e6edf3}.s,.l{fill:#9198a1}.lane{fill:#6e7681}.lane,.l{stroke:#0d1117}.rule{stroke:#262c36}.w{stroke:#6e7681}
.ah{fill:#6e7681}.wa{stroke:#2dd4bf}.aha{fill:#2dd4bf}}
"""

LANES = [  # (label, y of the rule above the lane)
    ("AFTER A CONVERSATION ENDS · OFF THE REPLY PATH · DASHED = MODEL, SOLID = CODE", 0),
    ("STORE · EVERY QUERY SCOPED TO ONE USER", 150),
    ("EACH USER TURN · REPLY PATH", 300),
]

# id: (x, y, title, subtitle, style)
BOXES = {
    "conv": (40, 52, "Conversation", "after it ends", ""),
    "extract": (260, 52, "Extract", "qwen3.5:9b · quotes", "dash"),
    "risk": (480, 52, "Risk check", "gemma4:e4b · veto only", "dash"),
    "policy": (700, 52, "Admission policy", "code, not a model", "acc"),
    "delete": (260, 202, "Delete", "hard + tombstone", "acc"),
    "store": (700, 202, "Store", "rows · FTS5 · vectors", ""),
    "turn": (40, 352, "User turn", "new message", ""),
    "request": (260, 352, "Forget check", "code · ask if unclear", "acc"),
    "retrieve": (480, 352, "Retrieval", "BM25 ⊕ embedding", ""),
    "reply": (700, 352, "Reply prompt", "top 3 or nothing", ""),
}

# (points, label, label x, label y, anchor, accent)
WIRES = [
    ([(216, 81), (260, 81)], "", 0, 0, "middle", False),
    ([(436, 81), (480, 81)], "", 0, 0, "middle", False),
    ([(656, 81), (700, 81)], "", 0, 0, "middle", False),
    ([(788, 110), (788, 202)], "admit or replace", 796, 160, "start", True),
    ([(216, 381), (260, 381)], "", 0, 0, "middle", False),
    ([(348, 352), (348, 260)], "forget request", 356, 310, "start", True),
    ([(436, 231), (700, 231)], "delete rows, keep tombstone", 568, 224, "middle", True),
    ([(436, 381), (480, 381)], "", 0, 0, "middle", False),
    ([(750, 260), (750, 322), (568, 322), (568, 352)], "this user's memories", 659, 315, "middle", False),
    ([(656, 381), (700, 381)], "", 0, 0, "middle", False),
]


def svg() -> str:
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
           'role="img" aria-label="Backstory architecture">',
           f"<style>{STYLE}</style>",
           '<defs><marker id="a" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" markerHeight="8" '
           'orient="auto"><path class="ah" d="M0 0L8 4L0 8z"/></marker>'
           '<marker id="aa" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" markerHeight="8" '
           'orient="auto"><path class="aha" d="M0 0L8 4L0 8z"/></marker></defs>']
    for _, y in LANES:
        if y:
            out.append(f'<line class="rule" x1="24" y1="{y}" x2="{W - 24}" y2="{y}"/>')
    for pts, label, lx, ly, anchor, acc in WIRES:
        d = " ".join(f"{x},{y}" for x, y in pts)
        out.append(f'<polyline class="w{" wa" if acc else ""}" points="{d}" '
                   f'marker-end="url(#{"aa" if acc else "a"})"/>')
        if label:
            out.append(f'<text class="l" x="{lx}" y="{ly}" text-anchor="{anchor}">{escape(label)}</text>')
    for label, y in LANES:  # after the wires, so the label halo masks any wire crossing it
        out.append(f'<text class="lane" x="40" y="{y + 30}">{escape(label)}</text>')
    for x, y, title, sub, style in BOXES.values():
        out.append(f'<rect class="box {style}" x="{x}" y="{y}" width="{BW}" height="{BH}" rx="6"/>')
        out.append(f'<text class="t" x="{x + 14}" y="{y + 24}">{escape(title)}</text>')
        out.append(f'<text class="s" x="{x + 14}" y="{y + 43}">{escape(sub)}</text>')
    out.append("</svg>")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    Path(__file__).resolve().parent.parent.joinpath("docs/architecture.svg").write_text(svg())
