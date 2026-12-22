from __future__ import annotations

import functools
import html
import io
import math
import textwrap
from collections import defaultdict, deque
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from .models import (
    GRAPH_KINDS,
    MAX_CANVAS_DIM,
    MAX_TOTAL_PIXELS,
    ChartSpec,
    EdgeSpec,
    NodeSpec,
    parse_quick_dsl,
)
from .themes import Theme, get_theme


@functools.lru_cache(maxsize=64)
def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        ["arialbd.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"]
        if bold
        else ["arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"]
    )
    for name in candidates:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


@functools.lru_cache(maxsize=128)
def _hex_to_rgba(hex_color: str, alpha: int = 255) -> tuple[int, int, int, int]:
    h = hex_color.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        return (28, 28, 28, alpha)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)


@functools.lru_cache(maxsize=128)
def _blend_rgb(fg_hex: str, bg_hex: str, alpha: int) -> tuple[int, int, int]:
    """Mathematically blend fg over bg for RGB surfaces without allocating an RGBA overlay."""
    fr, fg, fb, _ = _hex_to_rgba(fg_hex, 255)
    if alpha >= 255:
        return (fr, fg, fb)
    br, bg_g, bb, _ = _hex_to_rgba(bg_hex, 255)
    a = max(0, min(255, alpha)) / 255.0
    inv = 1.0 - a
    return (int(fr * a + br * inv), int(fg * a + bg_g * inv), int(fb * a + bb * inv))


class _DrawingSurface:
    """Dual PNG + SVG drawing surface so geometry is computed once."""

    def __init__(self, width: int, height: int, scale: int, fmt: str, bg: str, transparent: bool) -> None:
        self.w = max(240, min(MAX_CANVAS_DIM, width))
        self.h = max(180, min(MAX_CANVAS_DIM, height))
        s = max(1, min(4, scale)) if fmt == "png" else 1
        while s > 1 and (self.w * self.h * s * s) > MAX_TOTAL_PIXELS:
            s -= 1
        self.s = s
        self.fmt = fmt
        self.bg = bg
        self.transparent = transparent
        self.svg_parts: list[str] = []
        if fmt == "png":
            if transparent:
                self.img = Image.new("RGBA", (self.w * self.s, self.h * self.s), (0, 0, 0, 0))
                self.draw = ImageDraw.Draw(self.img, "RGBA")
            else:
                bg_rgb = _hex_to_rgba(bg, 255)[:3]
                self.img = Image.new("RGB", (self.w * self.s, self.h * self.s), bg_rgb)
                self.draw = ImageDraw.Draw(self.img)
        else:
            bg_attr = "" if transparent else f' style="background:{html.escape(bg)}"'
            self.svg_parts.append(
                f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
                f'viewBox="0 0 {self.w} {self.h}"{bg_attr}>'
            )
            if not transparent:
                self.svg_parts.append(f'<rect width="{self.w}" height="{self.h}" fill="{html.escape(bg)}"/>')

    def _png_fill(self, fill: str, alpha: int = 255) -> tuple[int, ...] | None:
        if not fill:
            return None
        if self.transparent:
            return _hex_to_rgba(fill, alpha)
        return _blend_rgb(fill, self.bg, alpha)

    def _png_stroke(self, color: str) -> tuple[int, ...] | None:
        if not color:
            return None
        rgba = _hex_to_rgba(color, 255)
        return rgba if self.transparent else rgba[:3]

    def rect(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        *,
        fill: str = "",
        outline: str = "",
        width: float = 1.5,
        radius: float = 0,
        dashed: bool = False,
        alpha: int = 255,
    ) -> None:
        if self.fmt == "png":
            f_col = self._png_fill(fill, alpha)
            o_col = self._png_stroke(outline)
            coords = [x1 * self.s, y1 * self.s, x2 * self.s, y2 * self.s]
            if dashed and o_col:
                if f_col:
                    self.draw.rounded_rectangle(coords, radius=radius * self.s, fill=f_col)
                self._png_dashed_rect(x1, y1, x2, y2, o_col, width)
            else:
                self.draw.rounded_rectangle(
                    coords,
                    radius=radius * self.s,
                    fill=f_col,
                    outline=o_col,
                    width=max(1, int(round(width * self.s))) if o_col else 0,
                )
        else:
            f_attr = html.escape(fill) if fill else "none"
            o_attr = html.escape(outline) if outline else "none"
            dash = ' stroke-dasharray="6 4"' if dashed else ""
            op = f' fill-opacity="{alpha / 255:.2f}"' if fill and alpha < 255 else ""
            self.svg_parts.append(
                f'<rect x="{x1:.1f}" y="{y1:.1f}" width="{max(1.0, x2 - x1):.1f}" height="{max(1.0, y2 - y1):.1f}" '
                f'rx="{radius:.1f}" fill="{f_attr}"{op} stroke="{o_attr}" stroke-width="{width:.1f}"{dash}/>'
            )

    def _png_dashed_rect(
        self, x1: float, y1: float, x2: float, y2: float, col: tuple[int, int, int, int], width: float
    ) -> None:
        for sx, sy, ex, ey in [(x1, y1, x2, y1), (x2, y1, x2, y2), (x2, y2, x1, y2), (x1, y2, x1, y1)]:
            self._png_styled_line(sx, sy, ex, ey, col, width, "dashed")

    def _png_styled_line(
        self, x1: float, y1: float, x2: float, y2: float, col: tuple[int, int, int, int], width: float, style: str
    ) -> None:
        w_px = max(1, int(round(width * self.s)))
        if style == "solid":
            self.draw.line([(x1 * self.s, y1 * self.s), (x2 * self.s, y2 * self.s)], fill=col, width=w_px)
            return
        dx, dy = x2 - x1, y2 - y1
        dist = math.hypot(dx, dy)
        if dist <= 0.1:
            return
        dash_len = 8.0 if style == "dashed" else 3.0
        gap_len = 5.0 if style == "dashed" else 4.0
        pos = 0.0
        while pos < dist:
            end = min(dist, pos + dash_len)
            t1, t2 = pos / dist, end / dist
            self.draw.line(
                [
                    ((x1 + dx * t1) * self.s, (y1 + dy * t1) * self.s),
                    ((x1 + dx * t2) * self.s, (y1 + dy * t2) * self.s),
                ],
                fill=col,
                width=w_px,
            )
            pos += dash_len + gap_len

    def line(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        *,
        color: str,
        width: float = 1.5,
        style: str = "solid",
    ) -> None:
        if self.fmt == "png":
            self._png_styled_line(x1, y1, x2, y2, _hex_to_rgba(color, 255), width, style)
        else:
            dash = (
                ' stroke-dasharray="7 4"'
                if style == "dashed"
                else (' stroke-dasharray="2 4"' if style == "dotted" else "")
            )
            self.svg_parts.append(
                f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                f'stroke="{html.escape(color)}" stroke-width="{width:.1f}"{dash}/>'
            )

    def polyline(
        self,
        pts: list[tuple[float, float]],
        *,
        color: str,
        width: float = 1.8,
        style: str = "solid",
    ) -> None:
        if len(pts) < 2:
            return
        if self.fmt == "png":
            col = _hex_to_rgba(color, 255)
            for i in range(len(pts) - 1):
                self._png_styled_line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], col, width, style)
        else:
            p_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
            dash = (
                ' stroke-dasharray="7 4"'
                if style == "dashed"
                else (' stroke-dasharray="2 4"' if style == "dotted" else "")
            )
            self.svg_parts.append(
                f'<polyline points="{p_str}" fill="none" stroke="{html.escape(color)}" '
                f'stroke-width="{width:.1f}" stroke-linejoin="round"{dash}/>'
            )

    def polygon(
        self,
        pts: list[tuple[float, float]],
        *,
        fill: str = "",
        outline: str = "",
        width: float = 1.5,
        alpha: int = 255,
    ) -> None:
        if self.fmt == "png":
            s_pts = [(x * self.s, y * self.s) for x, y in pts]
            f_col = self._png_fill(fill, alpha)
            o_col = self._png_stroke(outline)
            self.draw.polygon(s_pts, fill=f_col, outline=o_col, width=max(1, int(round(width * self.s))) if o_col else 0)
        else:
            p_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
            f_attr = html.escape(fill) if fill else "none"
            o_attr = html.escape(outline) if outline else "none"
            op = f' fill-opacity="{alpha / 255:.2f}"' if fill and alpha < 255 else ""
            self.svg_parts.append(
                f'<polygon points="{p_str}" fill="{f_attr}"{op} stroke="{o_attr}" stroke-width="{width:.1f}"/>'
            )

    def circle(
        self,
        cx: float,
        cy: float,
        r: float,
        *,
        fill: str = "",
        outline: str = "",
        width: float = 1.5,
        alpha: int = 255,
    ) -> None:
        if self.fmt == "png":
            f_col = self._png_fill(fill, alpha)
            o_col = self._png_stroke(outline)
            self.draw.ellipse(
                [(cx - r) * self.s, (cy - r) * self.s, (cx + r) * self.s, (cy + r) * self.s],
                fill=f_col,
                outline=o_col,
                width=max(1, int(round(width * self.s))) if o_col else 0,
            )
        else:
            f_attr = html.escape(fill) if fill else "none"
            o_attr = html.escape(outline) if outline else "none"
            self.svg_parts.append(
                f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="{f_attr}" '
                f'stroke="{o_attr}" stroke-width="{width:.1f}"/>'
            )

    def pieslice(
        self,
        cx: float,
        cy: float,
        r: float,
        start_deg: float,
        end_deg: float,
        *,
        fill: str,
        outline: str,
    ) -> None:
        if self.fmt == "png":
            self.draw.pieslice(
                [(cx - r) * self.s, (cy - r) * self.s, (cx + r) * self.s, (cy + r) * self.s],
                start=start_deg,
                end=end_deg,
                fill=_hex_to_rgba(fill, 255),
                outline=_hex_to_rgba(outline, 255),
                width=max(1, int(round(2 * self.s))),
            )
        else:
            if end_deg - start_deg >= 359.9:
                self.circle(cx, cy, r, fill=fill, outline=outline, width=2)
                return
            a1, a2 = math.radians(start_deg), math.radians(end_deg)
            x1, y1 = cx + r * math.cos(a1), cy + r * math.sin(a1)
            x2, y2 = cx + r * math.cos(a2), cy + r * math.sin(a2)
            large = 1 if (end_deg - start_deg) > 180 else 0
            d = f"M {cx:.1f} {cy:.1f} L {x1:.1f} {y1:.1f} A {r:.1f} {r:.1f} 0 {large} 1 {x2:.1f} {y2:.1f} Z"
            self.svg_parts.append(
                f'<path d="{d}" fill="{html.escape(fill)}" stroke="{html.escape(outline)}" stroke-width="2"/>'
            )

    def text(
        self,
        x: float,
        y: float,
        content: str,
        *,
        color: str,
        size: int = 14,
        bold: bool = False,
        anchor: str = "mm",
    ) -> None:
        if not content:
            return
        if self.fmt == "png":
            font = _load_font(int(size * self.s), bold=bold)
            self.draw.text((x * self.s, y * self.s), content, fill=_hex_to_rgba(color, 255), font=font, anchor=anchor)
        else:
            ta = "middle" if anchor.startswith("m") else ("end" if anchor.startswith("r") else "start")
            dy = "0.35em" if anchor.endswith("m") else ("0.85em" if anchor.endswith("a") or anchor.endswith("t") else "0")
            fw = "700" if bold else "400"
            self.svg_parts.append(
                f'<text x="{x:.1f}" y="{y:.1f}" dy="{dy}" text-anchor="{ta}" '
                f'font-family="Inter, Arial, sans-serif" font-size="{size}" font-weight="{fw}" '
                f'fill="{html.escape(color)}">{html.escape(content)}</text>'
            )

    def export(self) -> bytes:
        if self.fmt == "png":
            buf = io.BytesIO()
            try:
                self.img.save(buf, format="PNG", compress_level=1)
                return buf.getvalue()
            finally:
                self.img.close()
        self.svg_parts.append("</svg>")
        return "\n".join(self.svg_parts).encode("utf-8")


def _compute_layers(spec: ChartSpec) -> tuple[dict[str, int], dict[int, list[NodeSpec]]]:
    """Compute topological layers with barycenter ordering to minimize edge crossings."""
    nodes = spec.nodes
    adj: dict[str, list[str]] = defaultdict(list)
    parents: dict[str, list[str]] = defaultdict(list)
    indeg: dict[str, int] = {n.id: 0 for n in nodes}
    for e in spec.edges:
        if e.source in indeg and e.target in indeg and e.source != e.target:
            adj[e.source].append(e.target)
            parents[e.target].append(e.source)
            indeg[e.target] += 1

    layer: dict[str, int] = {n.id: 0 for n in nodes}
    q: deque[str] = deque([nid for nid, deg in indeg.items() if deg == 0])
    visited: set[str] = set()
    while q:
        curr = q.popleft()
        visited.add(curr)
        for nxt in adj[curr]:
            layer[nxt] = max(layer[nxt], layer[curr] + 1)
            indeg[nxt] -= 1
            if indeg[nxt] <= 0 and nxt not in visited:
                q.append(nxt)

    layers: dict[int, list[NodeSpec]] = defaultdict(list)
    for n in nodes:
        layers[layer[n.id]].append(n)

    # Barycenter sweep to minimize crossing edges
    num_layers = max(layers.keys()) + 1 if layers else 1
    order_idx: dict[str, float] = {n.id: float(i) for l_nodes in layers.values() for i, n in enumerate(l_nodes)}
    for l_idx in range(1, num_layers):
        l_nodes = layers[l_idx]
        l_nodes.sort(
            key=lambda n: (
                sum(order_idx[p] for p in parents[n.id]) / len(parents[n.id])
                if parents[n.id]
                else order_idx[n.id]
            )
        )
        for i, n in enumerate(l_nodes):
            order_idx[n.id] = float(i)

    return layer, layers


def _auto_canvas_size(spec: ChartSpec) -> tuple[int, int]:
    """Expand canvas dimensions when data/nodes exceed default bounds so nothing overlaps or crashes."""
    w, h = max(240, spec.width), max(180, spec.height)
    if spec.kind in GRAPH_KINDS:
        _, layers = _compute_layers(spec)
        num_layers = max(layers.keys()) + 1 if layers else 1
        max_per_layer = max((len(v) for v in layers.values()), default=1)
        if spec.layout in ("left-right", "timeline"):
            w = max(w, num_layers * 240 + 120)
            h = max(h, max_per_layer * 115 + 180)
        elif spec.layout == "grid":
            cols = max(1, min(5, math.ceil(math.sqrt(max(1, len(spec.nodes))))))
            rows = math.ceil(max(1, len(spec.nodes)) / cols)
            w = max(w, cols * 240 + 100)
            h = max(h, rows * 120 + 160)
        elif spec.layout == "radial":
            ring_n = max(1, len(spec.nodes) - 1)
            need = max(720, ring_n * 85 + 260)
            w = max(w, need)
            h = max(h, need)
        else:
            w = max(w, max_per_layer * 225 + 120)
            h = max(h, num_layers * 135 + 180)
    elif spec.kind in {"pie", "donut"}:
        h = max(h, len(spec.labels) * 38 + 180)
    elif spec.kind == "horizontal_bar":
        n_cats = max(len(spec.labels), max((len(s.values) for s in spec.series), default=1))
        h = max(h, n_cats * 46 + 180)
    elif spec.kind in {"bar", "line", "area"}:
        n_cats = max(len(spec.labels), max((len(s.values) for s in spec.series), default=1))
        w = max(w, n_cats * 68 + 180)
    elif spec.kind == "kpi":
        rows = math.ceil(max(1, len(spec.kpis)) / 4)
        h = max(h, rows * 170 + 160)
    return w, h


def _compute_graph_positions(
    spec: ChartSpec, box_x: float, box_y: float, box_w: float, box_h: float
) -> tuple[dict[str, tuple[float, float, float, float]], dict[str, int]]:
    """Compute (cx, cy, nw, nh) for each node based on layout mode."""
    nodes = spec.nodes
    if not nodes:
        return {}, {}

    nw = 178.0
    nh = 68.0
    pos: dict[str, tuple[float, float, float, float]] = {}

    if spec.layout == "manual":
        for idx, n in enumerate(nodes):
            cx = n.x if n.x is not None else box_x + 120 + (idx % 4) * 220
            cy = n.y if n.y is not None else box_y + 90 + (idx // 4) * 130
            pos[n.id] = (cx, cy, nw, nh)
        return pos, {n.id: 0 for n in nodes}

    if spec.layout == "radial":
        cx0, cy0 = box_x + box_w / 2, box_y + box_h / 2
        if len(nodes) == 1:
            pos[nodes[0].id] = (cx0, cy0, nw, nh)
            return pos, {nodes[0].id: 0}
        pos[nodes[0].id] = (cx0, cy0, nw, nh)
        rad = min(box_w, box_h) * 0.36
        for idx, n in enumerate(nodes[1:]):
            ang = 2 * math.pi * idx / max(1, len(nodes) - 1) - math.pi / 2
            pos[n.id] = (cx0 + rad * math.cos(ang), cy0 + rad * math.sin(ang), nw * 0.92, nh * 0.92)
        return pos, {n.id: 0 if i == 0 else 1 for i, n in enumerate(nodes)}

    if spec.layout == "grid" or (spec.layout == "timeline" and not spec.edges):
        if spec.layout == "timeline":
            cols = len(nodes)
            step_x = box_w / max(1, cols)
            for idx, n in enumerate(nodes):
                pos[n.id] = (box_x + step_x * (idx + 0.5), box_y + box_h * 0.5, max(110.0, min(nw, step_x - 24)), nh)
            return pos, {n.id: idx for idx, n in enumerate(nodes)}
        cols = max(1, min(5, math.ceil(math.sqrt(len(nodes)))))
        rows = math.ceil(len(nodes) / cols)
        cw = box_w / cols
        rh = box_h / rows
        for idx, n in enumerate(nodes):
            r_i, c_i = divmod(idx, cols)
            pos[n.id] = (box_x + cw * (c_i + 0.5), box_y + rh * (r_i + 0.5), max(110.0, min(nw, cw - 28)), nh)
        return pos, {n.id: idx // cols for idx, n in enumerate(nodes)}

    layer, layers = _compute_layers(spec)
    num_layers = max(layers.keys()) + 1 if layers else 1
    is_lr = spec.layout in ("left-right", "timeline")

    for l_idx in range(num_layers):
        group_nodes = layers[l_idx]
        count = len(group_nodes)
        for j_idx, n in enumerate(group_nodes):
            if is_lr:
                cx = box_x + (box_w / max(1, num_layers)) * (l_idx + 0.5)
                cy = box_y + (box_h / max(1, count)) * (j_idx + 0.5)
                w_fit = min(nw, (box_w / max(1, num_layers)) - 40)
                h_fit = min(nh, (box_h / max(1, count)) - 22)
            else:
                cx = box_x + (box_w / max(1, count)) * (j_idx + 0.5)
                cy = box_y + (box_h / max(1, num_layers)) * (l_idx + 0.5)
                w_fit = min(nw, (box_w / max(1, count)) - 28)
                h_fit = min(nh, (box_h / max(1, num_layers)) - 30)
            pos[n.id] = (cx, cy, max(110.0, w_fit), max(50.0, h_fit))
    return pos, layer


def _draw_node_shape(
    surf: _DrawingSurface,
    cx: float,
    cy: float,
    w: float,
    h: float,
    node: NodeSpec,
    theme: Theme,
    accent: str,
) -> None:
    x1, y1, x2, y2 = cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2
    fill = node.color or theme.surface
    stroke = accent

    if node.shape == "rect":
        surf.rect(x1, y1, x2, y2, fill=fill, outline=stroke, width=2, radius=0)
    elif node.shape == "pill":
        surf.rect(x1, y1, x2, y2, fill=fill, outline=stroke, width=2, radius=h / 2)
    elif node.shape == "diamond":
        surf.polygon([(cx, y1), (x2, cy), (cx, y2), (x1, cy)], fill=fill, outline=stroke, width=2)
    elif node.shape == "circle":
        rad = min(w, h) / 2
        surf.circle(cx, cy, rad, fill=fill, outline=stroke, width=2)
    elif node.shape == "hexagon":
        dx = min(22.0, w * 0.18)
        surf.polygon(
            [(x1 + dx, y1), (x2 - dx, y1), (x2, cy), (x2 - dx, y2), (x1 + dx, y2), (x1, cy)],
            fill=fill,
            outline=stroke,
            width=2,
        )
    elif node.shape == "cylinder":
        surf.rect(x1, y1 + 8, x2, y2 - 6, fill=fill, outline=stroke, width=2, radius=6)
        surf.rect(x1, y1, x2, y1 + 16, fill=theme.surface_alt, outline=stroke, width=2, radius=8)
    elif node.shape == "note":
        fold = 14.0
        surf.polygon(
            [(x1, y1), (x2 - fold, y1), (x2, y1 + fold), (x2, y2), (x1, y2)],
            fill=theme.surface_alt,
            outline=stroke,
            width=2,
        )
    else:  # rounded
        surf.rect(x1, y1, x2, y2, fill=fill, outline=stroke, width=2, radius=10)

    # Wrapped Label & Subtitle
    max_chars = max(10, int((w - 18) / 7.8))
    wrapped = textwrap.wrap(node.label, width=max_chars)[:2] or [node.label[:max_chars]]
    if len(wrapped) == 1:
        lbl_y = cy - 8 if node.subtitle else cy
        surf.text(cx, lbl_y, wrapped[0], color=theme.text, size=14, bold=True)
    else:
        base_y = cy - 12 if node.subtitle else cy - 7
        surf.text(cx, base_y, wrapped[0], color=theme.text, size=13, bold=True)
        surf.text(cx, base_y + 15, wrapped[1], color=theme.text, size=13, bold=True)
    if node.subtitle:
        sub_txt = node.subtitle if len(node.subtitle) <= max_chars + 4 else node.subtitle[: max_chars + 3] + "…"
        surf.text(cx, cy + (16 if len(wrapped) > 1 else 12), sub_txt, color=theme.text_muted, size=11)
    if node.badge:
        bw = max(36.0, len(node.badge) * 7.5 + 14)
        bx1, by1 = x2 - bw + 4, y1 - 10
        surf.rect(bx1, by1, x2 + 4, by1 + 20, fill=theme.badge_bg, outline=stroke, width=1.4, radius=8)
        surf.text((bx1 + x2 + 4) / 2, by1 + 10, node.badge, color=theme.badge_text, size=10, bold=True)


def _cubic_bezier(
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
    p3: tuple[float, float],
    steps: int = 16,
) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    for k in range(steps + 1):
        t = k / steps
        mt = 1.0 - t
        px = mt**3 * p0[0] + 3 * mt**2 * t * p1[0] + 3 * mt * t**2 * p2[0] + t**3 * p3[0]
        py = mt**3 * p0[1] + 3 * mt**2 * t * p1[1] + 3 * mt * t**2 * p2[1] + t**3 * p3[1]
        pts.append((px, py))
    return pts


def _draw_edge(
    surf: _DrawingSurface,
    e: EdgeSpec,
    p1: tuple[float, float, float, float],
    p2: tuple[float, float, float, float],
    theme: Theme,
    *,
    routing: str = "curved",
    is_skip_or_back: bool = False,
    corridor_y: float = 0.0,
    port_offset: float = 0.0,
) -> None:
    x1, y1, w1, h1 = p1
    x2, y2, w2, h2 = p2
    dx, dy = x2 - x1, y2 - y1
    col = e.color or theme.edge
    mode = "orthogonal" if routing in ("orthogonal", "sharp") else "curved"

    if is_skip_or_back and corridor_y > 0:
        sx, sy = x1 + port_offset, y1 + h1 / 2
        tx, ty = x2 + port_offset, y2 + h2 / 2
        if mode == "orthogonal":
            pts = [(sx, sy), (sx, corridor_y), (tx, corridor_y), (tx, ty)]
        else:
            pts = _cubic_bezier((sx, sy), (sx, corridor_y), (tx, corridor_y), (tx, ty), steps=18)
    else:
        horizontal = abs(dx) >= abs(dy)
        if horizontal:
            sx = x1 + (w1 / 2 if dx >= 0 else -w1 / 2)
            sy = y1 + port_offset
            tx = x2 - (w2 / 2 if dx >= 0 else -w2 / 2)
            ty = y2 + port_offset
        else:
            sx = x1 + port_offset
            sy = y1 + (h1 / 2 if dy >= 0 else -h1 / 2)
            tx = x2 + port_offset
            ty = y2 - (h2 / 2 if dy >= 0 else -h2 / 2)

        if mode == "orthogonal":
            if horizontal:
                mid_x = (sx + tx) / 2
                pts = [(sx, sy), (mid_x, sy), (mid_x, ty), (tx, ty)]
            else:
                mid_y = (sy + ty) / 2
                pts = [(sx, sy), (sx, mid_y), (tx, mid_y), (tx, ty)]
        else:
            if horizontal:
                pts = _cubic_bezier((sx, sy), ((sx + tx) / 2, sy), ((sx + tx) / 2, ty), (tx, ty), steps=14)
            else:
                pts = _cubic_bezier((sx, sy), (sx, (sy + ty) / 2), (tx, (sy + ty) / 2), (tx, ty), steps=14)

    surf.polyline(pts, color=col, width=1.8, style=e.style)

    # Arrowhead at (tx, ty)
    px0, py0 = pts[-2]
    ang = math.atan2(ty - py0, tx - px0)
    arr_len = 9.0
    a1 = (tx - arr_len * math.cos(ang - 0.42), ty - arr_len * math.sin(ang - 0.42))
    a2 = (tx - arr_len * math.cos(ang + 0.42), ty - arr_len * math.sin(ang + 0.42))
    surf.polygon([(tx, ty), a1, a2], fill=col, outline=col, width=1)

    if e.label:
        mx, my = (pts[len(pts) // 2 - 1][0] + pts[len(pts) // 2][0]) / 2, (pts[len(pts) // 2 - 1][1] + pts[len(pts) // 2][1]) / 2
        lw = max(44.0, len(e.label) * 7.5 + 14)
        surf.rect(mx - lw / 2, my - 11, mx + lw / 2, my + 11, fill=theme.surface_alt, outline=theme.border, width=1, radius=6)
        surf.text(mx, my, e.label, color=theme.text, size=11, bold=True)


def _render_graph(surf: _DrawingSurface, spec: ChartSpec, theme: Theme, top_y: float) -> None:
    pad_x = 42.0
    pad_b = 48.0
    pos, layer_map = _compute_graph_positions(spec, pad_x, top_y, surf.w - pad_x * 2, surf.h - top_y - pad_b)

    # Draw groups first
    for g in spec.groups:
        members = [pos[n.id] for n in spec.nodes if n.group == g.id and n.id in pos]
        if not members:
            continue
        gx1 = min(m[0] - m[2] / 2 for m in members) - 22
        gy1 = min(m[1] - m[3] / 2 for m in members) - 34
        gx2 = max(m[0] + m[2] / 2 for m in members) + 22
        gy2 = max(m[1] + m[3] / 2 for m in members) + 20
        g_col = g.color or theme.accent
        surf.rect(gx1, gy1, gx2, gy2, fill=theme.surface_alt, outline=g_col, width=1.6, radius=12, dashed=True, alpha=110)
        surf.text(gx1 + 14, gy1 + 14, g.label, color=g_col, size=12, bold=True, anchor="lm")

    # Draw edges with consistent diagram-wide arrow_style, corridor routing, and port spreading
    diagram_routing = "orthogonal" if spec.arrow_style in ("orthogonal", "sharp") else "curved"
    max_node_bottom = max((p[1] + p[3] / 2 for p in pos.values()), default=surf.h - 40)
    skip_idx = 0
    src_counts: dict[str, int] = defaultdict(int)
    for e in spec.edges:
        if e.source in pos and e.target in pos:
            l1 = layer_map.get(e.source, 0)
            l2 = layer_map.get(e.target, 0)
            is_skip = spec.layout in ("left-right", "top-down", "timeline") and (l2 <= l1 or (l2 - l1) > 1)
            corridor_y = 0.0
            if is_skip:
                corridor_y = min(surf.h - 14.0, max_node_bottom + 18.0 + (skip_idx % 4) * 14.0)
                skip_idx += 1
            off = ((src_counts[e.source] % 3) - 1) * 6.0 if src_counts[e.source] > 0 else 0.0
            src_counts[e.source] += 1
            _draw_edge(
                surf,
                e,
                pos[e.source],
                pos[e.target],
                theme,
                routing=diagram_routing,
                is_skip_or_back=is_skip,
                corridor_y=corridor_y,
                port_offset=off,
            )

    # Draw nodes
    for idx, n in enumerate(spec.nodes):
        if n.id not in pos:
            continue
        cx, cy, nw, nh = pos[n.id]
        accent = n.color or theme.palette[idx % len(theme.palette)]
        _draw_node_shape(surf, cx, cy, nw, nh, n, theme, accent)


def _render_data_chart(surf: _DrawingSurface, spec: ChartSpec, theme: Theme, top_y: float) -> None:
    if spec.kind == "kpi":
        count = max(1, len(spec.kpis))
        cols = min(4, count)
        rows = math.ceil(count / cols)
        pad = 36.0
        cw = (surf.w - pad * 2 - (cols - 1) * 20) / cols
        ch = (surf.h - top_y - pad - (rows - 1) * 20) / rows
        for idx, k in enumerate(spec.kpis):
            r_i, c_i = divmod(idx, cols)
            x1 = pad + c_i * (cw + 20)
            y1 = top_y + r_i * (ch + 20)
            acc = theme.palette[idx % len(theme.palette)]
            surf.rect(x1, y1, x1 + cw, y1 + ch, fill=theme.surface, outline=acc, width=2, radius=14)
            surf.text(x1 + 24, y1 + 32, k.label.upper(), color=theme.text_muted, size=12, bold=True, anchor="lm")
            surf.text(x1 + 24, y1 + ch * 0.52, k.value, color=theme.text, size=34, bold=True, anchor="lm")
            if k.delta:
                surf.text(x1 + 24, y1 + ch - 26, k.delta, color=acc, size=14, bold=True, anchor="lm")
        return

    if spec.kind in {"pie", "donut"}:
        vals = spec.series[0].values if spec.series else []
        total = sum(max(0.0, v) for v in vals) or 1.0
        cx = surf.w * 0.38
        cy = top_y + (surf.h - top_y) * 0.5
        rad = min(surf.w * 0.25, (surf.h - top_y) * 0.38)
        angle = -90.0
        for idx, v in enumerate(vals):
            sweep = (max(0.0, v) / total) * 360.0
            col = theme.palette[idx % len(theme.palette)]
            surf.pieslice(cx, cy, rad, angle, angle + sweep, fill=col, outline=theme.bg)
            angle += sweep
        if spec.kind == "donut":
            surf.circle(cx, cy, rad * 0.55, fill=theme.bg, outline=theme.border, width=1.5)
            if spec.center_text:
                surf.text(cx, cy, spec.center_text, color=theme.text, size=28, bold=True)

        # Legend
        lx = surf.w * 0.68
        ly = top_y + 40
        for idx, lbl in enumerate(spec.labels):
            val = vals[idx] if idx < len(vals) else 0
            pct = (val / total) * 100
            col = theme.palette[idx % len(theme.palette)]
            surf.rect(lx, ly + idx * 36, lx + 16, ly + idx * 36 + 16, fill=col, outline=col, radius=4)
            surf.text(lx + 26, ly + idx * 36 + 8, f"{lbl} ({pct:.1f}%)", color=theme.text, size=14, anchor="lm")
        return

    # Cartesian charts: bar, horizontal_bar, line, area, scatter
    ax_x1, ax_y1 = 96.0, top_y + 20
    ax_x2, ax_y2 = surf.w - 48.0, surf.h - 64.0
    aw, ah = ax_x2 - ax_x1, ax_y2 - ax_y1

    # Gridlines
    for g_i in range(5):
        gy = ax_y1 + (ah * g_i / 4)
        surf.line(ax_x1, gy, ax_x2, gy, color=theme.grid, width=1, style="dashed")
    surf.line(ax_x1, ax_y1, ax_x1, ax_y2, color=theme.border, width=1.5)
    surf.line(ax_x1, ax_y2, ax_x2, ax_y2, color=theme.border, width=1.5)

    if spec.kind == "scatter":
        all_pts = [p for s in spec.series for p in s.points]
        if not all_pts:
            return
        min_x = min(p[0] for p in all_pts)
        max_x = max(p[0] for p in all_pts) or 1.0
        min_y = min(p[1] for p in all_pts)
        max_y = max(p[1] for p in all_pts) or 1.0
        rx = max(1e-6, max_x - min_x)
        ry = max(1e-6, max_y - min_y)
        for s_idx, s in enumerate(spec.series):
            col = s.color or theme.palette[s_idx % len(theme.palette)]
            for px, py in s.points:
                sx = ax_x1 + ((px - min_x) / rx) * aw
                sy = ax_y2 - ((py - min_y) / ry) * ah
                surf.circle(sx, sy, 6, fill=col, outline=theme.bg, width=1.5)
        return

    all_vals = [v for s in spec.series for v in s.values] or [0.0, 1.0]
    max_v = max(max(all_vals), 1.0)
    n_cats = max(len(spec.labels), max((len(s.values) for s in spec.series), default=1))

    if spec.kind == "horizontal_bar":
        vals = spec.series[0].values if spec.series else []
        row_h = ah / max(1, n_cats)
        for idx in range(n_cats):
            v = vals[idx] if idx < len(vals) else 0.0
            bw = (max(0.0, v) / max_v) * aw
            cy = ax_y1 + row_h * (idx + 0.5)
            bh = min(34.0, row_h * 0.65)
            col = theme.palette[idx % len(theme.palette)]
            surf.rect(ax_x1, cy - bh / 2, ax_x1 + bw, cy + bh / 2, fill=col, outline=col, radius=5)
            lbl = spec.labels[idx] if idx < len(spec.labels) else str(idx + 1)
            surf.text(ax_x1 - 10, cy, lbl, color=theme.text, size=12, anchor="rm")
            surf.text(ax_x1 + bw + 8, cy, f"{v:g}", color=theme.text_muted, size=12, anchor="lm")
        return

    # Vertical bar / line / area
    col_w = aw / max(1, n_cats)
    for idx in range(n_cats):
        lbl = spec.labels[idx] if idx < len(spec.labels) else str(idx + 1)
        surf.text(ax_x1 + col_w * (idx + 0.5), ax_y2 + 20, lbl, color=theme.text_muted, size=12)

    for s_idx, s in enumerate(spec.series):
        col = s.color or theme.palette[s_idx % len(theme.palette)]
        if spec.kind == "bar":
            n_ser = max(1, len(spec.series))
            bw = min(44.0, (col_w * 0.72) / n_ser)
            for idx, v in enumerate(s.values):
                bh = (max(0.0, v) / max_v) * ah
                bx1 = ax_x1 + col_w * (idx + 0.5) - (n_ser * bw) / 2 + s_idx * bw
                surf.rect(bx1, ax_y2 - bh, bx1 + bw - 3, ax_y2, fill=col, outline=col, radius=4)
        else:
            pts: list[tuple[float, float]] = []
            for idx, v in enumerate(s.values):
                px = ax_x1 + col_w * (idx + 0.5)
                py = ax_y2 - (max(0.0, v) / max_v) * ah
                pts.append((px, py))
            if spec.kind == "area" and len(pts) >= 2:
                poly_pts = [(pts[0][0], ax_y2)] + pts + [(pts[-1][0], ax_y2)]
                surf.polygon(poly_pts, fill=col, outline="", alpha=70)
            surf.polyline(pts, color=col, width=2.8)
            for px, py in pts:
                surf.circle(px, py, 4.5, fill=col, outline=theme.bg, width=1.5)


def render_chart(
    spec: ChartSpec | dict[str, Any],
    *,
    output_format: str = "png",
    scale: int = 2,
    transparent: bool = False,
) -> bytes:
    """Render a ChartSpec (or dict) to PNG or SVG bytes."""
    if isinstance(spec, dict):
        spec = ChartSpec.from_dict(spec)

    errors = spec.validate()
    if errors:
        raise ValueError("Invalid ChartSpec: " + "; ".join(errors))

    fmt = "svg" if output_format.strip().lower() == "svg" else "png"
    theme = get_theme(spec.theme, spec.theme_overrides)
    canvas_w, canvas_h = _auto_canvas_size(spec)
    surf = _DrawingSurface(canvas_w, canvas_h, scale, fmt, theme.bg, transparent)

    # Blueprint grid for blueprint theme
    if theme.name == "blueprint" and not transparent:
        for gx in range(0, canvas_w, 32):
            surf.line(gx, 0, gx, canvas_h, color=theme.grid, width=1)
        for gy in range(0, canvas_h, 32):
            surf.line(0, gy, canvas_w, gy, color=theme.grid, width=1)

    top_y = 28.0
    if spec.title:
        surf.text(42, 34, spec.title, color=theme.text, size=24, bold=True, anchor="lm")
        top_y = 62.0
    if spec.subtitle:
        surf.text(42, top_y + 4, spec.subtitle, color=theme.text_muted, size=14, anchor="lm")
        top_y += 28.0

    if spec.kind in GRAPH_KINDS:
        _render_graph(surf, spec, theme, top_y + 10)
    else:
        _render_data_chart(surf, spec, theme, top_y + 10)

    return surf.export()


def render_quick(
    dsl: str,
    *,
    title: str = "",
    kind: str = "flowchart",
    theme: str = "blueprint",
    layout: str = "left-right",
    output_format: str = "png",
    scale: int = 2,
    transparent: bool = False,
) -> bytes:
    """Parse arrow DSL and render directly to PNG or SVG bytes."""
    spec = parse_quick_dsl(dsl, title=title, kind=kind, theme=theme, layout=layout)
    return render_chart(spec, output_format=output_format, scale=scale, transparent=transparent)
