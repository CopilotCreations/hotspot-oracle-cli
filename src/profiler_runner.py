"""
Profiler Runner Module

Handles runtime profiling of Python code using cProfile.
Captures per-function metrics including total time, cumulative time, and call count.
"""

import cProfile
import pstats
import subprocess
import sys
import tempfile
import os
from pathlib import Path
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from io import StringIO


@dataclass
class FunctionStats:
    """Statistics for a single function from profiling."""
    filename: str
    lineno: int
    function_name: str
    ncalls: int
    tottime: float  # Total time spent in this function (excluding subfunctions)
    cumtime: float  # Cumulative time (including subfunctions)
    callers: Dict[str, int] = field(default_factory=dict)
    callees: Dict[str, int] = field(default_factory=dict)

    @property
    def full_name(self) -> str:
        """Return fully qualified function name.

        Returns:
            A string in the format 'filename:lineno:function_name'.
        """
        return f"{self.filename}:{self.lineno}:{self.function_name}"

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization.

        Returns:
            A dictionary containing all function statistics fields.
        """
        return {
            "filename": self.filename,
            "lineno": self.lineno,
            "function_name": self.function_name,
            "ncalls": self.ncalls,
            "tottime": self.tottime,
            "cumtime": self.cumtime,
            "callers": self.callers,
            "callees": self.callees,
        }


@dataclass
class ProfilingResult:
    """Result of a profiling run."""
    success: bool
    stats: Dict[str, FunctionStats] = field(default_factory=dict)
    error_message: Optional[str] = None
    total_time: float = 0.0
    pstats_obj: Optional[pstats.Stats] = None

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization.

        Returns:
            A dictionary containing profiling result fields with nested stats.
        """
        return {
            "success": self.success,
            "stats": {k: v.to_dict() for k, v in self.stats.items()},
            "error_message": self.error_message,
            "total_time": self.total_time,
        }


class ProfilerRunner:
    """Runs profiling on Python code and collects metrics."""

    def __init__(self, repo_path: str):
        """
        Initialize the profiler runner.

        Args:
            repo_path: Path to the repository to profile.
        """
        self.repo_path = Path(repo_path).resolve()

    def detect_test_runner(self) -> Optional[str]:
        """
        Detect the available test runner in the repository.

        Returns:
            The test runner command if found, None otherwise.
        """
        # Check for pytest
        pytest_ini = self.repo_path / "pytest.ini"
        pyproject_toml = self.repo_path / "pyproject.toml"
        setup_cfg = self.repo_path / "setup.cfg"
        tests_dir = self.repo_path / "tests"

        if pytest_ini.exists() or tests_dir.exists():
            return "pytest"

        if pyproject_toml.exists():
            try:
                content = pyproject_toml.read_text()
                if "[tool.pytest" in content:
                    return "pytest"
            except Exception:
                pass

        if setup_cfg.exists():
            try:
                content = setup_cfg.read_text()
                if "[tool:pytest]" in content:
                    return "pytest"
            except Exception:
                pass

        # Check for unittest
        if tests_dir.exists():
            return "unittest"

        return None

    def run_with_pytest(self) -> ProfilingResult:
        """
        Run profiling using pytest as the workload.

        Returns:
            ProfilingResult containing the profiling data.
        """
        return self._run_profiled_command([sys.executable, "-m", "pytest", "-x", "-q"])

    def run_with_entrypoint(self, entrypoint: str, args: Optional[List[str]] = None) -> ProfilingResult:
        """
        Run profiling using a specific entrypoint script.

        Args:
            entrypoint: Path to the script to run.
            args: Optional arguments to pass to the script.

        Returns:
            ProfilingResult containing the profiling data.
        """
        cmd = [sys.executable, entrypoint]
        if args:
            cmd.extend(args)
        return self._run_profiled_command(cmd)

    def run_with_unittest(self) -> ProfilingResult:
        """
        Run profiling using unittest as the workload.

        Returns:
            ProfilingResult containing the profiling data.
        """
        return self._run_profiled_command([sys.executable, "-m", "unittest", "discover", "-s", "tests"])

    def _run_profiled_command(self, cmd: List[str]) -> ProfilingResult:
        """
        Run a command with cProfile and collect stats.

        Args:
            cmd: Command to run.

        Returns:
            ProfilingResult containing the profiling data.
        """
        profile_output = tempfile.NamedTemporaryFile(suffix=".prof", delete=False)
        profile_output.close()

        try:
            # Construct profiling command
            profile_cmd = [
                sys.executable, "-m", "cProfile",
                "-o", profile_output.name,
            ] + cmd[1:]  # Skip the python executable from cmd

            # Run the profiled command
            result = subprocess.run(
                profile_cmd,
                cwd=str(self.repo_path),
                capture_output=True,
                text=True,
                timeout=300,  # 5 minute timeout
            )

            # Load and parse the profile stats
            if os.path.exists(profile_output.name) and os.path.getsize(profile_output.name) > 0:
                stats = pstats.Stats(profile_output.name)
                return self._parse_stats(stats)
            else:
                return ProfilingResult(
                    success=False,
                    error_message=f"Profiling produced no output. stderr: {result.stderr}"
                )

        except subprocess.TimeoutExpired:
            return ProfilingResult(
                success=False,
                error_message="Profiling timed out after 5 minutes"
            )
        except Exception as e:
            return ProfilingResult(
                success=False,
                error_message=str(e)
            )
        finally:
            try:
                os.unlink(profile_output.name)
            except Exception:
                pass

    def profile_code_directly(self, code: str, globals_dict: Optional[dict] = None) -> ProfilingResult:
        """
        Profile code directly using cProfile (for testing purposes).

        Args:
            code: Python code to profile.
            globals_dict: Global variables for the code execution.

        Returns:
            ProfilingResult containing the profiling data.
        """
        profiler = cProfile.Profile()
        try:
            if globals_dict is None:
                globals_dict = {"__builtins__": __builtins__}
            else:
                globals_dict = {"__builtins__": __builtins__, **globals_dict}
            
            # Compile the code first to catch syntax errors
            compiled = compile(code, "<profiled_code>", "exec")
            
            profiler.enable()
            exec(compiled, globals_dict)
            profiler.disable()

            # Create stats from profiler
            stream = StringIO()
            stats = pstats.Stats(profiler, stream=stream)
            return self._parse_stats(stats)

        except Exception as e:
            return ProfilingResult(
                success=False,
                error_message=str(e)
            )

    def _parse_stats(self, stats: pstats.Stats) -> ProfilingResult:
        """
        Parse pstats.Stats into our FunctionStats format.

        Args:
            stats: pstats.Stats object to parse.

        Returns:
            ProfilingResult containing the parsed data.
        """
        function_stats: Dict[str, FunctionStats] = {}
        total_time = 0.0

        # stats.stats is a dict: {(filename, lineno, funcname): (ncalls, totcalls, tottime, cumtime, callers)}
        for (filename, lineno, funcname), (ncalls, totcalls, tottime, cumtime, callers) in stats.stats.items():
            # Handle primitive calls vs recursive calls
            if isinstance(ncalls, tuple):
                ncalls = ncalls[0]

            key = f"{filename}:{lineno}:{funcname}"
            caller_dict = {}

            # Parse callers
            if callers:
                for caller_key, caller_stats in callers.items():
                    if isinstance(caller_key, tuple) and len(caller_key) == 3:
                        caller_name = f"{caller_key[0]}:{caller_key[1]}:{caller_key[2]}"
                        if isinstance(caller_stats, tuple):
                            caller_dict[caller_name] = caller_stats[0]
                        else:
                            caller_dict[caller_name] = caller_stats

            func_stat = FunctionStats(
                filename=filename,
                lineno=lineno,
                function_name=funcname,
                ncalls=ncalls,
                tottime=tottime,
                cumtime=cumtime,
                callers=caller_dict,
            )
            function_stats[key] = func_stat
            total_time += tottime

        # Build callees from callers (reverse mapping)
        for key, func_stat in function_stats.items():
            for caller_key, call_count in func_stat.callers.items():
                if caller_key in function_stats:
                    function_stats[caller_key].callees[key] = call_count

        return ProfilingResult(
            success=True,
            stats=function_stats,
            total_time=total_time,
            pstats_obj=stats,
        )


def run_profiler(repo_path: str, run_tests: bool = False, entrypoint: Optional[str] = None) -> ProfilingResult:
    """
    Main entry point for profiling.

    Args:
        repo_path: Path to the repository.
        run_tests: Whether to run tests as the workload.
        entrypoint: Optional specific entrypoint to run.

    Returns:
        ProfilingResult containing the profiling data.
    """
    runner = ProfilerRunner(repo_path)

    if entrypoint:
        return runner.run_with_entrypoint(entrypoint)

    if run_tests:
        test_runner = runner.detect_test_runner()
        if test_runner == "pytest":
            return runner.run_with_pytest()
        elif test_runner == "unittest":
            return runner.run_with_unittest()
        else:
            return ProfilingResult(
                success=False,
                error_message="No test runner detected in repository"
            )

    # Default: try to detect and run tests
    test_runner = runner.detect_test_runner()
    if test_runner == "pytest":
        return runner.run_with_pytest()
    elif test_runner == "unittest":
        return runner.run_with_unittest()

    return ProfilingResult(
        success=False,
        error_message="No entrypoint specified and no test runner detected"
    )
