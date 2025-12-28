# Usage Guide

This guide provides detailed instructions for using the Performance Hotspots Analyzer.

## Table of Contents

1. [Installation](#installation)
2. [Basic Usage](#basic-usage)
3. [Advanced Usage](#advanced-usage)
4. [Understanding Output](#understanding-output)
5. [Best Practices](#best-practices)
6. [Troubleshooting](#troubleshooting)

## Installation

### Prerequisites

- Python 3.9 or higher
- The repository you want to analyze

### Setup

```bash
# Clone the repository
git clone <repository-url>
cd hotspot-oracle-cli

# Verify installation
python run.py --help
```

No external dependencies are required for the core tool.

### Optional Development Dependencies

```bash
pip install -r requirements.txt
```

This installs pytest, coverage tools, and linters for development.

## Basic Usage

### Analyze a Repository

```bash
python run.py /path/to/your/project
```

This will:
1. Auto-detect a test runner (pytest or unittest)
2. Run tests with profiling enabled
3. Build a static call graph
4. Compute impact scores
5. Display the top 10 hotspots

### Quick Start Examples

```bash
# Analyze current directory
python run.py .

# Analyze with explicit test running
python run.py /path/to/project --run-tests

# Get top 20 hotspots
python run.py /path/to/project --top 20

# Output as JSON
python run.py /path/to/project --json
```

## Advanced Usage

### Using a Specific Entrypoint

If your project doesn't have tests or you want to profile specific code:

```bash
python run.py /path/to/project --entrypoint main.py
```

The entrypoint should be a Python script that exercises the code you want to analyze.

### JSON Output for Automation

```bash
# Basic JSON output
python run.py /path/to/project --json

# Include call graph edges
python run.py /path/to/project --json --include-call-graph

# Include raw profiler stats
python run.py /path/to/project --json --include-raw-stats

# Full output with all data
python run.py /path/to/project --json --include-call-graph --include-raw-stats
```

### Static Analysis Only

Skip profiling for faster analysis (less accurate):

```bash
python run.py /path/to/project --skip-profiling
```

This analyzes only the call graph without runtime metrics.

### Disable Colors

For piping output or non-TTY environments:

```bash
python run.py /path/to/project --no-color
```

## Understanding Output

### Console Output Sections

#### 1. Summary
```
SUMMARY
  Functions analyzed: 142
  Total profiled time: 3.2451s
  Top hotspots shown: 10
```

- **Functions analyzed**: Total functions captured by profiler
- **Total profiled time**: Sum of execution time
- **Top hotspots shown**: Number of hotspots in the report

#### 2. Hotspots Table
```
#   Score      CumTime    Calls      Function                       Location
--------------------------------------------------------------------------------
1   12.4521    0.8234s    1,523      process_batch                  data/processor.py:45
```

- **#**: Rank by impact score
- **Score**: Computed impact score
- **CumTime**: Cumulative time including subcalls
- **Calls**: Number of times the function was called
- **Function**: Function name (truncated if long)
- **Location**: File path and line number

#### 3. Detailed Analysis
For each of the top 5 hotspots:

```
#1 process_batch
    Location: data/processor.py:45
    Impact Score: 12.4521
    Why it matters: Consumes 0.823s cumulative time. Called 1,523 times. Public API function.

    Optimization suggestion: [caching]
    Function is called frequently with significant time per call. Consider memoization or caching.

    Metrics:
      - Cumulative time: 0.8234s (total: 0.1234s)
      - Call count: 1,523
      - Fan out: 5 | Fan in: 2
      - Contains I/O operations
```

### JSON Output Structure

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
      "metrics": {
        "cumtime": 0.8234,
        "tottime": 0.1234,
        "call_count": 1523,
        "fan_out": 5,
        "fan_in": 2,
        "is_public": true,
        "has_io": true,
        "has_recursion": false,
        "contributions": {
          "cumtime": 0.8234,
          "call_count": 1.8,
          "fan_out": 1.5,
          "depth": 0.9,
          "public_surface": 1.5,
          "io": 1.2
        }
      },
      "optimization_category": "caching",
      "optimization_suggestion": "Function is called frequently with significant time per call. Consider memoization or caching.",
      "why_it_matters": "Consumes 0.823s cumulative time. Called 1,523 times. Public API function."
    }
  ],
  "weights_used": {
    "cumtime_weight": 1.0,
    "call_count_weight": 0.5,
    "fan_out_weight": 0.3,
    "call_depth_weight": 0.2,
    "public_surface_weight": 1.5,
    "io_weight": 1.2,
    "recursion_penalty": 0.8
  }
}
```

### Optimization Categories Explained

| Category | Meaning | Typical Solutions |
|----------|---------|-------------------|
| `algorithmic` | Core algorithm is slow | Better data structures, improved complexity |
| `caching` | Repeated expensive computations | Memoization, LRU cache, precomputation |
| `io` | I/O operations dominating | Async I/O, connection pooling, buffering |
| `batching` | Many small I/O operations | Batch reads/writes, bulk operations |
| `vectorization` | Loop-based numerical ops | NumPy, vectorized operations |
| `parallelization` | CPU-bound sequential work | Threading, multiprocessing |
| `memory` | Memory allocation overhead | Object pooling, pre-allocation |

## Best Practices

### 1. Use Representative Workloads

The profiler captures what actually runs. Ensure your tests/entrypoint:
- Exercises hot paths
- Uses realistic data sizes
- Covers typical use cases

### 2. Profile Multiple Times

Performance can vary. Run multiple times and look for consistent hotspots:

```bash
for i in 1 2 3; do
  python run.py /path/to/project --json > result_$i.json
done
```

### 3. Start with Static Analysis

When exploring a new codebase:

```bash
# Quick overview without running code
python run.py /path/to/project --skip-profiling
```

### 4. Focus on High-Impact Items

The impact score prioritizes functions that:
- Are called frequently
- Take significant time
- Are public APIs
- Have many downstream calls

Focus on the top 3-5 items first.

### 5. Use JSON for CI/CD

Integrate into your pipeline:

```yaml
- name: Performance Analysis
  run: |
    python run.py . --json > perf_report.json
    # Parse and alert on regressions
```

## Troubleshooting

### "No test runner detected"

**Cause**: No pytest.ini, pyproject.toml with pytest config, or tests/ directory found.

**Solutions**:
- Add a tests/ directory
- Use `--entrypoint` to specify a script
- Create pytest.ini

### "Profiling timed out"

**Cause**: Tests or script took longer than 5 minutes.

**Solutions**:
- Use a smaller test subset
- Specify faster entrypoint
- Use `--skip-profiling` for static analysis

### Empty hotspots list

**Cause**: No functions met the minimum threshold.

**Solutions**:
- Increase workload (more iterations/data)
- Check that code actually runs
- Lower the filter threshold (code modification required)

### Inaccurate call graph

**Cause**: Dynamic calls not captured by static analysis.

**Solutions**:
- This is expected for dynamic Python patterns
- Profiling data compensates for this
- Focus on profiled metrics for accuracy

### Colors not working

**Cause**: Terminal doesn't support ANSI colors.

**Solution**: Use `--no-color` flag

### Permission errors

**Cause**: Cannot read files in repository.

**Solutions**:
- Check file permissions
- Avoid symlinks to protected directories
- Run with appropriate user permissions

## Examples

### Analyze Django Project

```bash
# With Django tests
python run.py /path/to/django-project --run-tests

# With management command
python run.py /path/to/django-project --entrypoint manage.py runscript benchmark
```

### Analyze Flask API

```bash
# Create a benchmark script
cat > benchmark.py << 'EOF'
from app import create_app
import requests_mock

app = create_app()
client = app.test_client()

for _ in range(100):
    client.get('/api/users')
    client.post('/api/users', json={'name': 'test'})
EOF

python run.py . --entrypoint benchmark.py
```

### Compare Before/After

```bash
# Before optimization
git checkout main
python run.py . --json > before.json

# After optimization
git checkout feature/optimization
python run.py . --json > after.json

# Compare (use jq or Python)
python -c "
import json
before = json.load(open('before.json'))['hotspots'][0]['impact_score']
after = json.load(open('after.json'))['hotspots'][0]['impact_score']
print(f'Improvement: {(1 - after/before) * 100:.1f}%')
"
```
