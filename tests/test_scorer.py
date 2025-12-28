"""
Tests for the scorer module.
"""

import sys
import unittest
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.scorer import (
    OptimizationCategory,
    ScoringWeights,
    MetricBreakdown,
    Hotspot,
    ImpactScorer,
    ScoringResult,
    compute_hotspots,
)
from src.profiler_runner import ProfilingResult, FunctionStats
from src.callgraph import CallGraph, FunctionNode, FunctionType


class TestOptimizationCategory(unittest.TestCase):
    """Tests for OptimizationCategory enum."""

    def test_categories(self):
        """Test all optimization categories exist."""
        self.assertEqual(OptimizationCategory.ALGORITHMIC.value, "algorithmic")
        self.assertEqual(OptimizationCategory.CACHING.value, "caching")
        self.assertEqual(OptimizationCategory.IO.value, "io")
        self.assertEqual(OptimizationCategory.BATCHING.value, "batching")
        self.assertEqual(OptimizationCategory.VECTORIZATION.value, "vectorization")
        self.assertEqual(OptimizationCategory.PARALLELIZATION.value, "parallelization")
        self.assertEqual(OptimizationCategory.MEMORY.value, "memory")
        self.assertEqual(OptimizationCategory.UNKNOWN.value, "unknown")


class TestScoringWeights(unittest.TestCase):
    """Tests for ScoringWeights dataclass."""

    def test_default_weights(self):
        """Test default weight values."""
        weights = ScoringWeights()
        
        self.assertEqual(weights.cumtime_weight, 1.0)
        self.assertEqual(weights.call_count_weight, 0.5)
        self.assertEqual(weights.fan_out_weight, 0.3)
        self.assertEqual(weights.call_depth_weight, 0.2)
        self.assertEqual(weights.public_surface_weight, 1.5)
        self.assertEqual(weights.io_weight, 1.2)
        self.assertEqual(weights.recursion_penalty, 0.8)

    def test_custom_weights(self):
        """Test custom weight values."""
        weights = ScoringWeights(
            cumtime_weight=2.0,
            call_count_weight=1.0,
        )
        
        self.assertEqual(weights.cumtime_weight, 2.0)
        self.assertEqual(weights.call_count_weight, 1.0)

    def test_to_dict(self):
        """Test conversion to dictionary."""
        weights = ScoringWeights()
        result = weights.to_dict()
        
        self.assertIn("cumtime_weight", result)
        self.assertIn("call_count_weight", result)
        self.assertIn("fan_out_weight", result)


class TestMetricBreakdown(unittest.TestCase):
    """Tests for MetricBreakdown dataclass."""

    def test_default_values(self):
        """Test default metric values."""
        metrics = MetricBreakdown()
        
        self.assertEqual(metrics.cumtime, 0.0)
        self.assertEqual(metrics.tottime, 0.0)
        self.assertEqual(metrics.call_count, 0)
        self.assertEqual(metrics.fan_out, 0)
        self.assertFalse(metrics.is_public)
        self.assertFalse(metrics.has_io)

    def test_to_dict(self):
        """Test conversion to dictionary."""
        metrics = MetricBreakdown(
            cumtime=1.5,
            tottime=0.5,
            call_count=100,
            is_public=True,
        )
        result = metrics.to_dict()
        
        self.assertEqual(result["cumtime"], 1.5)
        self.assertEqual(result["tottime"], 0.5)
        self.assertEqual(result["call_count"], 100)
        self.assertTrue(result["is_public"])
        self.assertIn("contributions", result)


class TestHotspot(unittest.TestCase):
    """Tests for Hotspot dataclass."""

    def test_to_dict(self):
        """Test conversion to dictionary."""
        hotspot = Hotspot(
            function_name="test_func",
            qualified_name="module.test_func",
            filename="test.py",
            lineno=10,
            impact_score=5.5,
            metrics=MetricBreakdown(),
            optimization_category=OptimizationCategory.CACHING,
            optimization_suggestion="Consider caching",
            why_it_matters="High call count",
        )
        result = hotspot.to_dict()
        
        self.assertEqual(result["function_name"], "test_func")
        self.assertEqual(result["qualified_name"], "module.test_func")
        self.assertEqual(result["impact_score"], 5.5)
        self.assertEqual(result["optimization_category"], "caching")


class TestImpactScorer(unittest.TestCase):
    """Tests for ImpactScorer class."""

    def setUp(self):
        """Set up test fixtures."""
        self.scorer = ImpactScorer()

    def test_score_empty_profiling_result(self):
        """Test scoring with empty profiling result."""
        profiling = ProfilingResult(success=True)
        call_graph = CallGraph()
        
        hotspots = self.scorer.score(profiling, call_graph)
        
        self.assertEqual(len(hotspots), 0)

    def test_score_failed_profiling_result(self):
        """Test scoring with failed profiling result."""
        profiling = ProfilingResult(success=False, error_message="Failed")
        call_graph = CallGraph()
        
        hotspots = self.scorer.score(profiling, call_graph)
        
        self.assertEqual(len(hotspots), 0)

    def test_score_single_function(self):
        """Test scoring with a single function."""
        func_stats = FunctionStats(
            filename="test.py",
            lineno=10,
            function_name="test_func",
            ncalls=100,
            tottime=0.5,
            cumtime=1.0,
        )
        profiling = ProfilingResult(
            success=True,
            stats={"test.py:10:test_func": func_stats},
            total_time=1.0,
        )
        call_graph = CallGraph()
        
        hotspots = self.scorer.score(profiling, call_graph, top_n=10)
        
        self.assertEqual(len(hotspots), 1)
        self.assertEqual(hotspots[0].function_name, "test_func")
        self.assertGreater(hotspots[0].impact_score, 0)

    def test_score_multiple_functions(self):
        """Test scoring with multiple functions."""
        stats = {}
        for i in range(5):
            func_stats = FunctionStats(
                filename="test.py",
                lineno=i * 10,
                function_name=f"func_{i}",
                ncalls=(i + 1) * 10,
                tottime=(i + 1) * 0.1,
                cumtime=(i + 1) * 0.2,
            )
            stats[f"test.py:{i*10}:func_{i}"] = func_stats
        
        profiling = ProfilingResult(success=True, stats=stats, total_time=1.5)
        call_graph = CallGraph()
        
        hotspots = self.scorer.score(profiling, call_graph, top_n=10)
        
        self.assertEqual(len(hotspots), 5)
        # Should be sorted by impact score (descending)
        for i in range(len(hotspots) - 1):
            self.assertGreaterEqual(
                hotspots[i].impact_score,
                hotspots[i + 1].impact_score
            )

    def test_score_with_call_graph(self):
        """Test scoring with call graph information."""
        func_stats = FunctionStats(
            filename="test.py",
            lineno=10,
            function_name="test_func",
            ncalls=100,
            tottime=0.5,
            cumtime=1.0,
        )
        profiling = ProfilingResult(
            success=True,
            stats={"test.py:10:test_func": func_stats},
            total_time=1.0,
        )
        
        call_graph = CallGraph()
        func_node = FunctionNode(
            name="test_func",
            qualified_name="module.test_func",
            filename="test.py",
            lineno=10,
            end_lineno=20,
            function_type=FunctionType.PUBLIC,
            is_method=False,
            class_name=None,
            has_io=True,
            calls={"a", "b", "c"},
        )
        call_graph.add_function(func_node)
        
        hotspots = self.scorer.score(profiling, call_graph, top_n=10)
        
        self.assertEqual(len(hotspots), 1)
        metrics = hotspots[0].metrics
        self.assertTrue(metrics.is_public)
        self.assertTrue(metrics.has_io)
        self.assertEqual(metrics.fan_out, 3)

    def test_score_respects_top_n(self):
        """Test that scoring respects the top_n parameter."""
        stats = {}
        for i in range(20):
            func_stats = FunctionStats(
                filename="test.py",
                lineno=i * 10,
                function_name=f"func_{i}",
                ncalls=100,
                tottime=0.1,
                cumtime=0.2,
            )
            stats[f"test.py:{i*10}:func_{i}"] = func_stats
        
        profiling = ProfilingResult(success=True, stats=stats, total_time=2.0)
        call_graph = CallGraph()
        
        hotspots = self.scorer.score(profiling, call_graph, top_n=5)
        
        self.assertEqual(len(hotspots), 5)

    def test_score_filters_negligible_functions(self):
        """Test that negligible functions are filtered out."""
        func_stats = FunctionStats(
            filename="test.py",
            lineno=10,
            function_name="tiny_func",
            ncalls=1,
            tottime=0.00001,
            cumtime=0.00001,
        )
        profiling = ProfilingResult(
            success=True,
            stats={"test.py:10:tiny_func": func_stats},
            total_time=0.00001,
        )
        call_graph = CallGraph()
        
        hotspots = self.scorer.score(profiling, call_graph, top_n=10)
        
        self.assertEqual(len(hotspots), 0)


class TestOptimizationSuggestions(unittest.TestCase):
    """Tests for optimization suggestion logic."""

    def setUp(self):
        """Set up test fixtures."""
        self.scorer = ImpactScorer()

    def test_suggest_io_optimization(self):
        """Test I/O optimization suggestion."""
        metrics = MetricBreakdown(
            cumtime=1.0,
            call_count=50,
            has_io=True,
        )
        func_stats = FunctionStats(
            filename="t.py", lineno=1, function_name="f",
            ncalls=50, tottime=0.5, cumtime=1.0
        )
        
        category, suggestion = self.scorer._suggest_optimization(metrics, func_stats, None)
        
        self.assertEqual(category, OptimizationCategory.IO)

    def test_suggest_batching_for_high_io_calls(self):
        """Test batching suggestion for high I/O call count."""
        metrics = MetricBreakdown(
            cumtime=1.0,
            call_count=500,
            has_io=True,
        )
        func_stats = FunctionStats(
            filename="t.py", lineno=1, function_name="f",
            ncalls=500, tottime=0.5, cumtime=1.0
        )
        
        category, suggestion = self.scorer._suggest_optimization(metrics, func_stats, None)
        
        self.assertEqual(category, OptimizationCategory.BATCHING)

    def test_suggest_caching(self):
        """Test caching suggestion for high call count."""
        metrics = MetricBreakdown(
            cumtime=1.0,
            tottime=0.5,
            call_count=5000,
            has_io=False,
        )
        func_stats = FunctionStats(
            filename="t.py", lineno=1, function_name="f",
            ncalls=5000, tottime=0.5, cumtime=1.0
        )
        
        category, suggestion = self.scorer._suggest_optimization(metrics, func_stats, None)
        
        self.assertEqual(category, OptimizationCategory.CACHING)

    def test_suggest_algorithmic_for_high_fan_out(self):
        """Test algorithmic suggestion for high fan-out."""
        metrics = MetricBreakdown(
            cumtime=0.2,
            call_count=10,
            fan_out=15,
            has_io=False,
        )
        func_stats = FunctionStats(
            filename="t.py", lineno=1, function_name="f",
            ncalls=10, tottime=0.1, cumtime=0.2
        )
        
        category, suggestion = self.scorer._suggest_optimization(metrics, func_stats, None)
        
        self.assertEqual(category, OptimizationCategory.ALGORITHMIC)

    def test_suggest_algorithmic_for_recursion(self):
        """Test algorithmic suggestion for recursive functions."""
        metrics = MetricBreakdown(
            cumtime=0.5,
            call_count=10,
            has_recursion=True,
        )
        func_stats = FunctionStats(
            filename="t.py", lineno=1, function_name="f",
            ncalls=10, tottime=0.1, cumtime=0.5
        )
        
        category, suggestion = self.scorer._suggest_optimization(metrics, func_stats, None)
        
        self.assertEqual(category, OptimizationCategory.ALGORITHMIC)
        self.assertIn("recursive", suggestion.lower())


class TestComputeHotspots(unittest.TestCase):
    """Tests for compute_hotspots function."""

    def test_compute_hotspots_returns_scoring_result(self):
        """Test that compute_hotspots returns ScoringResult."""
        profiling = ProfilingResult(success=True)
        call_graph = CallGraph()
        
        result = compute_hotspots(profiling, call_graph)
        
        self.assertIsInstance(result, ScoringResult)

    def test_compute_hotspots_with_custom_weights(self):
        """Test compute_hotspots with custom weights."""
        func_stats = FunctionStats(
            filename="test.py",
            lineno=10,
            function_name="test_func",
            ncalls=100,
            tottime=0.5,
            cumtime=1.0,
        )
        profiling = ProfilingResult(
            success=True,
            stats={"test.py:10:test_func": func_stats},
            total_time=1.0,
        )
        call_graph = CallGraph()
        weights = ScoringWeights(cumtime_weight=2.0)
        
        result = compute_hotspots(profiling, call_graph, weights=weights)
        
        self.assertEqual(result.weights_used.cumtime_weight, 2.0)


class TestScoringResult(unittest.TestCase):
    """Tests for ScoringResult dataclass."""

    def test_to_dict(self):
        """Test conversion to dictionary."""
        result = ScoringResult(
            hotspots=[],
            weights_used=ScoringWeights(),
            total_functions_analyzed=100,
            total_profiled_time=5.5,
        )
        data = result.to_dict()
        
        self.assertIn("hotspots", data)
        self.assertIn("weights_used", data)
        self.assertEqual(data["total_functions_analyzed"], 100)
        self.assertEqual(data["total_profiled_time"], 5.5)


class TestImpactScoreComputation(unittest.TestCase):
    """Tests for impact score computation logic."""

    def setUp(self):
        """Set up test fixtures."""
        self.scorer = ImpactScorer()

    def test_compute_impact_score_basic(self):
        """Test basic impact score computation."""
        metrics = MetricBreakdown(
            cumtime=1.0,
            call_count=10,
        )
        
        score = self.scorer._compute_impact_score(metrics)
        
        self.assertGreater(score, 0)

    def test_compute_impact_score_with_fan_out(self):
        """Test that fan_out increases impact score."""
        metrics_low = MetricBreakdown(cumtime=1.0, call_count=10, fan_out=1)
        metrics_high = MetricBreakdown(cumtime=1.0, call_count=10, fan_out=10)
        
        score_low = self.scorer._compute_impact_score(metrics_low)
        score_high = self.scorer._compute_impact_score(metrics_high)
        
        self.assertGreater(score_high, score_low)

    def test_compute_impact_score_public_boost(self):
        """Test that public functions get a score boost."""
        metrics_private = MetricBreakdown(cumtime=1.0, call_count=10, is_public=False)
        metrics_public = MetricBreakdown(cumtime=1.0, call_count=10, is_public=True)
        
        score_private = self.scorer._compute_impact_score(metrics_private)
        score_public = self.scorer._compute_impact_score(metrics_public)
        
        self.assertGreater(score_public, score_private)

    def test_compute_impact_score_io_boost(self):
        """Test that I/O functions get a score boost."""
        metrics_no_io = MetricBreakdown(cumtime=1.0, call_count=10, has_io=False)
        metrics_io = MetricBreakdown(cumtime=1.0, call_count=10, has_io=True)
        
        score_no_io = self.scorer._compute_impact_score(metrics_no_io)
        score_io = self.scorer._compute_impact_score(metrics_io)
        
        self.assertGreater(score_io, score_no_io)

    def test_compute_impact_score_recursion_penalty(self):
        """Test that recursive functions get a score penalty."""
        metrics_no_rec = MetricBreakdown(cumtime=1.0, call_count=10, has_recursion=False)
        metrics_rec = MetricBreakdown(cumtime=1.0, call_count=10, has_recursion=True)
        
        score_no_rec = self.scorer._compute_impact_score(metrics_no_rec)
        score_rec = self.scorer._compute_impact_score(metrics_rec)
        
        self.assertLess(score_rec, score_no_rec)


class TestExplainImpact(unittest.TestCase):
    """Tests for impact explanation generation."""

    def setUp(self):
        """Set up test fixtures."""
        self.scorer = ImpactScorer()

    def test_explain_high_cumtime(self):
        """Test explanation for high cumulative time."""
        metrics = MetricBreakdown(cumtime=0.5)
        
        explanation = self.scorer._explain_impact(metrics, 1.0)
        
        self.assertIn("0.5", explanation)
        self.assertIn("time", explanation.lower())

    def test_explain_high_call_count(self):
        """Test explanation for high call count."""
        metrics = MetricBreakdown(call_count=1000)
        
        explanation = self.scorer._explain_impact(metrics, 1.0)
        
        self.assertIn("1,000", explanation)
        self.assertIn("times", explanation.lower())

    def test_explain_public_function(self):
        """Test explanation for public functions."""
        metrics = MetricBreakdown(is_public=True)
        
        explanation = self.scorer._explain_impact(metrics, 1.0)
        
        self.assertIn("Public", explanation)

    def test_explain_io_operations(self):
        """Test explanation for I/O operations."""
        metrics = MetricBreakdown(has_io=True)
        
        explanation = self.scorer._explain_impact(metrics, 1.0)
        
        self.assertIn("I/O", explanation)


if __name__ == "__main__":
    unittest.main()
