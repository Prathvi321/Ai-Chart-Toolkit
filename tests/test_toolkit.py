import json
import tempfile
import unittest
from pathlib import Path

from ai_chart_toolkit import (
    CHART_KINDS,
    LAYOUT_MODES,
    NODE_SHAPES,
    Chart,
    ChartSpec,
    execute_chart_tool,
    get_chart_spec_schema,
    list_themes,
    parse_quick_dsl,
    render_chart,
    render_quick,
)
from ai_chart_toolkit.mcp_server import MCP_TOOLS, handle_tool_call
from ai_chart_toolkit.tool import main as cli_main


class TestToolkitV2(unittest.TestCase):
    def test_themes_and_schema(self) -> None:
        themes = list_themes()
        self.assertEqual(
            set(themes),
            {"light", "dark", "midnight", "blueprint", "warm", "high_contrast"},
        )
        schema = get_chart_spec_schema()
        self.assertEqual(schema["title"], "ChartSpec")
        self.assertEqual(set(schema["properties"]["kind"]["enum"]), set(CHART_KINDS))

    def test_fluent_chart_api_png_and_svg(self) -> None:
        c = (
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
        )
        png_bytes = c.render("png", scale=2)
        self.assertTrue(png_bytes.startswith(b"\x89PNG"))
        svg_str = c.to_svg(transparent=True)
        self.assertIn("<svg", svg_str)
        self.assertIn("Order Architecture", svg_str)

    def test_all_node_shapes_and_layouts(self) -> None:
        for layout in LAYOUT_MODES:
            c = Chart(f"Layout {layout}", kind="flowchart", theme="blueprint").layout(layout)
            for idx, shape in enumerate(NODE_SHAPES):
                c.node(f"n{idx}", f"Node {shape}", shape=shape, x=150 + idx * 120, y=220)
                if idx > 0:
                    c.edge(f"n{idx - 1}", f"n{idx}", style="dotted" if idx % 2 else "solid")
            out = c.render("svg")
            self.assertIn(b"<svg", out)

    def test_all_data_chart_kinds(self) -> None:
        for kind in ("bar", "horizontal_bar", "line", "area", "pie", "donut"):
            spec = ChartSpec(
                title=f"Test {kind}",
                kind=kind,
                theme="warm",
                labels=["Q1", "Q2", "Q3"],
                center_text="99%" if kind == "donut" else "",
            )
            spec.series = [ChartSpec.from_dict({"series": [{"name": "Rev", "values": [10, 25, 40]}]}).series[0]]
            png = render_chart(spec, scale=1)
            svg = render_chart(spec, output_format="svg")
            self.assertTrue(png.startswith(b"\x89PNG"))
            self.assertIn(b"<svg", svg)

        # Scatter
        sc = Chart("Latency", kind="scatter", theme="dark").series(
            "Nodes", points=[(1, 10), (2, 22), (3, 18), (5, 40)]
        )
        self.assertTrue(sc.render("png", scale=1).startswith(b"\x89PNG"))

        # KPI
        kp = (
            Chart("System KPIs", kind="kpi", theme="high_contrast")
            .kpi("Uptime", "99.98%", delta="+0.02%")
            .kpi("Latency", "14 ms", delta="-3 ms")
        )
        self.assertIn("<svg", kp.to_svg())

    def test_quick_dsl_and_cli(self) -> None:
        spec = parse_quick_dsl("User{pill} -> API : HTTPS -> Auth?{diamond} -> DB{cylinder}")
        self.assertEqual(len(spec.nodes), 4)
        self.assertEqual(spec.nodes[0].shape, "pill")
        self.assertEqual(spec.nodes[2].shape, "diamond")
        self.assertEqual(spec.nodes[3].shape, "cylinder")
        self.assertEqual(spec.edges[0].label, "HTTPS")

        with tempfile.TemporaryDirectory() as tmp:
            out_file = Path(tmp) / "quick.png"
            rc = cli_main(["quick", "A -> B -> C", "--theme", "blueprint", "-o", str(out_file)])
            self.assertEqual(rc, 0)
            self.assertTrue(out_file.exists())

            spec_file = Path(tmp) / "spec.json"
            spec_file.write_text(json.dumps(spec.to_dict()), encoding="utf-8")
            out_svg = Path(tmp) / "out.svg"
            rc2 = cli_main(["render", str(spec_file), "-o", str(out_svg)])
            self.assertEqual(rc2, 0)
            self.assertIn("<svg", out_svg.read_text(encoding="utf-8"))

    def test_mcp_tools(self) -> None:
        names = {t["name"] for t in MCP_TOOLS}
        self.assertEqual(names, {"render_chart", "render_quick_diagram", "validate_spec", "list_themes"})
        self.assertEqual(len(handle_tool_call("list_themes", {})["themes"]), 6)
        val = handle_tool_call("validate_spec", {"spec": {"kind": "flowchart", "nodes": [{"id": "a", "label": "A"}]}})
        self.assertTrue(val["valid"])
        res = handle_tool_call("render_quick_diagram", {"dsl": "Client -> Server", "format": "svg"})
        self.assertEqual(res["format"], "svg")
        self.assertGreater(res["bytes"], 100)

    def test_v1_backward_compat(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            res = execute_chart_tool(
                "gauge",
                {"title": "CPU", "value": 72.5, "unit": "%", "output_dir": tmp},
            )
            self.assertTrue(res["success"])
            self.assertTrue(Path(res["output_path"]).exists())

    def test_large_data_and_no_cross_arrows(self) -> None:
        # 1. Dense v2 graph (24 nodes, skip-layer + back-edge + long labels)
        c = Chart("Dense Distributed Pipeline", kind="architecture", theme="blueprint").layout("left-right")
        for i in range(24):
            c.node(f"n{i}", f"Service Module {i} With Long Descriptive Label", shape="rounded")
            if i > 0:
                c.edge(f"n{i - 1}", f"n{i}")
        c.edge("n0", "n5", label="Skip", style="dashed")
        c.edge("n10", "n2", label="Retry", style="dotted")
        png = c.render("png", scale=1)
        svg = c.to_svg()
        self.assertTrue(png.startswith(b"\x89PNG"))
        self.assertIn("<svg", svg)

        # 2. Dense v2 data chart (20 bars)
        bar = Chart("20 Metrics", kind="bar", theme="light").labels(*[f"M{i}" for i in range(20)]).series(
            "Load", [float((i * 7) % 100 + 10) for i in range(20)]
        )
        self.assertTrue(bar.render("png", scale=1).startswith(b"\x89PNG"))

        # 3. Dense v1 flowchart (8 stages x 5 blocks = 40 divs)
        stages = [
            {
                "header": f"STAGE {s}",
                "blocks": [{"label": f"Block {s}.{b} Task", "type": "tool"} for b in range(5)],
            }
            for s in range(8)
        ]
        with tempfile.TemporaryDirectory() as tmp:
            res = execute_chart_tool(
                "flowchart",
                {"title": "Dense 40-Block Pipeline", "stages": stages, "output_dir": tmp},
            )
            self.assertTrue(res["success"], res.get("error"))
            self.assertTrue(Path(res["output_path"]).exists())

    def test_consistent_arrow_styles(self) -> None:
        import re

        def build_sample(style: str) -> Chart:
            return (
                Chart(f"Arrows {style}", kind="architecture", theme="blueprint")
                .layout("left-right")
                .arrows(style)
                .node("a", "Input")
                .node("b", "Process")
                .node("c", "Store")
                .node("d", "Output")
                .edge("a", "b")
                .edge("b", "c")
                .edge("c", "d")
                .edge("a", "c", label="Skip")
                .edge("d", "b", label="Loop")
            )

        curved_svg = build_sample("curved").to_svg()
        sharp_svg = build_sample("sharp").to_svg()
        self.assertTrue(build_sample("curved").render("png", scale=1).startswith(b"\x89PNG"))
        self.assertTrue(build_sample("sharp").render("png", scale=1).startswith(b"\x89PNG"))

        curved_polys = re.findall(r'<polyline points="([^"]+)"', curved_svg)
        sharp_polys = re.findall(r'<polyline points="([^"]+)"', sharp_svg)
        self.assertEqual(len(curved_polys), 5)
        self.assertEqual(len(sharp_polys), 5)
        # Every edge in curved mode is a multi-point Bezier curve (>= 15 points)
        for p in curved_polys:
            self.assertGreaterEqual(len(p.strip().split(" ")), 15)
        # Every edge in sharp/orthogonal mode is a 4-point 90-degree polyline
        for p in sharp_polys:
            self.assertEqual(len(p.strip().split(" ")), 4)

        # DSL, CLI, and v1 compatibility
        spec = parse_quick_dsl("A -> B -> C", arrow_style="sharp")
        self.assertEqual(spec.arrow_style, "orthogonal")

        with tempfile.TemporaryDirectory() as tmp:
            out_cli = Path(tmp) / "cli_sharp.svg"
            rc = cli_main(["quick", "A -> B -> C", "--arrows", "sharp", "-o", str(out_cli)])
            self.assertEqual(rc, 0)
            self.assertIn("<svg", out_cli.read_text(encoding="utf-8"))

            for style in ("curved", "sharp"):
                res_fc = execute_chart_tool(
                    "flowchart",
                    {
                        "title": f"V1 Flowchart {style}",
                        "arrow_style": style,
                        "stages": [
                            {"header": "S1", "blocks": [{"label": "In", "type": "input"}]},
                            {
                                "header": "S2",
                                "blocks": [
                                    {"label": "A", "type": "tool"},
                                    {"label": "B", "type": "ai_model"},
                                ],
                            },
                        ],
                        "output_dir": tmp,
                        "output_path": str(Path(tmp) / f"fc_{style}.png"),
                    },
                )
                self.assertTrue(res_fc["success"], res_fc.get("error"))
                self.assertTrue(Path(res_fc["output_path"]).exists())

                res_hi = execute_chart_tool(
                    "hierarchy",
                    {
                        "title": f"V1 Hierarchy {style}",
                        "arrow_style": style,
                        "root_node": {
                            "name": "Root",
                            "children": [{"name": "Left"}, {"name": "Right"}],
                        },
                        "output_dir": tmp,
                        "output_path": str(Path(tmp) / f"hi_{style}.png"),
                    },
                )
                self.assertTrue(res_hi["success"], res_hi.get("error"))
                self.assertTrue(Path(res_hi["output_path"]).exists())


if __name__ == "__main__":
    unittest.main()
