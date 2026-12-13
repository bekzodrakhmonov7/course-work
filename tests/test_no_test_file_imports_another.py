"""A helper shared by test files lives in a helper module of tests/ (chat, hubs, pages, ...), never in a test file:
no file of tests/ imports from a `test_*` module."""

import ast
from pathlib import Path


def test_no_file_of_the_tests_imports_from_a_test_file():
    imports = []
    for path in sorted(Path(__file__).parent.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom):
                modules = [node.module or ""]
                # `from tests import test_x` and `from . import test_x` name the test file as what is imported.
                if node.module in (None, "tests"):
                    modules += [f"{node.module or ''}.{alias.name}" for alias in node.names]
            elif isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            else:
                continue
            imports += [f"{path.name}:{node.lineno} {m}" for m in modules if m.split(".")[-1].startswith("test_")]
    assert imports == []
