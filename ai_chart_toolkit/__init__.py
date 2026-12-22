from __future__ import annotations

"""
ai-chart-toolkit v2.0.1
Universal diagram, blueprint, and data chart generator for developers and AI agents.
"""

__version__ = "2.0.1"

from .engine import (
    PALETTES,
    generate_circular_gauge,
    generate_circular_rings,
    generate_flowchart,
    generate_hierarchy_chart,
    generate_pie_chart,
)
from .models import (
    CHART_KINDS,
    EDGE_ROUTINGS,
    EDGE_STYLES,
    LAYOUT_MODES,
    NODE_SHAPES,
    Chart,
    ChartSpec,
    EdgeSpec,
    GroupSpec,
    KpiSpec,
    NodeSpec,
    SeriesSpec,
    get_chart_spec_schema,
    parse_quick_dsl,
)
from .renderer import render_chart, render_quick
from .schemas import (
    UNIFIED_TOOL_SCHEMA,
    get_claude_tool_schema,
    get_gemini_tool_schema,
    get_openai_tool_schema,
)
from .themes import THEMES, Theme, get_theme, list_themes
from .tool import execute_chart_tool

__all__ = [
    "__version__",
    "CHART_KINDS",
    "NODE_SHAPES",
    "EDGE_STYLES",
    "EDGE_ROUTINGS",
    "LAYOUT_MODES",
    "Chart",
    "ChartSpec",
    "NodeSpec",
    "EdgeSpec",
    "GroupSpec",
    "SeriesSpec",
    "KpiSpec",
    "Theme",
    "THEMES",
    "list_themes",
    "get_theme",
    "render_chart",
    "render_quick",
    "parse_quick_dsl",
    "get_chart_spec_schema",
    "execute_chart_tool",
    "generate_flowchart",
    "generate_hierarchy_chart",
    "generate_pie_chart",
    "generate_circular_rings",
    "generate_circular_gauge",
    "UNIFIED_TOOL_SCHEMA",
    "get_openai_tool_schema",
    "get_claude_tool_schema",
    "get_gemini_tool_schema",
    "PALETTES",
]
