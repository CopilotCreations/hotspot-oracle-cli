"""
Reporter Module

Handles output formatting for hotspot analysis results.
Supports console table output and JSON format.
"""

import json
import sys
from dataclasses import dataclass
from typing import List, Optional, TextIO

from .scorer import ScoringResult, Hotspot
from .callgraph import CallGraph
from .profiler_runner import ProfilingResult


@dataclass
class ReportConfig:
    """Configuration for report output."""
    format: str = "console"  # "console" or "json"
    show_call_graph: bool = False
    show_raw_stats: bool = False
    color_enabled: bool = True
    max_filename_length: int = 40


class ConsoleColors:
    """ANSI color codes for console output."""
    RESET = "\033[0m"
    BOLD = "\033[1m"
    RED = "\033[91m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    BLUE = "\033[94m"
    MAGENTA = "\033[95m"
    CYAN = "\033[96m"
    WHITE = "\033[97m"
    DIM = "\033[2m"


class Reporter:
    """Generates reports from scoring results."""

    def __init__(self, config: Optional[ReportConfig] = None):
        """
        Initialize the reporter.

        Args:
            config: Report configuration.
        """
        self.config = config or ReportConfig()
        self._colors_enabled = self.config.color_enabled and sys.stdout.isatty()

    def _color(self, text: str, color: str) -> str:
        """Apply color to text if colors are enabled.

        Args:
            text: The text to colorize.
            color: ANSI color code to apply.

        Returns:
            The colorized text if colors are enabled, otherwise the original text.
        """
        if self._colors_enabled:
            return f"{color}{text}{ConsoleColors.RESET}"
        return text

    def _truncate(self, text: str, max_length: int) -> str:
        """Truncate text to max length with ellipsis.

        Args:
            text: The text to truncate.
            max_length: Maximum allowed length including ellipsis.

        Returns:
            The original text if within limit, otherwise truncated with '...' suffix.
        """
        if len(text) <= max_length:
            return text
        return text[:max_length - 3] + "..."

    def report(
        self,
        result: ScoringResult,
        call_graph: Optional[CallGraph] = None,
        profiling_result: Optional[ProfilingResult] = None,
        output: Optional[TextIO] = None
    ) -> str:
        """
        Generate a report from scoring results.

        Args:
            result: The scoring result to report.
            call_graph: Optional call graph for additional output.
            profiling_result: Optional profiling result for raw stats.
            output: Optional output stream (defaults to stdout).

        Returns:
            The generated report as a string.
        """
        if self.config.format == "json":
            return self._report_json(result, call_graph, profiling_result, output)
        else:
            return self._report_console(result, call_graph, profiling_result, output)

    def _report_console(
        self,
        result: ScoringResult,
        call_graph: Optional[CallGraph] = None,
        profiling_result: Optional[ProfilingResult] = None,
        output: Optional[TextIO] = None
    ) -> str:
        """Generate console report with colored table output.

        Args:
            result: The scoring result containing hotspots to display.
            call_graph: Optional call graph (not used in console output).
            profiling_result: Optional profiling result (not used in console output).
            output: Optional output stream to write to. Defaults to stdout.

        Returns:
            The formatted console report as a string.
        """
        lines: List[str] = []

        # Header
        lines.append("")
        lines.append(self._color("=" * 80, ConsoleColors.CYAN))
        lines.append(self._color("  PERFORMANCE HOTSPOT ANALYSIS", ConsoleColors.BOLD))
        lines.append(self._color("=" * 80, ConsoleColors.CYAN))
        lines.append("")

        # Summary
        lines.append(self._color("SUMMARY", ConsoleColors.BOLD))
        lines.append(f"  Functions analyzed: {result.total_functions_analyzed}")
        lines.append(f"  Total profiled time: {result.total_profiled_time:.4f}s")
        lines.append(f"  Top hotspots shown: {len(result.hotspots)}")
        lines.append("")

        if not result.hotspots:
            lines.append(self._color("  No significant hotspots detected.", ConsoleColors.GREEN))
            lines.append("")
        else:
            # Hotspots table
            lines.append(self._color("TOP HOTSPOTS (by impact score)", ConsoleColors.BOLD))
            lines.append("")

            # Table header
            header = f"{'#':<3} {'Score':<10} {'CumTime':<10} {'Calls':<10} {'Function':<30} {'Location'}"
            lines.append(self._color(header, ConsoleColors.DIM))
            lines.append("-" * 80)

            for i, hotspot in enumerate(result.hotspots, 1):
                score_str = f"{hotspot.impact_score:.4f}"
                cumtime_str = f"{hotspot.metrics.cumtime:.4f}s"
                calls_str = f"{hotspot.metrics.call_count:,}"
                func_str = self._truncate(hotspot.function_name, 28)
                location = self._truncate(f"{hotspot.filename}:{hotspot.lineno}", 30)

                # Color code by impact
                if i <= 3:
                    score_color = ConsoleColors.RED
                elif i <= 6:
                    score_color = ConsoleColors.YELLOW
                else:
                    score_color = ConsoleColors.WHITE

                line = f"{i:<3} {self._color(score_str, score_color):<10} {cumtime_str:<10} {calls_str:<10} {func_str:<30} {location}"
                lines.append(line)

            lines.append("")

            # Detailed analysis
            lines.append(self._color("DETAILED ANALYSIS", ConsoleColors.BOLD))
            lines.append("")

            for i, hotspot in enumerate(result.hotspots[:5], 1):
                lines.append(self._color(f"#{i} {hotspot.function_name}", ConsoleColors.CYAN))
                lines.append(f"    Location: {hotspot.filename}:{hotspot.lineno}")
                lines.append(f"    Impact Score: {self._color(f'{hotspot.impact_score:.4f}', ConsoleColors.YELLOW)}")
                lines.append(f"    Why it matters: {hotspot.why_it_matters}")
                lines.append("")
                lines.append(f"    {self._color('Optimization suggestion:', ConsoleColors.GREEN)} [{hotspot.optimization_category.value}]")
                lines.append(f"    {hotspot.optimization_suggestion}")
                lines.append("")

                # Metrics breakdown
                lines.append(f"    {self._color('Metrics:', ConsoleColors.DIM)}")
                m = hotspot.metrics
                lines.append(f"      - Cumulative time: {m.cumtime:.4f}s (total: {m.tottime:.4f}s)")
                lines.append(f"      - Call count: {m.call_count:,}")
                lines.append(f"      - Fan out: {m.fan_out} | Fan in: {m.fan_in}")
                if m.has_io:
                    lines.append(f"      - {self._color('Contains I/O operations', ConsoleColors.YELLOW)}")
                if m.has_recursion:
                    lines.append(f"      - {self._color('Contains recursion', ConsoleColors.YELLOW)}")
                if m.is_public:
                    lines.append(f"      - Public API function")
                lines.append("")
                lines.append("-" * 40)
                lines.append("")

        # Footer
        lines.append(self._color("=" * 80, ConsoleColors.CYAN))
        lines.append("")

        report_text = "\n".join(lines)

        if output:
            output.write(report_text)
        else:
            print(report_text)

        return report_text

    def _report_json(
        self,
        result: ScoringResult,
        call_graph: Optional[CallGraph] = None,
        profiling_result: Optional[ProfilingResult] = None,
        output: Optional[TextIO] = None
    ) -> str:
        """Generate JSON report with structured data.

        Args:
            result: The scoring result containing hotspots to serialize.
            call_graph: Optional call graph to include if show_call_graph is enabled.
            profiling_result: Optional profiling result to include if show_raw_stats is enabled.
            output: Optional output stream to write to. Defaults to stdout.

        Returns:
            The formatted JSON report as a string.
        """
        report_data = {
            "summary": {
                "total_functions_analyzed": result.total_functions_analyzed,
                "total_profiled_time": result.total_profiled_time,
                "hotspots_count": len(result.hotspots),
            },
            "hotspots": [h.to_dict() for h in result.hotspots],
            "weights_used": result.weights_used.to_dict(),
        }

        if self.config.show_call_graph and call_graph:
            report_data["call_graph"] = {
                "edges": call_graph.edges,
                "modules": list(call_graph.modules),
                "function_count": len(call_graph.functions),
            }

        if self.config.show_raw_stats and profiling_result:
            report_data["raw_profiler_stats"] = profiling_result.to_dict()

        report_text = json.dumps(report_data, indent=2, default=str)

        if output:
            output.write(report_text)
        else:
            print(report_text)

        return report_text


def generate_report(
    result: ScoringResult,
    format: str = "console",
    call_graph: Optional[CallGraph] = None,
    profiling_result: Optional[ProfilingResult] = None,
    show_call_graph: bool = False,
    show_raw_stats: bool = False,
    output: Optional[TextIO] = None
) -> str:
    """
    Main entry point for generating reports.

    Args:
        result: Scoring result to report.
        format: Output format ("console" or "json").
        call_graph: Optional call graph for additional output.
        profiling_result: Optional profiling result for raw stats.
        show_call_graph: Whether to include call graph in output.
        show_raw_stats: Whether to include raw profiler stats.
        output: Optional output stream.

    Returns:
        The generated report as a string.
    """
    config = ReportConfig(
        format=format,
        show_call_graph=show_call_graph,
        show_raw_stats=show_raw_stats,
    )
    reporter = Reporter(config)
    return reporter.report(result, call_graph, profiling_result, output)
