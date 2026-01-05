#!/usr/bin/env python3
"""
Performance Hotspots Analyzer - CLI Entry Point

A CLI tool to identify the most impactful performance bottlenecks in a repository
by combining runtime profiling data with static call-graph analysis and impact heuristics.

Usage:
    python run.py /path/to/repo
    python run.py /path/to/repo --run-tests
    python run.py /path/to/repo --entrypoint script.py
    python run.py /path/to/repo --top 20 --json
"""

import argparse
import sys
import os
from pathlib import Path

# Add src to path for module imports
sys.path.insert(0, str(Path(__file__).parent))

from src.profiler_runner import run_profiler, ProfilerRunner
from src.callgraph import build_call_graph
from src.scorer import compute_hotspots, ScoringWeights
from src.reporter import generate_report


def parse_args() -> argparse.Namespace:
    """Parse command line arguments.

    Configures and parses CLI arguments for the performance hotspot analyzer,
    including options for profiling mode, output format, and filtering.

    Returns:
        argparse.Namespace: Parsed command line arguments containing:
            - repo_path: Path to the repository to analyze
            - run_tests: Whether to run tests as the profiling workload
            - entrypoint: Specific script to run for profiling
            - top: Number of top hotspots to display
            - json_output: Whether to output in JSON format
            - include_call_graph: Include call graph edges in output
            - include_raw_stats: Include raw profiler statistics
            - no_color: Disable colored output
            - skip_profiling: Skip profiling and use static analysis only
    """
    parser = argparse.ArgumentParser(
        prog="perf_hotspots",
        description="""
        Performance Hotspot Analyzer - Identify the most impactful performance 
        bottlenecks in a Python repository by combining runtime profiling data 
        with static call-graph analysis and impact heuristics.
        """,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s /path/to/repo                    # Auto-detect and run tests
  %(prog)s /path/to/repo --run-tests        # Explicitly run tests
  %(prog)s /path/to/repo --entrypoint app.py # Profile specific script
  %(prog)s /path/to/repo --top 20 --json    # Top 20 hotspots in JSON

Output:
  The tool ranks hotspots by IMPACT SCORE, not just raw execution time.
  This helps identify which optimizations will have the most real-world benefit.
        """
    )

    parser.add_argument(
        "repo_path",
        type=str,
        help="Path to the repository to analyze"
    )

    parser.add_argument(
        "--run-tests",
        action="store_true",
        dest="run_tests",
        help="Run tests as the profiling workload (pytest or unittest)"
    )

    parser.add_argument(
        "--entrypoint",
        type=str,
        default=None,
        help="Specific script to run for profiling"
    )

    parser.add_argument(
        "--top",
        type=int,
        default=10,
        help="Number of top hotspots to display (default: 10)"
    )

    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Output results in JSON format"
    )

    parser.add_argument(
        "--include-call-graph",
        action="store_true",
        dest="include_call_graph",
        help="Include call graph edges in JSON output"
    )

    parser.add_argument(
        "--include-raw-stats",
        action="store_true",
        dest="include_raw_stats",
        help="Include raw profiler statistics in JSON output"
    )

    parser.add_argument(
        "--no-color",
        action="store_true",
        dest="no_color",
        help="Disable colored output"
    )

    parser.add_argument(
        "--skip-profiling",
        action="store_true",
        dest="skip_profiling",
        help="Skip profiling and only analyze static call graph (faster but less accurate)"
    )

    parser.add_argument(
        "--version",
        action="version",
        version="%(prog)s 1.0.0"
    )

    return parser.parse_args()


def validate_repo_path(repo_path: str) -> Path:
    """Validate that the repository path exists and is a directory.

    Args:
        repo_path: Path to the repository to validate.

    Returns:
        Path: Resolved absolute path to the repository.

    Raises:
        SystemExit: If the path does not exist or is not a directory.
    """
    path = Path(repo_path).resolve()
    if not path.exists():
        print(f"Error: Repository path does not exist: {path}", file=sys.stderr)
        sys.exit(1)
    if not path.is_dir():
        print(f"Error: Repository path is not a directory: {path}", file=sys.stderr)
        sys.exit(1)
    return path


def main() -> int:
    """Main entry point for the performance hotspot analyzer.

    Orchestrates the full analysis pipeline:
        1. Validates the repository path
        2. Builds a static call graph from the codebase
        3. Runs profiling (unless skipped) to collect runtime statistics
        4. Computes impact scores combining static and dynamic analysis
        5. Generates and outputs the hotspot report

    Returns:
        int: Exit code (0 for success).
    """
    args = parse_args()

    # Validate repository path
    repo_path = validate_repo_path(args.repo_path)

    # Determine output format
    output_format = "json" if args.json_output else "console"

    if output_format == "console":
        print(f"Analyzing repository: {repo_path}")
        print()

    # Step 1: Build static call graph
    if output_format == "console":
        print("Building static call graph...")

    call_graph = build_call_graph(str(repo_path))

    if output_format == "console":
        print(f"  Found {len(call_graph.functions)} functions in {len(call_graph.modules)} modules")
        print()

    # Step 2: Run profiling (unless skipped)
    profiling_result = None
    if not args.skip_profiling:
        if output_format == "console":
            if args.entrypoint:
                print(f"Profiling with entrypoint: {args.entrypoint}")
            elif args.run_tests:
                runner = ProfilerRunner(str(repo_path))
                test_runner = runner.detect_test_runner()
                print(f"Profiling with test runner: {test_runner or 'auto-detect'}")
            else:
                print("Profiling repository...")

        profiling_result = run_profiler(
            str(repo_path),
            run_tests=args.run_tests,
            entrypoint=args.entrypoint
        )

        if not profiling_result.success:
            if output_format == "console":
                print(f"Warning: Profiling failed: {profiling_result.error_message}", file=sys.stderr)
                print("Continuing with static analysis only...")
                print()
            # Create empty profiling result for scoring
            from src.profiler_runner import ProfilingResult
            profiling_result = ProfilingResult(success=True, stats={})
        else:
            if output_format == "console":
                print(f"  Profiled {len(profiling_result.stats)} functions")
                print(f"  Total execution time: {profiling_result.total_time:.4f}s")
                print()
    else:
        if output_format == "console":
            print("Skipping profiling (static analysis only)")
            print()
        from src.profiler_runner import ProfilingResult
        profiling_result = ProfilingResult(success=True, stats={})

    # Step 3: Compute impact scores
    if output_format == "console":
        print("Computing impact scores...")
        print()

    scoring_result = compute_hotspots(
        profiling_result,
        call_graph,
        top_n=args.top
    )

    # Step 4: Generate report
    generate_report(
        scoring_result,
        format=output_format,
        call_graph=call_graph if args.include_call_graph else None,
        profiling_result=profiling_result if args.include_raw_stats else None,
        show_call_graph=args.include_call_graph,
        show_raw_stats=args.include_raw_stats
    )

    return 0


if __name__ == "__main__":
    sys.exit(main())
