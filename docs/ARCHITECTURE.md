# Architecture Documentation

This document describes the architecture of the Performance Hotspots Analyzer tool.

## Overview

The tool is designed with a modular architecture that separates concerns into distinct components:

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              CLI (run.py)                                    │
│                         Command-line interface                               │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                    ┌─────────────────┼─────────────────┐
                    │                 │                 │
                    ▼                 ▼                 ▼
┌─────────────────────────┐ ┌─────────────────┐ ┌─────────────────────────────┐
│   profiler_runner.py    │ │  callgraph.py   │ │        reporter.py          │
│   Runtime Profiling     │ │ Static Analysis │ │     Output Formatting       │
└─────────────────────────┘ └─────────────────┘ └─────────────────────────────┘
                    │                 │                         ▲
                    │                 │                         │
                    └────────┬────────┘                         │
                             │                                  │
                             ▼                                  │
                    ┌─────────────────┐                         │
                    │    scorer.py    │─────────────────────────┘
                    │ Impact Scoring  │
                    └─────────────────┘
```

## Module Descriptions

### 1. CLI Entry Point (`run.py`)

**Purpose**: Provides the command-line interface and orchestrates the analysis pipeline.

**Responsibilities**:
- Parse command-line arguments
- Validate inputs
- Coordinate module execution
- Handle errors gracefully

**Key Functions**:
- `parse_args()`: Parse and validate CLI arguments
- `main()`: Main entry point orchestrating the pipeline

### 2. Profiler Runner (`src/profiler_runner.py`)

**Purpose**: Handles runtime profiling of Python code using cProfile.

**Key Classes**:

#### `FunctionStats`
Dataclass holding profiling statistics for a single function:
- `filename`: Source file path
- `lineno`: Line number
- `function_name`: Function name
- `ncalls`: Number of calls
- `tottime`: Total time (exclusive)
- `cumtime`: Cumulative time (inclusive)
- `callers`: Dict of caller functions
- `callees`: Dict of called functions

#### `ProfilingResult`
Dataclass representing the complete profiling result:
- `success`: Whether profiling succeeded
- `stats`: Dict of function statistics
- `error_message`: Error if failed
- `total_time`: Total profiled time

#### `ProfilerRunner`
Main class for running profiling:
- `detect_test_runner()`: Auto-detect pytest/unittest
- `run_with_pytest()`: Profile using pytest
- `run_with_entrypoint()`: Profile specific script
- `profile_code_directly()`: Profile code string (for testing)

**Data Flow**:
```
Repository Path → ProfilerRunner → cProfile → pstats.Stats → ProfilingResult
```

### 3. Call Graph (`src/callgraph.py`)

**Purpose**: Build static call graphs from Python source code using AST analysis.

**Key Classes**:

#### `FunctionType` (Enum)
Classification of function types:
- `PUBLIC`: Public functions
- `PRIVATE`: Functions starting with `_`
- `DUNDER`: Dunder methods (`__init__`, etc.)
- `STATICMETHOD`, `CLASSMETHOD`, `PROPERTY`

#### `FunctionNode`
Represents a function in the call graph:
- `name`: Simple function name
- `qualified_name`: Full dotted name
- `filename`, `lineno`: Location
- `function_type`: Classification
- `calls`: Set of called functions
- `called_by`: Set of callers
- `has_io`: Whether it contains I/O
- `has_recursion`: Whether it's recursive

#### `CallGraph`
The complete call graph:
- `functions`: Dict of FunctionNode
- `edges`: List of (caller, callee) tuples
- `modules`: Set of module names

#### `CallGraphVisitor`
AST visitor that extracts function information:
- Visits function definitions
- Tracks class context
- Detects I/O operations
- Captures function calls

#### `CallGraphBuilder`
Builds the call graph from a repository:
- Finds Python files
- Parses AST
- Resolves call edges

**Data Flow**:
```
Repository Path → Find .py files → Parse AST → Extract Functions → Resolve Edges → CallGraph
```

### 4. Scorer (`src/scorer.py`)

**Purpose**: Compute impact scores by combining profiling data with call graph analysis.

**Key Classes**:

#### `OptimizationCategory` (Enum)
Categories of optimization suggestions:
- `ALGORITHMIC`: Algorithm improvements
- `CACHING`: Memoization/caching
- `IO`: I/O optimization
- `BATCHING`: Batch operations
- `VECTORIZATION`: Use vectorized operations
- `PARALLELIZATION`: Parallel processing
- `MEMORY`: Memory optimization

#### `ScoringWeights`
Configurable weights for the impact formula:
- `cumtime_weight`: Weight for cumulative time
- `call_count_weight`: Weight for call frequency
- `fan_out_weight`: Weight for downstream calls
- `call_depth_weight`: Penalty for deep functions
- `public_surface_weight`: Boost for public APIs
- `io_weight`: Boost for I/O operations
- `recursion_penalty`: Penalty for recursion

#### `MetricBreakdown`
Detailed metrics for a function:
- All raw metrics
- Individual weighted contributions

#### `Hotspot`
A ranked performance hotspot:
- Function identification
- Impact score
- Metrics breakdown
- Optimization suggestion

#### `ImpactScorer`
Main scoring logic:
- `score()`: Compute and rank hotspots
- `_compute_impact_score()`: Apply the impact formula
- `_suggest_optimization()`: Determine optimization category

**Impact Score Formula**:
```python
impact = base_score × call_count_factor × fan_out_factor × depth_factor × public_factor × io_factor × recursion_factor
```

Where:
- `base_score = cumtime × cumtime_weight`
- `call_count_factor = 1 + log1p(call_count) × call_count_weight`
- `fan_out_factor = 1 + fan_out × fan_out_weight`
- `depth_factor = 1 / (1 + reverse_call_depth × call_depth_weight)`
- `public_factor = public_surface_weight if is_public else 1`
- `io_factor = io_weight if has_io else 1`
- `recursion_factor = recursion_penalty if has_recursion else 1`

### 5. Reporter (`src/reporter.py`)

**Purpose**: Generate formatted output from scoring results.

**Key Classes**:

#### `ReportConfig`
Configuration for report output:
- `format`: "console" or "json"
- `show_call_graph`: Include call graph in output
- `show_raw_stats`: Include raw profiler stats
- `color_enabled`: Use ANSI colors

#### `Reporter`
Generates reports:
- `report()`: Main entry point
- `_report_console()`: Generate console table
- `_report_json()`: Generate JSON output

**Console Output Sections**:
1. Header with title
2. Summary (functions analyzed, time, etc.)
3. Hotspots table (sorted by impact)
4. Detailed analysis (top 5 with explanations)
5. Footer

**JSON Output Structure**:
```json
{
  "summary": {...},
  "hotspots": [...],
  "weights_used": {...},
  "call_graph": {...},         // if requested
  "raw_profiler_stats": {...}  // if requested
}
```

## Data Flow

The complete data flow through the system:

```
1. Input: Repository Path
   │
2. ├──→ ProfilerRunner
   │     │
   │     └──→ Run tests/script with cProfile
   │          │
   │          └──→ ProfilingResult (function stats)
   │
   └──→ CallGraphBuilder
         │
         └──→ Parse all .py files
              │
              └──→ CallGraph (nodes + edges)

3. Scorer
   │
   ├──→ Merge profiling stats with call graph
   │
   ├──→ Compute impact scores
   │
   └──→ Rank and select top N hotspots
        │
        └──→ ScoringResult

4. Reporter
   │
   └──→ Format output (console/JSON)
        │
        └──→ Output to stdout/file
```

## Design Principles

### 1. Separation of Concerns
Each module has a single responsibility:
- Profiling is separate from analysis
- Scoring is separate from output
- Static and dynamic analysis are independent

### 2. Stdlib Only
The tool uses only Python standard library to:
- Minimize dependencies
- Ensure portability
- Reduce installation complexity

### 3. Deterministic Results
Given the same input:
- Call graph is deterministic
- Scoring uses stable sorting
- Output is reproducible

### 4. Graceful Degradation
The tool handles failures gracefully:
- Invalid Python files are skipped
- Missing profiling data uses static analysis only
- Errors don't crash the tool

### 5. Extensibility
The architecture supports extensions:
- Custom scoring weights
- New optimization categories
- Additional output formats

## Error Handling

### Profiling Errors
- Timeout after 5 minutes
- Capture subprocess errors
- Return ProfilingResult with `success=False`

### Parsing Errors
- Skip files with syntax errors
- Log warnings (not errors)
- Continue with remaining files

### Scoring Errors
- Filter out functions with negligible metrics
- Handle missing call graph matches
- Return empty list if no hotspots found

## Performance Considerations

### Call Graph Building
- Skip common non-source directories
- Use AST parsing (faster than regex)
- Single pass through files

### Profiling
- Use cProfile (C implementation)
- Subprocess isolation
- Timeout protection

### Scoring
- O(n) for profiled functions
- O(n log n) for sorting
- Lazy depth calculation (cached)

## Testing Strategy

### Unit Tests
- Each module has dedicated test file
- Test individual functions/classes
- Mock external dependencies

### Integration Tests
- End-to-end pipeline tests
- Sample project fixtures
- Error condition tests

### Coverage Target
- Minimum 75% code coverage
- Critical paths fully covered
- Edge cases tested
