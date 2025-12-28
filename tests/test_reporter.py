"""
Tests for the reporter module.
"""

import io
import json
import sys
import unittest
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.reporter import (
    ReportConfig,
    ConsoleColors,
    Reporter,
    generate_report,
)
from src.scorer import (
    ScoringResult,
    ScoringWeights,
    Hotspot,
    MetricBreakdown,
    OptimizationCategory,
)
from src.callgraph import CallGraph, FunctionNode, FunctionType
from src.profiler_runner import ProfilingResult, FunctionStats


class TestReportConfig(unittest.TestCase):
    """Tests for ReportConfig dataclass."""

    def test_default_config(self):
        """Test default configuration values."""
        config = ReportConfig()
        
        self.assertEqual(config.format, "console")
        self.assertFalse(config.show_call_graph)
        self.assertFalse(config.show_raw_stats)
        self.assertTrue(config.color_enabled)
        self.assertEqual(config.max_filename_length, 40)

    def test_custom_config(self):
        """Test custom configuration values."""
        config = ReportConfig(
            format="json",
            show_call_graph=True,
            show_raw_stats=True,
        )
        
        self.assertEqual(config.format, "json")
        self.assertTrue(config.show_call_graph)
        self.assertTrue(config.show_raw_stats)


class TestConsoleColors(unittest.TestCase):
    """Tests for ConsoleColors class."""

    def test_color_codes_exist(self):
        """Test that all color codes are defined."""
        self.assertTrue(hasattr(ConsoleColors, "RESET"))
        self.assertTrue(hasattr(ConsoleColors, "BOLD"))
        self.assertTrue(hasattr(ConsoleColors, "RED"))
        self.assertTrue(hasattr(ConsoleColors, "GREEN"))
        self.assertTrue(hasattr(ConsoleColors, "YELLOW"))
        self.assertTrue(hasattr(ConsoleColors, "BLUE"))
        self.assertTrue(hasattr(ConsoleColors, "CYAN"))

    def test_color_codes_are_strings(self):
        """Test that color codes are ANSI escape strings."""
        self.assertIsInstance(ConsoleColors.RESET, str)
        self.assertTrue(ConsoleColors.RESET.startswith("\033["))


class TestReporter(unittest.TestCase):
    """Tests for Reporter class."""

    def setUp(self):
        """Set up test fixtures."""
        self.scoring_result = ScoringResult(
            hotspots=[
                Hotspot(
                    function_name="test_func",
                    qualified_name="module.test_func",
                    filename="test.py",
                    lineno=10,
                    impact_score=5.5,
                    metrics=MetricBreakdown(
                        cumtime=1.0,
                        tottime=0.5,
                        call_count=100,
                        fan_out=3,
                        is_public=True,
                    ),
                    optimization_category=OptimizationCategory.CACHING,
                    optimization_suggestion="Consider caching results",
                    why_it_matters="High call count",
                ),
                Hotspot(
                    function_name="another_func",
                    qualified_name="module.another_func",
                    filename="test.py",
                    lineno=50,
                    impact_score=2.5,
                    metrics=MetricBreakdown(
                        cumtime=0.5,
                        tottime=0.2,
                        call_count=50,
                        has_io=True,
                    ),
                    optimization_category=OptimizationCategory.IO,
                    optimization_suggestion="Optimize I/O",
                    why_it_matters="Contains I/O operations",
                ),
            ],
            weights_used=ScoringWeights(),
            total_functions_analyzed=50,
            total_profiled_time=10.5,
        )

    def test_reporter_init_default_config(self):
        """Test reporter initialization with default config."""
        reporter = Reporter()
        
        self.assertIsNotNone(reporter.config)
        self.assertEqual(reporter.config.format, "console")

    def test_reporter_init_custom_config(self):
        """Test reporter initialization with custom config."""
        config = ReportConfig(format="json")
        reporter = Reporter(config)
        
        self.assertEqual(reporter.config.format, "json")

    def test_truncate_short_text(self):
        """Test truncation of short text."""
        reporter = Reporter()
        
        result = reporter._truncate("short", 10)
        
        self.assertEqual(result, "short")

    def test_truncate_long_text(self):
        """Test truncation of long text."""
        reporter = Reporter()
        
        result = reporter._truncate("this is a very long text", 10)
        
        self.assertEqual(len(result), 10)
        self.assertTrue(result.endswith("..."))

    def test_color_disabled(self):
        """Test color application when disabled."""
        config = ReportConfig(color_enabled=False)
        reporter = Reporter(config)
        reporter._colors_enabled = False
        
        result = reporter._color("text", ConsoleColors.RED)
        
        self.assertEqual(result, "text")

    def test_console_report_format(self):
        """Test console report generation."""
        config = ReportConfig(format="console", color_enabled=False)
        reporter = Reporter(config)
        output = io.StringIO()
        
        report = reporter.report(self.scoring_result, output=output)
        
        self.assertIn("PERFORMANCE HOTSPOT ANALYSIS", report)
        self.assertIn("SUMMARY", report)
        self.assertIn("TOP HOTSPOTS", report)
        self.assertIn("test_func", report)
        self.assertIn("50", report)  # total functions

    def test_console_report_shows_metrics(self):
        """Test that console report shows metric details."""
        config = ReportConfig(format="console", color_enabled=False)
        reporter = Reporter(config)
        
        report = reporter.report(self.scoring_result)
        
        self.assertIn("Cumulative time", report)
        self.assertIn("Call count", report)

    def test_console_report_shows_optimization_suggestions(self):
        """Test that console report shows optimization suggestions."""
        config = ReportConfig(format="console", color_enabled=False)
        reporter = Reporter(config)
        
        report = reporter.report(self.scoring_result)
        
        self.assertIn("Optimization suggestion", report)
        self.assertIn("caching", report)

    def test_json_report_format(self):
        """Test JSON report generation."""
        config = ReportConfig(format="json")
        reporter = Reporter(config)
        output = io.StringIO()
        
        report = reporter.report(self.scoring_result, output=output)
        
        # Should be valid JSON
        data = json.loads(report)
        
        self.assertIn("summary", data)
        self.assertIn("hotspots", data)
        self.assertEqual(len(data["hotspots"]), 2)

    def test_json_report_includes_weights(self):
        """Test that JSON report includes scoring weights."""
        config = ReportConfig(format="json")
        reporter = Reporter(config)
        
        report = reporter.report(self.scoring_result)
        data = json.loads(report)
        
        self.assertIn("weights_used", data)

    def test_json_report_with_call_graph(self):
        """Test JSON report with call graph included."""
        config = ReportConfig(format="json", show_call_graph=True)
        reporter = Reporter(config)
        
        call_graph = CallGraph()
        call_graph.modules.add("test")
        call_graph.edges.append(("a", "b"))
        
        report = reporter.report(self.scoring_result, call_graph=call_graph)
        data = json.loads(report)
        
        self.assertIn("call_graph", data)
        self.assertIn("edges", data["call_graph"])

    def test_json_report_with_raw_stats(self):
        """Test JSON report with raw profiler stats included."""
        config = ReportConfig(format="json", show_raw_stats=True)
        reporter = Reporter(config)
        
        profiling = ProfilingResult(
            success=True,
            stats={"key": FunctionStats(
                filename="t.py", lineno=1, function_name="f",
                ncalls=10, tottime=0.1, cumtime=0.2
            )},
            total_time=0.2,
        )
        
        report = reporter.report(self.scoring_result, profiling_result=profiling)
        data = json.loads(report)
        
        self.assertIn("raw_profiler_stats", data)

    def test_empty_hotspots_report(self):
        """Test report with no hotspots."""
        empty_result = ScoringResult(
            hotspots=[],
            weights_used=ScoringWeights(),
            total_functions_analyzed=0,
            total_profiled_time=0.0,
        )
        config = ReportConfig(format="console", color_enabled=False)
        reporter = Reporter(config)
        
        report = reporter.report(empty_result)
        
        self.assertIn("No significant hotspots", report)


class TestGenerateReport(unittest.TestCase):
    """Tests for generate_report function."""

    def setUp(self):
        """Set up test fixtures."""
        self.scoring_result = ScoringResult(
            hotspots=[
                Hotspot(
                    function_name="test_func",
                    qualified_name="module.test_func",
                    filename="test.py",
                    lineno=10,
                    impact_score=5.5,
                    metrics=MetricBreakdown(),
                    optimization_category=OptimizationCategory.ALGORITHMIC,
                    optimization_suggestion="Optimize algorithm",
                    why_it_matters="Hot path",
                ),
            ],
            weights_used=ScoringWeights(),
            total_functions_analyzed=10,
            total_profiled_time=1.0,
        )

    def test_generate_report_console(self):
        """Test generating console report."""
        output = io.StringIO()
        
        report = generate_report(
            self.scoring_result,
            format="console",
            output=output,
        )
        
        self.assertIn("PERFORMANCE HOTSPOT ANALYSIS", report)

    def test_generate_report_json(self):
        """Test generating JSON report."""
        output = io.StringIO()
        
        report = generate_report(
            self.scoring_result,
            format="json",
            output=output,
        )
        
        # Should be valid JSON
        data = json.loads(report)
        self.assertIn("hotspots", data)

    def test_generate_report_with_options(self):
        """Test generating report with all options."""
        call_graph = CallGraph()
        profiling = ProfilingResult(success=True)
        
        report = generate_report(
            self.scoring_result,
            format="json",
            call_graph=call_graph,
            profiling_result=profiling,
            show_call_graph=True,
            show_raw_stats=True,
        )
        
        data = json.loads(report)
        self.assertIn("call_graph", data)
        self.assertIn("raw_profiler_stats", data)


class TestReportContent(unittest.TestCase):
    """Tests for specific report content elements."""

    def test_report_summary_accuracy(self):
        """Test that report summary reflects actual data."""
        result = ScoringResult(
            hotspots=[],
            weights_used=ScoringWeights(),
            total_functions_analyzed=42,
            total_profiled_time=3.14159,
        )
        
        report = generate_report(result, format="json")
        data = json.loads(report)
        
        self.assertEqual(data["summary"]["total_functions_analyzed"], 42)
        self.assertAlmostEqual(data["summary"]["total_profiled_time"], 3.14159)

    def test_report_hotspot_ordering(self):
        """Test that hotspots are ordered correctly in report."""
        hotspots = [
            Hotspot(
                function_name=f"func_{i}",
                qualified_name=f"m.func_{i}",
                filename="t.py",
                lineno=i,
                impact_score=float(10 - i),  # Descending scores
                metrics=MetricBreakdown(),
                optimization_category=OptimizationCategory.UNKNOWN,
                optimization_suggestion="",
                why_it_matters="",
            )
            for i in range(5)
        ]
        
        result = ScoringResult(
            hotspots=hotspots,
            weights_used=ScoringWeights(),
            total_functions_analyzed=5,
            total_profiled_time=1.0,
        )
        
        report = generate_report(result, format="json")
        data = json.loads(report)
        
        # First hotspot should have highest score
        self.assertEqual(data["hotspots"][0]["impact_score"], 10.0)
        self.assertEqual(data["hotspots"][4]["impact_score"], 6.0)


class TestReporterEdgeCases(unittest.TestCase):
    """Tests for edge cases in reporter."""

    def test_very_long_function_name(self):
        """Test handling of very long function names."""
        long_name = "a" * 100
        hotspot = Hotspot(
            function_name=long_name,
            qualified_name=f"module.{long_name}",
            filename="test.py",
            lineno=1,
            impact_score=1.0,
            metrics=MetricBreakdown(),
            optimization_category=OptimizationCategory.UNKNOWN,
            optimization_suggestion="",
            why_it_matters="",
        )
        result = ScoringResult(
            hotspots=[hotspot],
            weights_used=ScoringWeights(),
            total_functions_analyzed=1,
            total_profiled_time=1.0,
        )
        
        config = ReportConfig(format="console", color_enabled=False)
        reporter = Reporter(config)
        
        # Should not raise an error
        report = reporter.report(result)
        self.assertIsInstance(report, str)

    def test_special_characters_in_names(self):
        """Test handling of special characters in names."""
        hotspot = Hotspot(
            function_name="test<>func",
            qualified_name="module.test<>func",
            filename="path/with spaces/test.py",
            lineno=1,
            impact_score=1.0,
            metrics=MetricBreakdown(),
            optimization_category=OptimizationCategory.UNKNOWN,
            optimization_suggestion="",
            why_it_matters="",
        )
        result = ScoringResult(
            hotspots=[hotspot],
            weights_used=ScoringWeights(),
            total_functions_analyzed=1,
            total_profiled_time=1.0,
        )
        
        # JSON format should handle special characters
        report = generate_report(result, format="json")
        data = json.loads(report)
        
        self.assertEqual(data["hotspots"][0]["function_name"], "test<>func")

    def test_zero_values(self):
        """Test handling of zero metric values."""
        hotspot = Hotspot(
            function_name="zero_func",
            qualified_name="module.zero_func",
            filename="test.py",
            lineno=1,
            impact_score=0.0,
            metrics=MetricBreakdown(
                cumtime=0.0,
                tottime=0.0,
                call_count=0,
            ),
            optimization_category=OptimizationCategory.UNKNOWN,
            optimization_suggestion="",
            why_it_matters="",
        )
        result = ScoringResult(
            hotspots=[hotspot],
            weights_used=ScoringWeights(),
            total_functions_analyzed=1,
            total_profiled_time=0.0,
        )
        
        # Should not raise any division by zero errors
        report = generate_report(result, format="console")
        self.assertIsInstance(report, str)


if __name__ == "__main__":
    unittest.main()
