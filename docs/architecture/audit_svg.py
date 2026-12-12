"""Audit a generated sheet AS DRAWN: every element, in paint order.

check() in build.py works on the model: cards, routes, labels. This works on
the file, which is the only thing a reader sees, and it caught three classes
check() could not:

  * a DIAGONAL segment. Fanning two edges apart at a shared card side gave
    their ends different heights, and the line between them tilted.
  * a ZERO-LENGTH segment, where an L's two legs start at the same x. The
    arrowhead's orientation is then undefined and it can point sideways.
  * ink buried under something painted later. Boundary names are drawn after
    the edges on purpose, and their knockouts were swallowing arrowheads;
    a label pill was clipping one by 4px.

Paint order is the whole point: boundaries, then edges, then edge labels,
then boundary names, then cards. Anything earlier that an opaque later shape
covers is invisible, however correct the geometry says it is.

    python3 audit_svg.py *.svg
"""
import re, sys, math

def parse(path):
    s = open(path).read()
    body = s
    # everything inside the translated group is offset by (MARGIN, head)
    m = re.search(r'<g transform="translate\(([\d.]+),([\d.]+)\)">(.*?)</g>', body, re.S)
    ox, oy, inner = float(m.group(1)), float(m.group(2)), m.group(3)
    els = []
    order = 0
    for tag in re.finditer(r'<(rect|text|path|circle|use|line)\b([^>]*)>(?:([^<]*)</text>)?', inner, re.S):
        kind, attrs, txt = tag.group(1), tag.group(2), tag.group(3)
        a = dict(re.findall(r'([\w:-]+)="([^"]*)"', attrs))
        els.append((order, kind, a, txt, ox, oy)); order += 1
    return els

def bbox(kind, a, txt):
    f = lambda k, d=0.0: float(a.get(k, d))
    if kind == "rect":
        return (f("x"), f("y"), f("x")+f("width"), f("y")+f("height"))
    if kind == "circle":
        return (f("cx")-f("r"), f("cy")-f("r"), f("cx")+f("r"), f("cy")+f("r"))
    if kind == "use":
        return (f("x"), f("y"), f("x")+f("width",24), f("y")+f("height",24))
    if kind == "text":
        size = f("font-size", 13)
        w = len(txt or "") * size * 0.58
        anc = a.get("text-anchor", "start")
        x = f("x") - (w/2 if anc == "middle" else 0)
        return (x, f("y")-size*0.80, x+w, f("y")+size*0.28)
    return None

def segs(a):
    d = a.get("d", "")
    pts = [tuple(map(float, p.split(","))) for p in re.findall(r'[ML]([-\d.]+,[-\d.]+)', d)]
    return list(zip(pts, pts[1:])), pts

def ov(b1, b2, pad=0):
    return (b1[0]-pad < b2[2] and b2[0] < b1[2]+pad and b1[1]-pad < b2[3] and b2[1] < b1[3]+pad)

def audit(path):
    els = parse(path)
    out = []
    # Anything opaque painted after the edges: the cards, and the knockout
    # rectangles behind the boundary names.
    def tag(a):
        w, h = float(a.get("width", 0)), float(a.get("height", 0))
        if w >= 200 and h >= 100:
            return "card"
        if a.get("opacity") == "0.96":
            return "label pill"
        return "boundary-name knockout"
    cards = [(o, bbox(k, a, t), tag(a)) for o, k, a, t, _, _ in els
             if k == "rect" and a.get("fill", "").startswith("#")
             and not a.get("stroke-dasharray") and float(a.get("width", 0)) > 60
             and float(a.get("height", 0)) > 20]
    groups = [(o, bbox(k, a, t)) for o, k, a, t, _, _ in els
              if k == "rect" and a.get("stroke-dasharray") and float(a.get("width", 0)) > 300]
    paths = [(o, a) for o, k, a, t, _, _ in els if k == "path" and a.get("marker-end")]
    texts = [(o, bbox(k, a, t), t, a) for o, k, a, t, _, _ in els if k == "text" and t]

    for o, a in paths:
        ss, pts = segs(a)
        for (p, q) in ss:
            if p[0] != q[0] and p[1] != q[1]:
                out.append(f"TILTED segment {p}->{q}")
            if p == q:
                out.append(f"ZERO-LENGTH segment at {p} (arrowhead orientation undefined)")
        tip = pts[-1]
        prev = pts[-2]
        # the marker is ~13px long, drawn back from the tip along the segment
        dx, dy = tip[0]-prev[0], tip[1]-prev[1]
        L = math.hypot(dx, dy) or 1
        head = (tip[0]-dx/L*13, tip[1]-dy/L*13, tip[0], tip[1])
        hb = (min(head[0], head[2]), min(head[1], head[3]),
              max(head[0], head[2]), max(head[1], head[3]))
        for co, cb, ct in cards:
            if co > o and ov(hb, cb, -3):
                out.append(f"ARROWHEAD at {tip} is under a {ct} drawn later")
        # a run buried under a card drawn later
        for (p, q) in ss:
            sb = (min(p[0], q[0]), min(p[1], q[1]), max(p[0], q[0]), max(p[1], q[1]))
            for co, cb, ct in cards:
                if co <= o or not ov(sb, cb, -6):
                    continue
                # A label pill centred ON this line is its own knockout and
                # is meant to break it. Anything else over a line is a defect.
                if ct == "label pill":
                    cy, cx = (cb[1]+cb[3])/2, (cb[0]+cb[2])/2
                    if p[1] == q[1] and abs(cy - p[1]) < 3:
                        continue
                    if p[0] == q[0] and abs(cx - p[0]) < 3:
                        continue
                out.append(f"LINE {p}->{q} runs under a {ct} drawn later")
    for i, (o, b, t, a) in enumerate(texts):
        for co, cb, ct in cards:
            if co > o and ov(b, cb, -1) and not (cb[0] <= b[0] and b[2] <= cb[2] and cb[1] <= b[1] and b[3] <= cb[3]):
                out.append(f"TEXT '{t}' is under a {ct} drawn later")
        for j in range(i+1, len(texts)):
            o2, b2, t2, a2 = texts[j]
            if ov(b, b2, -1):
                out.append(f"TEXT '{t}' overlaps TEXT '{t2}'")
    return out

def main(paths):
    bad = 0
    for p in paths:
        issues = sorted(set(audit(p)))
        print(f"  audited {p}: {len(issues)} issue(s)")
        for i in issues:
            print("     ", i)
        bad += len(issues)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
