# Performance Hotspots Analyzer

A Python CLI tool to identify the most impactful performance bottlenecks in a repository by combining runtime profiling data with static call-graph analysis and impact heuristics.

## Overview

Not all slow code matters equally. This tool ranks performance hotspots by **real-world impact**, not just raw execution time. It answers the critical question: *"What should I optimize first?"*

## Features

- **Runtime Profiling**: Uses cProfile to capture real execution metrics
- **Static Call Graph Analysis**: AST-based analysis for understanding code structure
- **Impact Scoring**: Ranks hotspots by actual impact, not just raw time
- **Optimization Suggestions**: Categorized suggestions (algorithmic, caching, I/O, batching, etc.)
- **Multiple Output Formats**: Console tables and JSON for automation
- **Zero External Dependencies**: Uses Python stdlib only

## Installation

```bash
# Clone the repository
git clone <repository-url>
cd hotspot-oracle-cli

# No external dependencies required - uses Python stdlib only
# Optionally install development dependencies
pip install -r requirements.txt
```

## Quick Start

```bash
# Analyze a repository (auto-detects test runner)
python run.py /path/to/repo

# Run with explicit test execution
python run.py /path/to/repo --run-tests

# Use a specific entrypoint
python run.py /path/to/repo --entrypoint script.py

# Get top 20 hotspots in JSON format
python run.py /path/to/repo --top 20 --json
```

## How It Works

### 1. Workload Discovery
The tool first discovers how to run your project:
- Prefers pytest if available
- Falls back to unittest if tests exist
- Uses user-specified entrypoint if provided

### 2. Runtime Profiling
During execution, the tool captures per-function metrics:
- Total time (exclusive)
- Cumulative time (inclusive of subcalls)
- Call count

### 3. Static Analysis
Parses your codebase's AST to build:
- Complete call graph
- Function classifications (public/private/methods)
- I/O operation detection
- Recursion detection

### 4. Impact Scoring

The core innovation is the **Impact Score** formula:

```
impact = cumulative_time
       × call_count_factor
       × fan_out_factor
       × call_depth_weight
       × public_surface_weight
       × io_weight
       × recursion_factor
```

Where:
- **fan_out**: Number of downstream calls (high fan-out = more impact)
- **call_depth_weight**: Penalizes deep internal helpers
- **public_surface_weight**: Boosts APIs and entrypoints
- **io_weight**: Boosts functions with I/O operations
- **recursion_factor**: Slight penalty for recursive functions

### 5. Output

For each hotspot, you get:
- Function name and location
- Impact score with metric breakdown
- Why it matters (human-readable explanation)
- Optimization suggestion with category

## CLI Reference

```
usage: perf_hotspots [-h] [--run-tests] [--entrypoint ENTRYPOINT] [--top TOP]
                     [--json] [--include-call-graph] [--include-raw-stats]
                     [--no-color] [--skip-profiling] [--version]
                     repo_path

Arguments:
  repo_path             Path to the repository to analyze

Options:
  --run-tests           Run tests as the profiling workload
  --entrypoint FILE     Specific script to run for profiling
  --top N               Number of top hotspots to display (default: 10)
  --json                Output results in JSON format
  --include-call-graph  Include call graph edges in JSON output
  --include-raw-stats   Include raw profiler statistics in JSON output
  --no-color            Disable colored output
  --skip-profiling      Skip profiling, analyze call graph only
  --version             Show version number
```

## Example Output

### Console Output
```
================================================================================
  PERFORMANCE HOTSPOT ANALYSIS
================================================================================

SUMMARY
  Functions analyzed: 142
  Total profiled time: 3.2451s
  Top hotspots shown: 10

TOP HOTSPOTS (by impact score)

#   Score      CumTime    Calls      Function                       Location
--------------------------------------------------------------------------------
1   12.4521    0.8234s    1,523      process_batch                  data/processor.py:45
2   8.3412     0.4123s    892        validate_input                 utils/validation.py:12
...

DETAILED ANALYSIS

#1 process_batch
    Location: data/processor.py:45
    Impact Score: 12.4521
    Why it matters: Consumes 0.823s cumulative time. Called 1,523 times. Public API function.

    Optimization suggestion: [caching]
    Function is called frequently with significant time per call. Consider memoization or caching.
```

### JSON Output
```json
{
  "summary": {
    "total_functions_analyzed": 142,
    "total_profiled_time": 3.2451,
    "hotspots_count": 10
  },
  "hotspots": [
    {
      "function_name": "process_batch",
      "qualified_name": "data.processor.process_batch",
      "filename": "data/processor.py",
      "lineno": 45,
      "impact_score": 12.4521,
      "metrics": {...},
      "optimization_category": "caching",
      "optimization_suggestion": "...",
      "why_it_matters": "..."
    }
  ]
}
```

## Optimization Categories

The tool suggests optimizations in these categories:

| Category | When Suggested |
|----------|----------------|
| `algorithmic` | High cumulative time, complex logic |
| `caching` | High call count with significant per-call time |
| `io` | Functions with I/O operations |
| `batching` | High I/O call count |
| `vectorization` | Numerical operations on collections |
| `parallelization` | CPU-bound operations |
| `memory` | Memory-intensive operations |

## Project Structure

```
hotspot-oracle-cli/
├── run.py                      # CLI entry point
├── requirements.txt            # Development dependencies
├── .gitignore                  # Git ignore patterns
│
├── src/                        # Source code
│   ├── __init__.py
│   ├── profiler_runner.py      # Runtime profiling
│   ├── callgraph.py            # Static call graph analysis
│   ├── scorer.py               # Impact score computation
│   └── reporter.py             # Output formatting
│
├── tests/                      # Test suite
│   ├── test_profiler_runner.py
│   ├── test_callgraph.py
│   ├── test_scorer.py
│   ├── test_reporter.py
│   └── test_integration.py
│
├── docs/                       # Documentation
│   ├── ARCHITECTURE.md
│   ├── USAGE.md
│   └── SUGGESTIONS.md
│
└── .github/workflows/          # CI/CD
    └── ci.yml
```

## Development

### Running Tests

```bash
# Run all tests
python -m pytest tests/ -v

# Run with coverage
python -m pytest tests/ --cov=src --cov-report=term-missing

# Run specific test file
python -m pytest tests/test_scorer.py -v
```

### Code Quality

```bash
# Type checking (if mypy is installed)
mypy src/

# Linting (if flake8 is installed)
flake8 src/ tests/
```

## Limitations

- **Python Only**: Currently only analyzes Python codebases
- **Static Analysis Conservative**: Call graph may miss dynamic calls
- **Profiling Overhead**: Profiling adds overhead to execution time
- **No Auto-Optimization**: The tool suggests but does not modify code

## Contributing

1. Fork the repository
2. Create a feature branch
3. Add tests for new functionality
4. Ensure all tests pass
5. Submit a pull request

## License

MIT License - see LICENSE file for details
