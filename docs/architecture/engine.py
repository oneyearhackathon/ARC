#!/usr/bin/env python3
"""Layout engine for the ARC architecture diagram (diagram as code).

Cards sit on a grid, every edge is routed orthogonally along the gutters with
ports and lanes so no line is drawn along another, labels are placed clear of
cards, other labels and arrowheads, and check() asserts the geometry before
anything is written. audit_svg.py then checks the drawn file in paint order.
Adapted from the team lead's diagram tooling; the sheet itself is in build.py.
"""
import argparse
import html
import os
import re
import shutil
import subprocess
import sys

import audit_svg

HERE = os.path.dirname(os.path.abspath(__file__))
ICONS = os.path.join(HERE, "icons")

# ---- the house style. -------------------------------------------------------
# Every token below comes from a reference deck rather than being chosen. It supersedes the AWS Security
# Reference Architecture convention this generator used before, which drew
# bare icons on white with no card around them: that is how AWS draws, and it
# is not how this company draws.
#
# The three things that convention gets right and the AWS one does not, for a
# diagram that goes in a document:
#   1. every service is a white CARD, so a reader can see where one component
#      ends and the next begins;
#   2. each card carries its own one or two lines of description, so the page
#      needs no wall of prose underneath it;
#   3. the legend sits in the bottom-left dead space, which is otherwise the
#      emptiest part of any left-to-right diagram.
INK      = "#343434"   # service names, and any label on white.
MUTED    = "#5A6675"   # descriptions, edge labels, arrows, legend text.
CARD     = "#FFFFFF"
CARD_EDGE= "#D3D8E0"
ACCENT   = "#84181A"   # dark red: the title rule, and every edge that
                       # is conditional or one-time rather than continuous.
FLOW     = "#5A6675"   # continuous flow.
STEP     = "#343434"
FONT     = "Montserrat, 'Helvetica Neue', Arial, sans-serif"

# Boundary colours and their interior tints, as the reference pairs them: the
# stroke is the provider's own brand colour, the fill is that colour at about
# 4% over white.
CLOUD    = "#FF9900"; CLOUD_TINT = "#FFFBF5"   # AWS Cloud
CLOUD_INK= "#232F3E"                            # AWS Cloud label ink
REGION   = "#8C4FFF"; REGION_TINT = "#FAF7FF"   # an AWS service grouping
GROUP    = "#9AA4B2"; GROUP_TINT  = "#F7F8FA"   # anything not AWS
PHASE    = "#7C8AA0"; PHASE_TINT  = "#FFFFFF"   # a phase band inside the region
EXTERNAL = "#4285F4"; EXTERNAL_TINT = "#F6F9FE" # a third-party cloud

# Official brand marks for the services that are NOT AWS. Simple Icons ships
# most of these as one monochrome path under CC0, so the colour is applied
# here and the artwork is unaltered. Granola and TrackingTime publish no
# Simple Icon, so their marks are the vendors' own multi-colour SVGs, taken
# from www.granola.ai/favicon/favicon.svg (1024x1024) and
# trackingtime.co/.../img/logo-isotipo.svg (82x82); those two carry their own
# fills and must NOT be recoloured, which is why they are absent from BRAND.
BRAND = {
    "brand-slack": "#4A154B",
    "brand-github": "#181717",
    "brand-googledrive": "#4285F4",
    "brand-linear": "#5E6AD2",
    "brand-anthropic": "#191919",
}

# ---- the grid. A CARD is drawn inside CELL, so the difference IS the gutter.
# The reference cards are 215x150 and 312x140 with a 57px gutter between them
# on a 1480px canvas. NODE_W below is the middle of that range: wide enough
# for a two-line description at 18px without hyphenating ordinary words.
# The gutter between two cards IS 2 * PAD_X, and between two rows it is
# 2 * PAD_Y. At PAD_X 18 the sheets read as a grid of touching boxes. 28 gives
# a 56px channel, which is roughly the 57px the reference leaves.
#
# PAD_Y is the one that matters for LINES. Every horizontal edge run, every
# dashed run and every 30px label pill lives in the row gutter, down its
# middle. At PAD_Y 33 a pill had 18px of air above and below it before it hit
# the card; at 50 it has 35.
# CELL_W was 288, which left 56px between two cards. An edge label needs
# len*CH_EDGE+22 and at least 10px of slack, so "commit" (64px) never fit and
# place_labels() dropped every label on the knowledge sheet once its six steps
# sat in one band. 320 leaves 88px, which fits every label this file draws.
CELL_W, CELL_H = 320, 250
NODE_W, NODE_H = 232, 150
# A row with no cards in it is a GAP, not a row. Rows 1 of the report-run and
# end-to-end sheets are empty and were each costing a full CELL_H of blank
# canvas between the external services and the account.
# It must still clear the deepest boundary hanging up into it: the AWS Cloud
# reaches 126px above the first card row to make room for three stacked
# labels, and at 52 the cloud rectangle cut straight through Linear,
# TrackingTime and GitHub. Lowered 84 to 60 when PAD_Y went 33 -> 50, so the
# gap above the account stays where it was while the row gutters grow.
EMPTY_ROW = 60
MARGIN = 40
PAD_X, PAD_Y = (CELL_W - NODE_W) // 2, (CELL_H - NODE_H) // 2
assert PAD_X * 2 + NODE_W == CELL_W
assert PAD_Y * 2 + NODE_H == CELL_H
ICON = 40          # the reference draws a 24-unit mark at scale 2.0 inside a
                   # 140-tall card. 46 on a 156-tall card is the same ratio.
PAD_IN = 18        # padding inside a card, all four sides.
RADIUS_CARD  = 10  # rx on a service card, off the reference.
RADIUS_GROUP = 16  # rx on a boundary.

# Type, all off the reference: the service name is BOLD, which is the opposite
# of the AWS convention that used to be encoded here.
F_TITLE, F_SUB, F_GROUP, F_GROUP_SUB, F_EDGE = 19, 14, 20, 14, 13.5
F_H1, F_H2, F_NOTE = 27, 16, 13.5
SW_NODE, SW_GROUP, SW_REGION, SW_EDGE = 1.8, 2.4, 2.4, 2.6
# The arrowhead marker is 6.5 stroke-widths long, so this is how much ink sits
# at the end of every edge. A label pill painted over it hides where the arrow
# lands, which is only visible in the rendered file.
HEAD_LEN = 6.5 * SW_EDGE
DASH_GROUP = "10 6"   # boundary dash, exactly as the reference sets it.
DASH_EDGE  = "9 6"    # one-time / conditional edge dash.
# Measured advance width per character for this font at each size.
CH_TITLE, CH_BODY, CH_EDGE, CH_NOTE = 11.4, 7.5, 7.0, 7.0
BADGE_W = 56       # the rule or swatch in a legend row.
LEGEND_W = 380     # the legend column, before the notes begin beside it.
BADGE_R = 14

RUN_CLEAR = 20     # air between a routed line and a boundary rule.
# Sideways there is less room to give. A column gutter is PAD_X wide (28px)
# and a phase boundary's vertical side is drawn 12px inside the cell, so the
# rule sits IN the gutter the router uses: the widest gap a lane can hold,
# without touching the card on the other side, is 12px. That is the number the
# end-to-end loop gets, and it is the ceiling, not a preference.
V_RUN_CLEAR = 10
LABEL_CLEAR = 8    # air between a label pill and a rule, a card or another pill.
PILL_H = 30

class Node:
    def __init__(self, key, col, row, title, sub="", icon=None, step=None, kind="aws",
                 accent=None):
        self.key, self.col, self.row = key, col, row
        self.title, self.sub, self.icon, self.step, self.kind = title, sub, icon, step, kind
        # accent: the colour of the icon tile behind a card with no vendor
        # mark, so our own code still reads as a component rather than as a
        # caption floating in a box.
        self.accent = accent

    x = property(lambda s: s.col * CELL_W + PAD_X)
    # h and y come from layout(): a card is as tall as its own content, and
    # every card in a row shares the tallest of them, so the row still reads
    # as a row. A fixed 174px height left the one-line cards (Slack,
    # DynamoDB) two thirds empty, which is the dead space this removes.
    h = property(lambda s: getattr(s, "_h", NODE_H))
    y = property(lambda s: getattr(s, "_y", s.row * CELL_H + PAD_Y))
    cx = property(lambda s: s.x + NODE_W / 2)
    cy = property(lambda s: s.y + s.h / 2)
    # Every node is a CARD of a known size, so an edge attaches to the card's
    # own edge at the card's own centre line. The old icon-edge attachment
    # belonged to the AWS convention, where there was no card to attach to;
    # kept here it drew arrows that stopped 40px short of a visible border.
    icy = property(lambda s: s.y + s.h / 2)
    half = property(lambda s: NODE_W / 2)
    ilx = property(lambda s: s.x)
    irx = property(lambda s: s.x + NODE_W)

    def box(self):
        return (self.x, self.y, self.x + NODE_W, self.y + self.h)


class Group:
    """A labelled boundary around an inclusive cell range."""

    def __init__(self, label, c0, r0, c1, r1, colour=GROUP, dashed=True, inset=0, lift=0,
                 drop=0, icon=None, tint=None, qual="", ink=None, label_size=None):
        self.label, self.colour, self.dashed, self.icon, self.tint = label, colour, dashed, icon, tint
        # qual: the grey qualifier that follows the bold boundary name, as
        # "account | single region" does on the reference.
        # ink: the boundary label's own colour when it is not the stroke
        # colour. AWS Cloud is the one case: an orange rule, Squid Ink text.
        self.qual, self.ink = qual, ink or colour
        # A nested boundary sets its name smaller than the one containing it,
        # which is both how the reference reads and what keeps a phase label
        # inside a one-column box.
        self.label_size = label_size or F_GROUP
        self.c0, self.r0, self.c1, self.r1 = c0, r0, c1, r1
        # SYMMETRY: the gap under the content equals the gap over it. `lift`
        # is the one that has to be big enough for this boundary's name, and a
        # `drop` set by hand to whatever cleared the edge underneath made every
        # box sit low in its own frame. Left and right were already equal, both
        # being `inset`.
        self.inset, self.lift, self.drop = inset, lift, lift
        # The spec's own lift and drop. fit_group_drops() may grow `drop`, and
        # the edge router must not see that: the router's own dodge is what
        # produced the run the drop is being fitted to, so a router reading the
        # fitted value would chase it.
        self._lift0, self._drop0 = lift, lift

    # cols() was tried and taken out on 2026-09-21: a band hugging its
    # content made "2 · What runs" and "3 · What notices when it does not"
    # start in the middle of the operations sheet, staggered against each
    # other, which reads worse than the empty half it removed. Bands keep
    # their declared width; rows still hug, because an empty ROW inside a
    # boundary is a band of nothing, not a margin.

    def rows(self):
        """The rows the boundary actually HOLDS, not the ones it declares.

        A boundary declared over rows 2-4 with cards only in 2 and 3 drew a
        whole empty row band inside itself: on the end-to-end sheet "1 · Ingest
        and embed" ran a third of the sheet deep with nothing in the bottom
        third, and the knowledge sheet did it twice. The declared range still
        decides membership; only the drawn box hugs. A boundary that holds no
        card keeps its declared range, having nothing to hug.
        """
        rs = [n.row for n in _NODES
              if self.c0 <= n.col <= self.c1 and self.r0 <= n.row <= self.r1]
        return (min(rs), max(rs)) if rs else (self.r0, self.r1)

    def box(self):
        # DROP extends the bottom edge clear of the row gutter the edge router
        # uses. Without it the boundary of the AWS Cloud landed on top of the
        # archive edge, so the two read as one line.
        i = self.inset
        # Vertically the box hangs off the CARD tops and bottoms it encloses,
        # which is the only thing that still means anything once rows are
        # stacked by content rather than on a fixed pitch.
        r0, r1 = self.rows()
        return (self.c0 * CELL_W + i, row_span(r0)[0] - self.lift,
                (self.c1 + 1) * CELL_W - i, row_span(r1)[1] + self.drop)

    def box0(self):
        """The box the SPEC asks for, before any fitting. The router reads this
        one so that routing is the same on every pass."""
        i = self.inset
        r0, r1 = self.rows()
        return (self.c0 * CELL_W + i, row_span(r0)[0] - self._lift0,
                (self.c1 + 1) * CELL_W - i, row_span(r1)[1] + self._drop0)


class Edge:
    def __init__(self, a, b, label="", dashed=False, route="auto", pill=None):
        self.a, self.b, self.label, self.dashed, self.route = a, b, label, dashed, route
        # pill: the fill behind an edge label. It must match whatever the
        # label sits on, or the knockout shows as a white scar across a
        # tinted boundary. The reference sets it to #FFFBF5 for the one label
        # that crosses the AWS Cloud tint.
        self.pill = pill or "#FFFFFF"


def esc(t):
    return html.escape(t, quote=False)


def symbol(name):
    """One icon file becomes one <symbol>, with its internal ids prefixed so
    two icons cannot collide on an id like "Rectangle"."""
    with open(os.path.join(ICONS, name + ".svg")) as fh:
        raw = fh.read()
    inner = re.search(r"<svg[^>]*>(.*)</svg>", raw, re.S).group(1)
    inner = re.sub(r"<title>.*?</title>", "", inner, flags=re.S)
    for i in sorted(set(re.findall(r'\bid="([^"]+)"', inner)), key=len, reverse=True):
        safe = f"{name}__{i}"
        inner = inner.replace(f'id="{i}"', f'id="{safe}"')
        inner = inner.replace(f"url(#{i})", f"url(#{safe})")
        for attr in ('xlink:href', 'href'):
            inner = inner.replace(f'{attr}="#{i}"', f'{attr}="#{safe}"')
    # Strip trailing whitespace per line. The official icon files carry it, and
    # inlining them verbatim made `git diff --check` fail on every generated
    # SVG, which is a lint error nobody caused and nobody could fix by editing
    # the output. The icon artwork itself is untouched: only line-end padding
    # goes, so the trademark rule about not altering the icons still holds.
    inner = "\n".join(line.rstrip() for line in inner.split("\n"))
    vb = re.search(r'viewBox="([^"]+)"', raw)
    return f'<symbol id="ic-{name}" viewBox="{vb.group(1) if vb else "0 0 64 64"}">{inner}</symbol>'


def wrap(text, width, ch):
    """Greedy wrap on a measured character width, so a long line is broken
    rather than silently running past the node edge."""
    out, line = [], ""
    for word in text.split():
        trial = (line + " " + word).strip()
        if len(trial) * ch > width and line:
            out.append(line)
            line = word
        else:
            line = trial
    if line:
        out.append(line)
    return out


_LANES = {}        # id(edge) -> how far off the shared gutter lane this edge
                   # runs, so several edges into one card do not draw one line.
_PORTS = {}        # (id(edge), "a"|"b") -> how far along the card edge that end
                   # sits, so two edges meeting one card's side do not share a
                   # stub. See assign_ports().


def assign_ports(edges):
    """Fan out the ends of edges that meet one side of one card.

    Two edges reaching the same side landed on the same point and drew one
    line over the other for the length of the stub. Where one is dashed and
    the other solid that reads as a dashed line laid on a solid one: the
    end-to-end loop into AgentCore, and two of the retry edges on the
    operations sheet. The spacing is along the card edge, so nothing moves off
    its own row or column.
    """
    _PORTS.clear()
    sides = {}
    for e in edges:
        pts = route(e.a, e.b, e.route)
        for end, node, seg in (("a", e.a, (pts[0], pts[1])),
                               ("b", e.b, (pts[-1], pts[-2]))):
            (px, py), (qx, qy) = seg
            if py == qy:
                side = ("r" if abs(px - node.irx) < 1
                        else "l" if abs(px - node.ilx) < 1 else None)
            elif px == qx:
                # The TOP and BOTTOM edges too. An arrow does not have to
                # leave a card at its middle, and two that do share a stub:
                # "read keys" and "claim" left CodeBuild as one line for 50px
                # on the report-run sheet, and so did four other pairs.
                side = ("b" if abs(py - (node.y + node.h)) < 1
                        else "t" if abs(py - node.y) < 1 else None)
            else:
                continue
            if side:
                sides.setdefault((node.key, side), []).append((e, end))
    for members in sides.values():
        if len(members) < 2:
            continue
        step = 18
        first = -step * (len(members) - 1) / 2
        for i, (e, end) in enumerate(members):
            _PORTS[(id(e), end)] = first + i * step
    # ONE LANE EACH IN A SHARED GUTTER. Three sources dropping into one card
    # put their horizontal legs at the same y and drew 302px of one line where
    # there are three: Linear, TrackingTime and GitHub into the report job, on
    # two sheets. Fanning the card's edge was not enough, because the legs
    # above it still shared the lane. Order by the x they come from, so the
    # lanes do not cross each other either.
    _LANES.clear()
    lanes = {}
    for e in edges:
        pts = route(e.a, e.b, e.route, e)
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            if ay == by and abs(bx - ax) > 40 and e.a.row != e.b.row:
                lanes.setdefault((e.b.key, round(ay / 10)), []).append((min(ax, bx), e))
                break
    for members in lanes.values():
        if len(members) < 2:
            continue
        members.sort(key=lambda m: -m[0])
        step = 14
        first = -step * (len(members) - 1) / 2
        for i, (_, e) in enumerate(members):
            _LANES[id(e)] = first + i * step

    # STRAIGHT BEATS CENTRED. A fan at one end and the card's centre at the
    # other bends a line that had no reason to bend: "assessment" stepped 9px
    # sideways between Bedrock and the guards because the guards' top edge was
    # shared and Bedrock's bottom was not. Carry the offset to the far end
    # when nothing else is on that side of that card, judged by side and not
    # by the card as a whole: an edge on the card's LEFT has no bearing on
    # what its BOTTOM can do.
    occupied = {key: {id(x) for x, _ in members} for key, members in sides.items()}
    for e in edges:
        if e.a.row != e.b.row and e.a.col != e.b.col:
            continue
        same_row = e.a.row == e.b.row
        for end, other, node in (("a", "b", e.b), ("b", "a", e.a)):
            off = _PORTS.get((id(e), end))
            if off is None or (id(e), other) in _PORTS:
                continue
            side = (("l" if e.a.col < e.b.col else "r") if same_row
                    else ("t" if e.a.row < e.b.row else "b")) if other == "b" else \
                   (("r" if e.a.col < e.b.col else "l") if same_row
                    else ("b" if e.a.row < e.b.row else "t"))
            peers = occupied.get((node.key, side), set()) - {id(e)}
            if peers:
                continue
            limit = (node.h / 2 - 24) if same_row else (NODE_W / 2 - 26)
            if abs(off) > limit:
                continue
            _PORTS[(id(e), other)] = off


def _port(node, e, end):
    """The y where an edge meets a card's left or right side."""
    return node.icy + (_PORTS.get((id(e), end), 0) if e is not None else 0)


def _portx(node, e, end):
    """The x where an edge meets a card's top or bottom edge."""
    off = _PORTS.get((id(e), end), 0) if e is not None else 0
    # Never past the card's own corner, with the radius left alone.
    return node.cx + max(-NODE_W / 2 + 26, min(NODE_W / 2 - 26, off))


def route(a, b, mode, e=None):
    """An edge only ever travels along a cell boundary, never through a cell."""
    return _dedupe(_route(a, b, mode, e))


def _dedupe(pts):
    """Drop a repeated point. An L whose two legs start at the same x emits
    the corner twice, and a zero-length final segment leaves the arrowhead's
    orientation undefined, which is how a head ends up pointing sideways."""
    out = [pts[0]]
    for p in pts[1:]:
        if p != out[-1]:
            out.append(p)
    return out


def _route(a, b, mode, e=None):
    if mode == "auto":
        if a.row == b.row:
            mode = "h"
        elif a.col == b.col:
            mode = "v"
        elif abs(a.row - b.row) > 1:
            mode = "hvh"
        else:
            mode = "hv"
    if mode == "h" and abs(a.col - b.col) > 1:
        # Same row, not adjacent: a straight line would cross whatever sits
        # between them, so detour through the gutter below the row.
        gut = gutter_below(a.row, min(a.cx, b.cx), max(a.cx, b.cx))
        return [(a.cx, a.y + a.h), (a.cx, gut), (b.cx, gut), (b.cx, b.y + b.h)]
    if mode == "h":
        ya, yb = _port(a, e, "a"), _port(b, e, "b")
        px, qx = (a.irx, b.ilx) if a.col < b.col else (a.ilx, b.irx)
        if ya == yb:
            return [(px, ya), (qx, yb)]
        # Fanned ends on one side of a card give the two ends different
        # heights, and a straight line between them is a DIAGONAL. Every other
        # line on the sheet is orthogonal, so it reads as a mistake. Step
        # through the middle of the gap instead.
        mx = (px + qx) / 2
        return [(px, ya), (mx, ya), (mx, yb), (qx, yb)]
    if mode == "v" and abs(a.row - b.row) > 1:
        # Same column, not adjacent: straight down would cross whatever sits
        # between. The mirror of the non-adjacent case for rows, which existed;
        # this one did not, and transposing a sheet found it immediately
        # (cb->lock ran through ssm). Detour through the column gutter beside.
        gx = a.col * CELL_W + CELL_W - PAD_X / 2
        ya, yb = _port(a, e, "a"), _port(b, e, "b")
        return [(a.irx, ya), (gx, ya), (gx, yb), (b.irx, yb)]
    if mode == "v":
        xa, xb = _portx(a, e, "a"), _portx(b, e, "b")
        if xa == xb:
            return ([(xa, a.y + a.h), (xa, b.y)] if a.row < b.row
                    else [(xa, a.y), (xa, b.y + b.h)])
        mid = ((a.y + a.h) + b.y) / 2 if a.row < b.row else (a.y + (b.y + b.h)) / 2
        return ([(xa, a.y + a.h), (xa, mid), (xb, mid), (xb, b.y)] if a.row < b.row
                else [(xa, a.y), (xa, mid), (xb, mid), (xb, b.y + b.h)])
    if mode == "hvh":
        # Out sideways, down a COLUMN gutter, back in. A column gutter has
        # nothing in it by construction, which a row gutter cannot promise
        # across a jump of more than one row.
        ya, yb = _port(a, e, "a"), _port(b, e, "b")
        lo_y, hi_y = min(ya, yb), max(ya, yb)
        if b.col > a.col:
            gx = _v_lane(b.col * CELL_W - PAD_X / 2, a.col, b.col, lo_y, hi_y, a, b)
            return [(a.irx, ya), (gx, ya), (gx, yb), (b.ilx, yb)]
        gx = _v_lane(a.col * CELL_W - PAD_X / 2, b.col, a.col, lo_y, hi_y, a, b)
        return [(a.ilx, ya), (gx, ya), (gx, yb), (b.irx, yb)]
    # hv: an L through the gutter below the upper node's row.
    xa, xb = _portx(a, e, "a"), _portx(b, e, "b")
    # ONE BEND, NOT TWO. Out of a's bottom, along a gutter and into b's top is
    # a Z: two bends for a step of one row and one column. Leaving a's SIDE at
    # its own height and dropping into b's top is one bend and the same two
    # cards, because an arrow may touch a card anywhere on its edge rather
    # than only at the middle. Taken only when the leg crosses no card and no
    # boundary rule, which is what the gutter route was protecting against.
    ya, yb = _port(a, e, "a"), _port(b, e, "b")
    # Only when b is in another column: with b in the same one the side leg
    # runs back under a's own card, which is how the first version of this
    # drew four lines under the cards they came from.
    side_x = a.irx if b.col > a.col else a.ilx
    same_col = a.col == b.col
    leg = ((side_x, ya), (xb, ya))
    drop = ((xb, ya), (xb, b.y if a.row < b.row else b.y + b.h))
    if e is not None and not same_col and not any(
            _seg_hits_node(p, q, n, {a.key, b.key})
            for p, q in (leg, drop) for n in _NODES):
        rules_hit = any(
            kind == "h" and abs(c - ya) < RUN_CLEAR
            and min(max(side_x, xb), r1) > max(min(side_x, xb), r0)
            for kind, c, r0, r1 in _RULES)
        if not rules_hit and abs(xb - side_x) > 24:
            return [(side_x, ya), (xb, ya), drop[1]]
    lo_x, hi_x = min(xa, xb), max(xa, xb)
    lane = _LANES.get(id(e), 0.0) if e is not None else 0.0
    if a.row < b.row:
        gut = gutter_below(a.row, lo_x, hi_x, lane)
        start, end = (xa, a.y + a.h), (xb, b.y)
    else:
        if b.kind == "external":
            # A line going back OUT to something outside the account travels
            # just under that card, above every boundary, rather than in the
            # middle of the band. The middle is where three nested top rules
            # sit 28px apart, and no lane there clears all three: the two
            # arrows back to Slack on the ask sheet had nowhere legal to run.
            gut = _lift_off_rules(row_span(b.row)[1] + 26 + lane,
                                  row_span(b.row)[1] + 14,
                                  row_span(b.row)[1] + 58, lo_x, hi_x, +1)
        else:
            gut = gutter_above(a.row, lo_x, hi_x, lane)
        start, end = (xa, a.y), (xb, b.y + b.h)
    return [start, (xa, gut), (xb, gut), end]


def _seg_hits_node(p, q, n, skip):
    """True if segment p-q passes through node n's box."""
    if n.key in skip:
        return False
    x0, y0, x1, y1 = n.box()
    (ax, ay), (bx, by) = p, q
    if ay == by:                                  # horizontal
        return y0 < ay < y1 and min(ax, bx) < x1 and max(ax, bx) > x0
    if ax == bx:                                  # vertical
        return x0 < ax < x1 and min(ay, by) < y1 and max(ay, by) > y0
    return False


def fit_title(title):
    """Wrap a card name to at most two lines, stepping the type down until it
    fits the card. Returns (lines, size). Five names on the report-run sheet
    ran past their own border before this existed."""
    avail = NODE_W - 2 * PAD_IN
    size = F_TITLE
    lines = wrap(title, avail, CH_TITLE)
    while len(lines) > 2 or max(len(l) for l in lines) * (size * 0.60) > avail:
        size -= 0.5
        if size < 13.0:
            break
        lines = wrap(title, avail / (size * 0.60 / CH_TITLE), CH_TITLE)
    return lines, size


def card_content_height(n):
    """How tall this card's own content is: mark, name, description."""
    tlines, tsize = fit_title(n.title)
    dlines = wrap(n.sub, NODE_W - 2 * PAD_IN, CH_BODY)[:3]
    h = ICON + 18 + len(tlines) * (tsize + 3)
    if dlines:
        h += 8 + len(dlines) * 19
    return h


_ROWS = {}


def row_span(row):
    return _ROWS.get(row, (row * CELL_H + PAD_Y, row * CELL_H + CELL_H - PAD_Y))


_RRULES = []       # the boundary rules the ROUTER sees, frozen at spec values.


def set_route_rules(groups):
    _RRULES.clear()
    for g in groups:
        # box(), not box0(), since settle() runs this to a fixed point: the
        # router chasing the fitted value was the reason for box0(), and the
        # loop is what makes chasing safe. A symmetric boundary's lift grows
        # with its drop, so the spec value is no longer where the line is.
        x0, y0, x1, y1 = g.box()
        _RRULES.append(("h", y0, x0, x1))
        _RRULES.append(("h", y1, x0, x1))
        # THE NAME BAND IS AN OBSTACLE TOO. A boundary's name is painted after
        # the edges and knocks out whatever is under it, and group_label_x can
        # only slide sideways: against a run that spans the sheet there is no
        # sideways left, and the ask sheet has two of those coming back up to
        # Slack. Told about the band, the router lifts the run clear instead.
        kw = (len(g.label) * (g.label_size * 0.60)
              + (20 + len(g.qual) * (F_GROUP_SUB * 0.60) if g.qual else 0) + 14)
        _RRULES.append(("h", y0 + 26, x0, x0 + kw + 40))
        # The VERTICAL sides too. Only the horizontal ones were here, so a
        # column gutter was never compared against a boundary's left or right
        # rule: the end-to-end loop ran down x=1426 with phase 2's right rule
        # at 1428, a dashed line 2px from a dashed rule.
        _RRULES.append(("v", x0, y0, y1))
        _RRULES.append(("v", x1, y0, y1))


def _lift_off_rules(y, lo, hi, x0, x1, away):
    """Nudge a gutter run off a boundary rule it would be drawn along.

    The run never CROSSES a rule: whichever side of a boundary it starts on it
    stays on, so nudging it cannot smuggle an edge into or out of a box. It
    tries `away` first, which is the direction that opens the gutter rather
    than the one that pushes the run at the cards. A run dropping out of the
    external services towards the account used to land 9px above the AWS
    Cloud's top rule; it now clears it by 21.

    When no position in the band clears every rule the run stays put and
    fit_group_drops moves the BOUNDARY instead, which is the right answer for
    a run lying on the bottom rule of the box it belongs inside.
    """
    if x0 is None or x1 is None or x1 - x0 <= 0:
        return y
    near = [c for kind, c, a, b in _RRULES
            if kind == "h" and min(x1, b) > max(x0, a)]
    if not any(abs(c - y) < RUN_CLEAR for c in near):
        return y
    step = 6
    while step <= 60:
        for cand in (y + away * step, y - away * step):
            if not lo <= cand <= hi:
                continue
            if all(abs(c - cand) >= RUN_CLEAR and ((cand < c) == (y < c))
                   for c in near):
                return cand
        step += 6
    return y


def _v_clear(x, y0, y1):
    """Distance from a vertical lane to the nearest vertical boundary rule it
    runs beside. A big number when there is none."""
    ds = [abs(x - c) for kind, c, a, b in _RRULES
          if kind == "v" and min(y1, b) > max(y0, a)]
    return min(ds) if ds else 1e9


def _legs_clear(gx, a, b, ay=None, by=None):
    """True when neither horizontal leg of an hvh route at lane gx crosses a
    card. Every column gutter is card-free, but the legs reaching it are not:
    moving the end-to-end loop's lane two columns left ran its own leg straight
    through the Retrieval card."""
    skip = {a.key, b.key}
    ay = a.icy if ay is None else ay
    by = b.icy if by is None else by
    legs = (((a.irx if gx > a.cx else a.ilx, ay), (gx, ay)),
            ((gx, by), (b.ilx if gx < b.cx else b.irx, by)))
    return not any(_seg_hits_node(p, q, n, skip) for p, q in legs for n in _NODES)


def _v_lane(base, lo_col, hi_col, y0, y1, a=None, b=None):
    """A column gutter clear of every vertical boundary rule.

    Every column gutter is card-free by construction, so any of them between
    the two nodes is a legal lane; only the boundary rules rule them out. The
    preferred lane wins when it clears, then the nearest alternative gutter,
    then a nudge inside the preferred lane's own 28px band, which is better
    than nothing where no gutter clears.
    """
    if _v_clear(base, y0, y1) >= RUN_CLEAR:
        return base
    alts = sorted((c * CELL_W - PAD_X / 2 for c in range(lo_col + 1, hi_col + 1)),
                  key=lambda x: abs(x - base))
    for cand in alts:
        if _v_clear(cand, y0, y1) < RUN_CLEAR:
            continue
        if a is not None and not _legs_clear(cand, a, b, y0 if a.icy <= b.icy else y1, y1 if a.icy <= b.icy else y0):
            continue
        return cand
    best, score = base, _v_clear(base, y0, y1)
    for off in (-10, -6, 6, 10):
        cand = base + off
        d = _v_clear(cand, y0, y1)
        if d > score:
            best, score = cand, d
    return best


def gutter_below(row, x0=None, x1=None, lane=0.0):
    """The middle of the empty band under a row. Cards are centred in their
    cell and no longer all the same height, so (row+1)*CELL_H - PAD_Y/2 landed
    exactly ON the bottom edge of a 150px card and the router drew along it."""
    _, bot = row_span(row)
    top_next, _ = row_span(row + 1)
    y = (bot + top_next) / 2 if (row + 1) in _ROWS else bot + PAD_Y / 2
    lo, hi = bot + 12, (top_next - 12) if (row + 1) in _ROWS else bot + PAD_Y - 6
    # The lane goes in BEFORE the lift, so a lane that lands on a boundary
    # rule is dodged like any other run rather than drawn on it.
    return _lift_off_rules(min(max(y + lane, lo), hi), lo, hi, x0, x1, -1)


def gutter_above(row, x0=None, x1=None, lane=0.0):
    top, _ = row_span(row)
    _, bot_prev = row_span(row - 1)
    y = (bot_prev + top) / 2 if (row - 1) in _ROWS else top - PAD_Y / 2
    lo, hi = ((bot_prev + 12) if (row - 1) in _ROWS else top - PAD_Y + 6), top - 12
    return _lift_off_rules(min(max(y + lane, lo), hi), lo, hi, x0, x1, +1)


_NODES = []        # the laid-out cards, so the router can reject a lane whose
                   # horizontal legs would cross one.


def layout(nodes):
    """Set each card's height and top edge.

    Every card in a row gets the tallest content height in that row, so a row
    still reads as a row. Rows are then stacked CUMULATIVELY rather than on a
    fixed CELL_H pitch: a row is as tall as it needs to be, and a row holding
    no cards collapses to EMPTY_ROW instead of a full cell. That gap between
    the external services and the AWS Cloud was a whole empty cell wide."""
    _ROWS.clear()
    _NODES[:] = list(nodes)
    top_row = max(n.row for n in nodes)
    y = 0.0
    for row in range(top_row + 1):
        peers = [n for n in nodes if n.row == row]
        if not peers:
            y += EMPTY_ROW
            continue
        h = max(card_content_height(n) for n in peers) + 2 * PAD_IN
        top = y + PAD_Y
        for n in peers:
            n._h = h
            n._y = top
        _ROWS[row] = (top, top + h)
        y = top + h + PAD_Y


def sheet_height():
    """The drawn height of the laid-out rows."""
    return max(b for _, b in _ROWS.values()) + PAD_Y if _ROWS else 0


def settle(nodes, groups, edges):
    """Rules, ports, boundary padding and row positions, to a fixed point.

    Each one feeds the next: a symmetric boundary needs room, making room
    moves the rows, moved rows move the runs the padding was fitted to. Three
    passes is enough for every sheet here; the loop stops as soon as nothing
    moved, and stopping early would only mean a boundary sat on a card, which
    check() would catch anyway.
    """
    layout(nodes)
    before = None
    for _ in range(5):
        set_route_rules(groups)
        assign_ports(edges)
        fit_group_drops(edges, groups)
        fit_rows_around_groups(nodes, groups)
        now = (tuple(sorted(_ROWS.items())), tuple((g.lift, g.drop) for g in groups))
        if now == before:
            break
        before = now
    set_rules(groups)


def check(name, nodes, edges, groups=()):
    """Geometry assertions. A layout mistake fails the build, because the one
    thing a reader notices instantly is a box sitting on another box."""
    settle(nodes, groups, edges)
    seen = {}
    for n in nodes:
        cell = (n.col, n.row)
        assert cell not in seen, f"{name}: {n.key} and {seen[cell]} share cell {cell}"
        seen[cell] = n.key
    for e in edges:
        pts = route(e.a, e.b, e.route, e)
        for p, q in zip(pts, pts[1:]):
            for n in nodes:
                assert not _seg_hits_node(p, q, n, {e.a.key, e.b.key}), (
                    f"{name}: edge {e.a.key}->{e.b.key} passes through {n.key}")
    # A node must not be wider than its cell once wrapped.
    for n in nodes:
        w = NODE_W - 2 * PAD_IN
        for line in wrap(n.sub, w, CH_BODY):
            assert len(line) * CH_BODY <= w + 0.5, f"{name}: sub too wide on {n.key}: {line}"
    # A BOUNDARY MUST ENCLOSE THE CARDS INSIDE IT, with clearance on all four
    # sides. Found 2026-09-20 by looking at the rendered sheet: the region
    # boundary used inset=22 against a card padding of 19, so the right-hand
    # cards of the end-to-end sheet stuck 3px out through their own region
    # line. No measurement in this file would have caught it, because none of
    # them compared the two shapes.
    for g in groups:
        gx0, gy0, gx1, gy1 = g.box()
        # The label, plus its mark and its qualifier, must fit the boundary.
        # "3 . Publish, archive or hold" ran past a one-column phase box.
        lw = 22 + (38 if g.icon else 0) + len(g.label) * (g.label_size * 0.60)
        if g.qual:
            lw += 20 + len(g.qual) * (F_GROUP_SUB * 0.60)
        assert lw + 16 <= gx1 - gx0, (
            f"{name}: boundary label '{g.label}' needs {lw:.0f}px "
            f"but its box is {gx1-gx0:.0f}px wide")
        for n in nodes:
            if not (g.c0 <= n.col <= g.c1 and g.r0 <= n.row <= g.r1):
                nx0, ny0, nx1, ny1 = n.box()
                overlaps = (nx0 < gx1 and gx0 < nx1) and (ny0 < gy1 and gy0 < ny1)
                assert not overlaps, (
                    f"{name}: boundary '{g.label}' runs through card {n.key}, "
                    f"which is outside it")
                continue
            nx0, ny0, nx1, ny1 = n.box()
            assert gx0 <= nx0 - 6 and nx1 + 6 <= gx1, (
                f"{name}: card {n.key} ({nx0:.0f}-{nx1:.0f}) is not inside "
                f"boundary '{g.label}' ({gx0:.0f}-{gx1:.0f}) horizontally")
            assert gy0 <= ny0 - 6 and ny1 + 6 <= gy1, (
                f"{name}: card {n.key} ({ny0:.0f}-{ny1:.0f}) is not inside "
                f"boundary '{g.label}' ({gy0:.0f}-{gy1:.0f}) vertically")
    # NOTHING DRAWN MAY LIE ON A BOUNDARY RULE. Found 2026-09-21 by rasterising
    # all four sheets at 2000px and looking: "embed" sat on the vertical rule
    # between phase 1 and phase 2, "upload" sat on that rule AND on the commit
    # run at once, and the "ingest" and "notify" runs were drawn along the
    # region's bottom rule so the two read as one line. Every earlier check in
    # this file compares cards against cards or cards against boundaries; none
    # of them ever compared a LINE or a LABEL against a boundary.
    # Both axes. Only the horizontal one was checked, so the end-to-end loop
    # ran down a column gutter 2px from phase 2's right rule, a dashed line
    # beside a dashed rule.
    for e in edges:
        pts = route(e.a, e.b, e.route, e)
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            if ay == by:
                axis, rc, lo, hi, cc = "h", RUN_CLEAR, min(ax, bx), max(ax, bx), ay
            elif ax == bx:
                axis, rc, lo, hi, cc = "v", V_RUN_CLEAR, min(ay, by), max(ay, by), ax
            else:
                continue
            for kind, c, r0, r1 in _RULES:
                if kind != axis or min(hi, r1) <= max(lo, r0):
                    continue
                assert abs(c - cc) >= rc, (
                    f"{name}: a {axis} run of {e.a.key}->{e.b.key} at {cc:.0f} is "
                    f"{abs(c-cc):.0f}px from a boundary rule at {c:.0f}; "
                    f"they read as one line")
    # AND NOTHING MAY LIE ON ANOTHER EDGE'S LINE. Found 2026-09-21 the same
    # way: "post" sat exactly where the guards -> Slack drop crossed the
    # guards -> archive run on the end-to-end sheet, and "claim" and
    # "assessment" did the same on the report-run sheet. A crossing line is
    # neither a rule nor a pill, so the check above could not see it. A
    # segment lying ON the label's own line is excluded: two edges meeting
    # head to tail draw one line, and a pill in it reads correctly.
    segs = {}
    for e in edges:
        pts = route(e.a, e.b, e.route, e)
        segs[id(e)] = [("h", ay, min(ax, bx), max(ax, bx)) if ay == by
                       else ("v", ax, min(ay, by), max(ay, by))
                       for (ax, ay), (bx, by) in zip(pts, pts[1:])
                       if ay == by or ax == bx]
    # A BOUNDARY'S FOUR GAPS. Top must equal bottom and left must equal
    # right, or the content sits off centre in its own frame. `drop` used to
    # be whatever cleared the run underneath, so every box on every sheet sat
    # low: 126px of air above the cards and 24 below.
    for g in groups:
        gx0, gy0, gx1, gy1 = g.box()
        r0, r1 = g.rows()
        top, bottom = row_span(r0)[0] - gy0, gy1 - row_span(r1)[1]
        assert abs(top - bottom) < 1, (
            f"{name}: boundary '{g.label}' has {top:.0f}px above its content "
            f"and {bottom:.0f}px below; they must match")
        assert abs((g.c0 * CELL_W + g.inset) - gx0) < 1 and \
               abs(((g.c1 + 1) * CELL_W - g.inset) - gx1) < 1, (
            f"{name}: boundary '{g.label}' is not inset equally left and right")
    placed = []
    for e, mx, my, w in place_labels(nodes, edges):
        box = pill_box(mx, my, w)
        pts = route(e.a, e.b, e.route, e)
        (ax, ay), (bx, by) = max(zip(pts, pts[1:]),
                                 key=lambda s: abs(s[0][0] - s[1][0]) + abs(s[0][1] - s[1][1]))
        horiz = ay == by
        line = ay if horiz else ax
        others = [sg for k, v in segs.items() if k != id(e) for sg in v
                  if not (sg[0] == ("h" if horiz else "v") and abs(sg[1] - line) < 1)]
        assert pill_clear(box, nodes, placed, others), (
            f"{name}: edge label '{e.label}' at ({mx:.0f},{my:.0f}) overlaps a "
            f"boundary rule, a card, another label or another edge's line")
        placed.append(box)
    # A DASHED LINE MAY NOT BE DRAWN ALONG A SOLID ONE. Two edges meeting one
    # side of one card shared the stub, so the end-to-end loop's dashed line
    # lay on the solid retrieve -> agent arrow for 52px, and two operations
    # edges did the same. assign_ports() fans them apart; this keeps them
    # apart. Same-style overlaps are left alone: three dashed sources
    # converging into one trunk is how the sheet is meant to read.
    runs = []
    for e in edges:
        pts = route(e.a, e.b, e.route, e)
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            if ay == by:
                runs.append(("h", ay, min(ax, bx), max(ax, bx), e))
            elif ax == bx:
                runs.append(("v", ax, min(ay, by), max(ay, by), e))
    for i, p in enumerate(runs):
        for q in runs[i + 1:]:
            if p[4] is q[4] or p[0] != q[0] or p[4].dashed == q[4].dashed:
                continue
            if abs(p[1] - q[1]) < 6 and min(p[3], q[3]) - max(p[2], q[2]) > 4:
                raise AssertionError(
                    f"{name}: dashed {p[4].a.key}->{p[4].b.key} and solid "
                    f"{q[4].a.key}->{q[4].b.key} are drawn along each other")
    # NO LINE IS DRAWN ALONG ANY OTHER LINE, whatever their style. Three
    # sources into one card shared one trunk for 302px on two sheets, which
    # reads as one arrow and is three. Ports fan the card edge, lanes fan the
    # gutter above it, and fit_rows_around_groups keeps 64px over a boundary
    # so the lanes have somewhere to go.
    for i, p in enumerate(runs):
        for q in runs[i + 1:]:
            if p[4] is q[4] or p[0] != q[0]:
                continue
            if abs(p[1] - q[1]) < 6 and min(p[3], q[3]) - max(p[2], q[2]) > 4:
                raise AssertionError(
                    f"{name}: {p[4].a.key}->{p[4].b.key} and "
                    f"{q[4].a.key}->{q[4].b.key} run along each other for "
                    f"{min(p[3], q[3]) - max(p[2], q[2]):.0f}px")
    return True


# ---- keeping lines and labels off the group rules. ------------------------
# Every boundary is a dashed rectangle, and its four sides are RULES. Two
# things kept landing on them, and a rasterised sheet showed both:
#   * an edge label is placed at the midpoint of its longest segment, and the
#     midpoint of a column gutter is exactly where the vertical rule between
#     two phase boxes runs. "embed" and "query" were drawn sitting on it.
#   * the gutter under the LAST row and the bottom edge of a boundary ending
#     on that row both land a few px below the same cards, so the "ingest" and
#     "notify" runs were drawn along a dashed rule and read as one line.
# Neither is visible in any measurement this file made before, because none of
# them compared an edge against a boundary.
_RULES = []        # ("h", y, x0, x1) or ("v", x, y0, y1), one per boundary side.


def set_rules(groups):
    _RULES.clear()
    for g in groups:
        x0, y0, x1, y1 = g.box()
        _RULES.append(("h", y0, x0, x1))
        _RULES.append(("h", y1, x0, x1))
        _RULES.append(("v", x0, y0, y1))
        _RULES.append(("v", x1, y0, y1))


def _h_runs(edges):
    """Every horizontal segment the router will draw."""
    out = []
    for e in edges:
        pts = route(e.a, e.b, e.route, e)
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            if ay == by:
                out.append((ay, min(ax, bx), max(ax, bx)))
    return out


def fit_rows_around_groups(nodes, groups):
    """Push a row down when a symmetric boundary would otherwise sit on it.

    A boundary's bottom gap now equals its top gap, and the top gap is set by
    the boundary's own name. On the report-run sheet that put the AWS Cloud's
    bottom edge 26px INTO the Slack card, which is outside it. Rows are stacked
    by content, so the room is made here rather than by cutting the gap and
    losing the symmetry.
    """
    if not _ROWS:
        return
    for _ in range(4):                       # a shift can expose the next one
        worst = 0.0
        row_at = None
        for g in groups:
            r0, r1 = g.rows()
            bottom = row_span(r1)[1] + g.drop
            for n in nodes:
                if g.c0 <= n.col <= g.c1 and g.r0 <= n.row <= g.r1:
                    continue
                if n.row <= r1 or not (n.x < (g.c1 + 1) * CELL_W and g.c0 * CELL_W < n.x + NODE_W):
                    continue
                need = bottom + 12 - n.y
                if need > worst:
                    worst, row_at = need, n.row
        # And the same above: `lift` grows with `drop` to stay symmetric, so a
        # boundary's top edge can reach the row of external cards over it.
        for g in groups:
            r0, r1 = g.rows()
            top = row_span(r0)[0] - g.lift
            for n in nodes:
                if g.c0 <= n.col <= g.c1 and g.r0 <= n.row <= g.r1:
                    continue
                if n.row >= r0 or not (n.x < (g.c1 + 1) * CELL_W and g.c0 * CELL_W < n.x + NODE_W):
                    continue
                # 64, not 12: the gap over a boundary is where the arrows
                # coming into it run, and three of them need three lanes.
                # At 12 the legal band was 2px wide and all three lanes
                # clamped onto each other, which is the 302px of one line
                # where there are three that this was meant to fix.
                need = (n.y + n.h) + 64 - top
                if need > worst:
                    worst, row_at = need, r0
        if worst <= 0 or row_at is None:
            return
        for row in sorted(_ROWS):
            if row >= row_at:
                top, bot = _ROWS[row]
                _ROWS[row] = (top + worst, bot + worst)
        for n in nodes:
            if n.row >= row_at:
                n._y = _ROWS[n.row][0]


def fit_group_drops(edges, groups):
    """Move a boundary's bottom edge clear of the edge run underneath it.

    `drop` is the lever the Group docstring already names; this sets it from
    the geometry instead of by hand. Boundaries that end on the same row move
    together by one delta, so the nesting order the spec writes (phase inside
    region inside cloud) survives. A run that is already clear is left alone,
    which is what keeps the cloud boundary well above the Slack card on the
    sheets where the flow leaves the account.
    """
    runs = _h_runs(edges)
    buckets = {}
    for g in groups:
        buckets.setdefault(g.rows()[1], []).append(g)
    for r1, gs in buckets.items():
        base = row_span(r1)[1]
        delta = 0
        for g in gs:
            gx0, _, gx1, _ = g.box()
            bottom = base + g.drop
            for ry, rx0, rx1 in runs:
                if min(gx1, rx1) <= max(gx0, rx0):
                    continue
                if abs(ry - bottom) >= RUN_CLEAR:
                    continue
                delta = max(delta, (ry + PILL_H / 2 + LABEL_CLEAR + 4) - bottom)
        if delta <= 0:
            continue
        # NOT by growing the padding. `drop` equals `lift` so the box stays
        # symmetric, and growing both pushed the three nested top rules down
        # into the gutter the incoming arrows use: with rules 36px apart there
        # is then no lane that clears all three. Move the rows below instead,
        # which moves the gutter the run is in and leaves every box's padding
        # as specified.
        for row in sorted(_ROWS):
            if row > r1:
                top, bot = _ROWS[row]
                _ROWS[row] = (top + delta, bot + delta)
        for n in _NODES:
            if n.row > r1:
                n._y = _ROWS[n.row][0]


def pill_box(mx, my, w):
    return (mx - w / 2, my - PILL_H / 2, mx + w / 2, my + PILL_H / 2)


def pill_clear(box, nodes, taken, segs=(), heads=()):
    """True when a label pill touches no boundary rule, no card, no pill
    already placed, and no OTHER edge's line.

    `segs` was the missing one. Checking rules, cards and pills still let a
    label land on another edge: on the end-to-end sheet the "post" pill sat
    exactly where the guards -> Slack drop crossed the guards -> archive run,
    because neither segment is a rule and neither is a pill.
    """
    bx0, by0, bx1, by1 = box
    x0, y0 = bx0 - LABEL_CLEAR, by0 - LABEL_CLEAR
    x1, y1 = bx1 + LABEL_CLEAR, by1 + LABEL_CLEAR
    for kind, c, a, b in segs:
        if kind == "v" and x0 < c < x1 and y0 < b and a < y1:
            return False
        if kind == "h" and y0 < c < y1 and x0 < b and a < x1:
            return False
    for kind, c, a, b in _RULES:
        if kind == "v" and x0 < c < x1 and y0 < b and a < y1:
            return False
        if kind == "h" and y0 < c < y1 and x0 < b and a < x1:
            return False
    for n in nodes:
        nx0, ny0, nx1, ny1 = n.box()
        if bx0 < nx1 and nx0 < bx1 and by0 < ny1 and ny0 < by1:
            return False
    for tx0, ty0, tx1, ty1 in taken:
        if x0 < tx1 and tx0 < x1 and y0 < ty1 and ty0 < y1:
            return False
    # An arrowhead needs the pill off it, not 8px of air around it: on an 88px
    # gap the air alone dropped "upload" and "query" from the knowledge sheet.
    for hx0, hy0, hx1, hy1 in heads:
        if bx0 < hx1 and hx0 < bx1 and by0 < hy1 and hy0 < by1:
            return False
    return True


def place_labels(nodes, edges):
    """Where every edge label goes: (edge, x, y, pill width) per drawn label.

    The midpoint of the longest segment is the first guess, not the answer.
    Slide along that segment until the pill clears everything; a label with
    nowhere to go is not drawn, which is the rule this file already applied to
    labels too wide for their gutter. The README carries the detail, and a
    missing word costs less than a word lying on a dashed boundary.
    """
    out = []
    # An ARROWHEAD is 13px of ink at the end of an edge and a pill painted
    # over it hides where the arrow lands: "passages" clipped the head into
    # Retrieval by 4px. Reserve both ends of every edge, this one included.
    taken, heads = [], []
    for e in edges:
        pts = route(e.a, e.b, e.route, e)
        # The END only: marker-end is the one arrowhead an edge carries, and
        # reserving the tail as well ate the whole 88px gap, so every label on
        # the knowledge sheet was dropped.
        for tip, prev in ((pts[-1], pts[-2]),):
            dx, dy = tip[0] - prev[0], tip[1] - prev[1]
            n = max(abs(dx), abs(dy)) or 1
            hx, hy = tip[0] - dx / n * HEAD_LEN, tip[1] - dy / n * HEAD_LEN
            heads.append((min(hx, tip[0]), min(hy, tip[1]),
                          max(hx, tip[0]), max(hy, tip[1])))
    # Every edge's own segments, as (axis, constant, lo, hi), so a label can be
    # tested against the lines it is not attached to.
    segs = {}
    for e in edges:
        pts = route(e.a, e.b, e.route, e)
        own = []
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            if ay == by:
                own.append(("h", ay, min(ax, bx), max(ax, bx)))
            elif ax == bx:
                own.append(("v", ax, min(ay, by), max(ay, by)))
        segs[id(e)] = own
    for e in edges:
        if not e.label:
            continue
        others = [sg for k, v in segs.items() if k != id(e) for sg in v]
        pts = route(e.a, e.b, e.route, e)
        (ax, ay), (bx, by) = max(
            zip(pts, pts[1:]),
            key=lambda s: abs(s[0][0] - s[1][0]) + abs(s[0][1] - s[1][1]))
        horiz = ay == by
        # A segment lying ON the label's own line is not a clash: two edges
        # meeting head to tail draw one line, and knocking a pill out of it
        # reads the same as knocking it out of this edge's half. Dropping
        # "upload" from the knowledge sheet was this case, not an overlap.
        line = ay if horiz else ax
        near = [sg for sg in others
                if not (sg[0] == ("h" if horiz else "v") and abs(sg[1] - line) < 1)]
        span = abs(bx - ax) if horiz else abs(by - ay)
        # 14, not 22. A phase boundary's vertical rules leave a 72px corridor
        # between two adjacent phases, and an 11px-a-side pill put "upload"
        # and "query" over a rule, so both were dropped from the knowledge
        # sheet. 7px a side fits them with 8px of air.
        w = len(e.label) * CH_EDGE + 14
        if (w if horiz else PILL_H) + 10 > span:
            continue
        mx, my = (ax + bx) / 2, (ay + by) / 2
        # Slack of 2, not 5: on an 88px gap a centred pill has nowhere to go,
        # and it has to move about 7px off centre to clear the arrowhead.
        limit = span / 2 - ((w if horiz else PILL_H) / 2) - 2
        # Try the TAIL side first. The head is the only end with an arrowhead,
        # so the pill that has to move is always moving away from it.
        tip = pts[-1]
        far = (bx, by) if (abs(tip[0]-bx) + abs(tip[1]-by)) < (abs(tip[0]-ax) + abs(tip[1]-ay)) else (ax, ay)
        bias = -1.0 if (far[0] > mx if horiz else far[1] > my) else 1.0
        offsets = [0.0]
        step = 6
        while step <= limit:
            offsets += [bias * step, -bias * step]
            step += 6
        if limit > 0:
            offsets += [bias * limit]
        placed_here = False
        for off in offsets:
            cx, cy = (mx + off, my) if horiz else (mx, my + off)
            box = pill_box(cx, cy, w)
            if pill_clear(box, nodes, taken, near, heads):
                out.append((e, cx, cy, w))
                taken.append(box)
                placed_here = True
                break
        if placed_here:
            continue
        # BESIDE the line, when nothing fits ON it. A drop between two phase
        # bands has boundary rules across its middle and an arrowhead at its
        # end, which leaves no room on the line itself; "JOB=sync" and
        # "non-zero exit" were dropped for that and the gap beside them was
        # empty. A label beside its own line needs no knockout at all.
        side = (PILL_H if horiz else w) / 2 + 12
        for along in (0.0, -12.0, 12.0, -24.0, 24.0):
            if abs(along) > max(limit, 0) + 24:
                continue
            for s_off in (side, -side):
                cx, cy = ((mx + along, my + s_off) if horiz
                          else (mx + s_off, my + along))
                box = pill_box(cx, cy, w)
                if pill_clear(box, nodes, taken, near, heads):
                    out.append((e, cx, cy, w))
                    taken.append(box)
                    placed_here = True
                    break
            if placed_here:
                break
    return out


def transpose(nodes, groups, edges=()):
    """Flip a sheet between left-to-right and top-to-bottom.

    An AWS diagram is drawn either way and both are conventional; what is not
    conventional is a sheet that runs left-to-right for one band and then drops
    down, which is what this file did before the orientation was a choice
    rather than an accident of where nodes happened to land.

    The spec is written once, in the reading order of the flow, and transposing
    swaps the grid axes. The edge router works on cell coordinates, so it
    follows without changes.
    """
    for n in nodes:
        n.col, n.row = n.row, n.col
    for g in groups:
        g.c0, g.r0, g.c1, g.r1 = g.r0, g.c0, g.r1, g.c1
    # An explicit route hint names an AXIS ("hv" is out sideways then down), so
    # it is wrong the moment the axes swap. Hand them back to the router, which
    # re-derives from the new coordinates. The checker caught cb->lock running
    # through ssm when they were left alone.
    for e in edges:
        e.route = "auto"
    return nodes, groups


def _notes_lines(note, width):
    """Wrap each note to the FULL canvas width.

    The notes ran to a hard-coded x before, which left them in a narrow column
    with the right half of the sheet empty underneath the drawing, and clipped
    the long ones off the bottom. Both the wrap width and the footer height now
    come from the real canvas.
    """
    out = []
    for i, line in enumerate(note):
        if i:
            out.append("")
        out.extend(wrap(line, width, CH_NOTE))
    return out


def group_label_x(g, edges, nodes):
    """Where a boundary's name starts, so its knockout covers no line.

    The name is painted AFTER the edges, on purpose: the dashed source arrow
    used to run through "every resource below lives here". The cost was the
    other half of the same problem, which only an audit of the drawn file
    found: the knockout behind "1 · Ingest and embed" sat on the drop into
    CodeBuild and swallowed its arrowhead, so the arrow arrived at nothing.
    Slide the name right until it covers no edge. If nothing clears, it stays
    at the left and check() says so.
    """
    x0, y0, x1, _ = g.box()
    kw = (len(g.label) * (g.label_size * 0.60)
          + (20 + len(g.qual) * (F_GROUP_SUB * 0.60) if g.qual else 0) + 14)
    base = x0 + 22 + ((26 + 12) if g.icon else 0)
    top, bot = y0 + 38 - g.label_size - 4, y0 + 50
    runs = []
    for e in edges:
        pts = route(e.a, e.b, e.route, e)
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            # an arrowhead reaches 13px back along its own last segment
            runs.append((min(ax, bx) - 13, min(ay, by) - 13,
                         max(ax, bx) + 13, max(ay, by) + 13))
    limit = x1 - kw - 22
    x = base
    while x <= limit:
        box = (x - 7 - (base - x0 - 22 if g.icon else 0), top, x - 7 + kw, bot)
        if not any(box[0] < r[2] and r[0] < box[2] and box[1] < r[3] and r[1] < box[3]
                   for r in runs):
            return x
        x += 16
    return base


def render(path, title, subtitle, nodes, groups, edges, note=None, legend=True):
    settle(nodes, groups, edges)
    cols = max(n.col for n in nodes) + 1
    rows = max(n.row for n in nodes) + 1
    # Boundaries hang off the card rows now, so the head and foot come from
    # how far the outermost one reaches past the drawn area, not from an
    # arithmetic on the old fixed pitch.
    over = max([g.lift - row_span(g.r0)[0] for g in groups] or [0])
    head = 96 + max(0, over)
    body = sheet_height()
    under = max([row_span(g.r1)[1] + g.drop - body for g in groups] or [0])
    W = cols * CELL_W + 2 * MARGIN
    # The notes are wrapped to the column they are actually DRAWN in, beside
    # the legend, not to the full canvas width. Measuring at full width and
    # drawing at column width made the band one to two lines too short and
    # clipped the last note off the bottom of the page.
    note_x = MARGIN + (LEGEND_W if legend else 0)
    nlines = _notes_lines(note, W - note_x - MARGIN) if note else []
    # The legend lives in the bottom band, on the LEFT, where a left-to-right
    # diagram always leaves space. The notes, if any, sit to its right in the
    # same band rather than under it, so the band is one row of content and
    # not two. Cramming the description into the left gutter and leaving the
    # right half of the page empty was the specific complaint this fixes.
    legend_rows = 3 if legend else 0
    band = max(legend_rows * 38, 19 * len(nlines)) + (34 if (legend or nlines) else 0)
    foot = max(0, under) + band + 22
    H = body + head + foot
    used = sorted({n.icon for n in nodes if n.icon} | {g.icon for g in groups if g.icon})

    o = [f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
         f'width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="{FONT}">']
    o.append("<defs>" + "".join(symbol(i) for i in used) +
             f'<marker id="ah" viewBox="0 0 10 10" refX="9.4" refY="5" markerWidth="6.5" '
             f'markerHeight="6.5" orient="auto-start-reverse">'
             f'<path d="M0,0 L10,5 L0,10 z" fill="{FLOW}"/></marker>'
             f'<marker id="ahx" viewBox="0 0 10 10" refX="9.4" refY="5" markerWidth="6.5" '
             f'markerHeight="6.5" orient="auto-start-reverse">'
             f'<path d="M0,0 L10,5 L0,10 z" fill="{ACCENT}"/></marker></defs>')
    o.append(f'<rect width="{W}" height="{H}" fill="#FFFFFF"/>')

    # ---- title block: name, one grey line, a short accent rule under it. --
    o.append(f'<text x="{MARGIN}" y="44" font-size="{F_H1}" font-weight="700" '
             f'fill="{INK}">{esc(title)}</text>')
    o.append(f'<text x="{MARGIN}" y="68" font-size="{F_H2}" fill="{MUTED}">{esc(subtitle)}</text>')
    o.append(f'<rect x="{MARGIN}" y="78" width="88" height="4" fill="{ACCENT}"/>')

    o.append(f'<g transform="translate({MARGIN},{head})">')

    # ---- boundaries: rounded, dashed, tinted, named in the brand colour. ---
    # TWO PASSES, and it has to be two. Every rectangle first, every label
    # second. Drawn group by group, the region's rectangle is painted after
    # the AWS Cloud's label and runs straight through it, knockout and all.
    for g in groups:
        x0, y0, x1, y1 = g.box()
        dash = f' stroke-dasharray="{DASH_GROUP}"' if g.dashed else ""
        o.append(f'<rect x="{x0}" y="{y0}" width="{x1-x0}" height="{y1-y0}" '
                 f'rx="{RADIUS_GROUP}" ry="{RADIUS_GROUP}" fill="{g.tint or "none"}" '
                 f'stroke="{g.colour}" stroke-width="{SW_GROUP}"{dash}/>')
    # ---- edges, under the cards so an arrow never crosses a card face. -----
    # TWO PASSES again, for the same reason the boundaries need two: drawn
    # edge by edge, a later arrow is painted over an earlier arrow's label
    # pill. On the knowledge sheet the drop from CodeBuild ran straight
    # through the word "commit".
    for e in edges:
        pts = route(e.a, e.b, e.route, e)
        d = "M" + " L".join(f"{x},{y}" for x, y in pts)
        col = ACCENT if e.dashed else FLOW
        mk = "ahx" if e.dashed else "ah"
        dash = f' stroke-dasharray="{DASH_EDGE}"' if e.dashed else ""
        o.append(f'<path d="{d}" fill="none" stroke="{col}" stroke-width="{SW_EDGE}" '
                 f'stroke-linejoin="round" stroke-linecap="round"{dash} '
                 f'marker-end="url(#{mk})"/>')
    for e, mx, my, w in place_labels(nodes, edges):
        # A rounded pill filled to match what it sits on, never a bare
        # white rectangle over a tinted boundary.
        o.append(f'<rect x="{mx-w/2}" y="{my-PILL_H/2}" width="{w}" height="{PILL_H}" '
                 f'rx="5" ry="5" fill="{e.pill}" opacity="0.96"/>')
        o.append(f'<text x="{mx}" y="{my+5}" font-size="{F_EDGE}" fill="{MUTED}" '
                 f'text-anchor="middle">{esc(e.label)}</text>')

    # Boundary names go ON TOP of the edges: the dashed source arrow ran
    # straight through 'every resource below lives here'.
    for g in groups:
        x0, y0, x1, y1 = g.box()
        bs = 26
        tx = group_label_x(g, edges, nodes)
        ix0 = tx - (bs + 12) if g.icon else tx
        # A knockout behind the name and its mark, filled with this
        # boundary's own tint because that is what sits behind the text.
        # Plain white would show as a pale scar across a tinted band.
        kw = (len(g.label) * (g.label_size * 0.60)
              + (20 + len(g.qual) * (F_GROUP_SUB * 0.60) if g.qual else 0) + 14)
        if g.icon:
            o.append(f'<rect x="{ix0-4}" y="{y0+14}" width="{bs+8}" height="{bs+8}" '
                     f'fill="{g.tint or "#FFFFFF"}"/>')
            fill = f' fill="{BRAND[g.icon]}"' if g.icon in BRAND else ""
            o.append(f'<use xlink:href="#ic-{g.icon}" x="{ix0}" y="{y0+18}" '
                     f'width="{bs}" height="{bs}"{fill}/>')
        o.append(f'<rect x="{tx-7}" y="{y0+38-g.label_size-4}" width="{kw}" '
                 f'height="{g.label_size+12}" fill="{g.tint or "#FFFFFF"}"/>')
        o.append(f'<text x="{tx}" y="{y0+38}" font-size="{g.label_size}" font-weight="700" '
                 f'fill="{g.ink}">{esc(g.label)}</text>')
        if g.qual:
            qx = tx + len(g.label) * (g.label_size * 0.60) + 20
            o.append(f'<text x="{qx}" y="{y0+38}" font-size="{F_GROUP_SUB}" '
                     f'fill="{MUTED}">{esc(g.qual)}</text>')

    # ---- the cards. ONE shape per service, centred: icon, bold name, then --
    # ---- the description INSIDE the card rather than in a footer. ----------
    for n in nodes:
        x, y = n.x, n.y
        card_fill = CARD
        dash = ""
        if n.kind == "logic":
            # Our own code, as against a managed service: same card, faint
            # dashed border, so a reader can tell at a glance which boxes this
            # team maintains. The reference marks a retired component the same
            # way.
            dash = ' stroke-dasharray="7 5"'
            card_fill = "#FCFDFF"
        o.append(f'<rect x="{x}" y="{y}" width="{NODE_W}" height="{n.h}" '
                 f'rx="{RADIUS_CARD}" ry="{RADIUS_CARD}" fill="{card_fill}" '
                 f'stroke="{CARD_EDGE}" stroke-width="{SW_NODE}"{dash}/>')
        # The content block is centred in the card, not pinned to the top. A
        # one-line card used to sit against its top edge with a third of the
        # box empty underneath.
        top = y + (n.h - card_content_height(n)) / 2
        # CENTRED, not ragged left. The icon sits on the card's centre line
        # with the name and the description under it, so a row of cards reads
        # as a row of components rather than as a left-aligned list. The step
        # badge stays in the corner, being a marker and not content.
        cx = x + NODE_W / 2
        ix, iy = cx - ICON / 2, top
        if n.icon:
            fill = f' fill="{BRAND[n.icon]}"' if n.icon in BRAND else ""
            o.append(f'<use xlink:href="#ic-{n.icon}" x="{ix}" y="{iy}" '
                     f'width="{ICON}" height="{ICON}"{fill}/>')
        else:
            # No published mark. Draw a tinted tile with the component's
            # initials, so the card still has an anchor in the same place as
            # every other card and the row reads as a row.
            c = n.accent or MUTED
            init = "".join(w[0] for w in n.title.split()[:2]).upper()
            o.append(f'<rect x="{ix}" y="{iy}" width="{ICON}" height="{ICON}" rx="8" '
                     f'fill="{c}" opacity="0.12"/>')
            o.append(f'<text x="{ix+ICON/2}" y="{iy+ICON/2+7}" font-size="18" '
                     f'font-weight="700" fill="{c}" text-anchor="middle">{esc(init)}</text>')
        avail = NODE_W - 2 * PAD_IN
        tlines, tsize = fit_title(n.title)
        ty = top + ICON + 18 + tsize
        for i, line in enumerate(tlines):
            o.append(f'<text x="{cx}" y="{ty+i*(tsize+3)}" font-size="{tsize:.1f}" '
                     f'font-weight="700" fill="{INK}" text-anchor="middle">'
                     f'{esc(line)}</text>')
        dy = ty + (len(tlines) - 1) * (tsize + 3) + 8 + 14
        for i, line in enumerate(wrap(n.sub, avail, CH_BODY)[:3]):
            o.append(f'<text x="{cx}" y="{dy+i*19}" font-size="{F_SUB}" '
                     f'fill="{MUTED}" text-anchor="middle">{esc(line)}</text>')
        if n.step is not None:
            bx, by = x + NODE_W - PAD_IN - 2, y + PAD_IN + 2
            o.append(f'<circle cx="{bx}" cy="{by}" r="{BADGE_R}" fill="{STEP}"/>')
            o.append(f'<text x="{bx}" y="{by+5}" font-size="14" font-weight="700" '
                     f'fill="#FFFFFF" text-anchor="middle">{n.step}</text>')
    o.append("</g>")

    # ---- the bottom band: legend left, notes filling the width to its right.
    by0 = head + body + max(0, under) + 26
    if legend:
        rows_ = (("solid", "Continuous flow, every run"),
                 ("dashed", "Not every run, or from off Azure"),
                 ("box", "Cloud / service boundary"))
        for i, (kind, text) in enumerate(rows_):
            ly = by0 + i * 38
            if kind == "solid":
                o.append(f'<line x1="{MARGIN}" y1="{ly}" x2="{MARGIN+56}" y2="{ly}" '
                         f'stroke="{FLOW}" stroke-width="{SW_EDGE}"/>')
            elif kind == "dashed":
                o.append(f'<line x1="{MARGIN}" y1="{ly}" x2="{MARGIN+56}" y2="{ly}" '
                         f'stroke="{ACCENT}" stroke-width="{SW_EDGE}" '
                         f'stroke-dasharray="{DASH_EDGE}"/>')
            else:
                o.append(f'<rect x="{MARGIN}" y="{ly-8}" width="56" height="16" rx="4" '
                         f'fill="{EXTERNAL_TINT}" stroke="{EXTERNAL}" stroke-width="1.8" '
                         f'stroke-dasharray="6 4"/>')
            # The legend sits to the LEFT of the notes, and its longest row
              # must stop before they start. "Not on every run, or from
              # outside AWS" ran 29px into the first note line.
            assert MARGIN + 70 + len(text) * CH_NOTE + 20 <= note_x, (
                f"legend row '{text}' overruns the notes column")
            o.append(f'<text x="{MARGIN+70}" y="{ly+5}" font-size="{F_NOTE}" '
                     f'fill="{MUTED}">{esc(text)}</text>')
    if nlines:
        nx = note_x
        for i, line in enumerate(nlines):
            if line:
                o.append(f'<text x="{nx}" y="{by0+i*19}" font-size="{F_NOTE}" '
                         f'fill="{MUTED}">{esc(line)}</text>')
    o.append("</svg>")
    with open(path, "w") as fh:
        fh.write("\n".join(o))
    return path


# ---------------------------------------------------------------------------
# Sheet 1: one scheduled report run (weekly or monthly), in order.
# ---------------------------------------------------------------------------
