"""
Scorer Module

Computes impact scores for functions by combining profiling data
with static call graph analysis using configurable heuristics.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from enum import Enum

from .profiler_runner import ProfilingResult, FunctionStats
from .callgraph import CallGraph, FunctionNode


class OptimizationCategory(Enum):
    """Categories of optimization suggestions."""
    ALGORITHMIC = "algorithmic"
    CACHING = "caching"
    IO = "io"
    BATCHING = "batching"
    VECTORIZATION = "vectorization"
    PARALLELIZATION = "parallelization"
    MEMORY = "memory"
    UNKNOWN = "unknown"


@dataclass
class ScoringWeights:
    """Configurable weights for the impact score formula."""
    cumtime_weight: float = 1.0
    call_count_weight: float = 0.5
    fan_out_weight: float = 0.3
    call_depth_weight: float = 0.2
    public_surface_weight: float = 1.5
    io_weight: float = 1.2
    recursion_penalty: float = 0.8

    def to_dict(self) -> dict:
        """Convert scoring weights to dictionary for JSON serialization.

        Returns:
            dict: Dictionary containing all weight values with their names as keys.
        """
        return {
            "cumtime_weight": self.cumtime_weight,
            "call_count_weight": self.call_count_weight,
            "fan_out_weight": self.fan_out_weight,
            "call_depth_weight": self.call_depth_weight,
            "public_surface_weight": self.public_surface_weight,
            "io_weight": self.io_weight,
            "recursion_penalty": self.recursion_penalty,
        }


@dataclass
class MetricBreakdown:
    """Breakdown of individual metrics contributing to the score."""
    cumtime: float = 0.0
    tottime: float = 0.0
    call_count: int = 0
    fan_out: int = 0
    fan_in: int = 0
    call_depth: int = 0
    reverse_call_depth: int = 0
    is_public: bool = False
    has_io: bool = False
    has_recursion: bool = False

    # Weighted contributions
    cumtime_contribution: float = 0.0
    call_count_contribution: float = 0.0
    fan_out_contribution: float = 0.0
    depth_contribution: float = 0.0
    public_contribution: float = 0.0
    io_contribution: float = 0.0

    def to_dict(self) -> dict:
        """Convert metric breakdown to dictionary for JSON serialization.

        Returns:
            dict: Dictionary containing all metrics and their weighted contributions.
        """
        return {
            "cumtime": self.cumtime,
            "tottime": self.tottime,
            "call_count": self.call_count,
            "fan_out": self.fan_out,
            "fan_in": self.fan_in,
            "call_depth": self.call_depth,
            "reverse_call_depth": self.reverse_call_depth,
            "is_public": self.is_public,
            "has_io": self.has_io,
            "has_recursion": self.has_recursion,
            "contributions": {
                "cumtime": self.cumtime_contribution,
                "call_count": self.call_count_contribution,
                "fan_out": self.fan_out_contribution,
                "depth": self.depth_contribution,
                "public_surface": self.public_contribution,
                "io": self.io_contribution,
            }
        }


@dataclass
class Hotspot:
    """Represents a performance hotspot with impact score and metadata."""
    function_name: str
    qualified_name: str
    filename: str
    lineno: int
    impact_score: float
    metrics: MetricBreakdown
    optimization_category: OptimizationCategory
    optimization_suggestion: str
    why_it_matters: str

    def to_dict(self) -> dict:
        """Convert hotspot to dictionary for JSON serialization.

        Returns:
            dict: Dictionary containing hotspot details including function info,
                impact score, metrics, and optimization suggestions.
        """
        return {
            "function_name": self.function_name,
            "qualified_name": self.qualified_name,
            "filename": self.filename,
            "lineno": self.lineno,
            "impact_score": self.impact_score,
            "metrics": self.metrics.to_dict(),
            "optimization_category": self.optimization_category.value,
            "optimization_suggestion": self.optimization_suggestion,
            "why_it_matters": self.why_it_matters,
        }


class ImpactScorer:
    """Computes impact scores for functions."""

    def __init__(self, weights: Optional[ScoringWeights] = None):
        """
        Initialize the scorer.

        Args:
            weights: Custom scoring weights (uses defaults if not provided).
        """
        self.weights = weights or ScoringWeights()

    def score(
        self,
        profiling_result: ProfilingResult,
        call_graph: CallGraph,
        top_n: int = 10
    ) -> List[Hotspot]:
        """
        Compute impact scores and return top hotspots.

        Args:
            profiling_result: Result from profiling.
            call_graph: Static call graph.
            top_n: Number of top hotspots to return.

        Returns:
            List of Hotspot objects sorted by impact score.
        """
        if not profiling_result.success:
            return []

        hotspots: List[Hotspot] = []

        for func_key, func_stats in profiling_result.stats.items():
            # Try to find matching function in call graph
            graph_func = self._find_matching_function(func_stats, call_graph)

            # Compute metrics
            metrics = self._compute_metrics(func_stats, graph_func, call_graph)

            # Skip functions with negligible impact
            if metrics.cumtime < 0.0001 and metrics.call_count < 10:
                continue

            # Compute impact score
            impact_score = self._compute_impact_score(metrics)

            # Determine optimization category and suggestion
            category, suggestion = self._suggest_optimization(metrics, func_stats, graph_func)

            # Generate explanation
            why_it_matters = self._explain_impact(metrics, impact_score)

            hotspot = Hotspot(
                function_name=func_stats.function_name,
                qualified_name=func_key,
                filename=func_stats.filename,
                lineno=func_stats.lineno,
                impact_score=impact_score,
                metrics=metrics,
                optimization_category=category,
                optimization_suggestion=suggestion,
                why_it_matters=why_it_matters,
            )
            hotspots.append(hotspot)

        # Sort by impact score (descending)
        hotspots.sort(key=lambda h: h.impact_score, reverse=True)

        return hotspots[:top_n]

    def _find_matching_function(
        self,
        func_stats: FunctionStats,
        call_graph: CallGraph
    ) -> Optional[FunctionNode]:
        """Find a matching function in the call graph.

        Attempts to match by function name and line number first, then falls back
        to matching by name and filename.

        Args:
            func_stats: Profiling statistics for the function to match.
            call_graph: Static call graph to search in.

        Returns:
            Optional[FunctionNode]: The matching function node if found, None otherwise.
        """
        # Try to match by function name and line number
        for qualified_name, func_node in call_graph.functions.items():
            if (func_node.name == func_stats.function_name and
                func_node.lineno == func_stats.lineno):
                return func_node
            # Also try matching just by name if line numbers don't match
            if func_node.name == func_stats.function_name:
                # Check if filename matches
                if func_stats.filename.endswith(func_node.filename.split('/')[-1]):
                    return func_node
        return None

    def _compute_metrics(
        self,
        func_stats: FunctionStats,
        graph_func: Optional[FunctionNode],
        call_graph: CallGraph
    ) -> MetricBreakdown:
        """Compute all metrics for a function.

        Combines profiling statistics with call graph information to produce
        a complete metric breakdown.

        Args:
            func_stats: Profiling statistics for the function.
            graph_func: Matching function node from call graph, if found.
            call_graph: Static call graph for computing depth metrics.

        Returns:
            MetricBreakdown: Complete metrics including timing, call counts,
                fan-in/out, depth, and flags for I/O and recursion.
        """
        metrics = MetricBreakdown(
            cumtime=func_stats.cumtime,
            tottime=func_stats.tottime,
            call_count=func_stats.ncalls,
        )

        if graph_func:
            metrics.fan_out = graph_func.fan_out
            metrics.fan_in = graph_func.fan_in
            metrics.is_public = graph_func.is_public
            metrics.has_io = graph_func.has_io
            metrics.has_recursion = graph_func.has_recursion
            metrics.call_depth = call_graph.get_call_depth(graph_func.qualified_name)
            metrics.reverse_call_depth = call_graph.get_reverse_call_depth(graph_func.qualified_name)

        return metrics

    def _compute_impact_score(self, metrics: MetricBreakdown) -> float:
        """Compute the impact score using weighted metrics.

        The formula combines cumulative time, call count (logarithmic), fan-out,
        call depth, public surface visibility, I/O presence, and recursion factors.

        Args:
            metrics: Metric breakdown for the function. This object is also
                updated with individual contribution values.

        Returns:
            float: The computed impact score combining all weighted factors.
        """
        # Base score from cumulative time
        base_score = metrics.cumtime * self.weights.cumtime_weight
        metrics.cumtime_contribution = base_score

        # Call count factor (logarithmic to prevent outliers from dominating)
        import math
        call_count_factor = 1 + math.log1p(metrics.call_count) * self.weights.call_count_weight
        metrics.call_count_contribution = math.log1p(metrics.call_count) * self.weights.call_count_weight

        # Fan out factor
        fan_out_factor = 1 + metrics.fan_out * self.weights.fan_out_weight
        metrics.fan_out_contribution = metrics.fan_out * self.weights.fan_out_weight

        # Call depth weight (penalize deep internal helpers)
        depth_factor = 1.0
        if metrics.reverse_call_depth > 0:
            depth_factor = 1.0 / (1 + metrics.reverse_call_depth * self.weights.call_depth_weight)
        metrics.depth_contribution = depth_factor

        # Public surface weight (boost APIs/entrypoints)
        public_factor = self.weights.public_surface_weight if metrics.is_public else 1.0
        metrics.public_contribution = public_factor if metrics.is_public else 0.0

        # I/O weight
        io_factor = self.weights.io_weight if metrics.has_io else 1.0
        metrics.io_contribution = io_factor if metrics.has_io else 0.0

        # Recursion penalty
        recursion_factor = self.weights.recursion_penalty if metrics.has_recursion else 1.0

        # Combine all factors
        impact_score = (
            base_score
            * call_count_factor
            * fan_out_factor
            * depth_factor
            * public_factor
            * io_factor
            * recursion_factor
        )

        return impact_score

    def _suggest_optimization(
        self,
        metrics: MetricBreakdown,
        func_stats: FunctionStats,
        graph_func: Optional[FunctionNode]
    ) -> Tuple[OptimizationCategory, str]:
        """Suggest an optimization based on metrics.

        Analyzes the metrics to determine the most appropriate optimization
        category and provides a human-readable suggestion.

        Args:
            metrics: Metric breakdown for the function.
            func_stats: Profiling statistics for the function.
            graph_func: Matching function node from call graph, if found.

        Returns:
            Tuple[OptimizationCategory, str]: A tuple containing the optimization
                category and a descriptive suggestion string.
        """
        
        # High I/O indication
        if metrics.has_io:
            if metrics.call_count > 100:
                return (
                    OptimizationCategory.BATCHING,
                    "Consider batching I/O operations to reduce overhead from multiple calls"
                )
            return (
                OptimizationCategory.IO,
                "Consider caching I/O results or using async I/O"
            )

        # High call count with significant time
        if metrics.call_count > 1000 and metrics.tottime > 0.1:
            return (
                OptimizationCategory.CACHING,
                "Function is called frequently with significant time per call. Consider memoization or caching."
            )

        # High fan out
        if metrics.fan_out > 10:
            return (
                OptimizationCategory.ALGORITHMIC,
                "Function has high fan-out. Consider restructuring to reduce dependency complexity."
            )

        # Recursion detected
        if metrics.has_recursion:
            return (
                OptimizationCategory.ALGORITHMIC,
                "Recursive function detected. Consider iterative approach or tail-call optimization."
            )

        # High cumulative time relative to total time (delegation heavy)
        if metrics.tottime > 0 and metrics.cumtime / metrics.tottime > 10:
            return (
                OptimizationCategory.ALGORITHMIC,
                "Function spends most time in sub-calls. Optimize called functions first."
            )

        # Default: algorithmic optimization
        if metrics.cumtime > 0.5:
            return (
                OptimizationCategory.ALGORITHMIC,
                "Consider algorithmic improvements or data structure optimizations."
            )

        # Low impact
        return (
            OptimizationCategory.UNKNOWN,
            "Low impact function. Focus on higher-impact hotspots first."
        )

    def _explain_impact(self, metrics: MetricBreakdown, impact_score: float) -> str:
        """Generate a human-readable explanation of why this hotspot matters.

        Creates a descriptive string explaining the key factors that make this
        function a performance hotspot.

        Args:
            metrics: Metric breakdown for the function.
            impact_score: The computed impact score for context.

        Returns:
            str: A human-readable explanation of the hotspot's significance.
        """
        parts = []

        if metrics.cumtime > 0.1:
            parts.append(f"Consumes {metrics.cumtime:.3f}s cumulative time")

        if metrics.call_count > 100:
            parts.append(f"Called {metrics.call_count:,} times")

        if metrics.is_public:
            parts.append("Public API function")

        if metrics.has_io:
            parts.append("Contains I/O operations")

        if metrics.fan_out > 5:
            parts.append(f"Calls {metrics.fan_out} other functions")

        if not parts:
            parts.append("Identified in profiling")

        return ". ".join(parts) + "."


@dataclass
class ScoringResult:
    """Complete result from scoring."""
    hotspots: List[Hotspot]
    weights_used: ScoringWeights
    total_functions_analyzed: int
    total_profiled_time: float

    def to_dict(self) -> dict:
        """Convert scoring result to dictionary for JSON serialization.

        Returns:
            dict: Dictionary containing hotspots, weights used, and summary statistics.
        """
        return {
            "hotspots": [h.to_dict() for h in self.hotspots],
            "weights_used": self.weights_used.to_dict(),
            "total_functions_analyzed": self.total_functions_analyzed,
            "total_profiled_time": self.total_profiled_time,
        }


def compute_hotspots(
    profiling_result: ProfilingResult,
    call_graph: CallGraph,
    top_n: int = 10,
    weights: Optional[ScoringWeights] = None
) -> ScoringResult:
    """
    Main entry point for computing hotspots.

    Args:
        profiling_result: Result from profiling.
        call_graph: Static call graph.
        top_n: Number of top hotspots to return.
        weights: Custom scoring weights.

    Returns:
        ScoringResult with ranked hotspots.
    """
    weights = weights or ScoringWeights()
    scorer = ImpactScorer(weights)
    hotspots = scorer.score(profiling_result, call_graph, top_n)

    return ScoringResult(
        hotspots=hotspots,
        weights_used=weights,
        total_functions_analyzed=len(profiling_result.stats),
        total_profiled_time=profiling_result.total_time,
    )
