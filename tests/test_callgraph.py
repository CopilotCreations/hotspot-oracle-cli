"""
Tests for the callgraph module.
"""

import ast
import os
import sys
import tempfile
import unittest
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.callgraph import (
    FunctionType,
    FunctionNode,
    CallGraph,
    CallGraphVisitor,
    CallGraphBuilder,
    build_call_graph,
    IO_FUNCTIONS,
    IO_MODULES,
)


class TestFunctionType(unittest.TestCase):
    """Tests for FunctionType enum."""

    def test_function_types(self):
        """Test all function types exist.

        Verifies that each FunctionType enum member has the expected
        string value representation.
        """
        self.assertEqual(FunctionType.PUBLIC.value, "public")
        self.assertEqual(FunctionType.PRIVATE.value, "private")
        self.assertEqual(FunctionType.DUNDER.value, "dunder")
        self.assertEqual(FunctionType.STATICMETHOD.value, "staticmethod")
        self.assertEqual(FunctionType.CLASSMETHOD.value, "classmethod")
        self.assertEqual(FunctionType.PROPERTY.value, "property")


class TestFunctionNode(unittest.TestCase):
    """Tests for FunctionNode dataclass."""

    def test_fan_out(self):
        """Test fan_out property.

        Verifies that fan_out correctly returns the count of functions
        called by this function.
        """
        node = FunctionNode(
            name="test",
            qualified_name="module.test",
            filename="test.py",
            lineno=1,
            end_lineno=5,
            function_type=FunctionType.PUBLIC,
            is_method=False,
            class_name=None,
            calls={"a", "b", "c"},
        )
        self.assertEqual(node.fan_out, 3)

    def test_fan_in(self):
        """Test fan_in property.

        Verifies that fan_in correctly returns the count of functions
        that call this function.
        """
        node = FunctionNode(
            name="test",
            qualified_name="module.test",
            filename="test.py",
            lineno=1,
            end_lineno=5,
            function_type=FunctionType.PUBLIC,
            is_method=False,
            class_name=None,
            called_by={"x", "y"},
        )
        self.assertEqual(node.fan_in, 2)

    def test_is_public(self):
        """Test is_public property.

        Verifies that is_public correctly identifies public vs private
        functions based on function type.
        """
        public_node = FunctionNode(
            name="test",
            qualified_name="module.test",
            filename="test.py",
            lineno=1,
            end_lineno=5,
            function_type=FunctionType.PUBLIC,
            is_method=False,
            class_name=None,
        )
        private_node = FunctionNode(
            name="_test",
            qualified_name="module._test",
            filename="test.py",
            lineno=1,
            end_lineno=5,
            function_type=FunctionType.PRIVATE,
            is_method=False,
            class_name=None,
        )
        
        self.assertTrue(public_node.is_public)
        self.assertFalse(private_node.is_public)

    def test_is_entrypoint(self):
        """Test is_entrypoint property.

        Verifies that is_entrypoint correctly identifies functions that
        have no callers (entry points into the codebase).
        """
        entrypoint = FunctionNode(
            name="main",
            qualified_name="module.main",
            filename="test.py",
            lineno=1,
            end_lineno=5,
            function_type=FunctionType.PUBLIC,
            is_method=False,
            class_name=None,
            called_by=set(),
        )
        non_entrypoint = FunctionNode(
            name="helper",
            qualified_name="module.helper",
            filename="test.py",
            lineno=1,
            end_lineno=5,
            function_type=FunctionType.PUBLIC,
            is_method=False,
            class_name=None,
            called_by={"module.main"},
        )
        
        self.assertTrue(entrypoint.is_entrypoint)
        self.assertFalse(non_entrypoint.is_entrypoint)

    def test_to_dict(self):
        """Test conversion to dictionary.

        Verifies that to_dict returns a dictionary representation of the
        FunctionNode with all expected fields properly serialized.
        """
        node = FunctionNode(
            name="test",
            qualified_name="module.test",
            filename="test.py",
            lineno=1,
            end_lineno=5,
            function_type=FunctionType.PUBLIC,
            is_method=True,
            class_name="TestClass",
            has_io=True,
            has_recursion=False,
            decorators=["staticmethod"],
            arg_count=2,
        )
        result = node.to_dict()
        
        self.assertEqual(result["name"], "test")
        self.assertEqual(result["qualified_name"], "module.test")
        self.assertEqual(result["function_type"], "public")
        self.assertTrue(result["is_method"])
        self.assertEqual(result["class_name"], "TestClass")
        self.assertTrue(result["has_io"])
        self.assertFalse(result["has_recursion"])


class TestCallGraph(unittest.TestCase):
    """Tests for CallGraph dataclass."""

    def test_add_function(self):
        """Test adding a function to the graph.

        Verifies that add_function correctly stores a FunctionNode in
        the graph's functions dictionary keyed by qualified name.
        """
        graph = CallGraph()
        node = FunctionNode(
            name="test",
            qualified_name="module.test",
            filename="test.py",
            lineno=1,
            end_lineno=5,
            function_type=FunctionType.PUBLIC,
            is_method=False,
            class_name=None,
        )
        graph.add_function(node)
        
        self.assertIn("module.test", graph.functions)
        self.assertEqual(graph.functions["module.test"], node)

    def test_add_edge(self):
        """Test adding an edge between functions.

        Verifies that add_edge correctly creates a caller-callee
        relationship and updates both the edge set and the nodes'
        calls/called_by sets.
        """
        graph = CallGraph()
        
        caller = FunctionNode(
            name="caller",
            qualified_name="module.caller",
            filename="test.py",
            lineno=1,
            end_lineno=5,
            function_type=FunctionType.PUBLIC,
            is_method=False,
            class_name=None,
        )
        callee = FunctionNode(
            name="callee",
            qualified_name="module.callee",
            filename="test.py",
            lineno=10,
            end_lineno=15,
            function_type=FunctionType.PUBLIC,
            is_method=False,
            class_name=None,
        )
        
        graph.add_function(caller)
        graph.add_function(callee)
        graph.add_edge("module.caller", "module.callee")
        
        self.assertIn(("module.caller", "module.callee"), graph.edges)
        self.assertIn("module.callee", graph.functions["module.caller"].calls)
        self.assertIn("module.caller", graph.functions["module.callee"].called_by)

    def test_get_call_depth(self):
        """Test calculating call depth.

        Verifies that get_call_depth returns the maximum depth of calls
        from a function through the call graph. For a chain a->b->c,
        depth(a)=3, depth(b)=2, depth(c)=1.
        """
        graph = CallGraph()
        
        # Create a chain: a -> b -> c
        a = FunctionNode(
            name="a", qualified_name="m.a", filename="t.py",
            lineno=1, end_lineno=5, function_type=FunctionType.PUBLIC,
            is_method=False, class_name=None,
        )
        b = FunctionNode(
            name="b", qualified_name="m.b", filename="t.py",
            lineno=10, end_lineno=15, function_type=FunctionType.PUBLIC,
            is_method=False, class_name=None,
        )
        c = FunctionNode(
            name="c", qualified_name="m.c", filename="t.py",
            lineno=20, end_lineno=25, function_type=FunctionType.PUBLIC,
            is_method=False, class_name=None,
        )
        
        graph.add_function(a)
        graph.add_function(b)
        graph.add_function(c)
        graph.add_edge("m.a", "m.b")
        graph.add_edge("m.b", "m.c")
        
        self.assertEqual(graph.get_call_depth("m.a"), 3)
        self.assertEqual(graph.get_call_depth("m.b"), 2)
        self.assertEqual(graph.get_call_depth("m.c"), 1)

    def test_get_call_depth_with_cycle(self):
        """Test call depth with circular dependency.

        Verifies that get_call_depth handles circular dependencies
        gracefully without entering an infinite loop and returns
        a valid integer depth.
        """
        graph = CallGraph()
        
        a = FunctionNode(
            name="a", qualified_name="m.a", filename="t.py",
            lineno=1, end_lineno=5, function_type=FunctionType.PUBLIC,
            is_method=False, class_name=None,
        )
        b = FunctionNode(
            name="b", qualified_name="m.b", filename="t.py",
            lineno=10, end_lineno=15, function_type=FunctionType.PUBLIC,
            is_method=False, class_name=None,
        )
        
        graph.add_function(a)
        graph.add_function(b)
        graph.add_edge("m.a", "m.b")
        graph.add_edge("m.b", "m.a")
        
        # Should not infinite loop
        depth = graph.get_call_depth("m.a")
        self.assertIsInstance(depth, int)

    def test_get_reverse_call_depth(self):
        """Test calculating reverse call depth.

        Verifies that get_reverse_call_depth returns the maximum depth
        of callers leading to a function. For a chain a->b->c,
        reverse_depth(a)=0, reverse_depth(b)=1, reverse_depth(c)=2.
        """
        graph = CallGraph()
        
        # Create a chain: a -> b -> c
        a = FunctionNode(
            name="a", qualified_name="m.a", filename="t.py",
            lineno=1, end_lineno=5, function_type=FunctionType.PUBLIC,
            is_method=False, class_name=None,
        )
        b = FunctionNode(
            name="b", qualified_name="m.b", filename="t.py",
            lineno=10, end_lineno=15, function_type=FunctionType.PUBLIC,
            is_method=False, class_name=None,
        )
        c = FunctionNode(
            name="c", qualified_name="m.c", filename="t.py",
            lineno=20, end_lineno=25, function_type=FunctionType.PUBLIC,
            is_method=False, class_name=None,
        )
        
        graph.add_function(a)
        graph.add_function(b)
        graph.add_function(c)
        graph.add_edge("m.a", "m.b")
        graph.add_edge("m.b", "m.c")
        
        # a is an entrypoint (no callers)
        self.assertEqual(graph.get_reverse_call_depth("m.a"), 0)
        self.assertEqual(graph.get_reverse_call_depth("m.b"), 1)
        self.assertEqual(graph.get_reverse_call_depth("m.c"), 2)

    def test_callgraph_to_dict(self):
        """Test CallGraph conversion to dictionary.

        Verifies that to_dict returns a dictionary representation of the
        CallGraph containing functions, edges, and modules.
        """
        graph = CallGraph()
        graph.modules.add("module")
        
        node = FunctionNode(
            name="test",
            qualified_name="module.test",
            filename="test.py",
            lineno=1,
            end_lineno=5,
            function_type=FunctionType.PUBLIC,
            is_method=False,
            class_name=None,
        )
        graph.add_function(node)
        
        result = graph.to_dict()
        
        self.assertIn("functions", result)
        self.assertIn("edges", result)
        self.assertIn("modules", result)
        self.assertIn("module", result["modules"])


class TestCallGraphVisitor(unittest.TestCase):
    """Tests for CallGraphVisitor AST visitor."""

    def test_visit_simple_function(self):
        """Test visiting a simple function.

        Verifies that the visitor correctly parses a simple public
        function and extracts its metadata.
        """
        code = """
def hello():
    pass
"""
        tree = ast.parse(code)
        visitor = CallGraphVisitor("test.py", "test")
        visitor.visit(tree)
        
        self.assertEqual(len(visitor.functions), 1)
        self.assertIn("test.hello", visitor.functions)
        func = visitor.functions["test.hello"]
        self.assertEqual(func.name, "hello")
        self.assertEqual(func.function_type, FunctionType.PUBLIC)
        self.assertFalse(func.is_method)

    def test_visit_private_function(self):
        """Test visiting a private function.

        Verifies that functions starting with underscore are correctly
        identified as PRIVATE function type.
        """
        code = """
def _private():
    pass
"""
        tree = ast.parse(code)
        visitor = CallGraphVisitor("test.py", "test")
        visitor.visit(tree)
        
        func = visitor.functions["test._private"]
        self.assertEqual(func.function_type, FunctionType.PRIVATE)

    def test_visit_dunder_method(self):
        """Test visiting a dunder method.

        Verifies that methods with double underscores (like __init__)
        are correctly identified as DUNDER function type and marked
        as methods with their class name.
        """
        code = """
class Test:
    def __init__(self):
        pass
"""
        tree = ast.parse(code)
        visitor = CallGraphVisitor("test.py", "test")
        visitor.visit(tree)
        
        func = visitor.functions["test.Test.__init__"]
        self.assertEqual(func.function_type, FunctionType.DUNDER)
        self.assertTrue(func.is_method)
        self.assertEqual(func.class_name, "Test")

    def test_visit_decorated_function(self):
        """Test visiting decorated functions.

        Verifies that decorators like @staticmethod, @classmethod, and
        @property are correctly detected and set the appropriate
        function type.
        """
        code = """
class Test:
    @staticmethod
    def static_method():
        pass

    @classmethod
    def class_method(cls):
        pass

    @property
    def prop(self):
        return 1
"""
        tree = ast.parse(code)
        visitor = CallGraphVisitor("test.py", "test")
        visitor.visit(tree)
        
        static = visitor.functions["test.Test.static_method"]
        self.assertEqual(static.function_type, FunctionType.STATICMETHOD)
        
        classm = visitor.functions["test.Test.class_method"]
        self.assertEqual(classm.function_type, FunctionType.CLASSMETHOD)
        
        prop = visitor.functions["test.Test.prop"]
        self.assertEqual(prop.function_type, FunctionType.PROPERTY)

    def test_detect_io_operations(self):
        """Test detection of I/O operations.

        Verifies that functions containing I/O operations like open()
        are correctly marked with has_io=True.
        """
        code = """
def read_file():
    with open('test.txt') as f:
        return f.read()
"""
        tree = ast.parse(code)
        visitor = CallGraphVisitor("test.py", "test")
        visitor.visit(tree)
        
        func = visitor.functions["test.read_file"]
        self.assertTrue(func.has_io)

    def test_detect_function_calls(self):
        """Test detection of function calls.

        Verifies that simple function calls within a function body
        are correctly tracked in the calls set.
        """
        code = """
def a():
    b()
    c()

def b():
    pass

def c():
    pass
"""
        tree = ast.parse(code)
        visitor = CallGraphVisitor("test.py", "test")
        visitor.visit(tree)
        
        func_a = visitor.functions["test.a"]
        self.assertIn("b", func_a.calls)
        self.assertIn("c", func_a.calls)

    def test_detect_attribute_calls(self):
        """Test detection of attribute method calls.

        Verifies that method calls on objects (like obj.method())
        are correctly tracked with their full attribute path.
        """
        code = """
def process():
    obj.method()
    module.submodule.function()
"""
        tree = ast.parse(code)
        visitor = CallGraphVisitor("test.py", "test")
        visitor.visit(tree)
        
        func = visitor.functions["test.process"]
        self.assertIn("obj.method", func.calls)
        self.assertIn("module.submodule.function", func.calls)

    def test_extract_docstring(self):
        """Test extraction of docstrings.

        Verifies that function docstrings are correctly extracted
        and stored in the FunctionNode.
        """
        code = '''
def documented():
    """This is a docstring."""
    pass
'''
        tree = ast.parse(code)
        visitor = CallGraphVisitor("test.py", "test")
        visitor.visit(tree)
        
        func = visitor.functions["test.documented"]
        self.assertEqual(func.docstring, "This is a docstring.")

    def test_async_function(self):
        """Test visiting async functions.

        Verifies that async function definitions are correctly parsed
        and added to the functions dictionary.
        """
        code = """
async def async_func():
    pass
"""
        tree = ast.parse(code)
        visitor = CallGraphVisitor("test.py", "test")
        visitor.visit(tree)
        
        self.assertIn("test.async_func", visitor.functions)


class TestCallGraphBuilder(unittest.TestCase):
    """Tests for CallGraphBuilder class."""

    def setUp(self):
        """Set up test fixtures.

        Creates a temporary directory for test files.
        """
        self.temp_dir = tempfile.mkdtemp()

    def tearDown(self):
        """Clean up temporary directory.

        Removes the temporary directory and all its contents.
        """
        import shutil
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_build_empty_directory(self):
        """Test building graph from empty directory.

        Verifies that building a call graph from an empty directory
        produces an empty graph with no functions or edges.
        """
        builder = CallGraphBuilder(self.temp_dir)
        graph = builder.build()
        
        self.assertEqual(len(graph.functions), 0)
        self.assertEqual(len(graph.edges), 0)

    def test_build_single_file(self):
        """Test building graph from single file.

        Verifies that building a call graph from a single Python file
        correctly extracts all functions defined in that file.
        """
        test_file = Path(self.temp_dir) / "module.py"
        test_file.write_text("""
def hello():
    world()

def world():
    pass
""")
        
        builder = CallGraphBuilder(self.temp_dir)
        graph = builder.build()
        
        self.assertEqual(len(graph.functions), 2)
        self.assertIn("module.hello", graph.functions)
        self.assertIn("module.world", graph.functions)

    def test_build_multiple_files(self):
        """Test building graph from multiple files.

        Verifies that building a call graph from multiple Python files
        correctly extracts functions from all files.
        """
        (Path(self.temp_dir) / "a.py").write_text("def func_a(): pass")
        (Path(self.temp_dir) / "b.py").write_text("def func_b(): pass")
        
        builder = CallGraphBuilder(self.temp_dir)
        graph = builder.build()
        
        self.assertEqual(len(graph.functions), 2)
        self.assertIn("a.func_a", graph.functions)
        self.assertIn("b.func_b", graph.functions)

    def test_build_skips_special_directories(self):
        """Test that special directories are skipped.

        Verifies that directories like __pycache__ are excluded from
        the call graph analysis while regular directories are included.
        """
        (Path(self.temp_dir) / "src").mkdir()
        (Path(self.temp_dir) / "src" / "module.py").write_text("def func(): pass")
        
        (Path(self.temp_dir) / "__pycache__").mkdir()
        (Path(self.temp_dir) / "__pycache__" / "cached.py").write_text("def cached(): pass")
        
        builder = CallGraphBuilder(self.temp_dir)
        graph = builder.build()
        
        # Should find src/module.py but not __pycache__/cached.py
        func_names = [f.name for f in graph.functions.values()]
        self.assertIn("func", func_names)
        self.assertNotIn("cached", func_names)

    def test_resolve_edges(self):
        """Test that call edges are resolved correctly.

        Verifies that function call relationships within the same module
        are correctly resolved and stored as edges in the graph.
        """
        test_file = Path(self.temp_dir) / "module.py"
        test_file.write_text("""
def caller():
    callee()

def callee():
    pass
""")
        
        builder = CallGraphBuilder(self.temp_dir)
        graph = builder.build()
        
        self.assertIn(("module.caller", "module.callee"), graph.edges)
        self.assertIn("module.callee", graph.functions["module.caller"].calls)
        self.assertIn("module.caller", graph.functions["module.callee"].called_by)


class TestBuildCallGraph(unittest.TestCase):
    """Tests for build_call_graph function."""

    def setUp(self):
        """Set up test fixtures.

        Creates a temporary directory for test files.
        """
        self.temp_dir = tempfile.mkdtemp()

    def tearDown(self):
        """Clean up temporary directory.

        Removes the temporary directory and all its contents.
        """
        import shutil
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_build_call_graph_function(self):
        """Test the main entry point function.

        Verifies that build_call_graph returns a properly constructed
        CallGraph instance with functions extracted from the directory.
        """
        test_file = Path(self.temp_dir) / "test.py"
        test_file.write_text("def test_func(): pass")
        
        graph = build_call_graph(self.temp_dir)
        
        self.assertIsInstance(graph, CallGraph)
        self.assertEqual(len(graph.functions), 1)


class TestIODetection(unittest.TestCase):
    """Tests for I/O detection constants."""

    def test_io_functions(self):
        """Test that common I/O functions are included.

        Verifies that the IO_FUNCTIONS set contains common I/O related
        function names used for detecting I/O operations in code.
        """
        self.assertIn("open", IO_FUNCTIONS)
        self.assertIn("read", IO_FUNCTIONS)
        self.assertIn("write", IO_FUNCTIONS)
        self.assertIn("print", IO_FUNCTIONS)

    def test_io_modules(self):
        """Test that common I/O modules are included.

        Verifies that the IO_MODULES set contains common I/O related
        module names used for detecting I/O operations in code.
        """
        self.assertIn("os", IO_MODULES)
        self.assertIn("io", IO_MODULES)
        self.assertIn("socket", IO_MODULES)


if __name__ == "__main__":
    unittest.main()
