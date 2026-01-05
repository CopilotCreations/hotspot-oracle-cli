"""
Call Graph Module

Builds static call graphs from Python source code using AST analysis.
Detects public functions, library boundaries, recursion, and I/O operations.
"""

import ast
import os
from pathlib import Path
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple
from enum import Enum


class FunctionType(Enum):
    """Classification of function types."""
    PUBLIC = "public"
    PRIVATE = "private"
    DUNDER = "dunder"
    STATICMETHOD = "staticmethod"
    CLASSMETHOD = "classmethod"
    PROPERTY = "property"


@dataclass
class FunctionNode:
    """Represents a function in the call graph."""
    name: str
    qualified_name: str
    filename: str
    lineno: int
    end_lineno: int
    function_type: FunctionType
    is_method: bool
    class_name: Optional[str]
    calls: Set[str] = field(default_factory=set)
    called_by: Set[str] = field(default_factory=set)
    has_io: bool = False
    has_recursion: bool = False
    decorators: List[str] = field(default_factory=list)
    docstring: Optional[str] = None
    arg_count: int = 0

    @property
    def fan_out(self) -> int:
        """Number of functions this function calls."""
        return len(self.calls)

    @property
    def fan_in(self) -> int:
        """Number of functions that call this function."""
        return len(self.called_by)

    @property
    def is_public(self) -> bool:
        """Check if this is a public function."""
        return self.function_type == FunctionType.PUBLIC

    @property
    def is_entrypoint(self) -> bool:
        """Check if this could be an entrypoint (public with no callers)."""
        return self.is_public and len(self.called_by) == 0

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization.

        Returns:
            dict: A dictionary representation of the FunctionNode suitable
                for JSON serialization.
        """
        return {
            "name": self.name,
            "qualified_name": self.qualified_name,
            "filename": self.filename,
            "lineno": self.lineno,
            "end_lineno": self.end_lineno,
            "function_type": self.function_type.value,
            "is_method": self.is_method,
            "class_name": self.class_name,
            "calls": list(self.calls),
            "called_by": list(self.called_by),
            "has_io": self.has_io,
            "has_recursion": self.has_recursion,
            "decorators": self.decorators,
            "fan_out": self.fan_out,
            "fan_in": self.fan_in,
            "arg_count": self.arg_count,
        }


@dataclass
class CallGraph:
    """Represents the complete call graph of a codebase."""
    functions: Dict[str, FunctionNode] = field(default_factory=dict)
    edges: List[Tuple[str, str]] = field(default_factory=list)
    modules: Set[str] = field(default_factory=set)

    def add_function(self, func: FunctionNode) -> None:
        """Add a function to the graph.

        Args:
            func: The FunctionNode to add to the call graph.
        """
        self.functions[func.qualified_name] = func

    def add_edge(self, caller: str, callee: str) -> None:
        """Add a call edge between two functions.

        Args:
            caller: Qualified name of the calling function.
            callee: Qualified name of the called function.
        """
        self.edges.append((caller, callee))
        if caller in self.functions:
            self.functions[caller].calls.add(callee)
        if callee in self.functions:
            self.functions[callee].called_by.add(caller)

    def get_call_depth(self, func_name: str, visited: Optional[Set[str]] = None) -> int:
        """
        Calculate the maximum call depth from this function.

        Args:
            func_name: Qualified function name.
            visited: Set of visited functions (for cycle detection).

        Returns:
            Maximum call depth from this function.
        """
        if visited is None:
            visited = set()

        if func_name in visited:
            return 0  # Cycle detected

        if func_name not in self.functions:
            return 0

        visited.add(func_name)
        func = self.functions[func_name]

        if not func.calls:
            return 1

        max_depth = 0
        for callee in func.calls:
            depth = self.get_call_depth(callee, visited.copy())
            max_depth = max(max_depth, depth)

        return max_depth + 1

    def get_reverse_call_depth(self, func_name: str, visited: Optional[Set[str]] = None) -> int:
        """
        Calculate how deep this function is from entrypoints.

        Args:
            func_name: Qualified function name.
            visited: Set of visited functions.

        Returns:
            Depth from entrypoints (0 if it is an entrypoint).
        """
        if visited is None:
            visited = set()

        if func_name in visited:
            return 0

        if func_name not in self.functions:
            return 0

        visited.add(func_name)
        func = self.functions[func_name]

        if not func.called_by:
            return 0  # This is an entrypoint

        min_depth = float('inf')
        for caller in func.called_by:
            depth = self.get_reverse_call_depth(caller, visited.copy())
            min_depth = min(min_depth, depth)

        return min_depth + 1 if min_depth != float('inf') else 0

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization.

        Returns:
            dict: A dictionary representation of the CallGraph containing
                functions, edges, and modules.
        """
        return {
            "functions": {k: v.to_dict() for k, v in self.functions.items()},
            "edges": self.edges,
            "modules": list(self.modules),
        }


# I/O function names that indicate I/O operations
IO_FUNCTIONS = {
    'open', 'read', 'write', 'close', 'print', 'input',
    'readline', 'readlines', 'writelines',
    'send', 'recv', 'connect', 'accept', 'bind', 'listen',
    'get', 'post', 'put', 'delete', 'patch',  # HTTP methods
    'execute', 'fetchone', 'fetchall', 'fetchmany', 'commit', 'rollback',  # DB
    'sleep',
}

# I/O module names
IO_MODULES = {
    'os', 'sys', 'io', 'socket', 'http', 'urllib', 'requests',
    'sqlite3', 'psycopg2', 'pymysql', 'asyncio', 'aiohttp',
    'subprocess', 'multiprocessing', 'threading', 'queue',
    'json', 'pickle', 'csv', 'xml', 'logging',
}


class CallGraphVisitor(ast.NodeVisitor):
    """AST visitor that builds a call graph."""

    def __init__(self, filename: str, module_name: str):
        """Initialize the CallGraphVisitor.

        Args:
            filename: Path to the source file being analyzed.
            module_name: The Python module name for the file.
        """
        self.filename = filename
        self.module_name = module_name
        self.functions: Dict[str, FunctionNode] = {}
        self.current_class: Optional[str] = None
        self.current_function: Optional[str] = None
        self.calls: List[Tuple[str, str, int]] = []  # (caller, callee, lineno)

    def _get_function_type(self, node: ast.FunctionDef, decorators: List[str]) -> FunctionType:
        """Determine the type of function based on name and decorators.

        Args:
            node: The AST node representing the function definition.
            decorators: List of decorator names applied to the function.

        Returns:
            FunctionType: The classification of the function type.
        """
        if node.name.startswith('__') and node.name.endswith('__'):
            return FunctionType.DUNDER
        if 'staticmethod' in decorators:
            return FunctionType.STATICMETHOD
        if 'classmethod' in decorators:
            return FunctionType.CLASSMETHOD
        if 'property' in decorators:
            return FunctionType.PROPERTY
        if node.name.startswith('_'):
            return FunctionType.PRIVATE
        return FunctionType.PUBLIC

    def _get_qualified_name(self, name: str) -> str:
        """Get fully qualified name for a function.

        Args:
            name: The simple function name.

        Returns:
            str: The fully qualified name including module and class context.
        """
        parts = [self.module_name]
        if self.current_class:
            parts.append(self.current_class)
        parts.append(name)
        return '.'.join(parts)

    def _extract_decorators(self, node: ast.FunctionDef) -> List[str]:
        """Extract decorator names from a function.

        Args:
            node: The AST node representing the function definition.

        Returns:
            List[str]: List of decorator names applied to the function.
        """
        decorators = []
        for dec in node.decorator_list:
            if isinstance(dec, ast.Name):
                decorators.append(dec.id)
            elif isinstance(dec, ast.Attribute):
                decorators.append(dec.attr)
            elif isinstance(dec, ast.Call):
                if isinstance(dec.func, ast.Name):
                    decorators.append(dec.func.id)
                elif isinstance(dec.func, ast.Attribute):
                    decorators.append(dec.func.attr)
        return decorators

    def _get_docstring(self, node: ast.FunctionDef) -> Optional[str]:
        """Extract docstring from a function.

        Args:
            node: The AST node representing the function definition.

        Returns:
            Optional[str]: The docstring if present, None otherwise.
        """
        return ast.get_docstring(node)

    def _check_for_io(self, node: ast.FunctionDef) -> bool:
        """Check if the function contains I/O operations.

        Args:
            node: The AST node representing the function definition.

        Returns:
            bool: True if the function contains I/O operations, False otherwise.
        """
        for child in ast.walk(node):
            if isinstance(child, ast.Call):
                if isinstance(child.func, ast.Name):
                    if child.func.id in IO_FUNCTIONS:
                        return True
                elif isinstance(child.func, ast.Attribute):
                    if child.func.attr in IO_FUNCTIONS:
                        return True
            elif isinstance(child, ast.Import):
                for alias in child.names:
                    if alias.name.split('.')[0] in IO_MODULES:
                        return True
            elif isinstance(child, ast.ImportFrom):
                if child.module and child.module.split('.')[0] in IO_MODULES:
                    return True
        return False

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        """Visit a class definition.

        Args:
            node: The AST node representing the class definition.
        """
        old_class = self.current_class
        self.current_class = node.name
        self.generic_visit(node)
        self.current_class = old_class

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        """Visit a function definition.

        Args:
            node: The AST node representing the function definition.
        """
        decorators = self._extract_decorators(node)
        func_type = self._get_function_type(node, decorators)
        qualified_name = self._get_qualified_name(node.name)

        func_node = FunctionNode(
            name=node.name,
            qualified_name=qualified_name,
            filename=self.filename,
            lineno=node.lineno,
            end_lineno=getattr(node, 'end_lineno', node.lineno),
            function_type=func_type,
            is_method=self.current_class is not None,
            class_name=self.current_class,
            decorators=decorators,
            docstring=self._get_docstring(node),
            has_io=self._check_for_io(node),
            arg_count=len(node.args.args),
        )

        self.functions[qualified_name] = func_node

        # Visit function body to find calls
        old_function = self.current_function
        self.current_function = qualified_name
        self.generic_visit(node)
        self.current_function = old_function

        # Check for recursion
        if qualified_name in func_node.calls:
            func_node.has_recursion = True

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        """Visit an async function definition (treat same as regular function).

        Args:
            node: The AST node representing the async function definition.
        """
        # Convert to regular FunctionDef handling
        self.visit_FunctionDef(node)  # type: ignore

    def visit_Call(self, node: ast.Call) -> None:
        """Visit a function call.

        Args:
            node: The AST node representing the function call.
        """
        if self.current_function:
            callee_name = self._resolve_call_name(node)
            if callee_name:
                self.calls.append((self.current_function, callee_name, node.lineno))
                if self.current_function in self.functions:
                    self.functions[self.current_function].calls.add(callee_name)

        self.generic_visit(node)

    def _resolve_call_name(self, node: ast.Call) -> Optional[str]:
        """Resolve the name of a called function.

        Args:
            node: The AST node representing the function call.

        Returns:
            Optional[str]: The resolved function name, or None if unresolvable.
        """
        if isinstance(node.func, ast.Name):
            return node.func.id
        elif isinstance(node.func, ast.Attribute):
            # Try to resolve attribute calls
            parts = []
            current = node.func
            while isinstance(current, ast.Attribute):
                parts.append(current.attr)
                current = current.value
            if isinstance(current, ast.Name):
                parts.append(current.id)
            parts.reverse()
            return '.'.join(parts)
        return None


class CallGraphBuilder:
    """Builds call graphs from Python source files."""

    def __init__(self, repo_path: str):
        """
        Initialize the call graph builder.

        Args:
            repo_path: Path to the repository root.
        """
        self.repo_path = Path(repo_path).resolve()
        self.graph = CallGraph()

    def build(self) -> CallGraph:
        """
        Build the call graph for all Python files in the repository.

        Returns:
            The constructed CallGraph.
        """
        python_files = self._find_python_files()

        for filepath in python_files:
            self._process_file(filepath)

        # Resolve call edges
        self._resolve_edges()

        return self.graph

    def _find_python_files(self) -> List[Path]:
        """Find all Python files in the repository.

        Returns:
            List[Path]: List of paths to Python files in the repository.
        """
        python_files = []
        for root, dirs, files in os.walk(self.repo_path):
            # Skip common non-source directories
            dirs[:] = [d for d in dirs if d not in {
                '.git', '__pycache__', '.venv', 'venv', 'env',
                'node_modules', '.tox', '.pytest_cache', 'build', 'dist',
                '.eggs', '*.egg-info',
            }]

            for file in files:
                if file.endswith('.py'):
                    python_files.append(Path(root) / file)

        return python_files

    def _get_module_name(self, filepath: Path) -> str:
        """Convert file path to module name.

        Args:
            filepath: Path to the Python file.

        Returns:
            str: The Python module name derived from the file path.
        """
        try:
            relative = filepath.relative_to(self.repo_path)
            parts = list(relative.parts)
            if parts[-1] == '__init__.py':
                parts = parts[:-1]
            else:
                parts[-1] = parts[-1].replace('.py', '')
            return '.'.join(parts)
        except ValueError:
            return filepath.stem

    def _process_file(self, filepath: Path) -> None:
        """Process a single Python file.

        Args:
            filepath: Path to the Python file to process.
        """
        try:
            content = filepath.read_text(encoding='utf-8')
        except Exception:
            try:
                content = filepath.read_text(encoding='latin-1')
            except Exception:
                return

        try:
            tree = ast.parse(content, filename=str(filepath))
        except SyntaxError:
            return

        module_name = self._get_module_name(filepath)
        self.graph.modules.add(module_name)

        visitor = CallGraphVisitor(str(filepath), module_name)
        visitor.visit(tree)

        # Add functions to graph
        for func in visitor.functions.values():
            self.graph.add_function(func)

    def _resolve_edges(self) -> None:
        """Resolve call edges between functions.

        Builds a lookup table of function names and resolves call references
        to their fully qualified names, preferring same-module matches.
        """
        # Build a lookup table for function names
        name_to_qualified: Dict[str, List[str]] = {}
        for qualified_name, func in self.graph.functions.items():
            simple_name = func.name
            if simple_name not in name_to_qualified:
                name_to_qualified[simple_name] = []
            name_to_qualified[simple_name].append(qualified_name)

        # Resolve calls - iterate over a copy of calls to avoid modification during iteration
        for qualified_name, func in self.graph.functions.items():
            resolved_calls = set()
            original_calls = list(func.calls)  # Create a copy to iterate
            for call in original_calls:
                # Try exact match first
                if call in self.graph.functions:
                    resolved_calls.add(call)
                    self.graph.add_edge(qualified_name, call)
                # Try simple name match
                elif call in name_to_qualified:
                    # Prefer same module
                    module = qualified_name.rsplit('.', 1)[0] if '.' in qualified_name else ''
                    best_match = None
                    for candidate in name_to_qualified[call]:
                        if candidate.startswith(module):
                            best_match = candidate
                            break
                    if best_match is None and name_to_qualified[call]:
                        best_match = name_to_qualified[call][0]
                    if best_match:
                        resolved_calls.add(best_match)
                        self.graph.add_edge(qualified_name, best_match)
            func.calls = resolved_calls


def build_call_graph(repo_path: str) -> CallGraph:
    """
    Build a call graph for a repository.

    Args:
        repo_path: Path to the repository.

    Returns:
        The constructed CallGraph.
    """
    builder = CallGraphBuilder(repo_path)
    return builder.build()
