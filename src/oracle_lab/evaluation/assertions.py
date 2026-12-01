"""Conservative check that a generated test contains an assertion.

``ast.parse`` looks for ``assert`` or ``pytest.raises``. It does not execute
the test and it does not decide whether the assertion encodes the right
behaviour.
"""

from __future__ import annotations

import ast

from oracle_lab.models import GeneratedTestCase, GeneratedTestSuite


def assertion_bearing(case: GeneratedTestCase) -> bool:
    """Return whether the test function contains an assertion-shaped statement."""
    try:
        tree = ast.parse(case.source)
    except SyntaxError:
        return False
    functions = [node for node in tree.body if isinstance(node, ast.FunctionDef)]
    if len(functions) != 1:
        return False
    return any(_is_assertion(node) for node in ast.walk(functions[0]))


def syntactically_valid(case: GeneratedTestCase) -> bool:
    """Return whether the stored source parses. Parsing does not run it."""
    try:
        ast.parse(case.source)
    except SyntaxError:
        return False
    return True


def count_assertions(suite: GeneratedTestSuite) -> tuple[int, int]:
    """Return ``(syntactically valid cases, assertion-bearing cases)``."""
    valid = sum(syntactically_valid(case) for case in suite.cases)
    bearing = sum(assertion_bearing(case) for case in suite.cases)
    return valid, bearing


def _is_assertion(node: ast.AST) -> bool:
    if isinstance(node, ast.Assert):
        return True
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Attribute) and func.attr == "raises":
        return True
    return isinstance(func, ast.Name) and func.id == "raises"
