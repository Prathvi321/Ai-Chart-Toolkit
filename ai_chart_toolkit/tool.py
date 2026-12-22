from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

from .engine import (
    generate_circular_gauge,
    generate_circular_rings,
    generate_flowchart,
    generate_hierarchy_chart,
    generate_pie_chart,
)
from .models import ChartSpec, get_chart_spec_schema, parse_quick_dsl
from .renderer import render_chart


def _sanitize_filename(title: str, chart_type: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9]+", "_", title.lower()).strip("_")
    if not clean:
        clean = f"ai_chart_{chart_type}"
    return f"{clean[:60]}.png"


def execute_chart_tool(chart_type: str, params: dict[str, Any]) -> dict[str, Any]:
    """
    Universal execution wrapper for v1 and v2 chart generation.
    Supports legacy v1 payloads (stages, root_node, metrics, value) and v2 ChartSpec payloads.
    """
    try:
        ctype = (chart_type or params.get("chart_type") or params.get("kind") or "").strip().lower()
        title = str(params.get("title", "AI Visual Diagram"))
        output_dir = str(params.get("output_dir", os.path.join(os.getcwd(), "output")))
        os.makedirs(output_dir, exist_ok=True)
        out_path = str(params.get("output_path") or os.path.join(output_dir, _sanitize_filename(title, ctype)))

        # If v2 nodes/series/kpis are provided, route through v2 renderer
        if any(k in params for k in ("nodes", "series", "kpis")) or ctype in {
            "architecture",
            "mindmap",
            "timeline",
            "bar",
            "horizontal_bar",
            "line",
            "area",
            "scatter",
            "kpi",
        }:
            spec_dict = dict(params)
            spec_dict["kind"] = ctype or "flowchart"
            fmt = "svg" if out_path.lower().endswith(".svg") else "png"
            data = render_chart(spec_dict, output_format=fmt, scale=int(params.get("scale", 2)))
            Path(out_path).parent.mkdir(parents=True, exist_ok=True)
            Path(out_path).write_bytes(data)
            return {
                "success": True,
                "chart_type": spec_dict["kind"],
                "title": title,
                "output_path": out_path,
                "absolute_path": os.path.abspath(out_path),
                "file_size_bytes": len(data),
            }

        theme = str(params.get("theme", "default"))
        arrow_style = str(params.get("arrow_style", params.get("arrows", "curved")))
        if ctype == "flowchart":
            stages = params.get("stages", [])
            if not stages:
                return {"success": False, "error": "Missing required 'stages' list for flowchart."}
            res_path = generate_flowchart(
                title=title,
                subtitle=params.get("subtitle", ""),
                stages=stages,
                output_path=out_path,
                theme=theme,
                arrow_style=arrow_style,
            ) or out_path
        elif ctype == "hierarchy":
            root_node = params.get("root_node")
            if not root_node:
                return {"success": False, "error": "Missing required 'root_node' object for hierarchy."}
            res_path = generate_hierarchy_chart(
                title=title,
                root_node=root_node,
                subtitle=params.get("subtitle", ""),
                output_path=out_path,
                theme=theme,
                arrow_style=arrow_style,
            ) or out_path
        elif ctype in ("donut", "pie"):
            data_list = params.get("data", [])
            if not data_list:
                return {"success": False, "error": f"Missing required 'data' list for {ctype}."}
            res_path = generate_pie_chart(
                title=title,
                data=data_list,
                subtitle=params.get("subtitle", ""),
                is_donut=(ctype == "donut"),
                center_text=params.get("center_text", ""),
                center_sub=params.get("center_sub", ""),
                output_path=out_path,
                theme=theme,
            ) or out_path
        elif ctype == "rings":
            metrics = params.get("metrics", [])
            if not metrics:
                return {"success": False, "error": "Missing required 'metrics' list for rings."}
            res_path = generate_circular_rings(
                title=title,
                metrics=metrics,
                subtitle=params.get("subtitle", ""),
                output_path=out_path,
                theme=theme,
            ) or out_path
        elif ctype == "gauge":
            if "value" not in params:
                return {"success": False, "error": "Missing required 'value' for gauge."}
            res_path = generate_circular_gauge(
                title=title,
                value=float(params["value"]),
                min_val=float(params.get("min_val", 0)),
                max_val=float(params.get("max_val", 100)),
                unit=params.get("unit", ""),
                subtitle=params.get("subtitle", ""),
                output_path=out_path,
                theme=theme,
            ) or out_path
        else:
            return {"success": False, "error": f"Unsupported chart_type: '{ctype}'."}

        return {
            "success": True,
            "chart_type": ctype,
            "title": title,
            "output_path": res_path,
            "absolute_path": os.path.abspath(res_path),
            "file_size_bytes": os.path.getsize(res_path),
        }
    except Exception as exc:
        return {"success": False, "error": str(exc)}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ai-chart", description="ai-chart-toolkit v2.0.2 CLI")
    sub = parser.add_subparsers(dest="command")

    p_quick = sub.add_parser("quick", help="Render diagram from arrow DSL")
    p_quick.add_argument("dsl", help="Arrow DSL, e.g. 'User{pill} -> API -> DB{cylinder}'")
    p_quick.add_argument("--title", default="")
    p_quick.add_argument("--kind", default="flowchart")
    p_quick.add_argument("--theme", default="blueprint")
    p_quick.add_argument("--layout", default="left-right")
    p_quick.add_argument(
        "--arrows",
        default="curved",
        choices=["curved", "sharp", "orthogonal"],
        help="Consistent arrow style for the entire diagram",
    )
    p_quick.add_argument("--scale", type=int, default=2)
    p_quick.add_argument("--transparent", action="store_true")
    p_quick.add_argument("-o", "--output", default="diagram.png")

    p_render = sub.add_parser("render", help="Render from ChartSpec JSON file or '-' for stdin")
    p_render.add_argument("spec_path", help="Path to JSON spec file or '-' for stdin")
    p_render.add_argument("-o", "--output", default="chart.png")
    p_render.add_argument("--theme", default="")
    p_render.add_argument(
        "--arrows",
        default="",
        choices=["", "curved", "sharp", "orthogonal"],
        help="Override arrow style for the entire diagram",
    )
    p_render.add_argument("--scale", type=int, default=2)
    p_render.add_argument("--format", dest="fmt", default="")
    p_render.add_argument("--transparent", action="store_true")

    sub.add_parser("schema", help="Print ChartSpec JSON Schema")
    return parser


def main(argv: list[str] | None = None) -> int:
    args_list = sys.argv[1:] if argv is None else argv

    # Legacy v1 direct JSON invocation: ai-chart '{"chart_type": "gauge", ...}'
    if args_list and args_list[0].lstrip().startswith("{"):
        payload = json.loads(args_list[0])
        ctype = str(payload.pop("chart_type", payload.pop("kind", "")))
        res = execute_chart_tool(ctype, payload)
        print(json.dumps(res, indent=2))
        return 0 if res.get("success") else 1

    parser = _build_parser()
    ns = parser.parse_args(args_list)

    if ns.command == "schema":
        print(json.dumps(get_chart_spec_schema(), indent=2))
        return 0

    if ns.command == "quick":
        spec = parse_quick_dsl(
            ns.dsl,
            title=ns.title,
            kind=ns.kind,
            theme=ns.theme,
            layout=ns.layout,
            arrow_style=ns.arrows,
        )
        fmt = "svg" if ns.output.lower().endswith(".svg") else "png"
        data = render_chart(spec, output_format=fmt, scale=ns.scale, transparent=ns.transparent)
        out = Path(ns.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
        print(str(out))
        return 0

    if ns.command == "render":
        raw_text = sys.stdin.read() if ns.spec_path == "-" else Path(ns.spec_path).read_text(encoding="utf-8")
        spec_dict = json.loads(raw_text)
        if ns.theme:
            spec_dict["theme"] = ns.theme
        if ns.arrows:
            spec_dict["arrow_style"] = ns.arrows
        spec = ChartSpec.from_dict(spec_dict)
        fmt = ns.fmt or ("svg" if ns.output.lower().endswith(".svg") else "png")
        data = render_chart(spec, output_format=fmt, scale=ns.scale, transparent=ns.transparent)
        out = Path(ns.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
        print(str(out))
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
