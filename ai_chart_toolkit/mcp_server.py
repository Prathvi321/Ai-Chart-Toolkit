from __future__ import annotations

import base64
import json
import sys
from pathlib import Path
from typing import Any

from .models import ChartSpec, get_chart_spec_schema, parse_quick_dsl
from .renderer import render_chart
from .themes import list_themes

MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "render_chart",
        "description": "Render a full ChartSpec JSON object into PNG or SVG (returns file path and/or base64).",
        "inputSchema": {
            "type": "object",
            "required": ["spec"],
            "properties": {
                "spec": get_chart_spec_schema(),
                "format": {"type": "string", "enum": ["png", "svg"], "default": "png"},
                "scale": {"type": "integer", "minimum": 1, "maximum": 4, "default": 2},
                "transparent": {"type": "boolean", "default": False},
                "output_path": {"type": "string"},
            },
        },
    },
    {
        "name": "render_quick_diagram",
        "description": "Render a diagram from compact arrow DSL (e.g., 'User{pill} -> API -> DB{cylinder}').",
        "inputSchema": {
            "type": "object",
            "required": ["dsl"],
            "properties": {
                "dsl": {"type": "string"},
                "title": {"type": "string", "default": ""},
                "kind": {"type": "string", "default": "flowchart"},
                "theme": {"type": "string", "default": "blueprint"},
                "layout": {"type": "string", "default": "left-right"},
                "arrow_style": {
                    "type": "string",
                    "enum": ["curved", "sharp", "orthogonal"],
                    "default": "curved",
                },
                "format": {"type": "string", "enum": ["png", "svg"], "default": "png"},
                "scale": {"type": "integer", "default": 2},
                "output_path": {"type": "string"},
            },
        },
    },
    {
        "name": "validate_spec",
        "description": "Validate a ChartSpec JSON object and return any schema or graph errors.",
        "inputSchema": {
            "type": "object",
            "required": ["spec"],
            "properties": {"spec": {"type": "object"}},
        },
    },
    {
        "name": "list_themes",
        "description": "List all available built-in themes in ai-chart-toolkit.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def _resolve_safe_output_path(raw_path: str, output_dir: Path | None = None) -> Path:
    """Resolve output_path inside the allowed output_dir, rejecting path traversal."""
    base_dir = (output_dir or Path.cwd()).resolve()
    candidate = Path(raw_path)
    resolved = candidate.resolve() if candidate.is_absolute() else (base_dir / candidate).resolve()
    if not resolved.is_relative_to(base_dir):
        raise ValueError(f"output_path '{raw_path}' escapes allowed output directory '{base_dir}'.")
    return resolved


def handle_tool_call(
    name: str,
    arguments: dict[str, Any],
    *,
    output_dir: Path | None = None,
) -> dict[str, Any]:
    """Execute one MCP tool call and return structured JSON content."""
    if name == "list_themes":
        return {"themes": list_themes()}

    if name == "validate_spec":
        spec = ChartSpec.from_dict(arguments.get("spec", {}))
        errors = spec.validate()
        return {"valid": len(errors) == 0, "errors": errors}

    if name == "render_quick_diagram":
        dsl = str(arguments.get("dsl", ""))
        spec = parse_quick_dsl(
            dsl,
            title=str(arguments.get("title", "")),
            kind=str(arguments.get("kind", "flowchart")),
            theme=str(arguments.get("theme", "blueprint")),
            layout=str(arguments.get("layout", "left-right")),
            arrow_style=str(arguments.get("arrow_style", arguments.get("arrows", "curved"))),
        )
        fmt = str(arguments.get("format", "png")).lower()
        data = render_chart(
            spec,
            output_format=fmt,
            scale=int(arguments.get("scale", 2)),
        )
        out_path = arguments.get("output_path")
        resolved_out: Path | None = None
        if out_path:
            resolved_out = _resolve_safe_output_path(str(out_path), output_dir)
            resolved_out.parent.mkdir(parents=True, exist_ok=True)
            resolved_out.write_bytes(data)
        return {
            "format": fmt,
            "bytes": len(data),
            "output_path": str(resolved_out) if resolved_out else None,
            "data_base64": base64.b64encode(data).decode("ascii"),
        }

    if name == "render_chart":
        spec_dict = arguments.get("spec", arguments)
        fmt = str(arguments.get("format", "png")).lower()
        data = render_chart(
            spec_dict,
            output_format=fmt,
            scale=int(arguments.get("scale", 2)),
            transparent=bool(arguments.get("transparent", False)),
        )
        out_path = arguments.get("output_path")
        resolved_out: Path | None = None
        if out_path:
            resolved_out = _resolve_safe_output_path(str(out_path), output_dir)
            resolved_out.parent.mkdir(parents=True, exist_ok=True)
            resolved_out.write_bytes(data)
        return {
            "format": fmt,
            "bytes": len(data),
            "output_path": str(resolved_out) if resolved_out else None,
            "data_base64": base64.b64encode(data).decode("ascii"),
        }

    raise ValueError(f"Unknown MCP tool: {name}")


def main(argv: list[str] | None = None) -> int:
    """Run stdio JSON-RPC 2.0 MCP server."""
    import argparse

    parser = argparse.ArgumentParser(prog="ai-chart-mcp", description="ai-chart-toolkit MCP server")
    parser.add_argument(
        "--output-dir",
        default="",
        help="Allowed root directory for output_path writes (defaults to current working directory)",
    )
    ns, _ = parser.parse_known_args(argv)
    allowed_dir = Path(ns.output_dir).resolve() if ns.output_dir else Path.cwd().resolve()

    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        req_id: Any = None
        try:
            req = json.loads(line)
            req_id = req.get("id")
            method = req.get("method", "")
            params = req.get("params", {}) or {}

            if method == "initialize":
                result: Any = {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "ai-chart-toolkit", "version": "2.0.2"},
                }
            elif method == "tools/list":
                result = {"tools": MCP_TOOLS}
            elif method == "tools/call":
                tool_name = str(params.get("name", ""))
                tool_args = params.get("arguments", {}) or {}
                payload = handle_tool_call(tool_name, tool_args, output_dir=allowed_dir)
                result = {"content": [{"type": "text", "text": json.dumps(payload)}]}
            elif method == "notifications/initialized":
                continue
            else:
                result = {}

            resp = {"jsonrpc": "2.0", "id": req_id, "result": result}
        except Exception as exc:
            resp = {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32000, "message": str(exc)}}

        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
