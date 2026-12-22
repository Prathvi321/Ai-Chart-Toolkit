# ai-chart-toolkit

**Website & Live Docs:** https://ai-chart-tool.netlify.app/  
**PyPI:** https://pypi.org/project/ai-chart-toolkit/  
**GitHub:** https://github.com/Prathvi321/Ai-Chart-Toolkit

Universal diagram, blueprint, and data chart generator built for **both developers/users and AI agents** (Claude, Gemini, Codex, Ollama, Cursor, and custom pipelines). Zero bloat—only `Pillow` is required; the CLI, MCP server, REST API, and SVG exporter all run on Python's standard library.

## What's New in v2.0.0

- **12 chart & diagram kinds:** `flowchart`, `architecture`, `mindmap`, `timeline`, `bar`, `horizontal_bar`, `line`, `area`, `pie`, `donut`, `scatter`, and `kpi`.
- **Flexible graph rendering:** 8 node shapes (`rounded`, `rect`, `pill`, `diamond`, `circle`, `hexagon`, `cylinder`, `note`), 3 edge styles (`solid`, `dashed`, `dotted`), 3 routing modes (`curved`, `orthogonal`, `straight`), group containers, badges, subtitles, and 6 layout modes (`top-down`, `left-right`, `radial`, `grid`, `timeline`, `manual`).
- **Retina PNG + Vector SVG + Base64:** Supersampled `1x–4x` high-DPI rendering, transparent backgrounds, and zero-dependency SVG output.
- **6 built-in themes + live overrides:** `light`, `dark`, `midnight`, `blueprint`, `warm`, `high_contrast`.
- **Packaging:** MIT license metadata, Python `>=3.10` + 3.13 classifiers, automatic subpackage & nested asset discovery, `py.typed` marker, dev extras, and `ruff`/`mypy`/`pytest` config.

## Quick Start (Developers & Users)

### 1. Fluent Python API

```python
from ai_chart_toolkit import Chart

(
    Chart("Order Architecture", kind="architecture", theme="midnight")
    .layout("left-right")
    .group("backend", "Backend Cluster")
    .node("web", "Web Client", shape="pill", subtitle="Next.js")
    .node("gw", "API Gateway", shape="hexagon", badge="JWT")
    .node("svc", "Order Service", shape="rounded", group="backend")
    .node("db", "PostgreSQL", shape="cylinder", group="backend")
    .edge("web", "gw", label="HTTPS")
    .edge("gw", "svc", label="gRPC", style="dashed")
    .edge("svc", "db", label="SQL", routing="orthogonal")
    .save("architecture.png")
)
```

### 2. One-Line CLI (`ai-chart`)

```bash
# Quick arrow DSL
ai-chart quick "User{pill} -> API : HTTPS -> Auth?{diamond} -> DB{cylinder}" \
  --title "Auth Flow" --theme blueprint -o auth_flow.png

# Full JSON spec (file or stdin)
ai-chart render spec.json -o chart.png --theme dark --scale 2

# Export JSON Schema for LLM structured outputs
ai-chart schema
```

## Quick Start (AI Agents)

### MCP Server (`ai-chart-mcp`)

Add to your MCP client config (Claude Desktop, Cursor, Gemini CLI, etc.):

```json
{
  "mcpServers": {
    "ai-chart-toolkit": {
      "command": "ai-chart-mcp"
    }
  }
}
```

Exposed MCP tools: `render_chart`, `render_quick_diagram`, `validate_spec`, `list_themes`.

### REST API (`ai-chart-api`)

```bash
ai-chart-api --host 127.0.0.1 --port 8765 --api-key YOUR_SECRET
```

- `GET /health` — server status and version
- `GET /themes` — available theme names
- `GET /schema` — full `ChartSpec` JSON Schema
- `POST /render` — accepts a `ChartSpec` JSON body; returns binary image or `{"data_base64": "..."}` when `"base64": true`
- `POST /quick` — accepts `{"dsl": "A -> B -> C", "theme": "midnight"}`

## Development & Publishing

```bash
pip install -e ".[dev]"
pytest
ruff check .
mypy ai_chart_toolkit
python -m build
```
