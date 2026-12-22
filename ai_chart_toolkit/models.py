from __future__ import annotations

import base64
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

CHART_KINDS: tuple[str, ...] = (
    "flowchart",
    "architecture",
    "mindmap",
    "timeline",
    "bar",
    "horizontal_bar",
    "line",
    "area",
    "pie",
    "donut",
    "scatter",
    "kpi",
)

NODE_SHAPES: tuple[str, ...] = (
    "rounded",
    "rect",
    "pill",
    "diamond",
    "circle",
    "hexagon",
    "cylinder",
    "note",
)

EDGE_STYLES: tuple[str, ...] = ("solid", "dashed", "dotted")
EDGE_ROUTINGS: tuple[str, ...] = ("curved", "orthogonal", "straight")
ARROW_STYLES: tuple[str, ...] = ("curved", "sharp", "orthogonal")
MAX_CANVAS_DIM: int = 4096
MAX_TOTAL_PIXELS: int = 36_000_000


def normalize_arrow_style(style: str) -> str:
    """Normalize diagram-level arrow style aliases ('sharp' -> 'orthogonal')."""
    cleaned = (style or "curved").strip().lower()
    if cleaned in ("sharp", "orthogonal"):
        return "orthogonal"
    if cleaned == "curved":
        return "curved"
    return cleaned
LAYOUT_MODES: tuple[str, ...] = (
    "top-down",
    "left-right",
    "radial",
    "grid",
    "timeline",
    "manual",
)

GRAPH_KINDS: frozenset[str] = frozenset({"flowchart", "architecture", "mindmap", "timeline"})
DATA_KINDS: frozenset[str] = frozenset(
    {"bar", "horizontal_bar", "line", "area", "pie", "donut", "scatter", "kpi"}
)


@dataclass
class NodeSpec:
    id: str
    label: str
    shape: str = "rounded"
    subtitle: str = ""
    badge: str = ""
    group: str = ""
    color: str = ""
    x: float | None = None
    y: float | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"id": self.id, "label": self.label, "shape": self.shape}
        if self.subtitle:
            out["subtitle"] = self.subtitle
        if self.badge:
            out["badge"] = self.badge
        if self.group:
            out["group"] = self.group
        if self.color:
            out["color"] = self.color
        if self.x is not None:
            out["x"] = self.x
        if self.y is not None:
            out["y"] = self.y
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> NodeSpec:
        shape = str(data.get("shape", "rounded")).lower()
        if shape not in NODE_SHAPES:
            shape = "rounded"
        return cls(
            id=str(data["id"]),
            label=str(data.get("label", data["id"])),
            shape=shape,
            subtitle=str(data.get("subtitle", "")),
            badge=str(data.get("badge", "")),
            group=str(data.get("group", "")),
            color=str(data.get("color", "")),
            x=float(data["x"]) if data.get("x") is not None else None,
            y=float(data["y"]) if data.get("y") is not None else None,
        )


@dataclass
class EdgeSpec:
    source: str
    target: str
    label: str = ""
    style: str = "solid"
    routing: str = "curved"
    color: str = ""

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "source": self.source,
            "target": self.target,
            "style": self.style,
            "routing": self.routing,
        }
        if self.label:
            out["label"] = self.label
        if self.color:
            out["color"] = self.color
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EdgeSpec:
        style = str(data.get("style", "solid")).lower()
        if style not in EDGE_STYLES:
            style = "solid"
        routing = str(data.get("routing", "curved")).lower()
        if routing not in EDGE_ROUTINGS:
            routing = "curved"
        return cls(
            source=str(data.get("source", data.get("from", ""))),
            target=str(data.get("target", data.get("to", ""))),
            label=str(data.get("label", "")),
            style=style,
            routing=routing,
            color=str(data.get("color", "")),
        )


@dataclass
class GroupSpec:
    id: str
    label: str
    color: str = ""

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"id": self.id, "label": self.label}
        if self.color:
            out["color"] = self.color
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GroupSpec:
        return cls(
            id=str(data["id"]),
            label=str(data.get("label", data["id"])),
            color=str(data.get("color", "")),
        )


@dataclass
class SeriesSpec:
    name: str
    values: list[float] = field(default_factory=list)
    points: list[tuple[float, float]] = field(default_factory=list)
    color: str = ""

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"name": self.name, "values": self.values}
        if self.points:
            out["points"] = [[p[0], p[1]] for p in self.points]
        if self.color:
            out["color"] = self.color
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SeriesSpec:
        pts: list[tuple[float, float]] = []
        for p in data.get("points", []) or []:
            if isinstance(p, (list, tuple)) and len(p) >= 2:
                pts.append((float(p[0]), float(p[1])))
        vals = [float(v) for v in (data.get("values", []) or [])]
        x_vals = data.get("x_values")
        if not pts and isinstance(x_vals, list) and vals:
            pts = [(float(x), float(y)) for x, y in zip(x_vals, vals)]
        return cls(
            name=str(data.get("name", "Series")),
            values=vals,
            points=pts,
            color=str(data.get("color", "")),
        )


@dataclass
class KpiSpec:
    label: str
    value: str
    delta: str = ""
    trend: str = "flat"

    def to_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "value": self.value,
            "delta": self.delta,
            "trend": self.trend,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> KpiSpec:
        return cls(
            label=str(data.get("label", "")),
            value=str(data.get("value", "")),
            delta=str(data.get("delta", "")),
            trend=str(data.get("trend", "flat")),
        )


@dataclass
class ChartSpec:
    title: str = ""
    kind: str = "flowchart"
    subtitle: str = ""
    theme: str = "light"
    theme_overrides: dict[str, Any] = field(default_factory=dict)
    layout: str = "top-down"
    arrow_style: str = "curved"
    width: int = 1280
    height: int = 720
    nodes: list[NodeSpec] = field(default_factory=list)
    edges: list[EdgeSpec] = field(default_factory=list)
    groups: list[GroupSpec] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)
    series: list[SeriesSpec] = field(default_factory=list)
    kpis: list[KpiSpec] = field(default_factory=list)
    center_text: str = ""
    x_label: str = ""
    y_label: str = ""

    def validate(self) -> list[str]:
        errors: list[str] = []
        if self.kind not in CHART_KINDS:
            errors.append(f"Unsupported chart kind '{self.kind}'. Must be one of {CHART_KINDS}.")
        if self.layout not in LAYOUT_MODES:
            errors.append(f"Unsupported layout '{self.layout}'. Must be one of {LAYOUT_MODES}.")
        if self.arrow_style not in ARROW_STYLES:
            errors.append(
                f"Unsupported arrow_style '{self.arrow_style}'. Must be one of {ARROW_STYLES}."
            )
        if self.width < 240 or self.height < 180:
            errors.append("Canvas width must be >= 240 and height >= 180.")
        if self.width > MAX_CANVAS_DIM or self.height > MAX_CANVAS_DIM:
            errors.append(f"Canvas dimensions must be <= {MAX_CANVAS_DIM}x{MAX_CANVAS_DIM}.")
        node_ids = {n.id for n in self.nodes}
        for e in self.edges:
            if e.source not in node_ids:
                errors.append(f"Edge source '{e.source}' does not match any node id.")
            if e.target not in node_ids:
                errors.append(f"Edge target '{e.target}' does not match any node id.")
        if self.kind in GRAPH_KINDS and not self.nodes:
            errors.append(f"Graph kind '{self.kind}' requires at least one node.")
        if self.kind in {"bar", "horizontal_bar", "line", "area", "pie", "donut"}:
            if not self.series and not self.labels:
                errors.append(f"Chart kind '{self.kind}' requires series or labels/values data.")
        if self.kind == "kpi" and not self.kpis:
            errors.append("Chart kind 'kpi' requires at least one KPI item.")
        return errors

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "kind": self.kind,
            "subtitle": self.subtitle,
            "theme": self.theme,
            "theme_overrides": self.theme_overrides,
            "layout": self.layout,
            "arrow_style": self.arrow_style,
            "width": self.width,
            "height": self.height,
            "nodes": [n.to_dict() for n in self.nodes],
            "edges": [e.to_dict() for e in self.edges],
            "groups": [g.to_dict() for g in self.groups],
            "labels": self.labels,
            "series": [s.to_dict() for s in self.series],
            "kpis": [k.to_dict() for k in self.kpis],
            "center_text": self.center_text,
            "x_label": self.x_label,
            "y_label": self.y_label,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ChartSpec:
        kind = str(data.get("kind", data.get("chart_type", "flowchart"))).lower()
        layout = str(data.get("layout", "top-down")).lower()
        arrow_style = normalize_arrow_style(
            str(data.get("arrow_style", data.get("arrows", "curved")))
        )
        nodes = [NodeSpec.from_dict(n) for n in (data.get("nodes", []) or [])]
        edges = [EdgeSpec.from_dict(e) for e in (data.get("edges", []) or [])]
        groups = [GroupSpec.from_dict(g) for g in (data.get("groups", []) or [])]
        series = [SeriesSpec.from_dict(s) for s in (data.get("series", []) or [])]
        labels = [str(x) for x in (data.get("labels", []) or [])]
        kpis = [KpiSpec.from_dict(k) for k in (data.get("kpis", []) or [])]

        # Support convenient {"data": [{"label": ..., "value": ...}]} shorthand for pie/donut/bar
        if not series and isinstance(data.get("data"), list):
            d_list = data["data"]
            labels = [str(item.get("label", "")) for item in d_list]
            series = [SeriesSpec(name="Values", values=[float(item.get("value", 0)) for item in d_list])]

        raw_w = int(data.get("width", 1280))
        raw_h = int(data.get("height", 720))
        clamped_w = max(240, min(MAX_CANVAS_DIM, raw_w))
        clamped_h = max(180, min(MAX_CANVAS_DIM, raw_h))
        return cls(
            title=str(data.get("title", "")),
            kind=kind,
            subtitle=str(data.get("subtitle", "")),
            theme=str(data.get("theme", "light")),
            theme_overrides=dict(data.get("theme_overrides", {}) or {}),
            layout=layout,
            arrow_style=arrow_style,
            width=clamped_w,
            height=clamped_h,
            nodes=nodes,
            edges=edges,
            groups=groups,
            labels=labels,
            series=series,
            kpis=kpis,
            center_text=str(data.get("center_text", "")),
            x_label=str(data.get("x_label", "")),
            y_label=str(data.get("y_label", "")),
        )


_NODE_TOKEN_RE = re.compile(r"^(.*?)(?:\{(\w+)\})?$")
_ARROW_RE = re.compile(r"\s*(-\.->|-->|->)\s*")


def _slug_id(label: str, existing: dict[str, NodeSpec]) -> str:
    base = re.sub(r"[^a-zA-Z0-9]+", "_", label.strip()).strip("_").lower() or "node"
    cand = base
    idx = 2
    while cand in existing:
        cand = f"{base}_{idx}"
        idx += 1
    return cand


def parse_quick_dsl(
    dsl: str,
    *,
    title: str = "",
    kind: str = "flowchart",
    theme: str = "blueprint",
    layout: str = "left-right",
    arrow_style: str = "curved",
) -> ChartSpec:
    """Parse arrow DSL like 'User{pill} -> API : HTTPS -> Auth?{diamond} -> DB{cylinder}'."""
    nodes_by_id: dict[str, NodeSpec] = {}
    label_to_id: dict[str, str] = {}
    edges: list[EdgeSpec] = []

    def ensure_node(raw: str) -> str:
        raw_clean = raw.strip()
        m = _NODE_TOKEN_RE.match(raw_clean)
        label = (m.group(1) if m else raw_clean).strip()
        shape = (m.group(2) if m and m.group(2) else "rounded").lower()
        if shape not in NODE_SHAPES:
            shape = "rounded"
        if label in label_to_id:
            nid = label_to_id[label]
            if shape != "rounded":
                nodes_by_id[nid].shape = shape
            return nid
        nid = _slug_id(label, nodes_by_id)
        label_to_id[label] = nid
        nodes_by_id[nid] = NodeSpec(id=nid, label=label, shape=shape)
        return nid

    for line in (dsl or "").splitlines():
        line = line.strip()
        if not line:
            continue
        parts = _ARROW_RE.split(line)
        # parts alternates: [node0, arrow0, node1, arrow1, node2, ...]
        if len(parts) == 1:
            ensure_node(parts[0])
            continue
        prev_id: str | None = None
        i = 0
        while i < len(parts):
            chunk = parts[i].strip()
            if i == 0:
                prev_id = ensure_node(chunk)
                i += 1
                continue
            arrow = chunk
            style = "dashed" if arrow == "-->" else ("dotted" if arrow == "-.->" else "solid")
            next_raw = parts[i + 1].strip() if i + 1 < len(parts) else ""
            # Check for edge label on source: "API : HTTPS" was in previous chunk?
            # Actually standard DSL: "User{pill} -> API : HTTPS -> Auth?{diamond}"
            # So ": HTTPS" is attached to the target BEFORE the next arrow, or after arrow!
            edge_label = ""
            if next_raw.startswith("|") and "|" in next_raw[1:]:
                lbl_part, rest_part = next_raw[1:].split("|", 1)
                edge_label = lbl_part.strip()
                next_node_raw = rest_part.strip()
            elif next_raw.startswith("[") and "]" in next_raw[1:]:
                lbl_part, rest_part = next_raw[1:].split("]", 1)
                edge_label = lbl_part.strip()
                next_node_raw = rest_part.strip()
            elif " : " in next_raw and "://" not in next_raw:
                left, right = next_raw.split(" : ", 1)
                next_node_raw = left.strip()
                edge_label = right.strip()
            else:
                next_node_raw = next_raw
            target_id = ensure_node(next_node_raw)
            if prev_id is not None:
                edges.append(EdgeSpec(source=prev_id, target=target_id, label=edge_label, style=style))
            prev_id = target_id
            i += 2

    return ChartSpec(
        title=title,
        kind=kind,
        theme=theme,
        layout=layout,
        arrow_style=normalize_arrow_style(arrow_style),
        nodes=list(nodes_by_id.values()),
        edges=edges,
    )


class Chart:
    """Fluent Python API for building and rendering charts and diagrams."""

    def __init__(
        self,
        title: str = "",
        *,
        kind: str = "flowchart",
        theme: str = "light",
        subtitle: str = "",
        arrow_style: str = "curved",
        width: int = 1280,
        height: int = 720,
    ) -> None:
        self.spec = ChartSpec(
            title=title,
            kind=kind,
            theme=theme,
            subtitle=subtitle,
            arrow_style=normalize_arrow_style(arrow_style),
            width=width,
            height=height,
        )

    def layout(self, mode: str) -> Chart:
        self.spec.layout = mode
        return self

    def arrows(self, style: str) -> Chart:
        """Set consistent diagram-wide arrow style ('curved' or 'sharp'/'orthogonal')."""
        self.spec.arrow_style = normalize_arrow_style(style)
        return self

    def theme_override(self, **kwargs: Any) -> Chart:
        self.spec.theme_overrides.update(kwargs)
        return self

    def group(self, group_id: str, label: str, *, color: str = "") -> Chart:
        self.spec.groups.append(GroupSpec(id=group_id, label=label, color=color))
        return self

    def node(
        self,
        node_id: str,
        label: str,
        *,
        shape: str = "rounded",
        subtitle: str = "",
        badge: str = "",
        group: str = "",
        color: str = "",
        x: float | None = None,
        y: float | None = None,
    ) -> Chart:
        self.spec.nodes.append(
            NodeSpec(
                id=node_id,
                label=label,
                shape=shape,
                subtitle=subtitle,
                badge=badge,
                group=group,
                color=color,
                x=x,
                y=y,
            )
        )
        return self

    def edge(
        self,
        source: str,
        target: str,
        *,
        label: str = "",
        style: str = "solid",
        routing: str = "curved",
        color: str = "",
    ) -> Chart:
        self.spec.edges.append(
            EdgeSpec(
                source=source,
                target=target,
                label=label,
                style=style,
                routing=routing,
                color=color,
            )
        )
        return self

    def labels(self, *items: str) -> Chart:
        self.spec.labels = list(items)
        return self

    def series(
        self,
        name: str,
        values: list[float] | None = None,
        *,
        points: list[tuple[float, float]] | None = None,
        color: str = "",
    ) -> Chart:
        self.spec.series.append(
            SeriesSpec(name=name, values=values or [], points=points or [], color=color)
        )
        return self

    def kpi(self, label: str, value: str, *, delta: str = "", trend: str = "flat") -> Chart:
        self.spec.kpis.append(KpiSpec(label=label, value=value, delta=delta, trend=trend))
        return self

    def center(self, text: str) -> Chart:
        self.spec.center_text = text
        return self

    def axes(self, x_label: str = "", y_label: str = "") -> Chart:
        self.spec.x_label = x_label
        self.spec.y_label = y_label
        return self

    def render(
        self,
        fmt: str = "png",
        *,
        scale: int = 2,
        transparent: bool = False,
    ) -> bytes:
        from .renderer import render_chart

        return render_chart(self.spec, output_format=fmt, scale=scale, transparent=transparent)

    def to_svg(self, *, transparent: bool = False) -> str:
        return self.render("svg", scale=1, transparent=transparent).decode("utf-8")

    def to_base64(
        self,
        fmt: str = "png",
        *,
        scale: int = 2,
        transparent: bool = False,
    ) -> str:
        raw = self.render(fmt, scale=scale, transparent=transparent)
        return base64.b64encode(raw).decode("ascii")

    def save(
        self,
        path: str | Path,
        *,
        scale: int = 2,
        transparent: bool = False,
    ) -> Path:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        fmt = "svg" if out.suffix.lower() == ".svg" else "png"
        data = self.render(fmt, scale=scale, transparent=transparent)
        out.write_bytes(data)
        return out


def get_chart_spec_schema() -> dict[str, Any]:
    """Return the full JSON Schema for ChartSpec."""
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "ChartSpec",
        "type": "object",
        "required": ["kind"],
        "properties": {
            "title": {"type": "string"},
            "subtitle": {"type": "string"},
            "kind": {"type": "string", "enum": list(CHART_KINDS)},
            "theme": {
                "type": "string",
                "enum": ["light", "dark", "midnight", "blueprint", "warm", "high_contrast"],
            },
            "layout": {"type": "string", "enum": list(LAYOUT_MODES)},
            "arrow_style": {
                "type": "string",
                "enum": list(ARROW_STYLES),
                "default": "curved",
            },
            "width": {"type": "integer", "minimum": 240, "default": 1280},
            "height": {"type": "integer", "minimum": 180, "default": 720},
            "nodes": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["id", "label"],
                    "properties": {
                        "id": {"type": "string"},
                        "label": {"type": "string"},
                        "shape": {"type": "string", "enum": list(NODE_SHAPES)},
                        "subtitle": {"type": "string"},
                        "badge": {"type": "string"},
                        "group": {"type": "string"},
                        "color": {"type": "string"},
                        "x": {"type": "number"},
                        "y": {"type": "number"},
                    },
                },
            },
            "edges": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["source", "target"],
                    "properties": {
                        "source": {"type": "string"},
                        "target": {"type": "string"},
                        "label": {"type": "string"},
                        "style": {"type": "string", "enum": list(EDGE_STYLES)},
                        "routing": {"type": "string", "enum": list(EDGE_ROUTINGS)},
                        "color": {"type": "string"},
                    },
                },
            },
            "groups": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["id", "label"],
                    "properties": {
                        "id": {"type": "string"},
                        "label": {"type": "string"},
                        "color": {"type": "string"},
                    },
                },
            },
            "labels": {"type": "array", "items": {"type": "string"}},
            "series": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["name"],
                    "properties": {
                        "name": {"type": "string"},
                        "values": {"type": "array", "items": {"type": "number"}},
                        "points": {
                            "type": "array",
                            "items": {
                                "type": "array",
                                "items": {"type": "number"},
                                "minItems": 2,
                                "maxItems": 2,
                            },
                        },
                        "color": {"type": "string"},
                    },
                },
            },
            "kpis": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["label", "value"],
                    "properties": {
                        "label": {"type": "string"},
                        "value": {"type": "string"},
                        "delta": {"type": "string"},
                        "trend": {"type": "string", "enum": ["up", "down", "flat"]},
                    },
                },
            },
            "center_text": {"type": "string"},
            "x_label": {"type": "string"},
            "y_label": {"type": "string"},
        },
    }
