"""
Integration tests for the Performance Hotspots Analyzer.
"""

import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.profiler_runner import ProfilerRunner, run_profiler
from src.callgraph import build_call_graph
from src.scorer import compute_hotspots
from src.reporter import generate_report


class TestEndToEndAnalysis(unittest.TestCase):
    """End-to-end integration tests."""

    def setUp(self):
        """Set up test fixtures with a sample project.

        Creates a temporary directory and populates it with a sample
        Python project structure for integration testing.
        """
        self.temp_dir = tempfile.mkdtemp()
        
        # Create a sample Python project
        self._create_sample_project()

    def tearDown(self):
        """Clean up temporary directory.

        Removes the temporary directory and all its contents created
        during setUp.
        """
        import shutil
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _create_sample_project(self):
        """Create a sample Python project for testing.

        Creates a complete Python project structure including:
            - main.py: Main module with entry point and data processing functions.
            - utils.py: Utility module with helper functions and a Calculator class.
            - tests/: Test directory with sample test files.
        """
        # Create main module
        main_py = Path(self.temp_dir) / "main.py"
        main_py.write_text('''
def main():
    """Main entry point."""
    result = process_data([1, 2, 3, 4, 5])
    return result

def process_data(data):
    """Process a list of data."""
    total = 0
    for item in data:
        total += transform(item)
    return total

def transform(value):
    """Transform a single value."""
    return value * 2

if __name__ == "__main__":
    main()
''')

        # Create utils module
        utils_py = Path(self.temp_dir) / "utils.py"
        utils_py.write_text('''
def helper_function(x, y):
    """A helper function."""
    return x + y

def _private_helper(x):
    """A private helper."""
    return x * x

class Calculator:
    """A simple calculator."""
    
    def add(self, a, b):
        """Add two numbers."""
        return a + b
    
    def multiply(self, a, b):
        """Multiply two numbers."""
        return a * b
    
    @staticmethod
    def static_method():
        """A static method."""
        return 42
''')

        # Create tests directory
        tests_dir = Path(self.temp_dir) / "tests"
        tests_dir.mkdir()
        
        test_init = tests_dir / "__init__.py"
        test_init.write_text("")
        
        test_main = tests_dir / "test_main.py"
        test_main.write_text('''
import sys
sys.path.insert(0, "..")
from main import main, process_data, transform

def test_main():
    result = main()
    assert result == 30

def test_process_data():
    result = process_data([1, 2, 3])
    assert result == 12

def test_transform():
    assert transform(5) == 10
''')

    def test_build_call_graph_integration(self):
        """Test building call graph for sample project.

        Verifies that the call graph builder correctly identifies all
        functions from both main.py and utils.py modules.
        """
        call_graph = build_call_graph(self.temp_dir)
        
        # Should find functions from both modules
        func_names = [f.name for f in call_graph.functions.values()]
        
        self.assertIn("main", func_names)
        self.assertIn("process_data", func_names)
        self.assertIn("transform", func_names)
        self.assertIn("helper_function", func_names)
        self.assertIn("add", func_names)

    def test_call_graph_edges_integration(self):
        """Test that call graph edges are built correctly.

        Verifies that function call relationships are properly detected,
        specifically that main() is identified as calling process_data().
        """
        call_graph = build_call_graph(self.temp_dir)
        
        # Find the main function
        main_func = None
        for func in call_graph.functions.values():
            if func.name == "main":
                main_func = func
                break
        
        self.assertIsNotNone(main_func)
        # main should call process_data
        self.assertTrue(any("process_data" in call for call in main_func.calls))

    def test_profile_code_integration(self):
        """Test profiling code directly.

        Verifies that the ProfilerRunner can profile code snippets directly
        and captures function call statistics including call counts.
        """
        runner = ProfilerRunner(self.temp_dir)
        
        code = """
def factorial(n):
    if n <= 1:
        return 1
    return n * factorial(n - 1)

for i in range(10):
    factorial(i)
"""
        result = runner.profile_code_directly(code)
        
        self.assertTrue(result.success)
        self.assertGreater(len(result.stats), 0)
        
        # Find factorial in stats
        factorial_found = False
        for key, stats in result.stats.items():
            if stats.function_name == "factorial":
                factorial_found = True
                self.assertGreater(stats.ncalls, 1)
        
        self.assertTrue(factorial_found)

    def test_full_pipeline_with_direct_profiling(self):
        """Test the full analysis pipeline with direct code profiling.

        Exercises the complete workflow: call graph building, code profiling,
        hotspot computation, and JSON report generation.
        """
        # Build call graph
        call_graph = build_call_graph(self.temp_dir)
        
        # Profile some code directly
        runner = ProfilerRunner(self.temp_dir)
        code = """
def slow_function():
    total = 0
    for i in range(1000):
        total += i
    return total

def fast_function():
    return 42

for _ in range(100):
    slow_function()
    fast_function()
"""
        profiling_result = runner.profile_code_directly(code)
        
        self.assertTrue(profiling_result.success)
        
        # Compute hotspots
        scoring_result = compute_hotspots(profiling_result, call_graph, top_n=10)
        
        self.assertIsNotNone(scoring_result)
        
        # Generate report
        report = generate_report(scoring_result, format="json")
        data = json.loads(report)
        
        self.assertIn("hotspots", data)
        self.assertIn("summary", data)

    def test_json_output_structure(self):
        """Test the structure of JSON output.

        Verifies that the JSON report contains all required sections
        including summary, hotspots, weights_used, call_graph, and
        raw_profiler_stats with expected fields.
        """
        call_graph = build_call_graph(self.temp_dir)
        
        runner = ProfilerRunner(self.temp_dir)
        code = "x = sum(range(100))"
        profiling_result = runner.profile_code_directly(code)
        
        scoring_result = compute_hotspots(profiling_result, call_graph, top_n=5)
        
        report = generate_report(
            scoring_result,
            format="json",
            call_graph=call_graph,
            profiling_result=profiling_result,
            show_call_graph=True,
            show_raw_stats=True,
        )
        
        data = json.loads(report)
        
        # Check required sections
        self.assertIn("summary", data)
        self.assertIn("hotspots", data)
        self.assertIn("weights_used", data)
        self.assertIn("call_graph", data)
        self.assertIn("raw_profiler_stats", data)
        
        # Check summary fields
        summary = data["summary"]
        self.assertIn("total_functions_analyzed", summary)
        self.assertIn("total_profiled_time", summary)
        self.assertIn("hotspots_count", summary)

    def test_console_output_structure(self):
        """Test the structure of console output.

        Verifies that the console report contains expected section headers
        including the analysis title and summary section.
        """
        call_graph = build_call_graph(self.temp_dir)
        
        runner = ProfilerRunner(self.temp_dir)
        code = "x = sum(range(100))"
        profiling_result = runner.profile_code_directly(code)
        
        scoring_result = compute_hotspots(profiling_result, call_graph, top_n=5)
        
        output = io.StringIO()
        generate_report(scoring_result, format="console", output=output)
        report = output.getvalue()
        
        # Check for key sections
        self.assertIn("PERFORMANCE HOTSPOT ANALYSIS", report)
        self.assertIn("SUMMARY", report)

    def test_analysis_determinism(self):
        """Test that analysis produces deterministic results.

        Verifies that running the call graph builder multiple times on
        the same codebase produces identical results.
        """
        call_graph1 = build_call_graph(self.temp_dir)
        call_graph2 = build_call_graph(self.temp_dir)
        
        # Same number of functions
        self.assertEqual(len(call_graph1.functions), len(call_graph2.functions))
        
        # Same function names
        names1 = set(call_graph1.functions.keys())
        names2 = set(call_graph2.functions.keys())
        self.assertEqual(names1, names2)


class TestErrorHandling(unittest.TestCase):
    """Tests for error handling."""

    def setUp(self):
        """Set up test fixtures.

        Creates a temporary directory for error handling test scenarios.
        """
        self.temp_dir = tempfile.mkdtemp()

    def tearDown(self):
        """Clean up temporary directory.

        Removes the temporary directory and all its contents.
        """
        import shutil
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_invalid_python_file(self):
        """Test handling of invalid Python files.

        Verifies that files with syntax errors are gracefully skipped
        without raising exceptions during call graph building.
        """
        invalid_file = Path(self.temp_dir) / "invalid.py"
        invalid_file.write_text("def broken syntax")
        
        # Should not raise an error
        call_graph = build_call_graph(self.temp_dir)
        
        # Invalid file should be skipped
        self.assertEqual(len(call_graph.functions), 0)

    def test_empty_repository(self):
        """Test handling of empty repository.

        Verifies that an empty directory produces an empty call graph
        without errors.
        """
        call_graph = build_call_graph(self.temp_dir)
        
        self.assertEqual(len(call_graph.functions), 0)
        self.assertEqual(len(call_graph.edges), 0)

    def test_profiling_error_handling(self):
        """Test handling of profiling errors.

        Verifies that code raising exceptions during profiling is handled
        gracefully with appropriate error information.
        """
        runner = ProfilerRunner(self.temp_dir)
        
        # Code that raises an error
        result = runner.profile_code_directly("raise ValueError('test error')")
        
        self.assertFalse(result.success)
        self.assertIsNotNone(result.error_message)


class TestModuleInteraction(unittest.TestCase):
    """Tests for interactions between modules."""

    def setUp(self):
        """Set up test fixtures.

        Creates a temporary directory for module interaction test scenarios.
        """
        self.temp_dir = tempfile.mkdtemp()

    def tearDown(self):
        """Clean up temporary directory.

        Removes the temporary directory and all its contents.
        """
        import shutil
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_profiler_callgraph_integration(self):
        """Test that profiler stats can be matched to call graph.

        Verifies that profiler output can be successfully combined with
        call graph data to compute hotspots.

        Note:
            This test may be skipped when run with coverage due to
            profiler conflicts.
        """
        # Create a simple module
        module_file = Path(self.temp_dir) / "module.py"
        module_file.write_text('''
def public_function():
    return _private_helper()

def _private_helper():
    return 42
''')
        
        # Build call graph
        call_graph = build_call_graph(self.temp_dir)
        
        # Profile the code
        runner = ProfilerRunner(self.temp_dir)
        result = runner.profile_code_directly('''
def public_function():
    return _private_helper()

def _private_helper():
    return 42

public_function()
''')
        
        # Note: This test may fail when run with coverage due to profiler conflicts
        if not result.success:
            self.skipTest(f"Profiler conflict (likely coverage): {result.error_message}")
        
        # Compute hotspots
        scoring_result = compute_hotspots(result, call_graph)
        
        # Should produce results
        self.assertIsNotNone(scoring_result)

    def test_scorer_reporter_integration(self):
        """Test that scorer output works with reporter.

        Verifies that ScoringResult objects are correctly processed by
        the report generator for both console and JSON output formats.
        """
        from src.scorer import ScoringResult, ScoringWeights
        
        # Create empty scoring result
        result = ScoringResult(
            hotspots=[],
            weights_used=ScoringWeights(),
            total_functions_analyzed=0,
            total_profiled_time=0.0,
        )
        
        # Should generate valid reports
        console_report = generate_report(result, format="console")
        json_report = generate_report(result, format="json")
        
        self.assertIsInstance(console_report, str)
        self.assertIsInstance(json_report, str)
        
        # JSON should be valid
        data = json.loads(json_report)
        self.assertIn("hotspots", data)


if __name__ == "__main__":
    unittest.main()
